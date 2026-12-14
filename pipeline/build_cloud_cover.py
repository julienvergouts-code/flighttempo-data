#!/usr/bin/env python3
"""Cloud cover worldwide (total, low, medium, high), from ECMWF IFS open data (CC BY 4.0), as small files for the app.

Same forecast run and grid as the winds (build_winds_aloft.py): steps 0 to 48 h every 6 h, 0.25-degree GRIB thinned
to a 1-degree grid, one gzip file per step:

  cloud_fNNN.bin.gz   uint8 array [type][lat][lon], row-major, values = cover in percent (0 to 100)
                      type order: 0 total (tcc), 1 low (lcc), 2 medium (mcc), 3 high (hcc)
                      lat: 181 rows from +90 to -90; lon: 360 columns from meta.grid.lon0 eastwards, 1 degree apart
  meta.json           run time, valid time of each step, types, grid, sha256 of every file, licence, attribution

Cloud cover is the share of sky covered at each point (a fraction of the column, not cloud layers with heights).
Exact cloud layers would need cloud water or ice on pressure levels, which the open data does not provide.

The files go to the rolling release "cloud-cover-latest" (meta.json last). The repository holds only the descriptor.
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

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_winds_aloft import BASES, STEPS, latest_run, step_url, thin  # noqa: E402

CLOUD_PARAMS = ["tcc", "lcc", "mcc", "hcc"]          # total, low, medium, high cloud cover (fraction 0 to 1 in GRIB)
ATTRIBUTION = ("Contains modified ECMWF open data (IFS), "
               "licensed under CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/).")


def encode_step(fields: dict[str, np.ndarray]) -> bytes:
    """fields[param] = 2-D cover on the 1-degree grid, fraction 0 to 1 -> raw uint8 percent."""
    planes = [np.clip(np.rint(np.asarray(fields[p]) * 100.0), 0, 100) for p in CLOUD_PARAMS]
    return np.stack(planes).astype(np.uint8).tobytes(order="C")


def decode_step(raw: bytes, rows: int = 181, cols: int = 360) -> np.ndarray:
    """Array [type][lat][lon] in percent, for tests and checks."""
    return np.frombuffer(raw, dtype=np.uint8).reshape(len(CLOUD_PARAMS), rows, cols).copy()


def wanted(index_text: str) -> list[tuple[int, int]]:
    """Byte ranges (offset, length) of the cloud fields at the surface, from an ECMWF .index file (JSON lines)."""
    out = []
    for line in index_text.splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        if rec.get("levtype") == "sfc" and rec.get("param") in CLOUD_PARAMS:
            out.append((int(rec["_offset"]), int(rec["_length"])))
    return sorted(out)


def fetch(target: Path, source: str) -> datetime:
    """Download only the cloud GRIB messages (byte ranges from the .index files), 16 at a time."""
    import requests
    from concurrent.futures import ThreadPoolExecutor

    from requests.adapters import HTTPAdapter
    from urllib3.util.retry import Retry

    session = requests.Session()
    session.headers["User-Agent"] = "flighttempo-data cloud-cover (github.com/julienvergouts-code/flighttempo-data)"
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
        if len(ranges) != len(CLOUD_PARAMS):
            raise RuntimeError(f"step {step}: {len(ranges)} cloud fields in the index, expected {len(CLOUD_PARAMS)}")
        jobs += [(step_url(base, run, step, "grib2"), off, length) for off, length in ranges]

    def get(job):
        url, off, length = job
        for _ in range(4):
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
            step, name = int(g.step), g.shortName
            if step not in fields or name not in CLOUD_PARAMS:
                continue
            lats, lons = g.latlons()
            grid, lon0 = thin(g.values, lats, lons)
            fields[step][name] = grid
    out.mkdir(parents=True, exist_ok=True)
    files = []
    for step in STEPS:
        missing = [p for p in CLOUD_PARAMS if p not in fields[step]]
        if missing:
            raise RuntimeError(f"step {step}: missing {missing}")
        data = gzip.compress(encode_step(fields[step]), compresslevel=9, mtime=0)
        name = f"cloud_f{step:03d}.bin.gz"
        (out / name).write_bytes(data)
        files.append({"file": name, "step": step, "validUtc": (run + timedelta(hours=step)).isoformat(),
                      "sizeBytes": len(data), "sha256": hashlib.sha256(data).hexdigest()})
    meta = {
        "schema": 1,
        "model": "ECMWF IFS (open data, 0.25 deg thinned to 1 deg)",
        "runUtc": run.isoformat(),
        "generatedAtUtc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "types": [{"index": i, "param": p, "meaning": m} for i, (p, m) in enumerate(zip(
            CLOUD_PARAMS, ["total", "low", "medium", "high"]))],
        "encoding": {"dtype": "uint8", "order": "[type][lat][lon] row-major", "unit": "percent cover 0-100"},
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
    grib = a.out.parent / "ecmwf_cloud.grib2"
    run = fetch(grib, a.source)
    meta = build(a.out, grib, run)
    print(json.dumps({"runUtc": meta["runUtc"], "files": len(meta["files"]),
                      "bytes": sum(f["sizeBytes"] for f in meta["files"])}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
