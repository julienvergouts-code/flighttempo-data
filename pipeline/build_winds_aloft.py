#!/usr/bin/env python3
"""Winds and temperatures aloft, worldwide, from ECMWF open data (IFS, CC BY 4.0), as small files for the app.

Each run takes the latest IFS forecast, keeps u, v and t on 9 pressure levels (FL050 to FL450) for steps 0 to 48 h
every 6 h, thins the 0.25-degree grid to 1 degree and writes one gzip file per step:

  winds_fNNN.bin.gz   int8 array [level][u, v, t][lat][lon], row-major
                      u, v: units of 2 kt (value * 2 = knots; east and north components)
                      t:    degrees Celsius
                      lat:  181 rows from +90 to -90; lon: 360 columns from meta.lon0 eastwards, 1 degree apart
  meta.json           run time, valid time of each step, levels (hPa and ISA pressure altitude), grid, sha256 of
                      every file, licence and attribution

The files go to the rolling release "winds-aloft-latest" (meta.json last, so a reader never sees a meta that
points at files not yet uploaded). The repository holds only the descriptor (weather/winds_aloft/).
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

LEVELS_HPA = [850, 700, 600, 500, 400, 300, 250, 200, 150]
STEPS = list(range(0, 49, 6))
PARAMS = ["u", "v", "t"]
MS_TO_KT = 1.0 / 0.514444
UV_UNIT_KT = 2.0
ATTRIBUTION = ("Contains modified ECMWF open data (IFS), "
               "licensed under CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/).")


def isa_pressure_altitude_ft(hpa: float) -> int:
    """ICAO standard atmosphere pressure altitude (troposphere formula, and the isothermal layer above 226.32 hPa)."""
    if hpa >= 226.32:
        return int(round((1 - (hpa / 1013.25) ** 0.190263) * 145366.45))
    return int(round(36089.24 + 20805.8 * np.log(226.32 / hpa)))


def encode_step(fields: dict[tuple[str, int], np.ndarray]) -> bytes:
    """fields[(param, hPa)] = 2-D array on the 1-degree grid (u, v in m/s; t in K) -> raw int8 bytes."""
    planes = []
    for level in LEVELS_HPA:
        u, v, t = (fields[(p, level)] for p in PARAMS)
        planes.append(np.clip(np.rint(u * MS_TO_KT / UV_UNIT_KT), -127, 127))
        planes.append(np.clip(np.rint(v * MS_TO_KT / UV_UNIT_KT), -127, 127))
        planes.append(np.clip(np.rint(t - 273.15), -128, 127))
    return np.stack(planes).astype(np.int8).tobytes(order="C")


def decode_step(raw: bytes, rows: int = 181, cols: int = 360) -> np.ndarray:
    """Inverse view, for tests and checks: array [level, param, lat, lon] in kt (u, v) and degC (t)."""
    a = np.frombuffer(raw, dtype=np.int8).reshape(len(LEVELS_HPA), 3, rows, cols).astype(np.float32)
    a[:, :2] *= UV_UNIT_KT
    return a


def thin(values: np.ndarray, lats: np.ndarray, lons: np.ndarray) -> tuple[np.ndarray, float]:
    """0.25-degree global grid -> every 4th point (1 degree), north to south; returns (grid, first longitude)."""
    if lats[0, 0] < lats[-1, 0]:
        values, lats, lons = values[::-1], lats[::-1], lons[::-1]
    step = int(round(1.0 / abs(lons[0, 1] - lons[0, 0])))
    grid = values[::step, ::step]
    if grid.shape != (181, 360):
        raise ValueError(f"unexpected grid after thinning: {grid.shape}")
    return np.asarray(grid, dtype=np.float32), float(lons[0, 0])


BASES = {"ecmwf": "https://data.ecmwf.int/forecasts",
         "aws": "https://ecmwf-forecasts.s3.eu-central-1.amazonaws.com"}


def step_url(base: str, run: datetime, step: int, ext: str) -> str:
    d, h = run.strftime("%Y%m%d"), run.strftime("%H")
    return f"{base}/{d}/{h}z/ifs/0p25/oper/{d}{h}0000-{step}h-oper-fc.{ext}"


def latest_run(session, base: str, now: datetime | None = None) -> datetime:
    """Newest 00/06/12/18z run whose last needed step is already published."""
    now = now or datetime.now(timezone.utc)
    run = now.replace(minute=0, second=0, microsecond=0, hour=now.hour - now.hour % 6)
    for _ in range(8):
        if session.head(step_url(base, run, STEPS[-1], "index"), timeout=30).status_code == 200:
            return run
        run -= timedelta(hours=6)
    raise RuntimeError("no complete IFS run found in the last 48 h")


def wanted(index_text: str) -> list[tuple[int, int]]:
    """Byte ranges (offset, length) of u, v, t on our pressure levels, from an ECMWF .index file (JSON lines)."""
    out = []
    for line in index_text.splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        if rec.get("levtype") == "pl" and rec.get("param") in PARAMS and int(rec.get("levelist", -1)) in LEVELS_HPA:
            out.append((int(rec["_offset"]), int(rec["_length"])))
    return sorted(out)


def fetch(target: Path, source: str) -> datetime:
    """Download only the needed GRIB messages (byte ranges from the .index files), 16 at a time."""
    import requests
    from concurrent.futures import ThreadPoolExecutor

    from requests.adapters import HTTPAdapter
    from urllib3.util.retry import Retry

    session = requests.Session()
    session.headers["User-Agent"] = "flighttempo-data winds-aloft (github.com/julienvergouts-code/flighttempo-data)"
    # The ECMWF hosts drop connections or return 503 while a run is still being published: back off and retry.
    retry = Retry(total=6, backoff_factor=20, status_forcelist=[429, 500, 502, 503, 504],
                  allowed_methods=["GET", "HEAD"], raise_on_status=False)
    session.mount("https://", HTTPAdapter(max_retries=retry))
    base = BASES[source]
    run = latest_run(session, base)
    jobs = []
    for step in STEPS:
        index = session.get(step_url(base, run, step, "index"), timeout=60)
        index.raise_for_status()
        ranges = wanted(index.text)
        if len(ranges) != len(PARAMS) * len(LEVELS_HPA):
            raise RuntimeError(f"step {step}: {len(ranges)} matching fields in the index")
        jobs += [(step_url(base, run, step, "grib2"), off, length) for off, length in ranges]

    def get(job):
        url, off, length = job
        for attempt in range(4):
            r = session.get(url, headers={"Range": f"bytes={off}-{off + length - 1}"}, timeout=120)
            if r.status_code == 206 and len(r.content) == length:
                return r.content
        raise RuntimeError(f"range {off}+{length} of {url} failed ({r.status_code})")

    with ThreadPoolExecutor(16) as pool, target.open("wb") as fh:
        for chunk in pool.map(get, jobs):
            fh.write(chunk)
    return run


def build(out: Path, grib: Path, run: datetime) -> dict:
    import pygrib

    fields: dict[int, dict] = {s: {} for s in STEPS}
    lon0 = None
    with pygrib.open(str(grib)) as grbs:
        for g in grbs:
            step, level, name = int(g.step), int(g.level), g.shortName
            if step not in fields or level not in LEVELS_HPA or name not in PARAMS:
                continue
            lats, lons = g.latlons()
            grid, lon0 = thin(g.values, lats, lons)
            fields[step][(name, level)] = grid
    out.mkdir(parents=True, exist_ok=True)
    files = []
    for step in STEPS:
        missing = [(p, lv) for lv in LEVELS_HPA for p in PARAMS if (p, lv) not in fields[step]]
        if missing:
            raise RuntimeError(f"step {step}: missing {missing[:4]}")
        data = gzip.compress(encode_step(fields[step]), compresslevel=9, mtime=0)
        name = f"winds_f{step:03d}.bin.gz"
        (out / name).write_bytes(data)
        files.append({"file": name, "step": step, "validUtc": (run + timedelta(hours=step)).isoformat(),
                      "sizeBytes": len(data), "sha256": hashlib.sha256(data).hexdigest()})
    meta = {
        "schema": 1,
        "model": "ECMWF IFS (open data, 0.25 deg thinned to 1 deg)",
        "runUtc": run.isoformat(),
        "generatedAtUtc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "levels": [{"hPa": lv, "isaPressureAltitudeFt": isa_pressure_altitude_ft(lv),
                    "nominalFL": int(round(isa_pressure_altitude_ft(lv) / 1000.0)) * 10} for lv in LEVELS_HPA],
        "params": ["u", "v", "t"],
        "encoding": {"dtype": "int8", "order": "[level][u,v,t][lat][lon] row-major", "uvUnitKt": UV_UNIT_KT,
                     "tUnit": "degC", "uvMeaning": "u = towards east, v = towards north (wind TO components)"},
        "grid": {"rows": 181, "cols": 360, "lat0": 90.0, "dlat": -1.0, "lon0": lon0, "dlon": 1.0},
        "files": files,
        "license": "CC BY 4.0 (ECMWF open data, ECMWF Terms of Use)",
        "licenseUrl": "https://creativecommons.org/licenses/by/4.0/",
        "attribution": ATTRIBUTION,
    }
    (out / "meta.json").write_text(json.dumps(meta, indent=1) + "\n", encoding="utf-8")
    return meta


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--source", default="ecmwf", choices=sorted(BASES), help="data.ecmwf.int or its AWS mirror")
    a = ap.parse_args(argv)
    a.out.mkdir(parents=True, exist_ok=True)
    grib = a.out.parent / "ecmwf_pl.grib2"
    run = fetch(grib, a.source)
    meta = build(a.out, grib, run)
    print(json.dumps({"runUtc": meta["runUtc"], "files": len(meta["files"]),
                      "bytes": sum(f["sizeBytes"] for f in meta["files"])}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
