#!/usr/bin/env python3
"""Cloud bases, tops and vertical cloud profile, worldwide, from NOAA GFS (CC0 / public domain), for the VSD.

Each run takes the latest complete GFS 0.25-degree run, reads only the needed GRIB messages (byte ranges from the
.idx files), thins to a 1-degree grid and writes two files per step:

  layers_fNNN.bin.gz   uint16 array [field][lat][lon], row-major, steps 6 to 48 h every 6 h
                        fields 0-5   low base, low top, middle base, middle top, high base, high top
                        fields 6-7   convective cloud base, convective cloud top
                                     (all in hundreds of feet of ISA pressure altitude, i.e. flight level)
                        field 8      cloud ceiling, hundreds of feet above mean sea level (model geopotential height)
                        fields 9-11  low, middle, high cloud cover, percent (0 to 100)
                        65535 = no cloud / no value at that point
                        Layer fields are GFS averages over the 6 h before the valid time; convective and
                        ceiling fields are instantaneous.
  profile_fNNN.bin.gz  uint8 array [level][lat][lon], steps 0 to 48 h every 6 h: cloud cover (percent) on
                        21 pressure levels from 1000 to 100 hPa (meta.profileLevels gives hPa and flight level)
  meta.json            run, valid times, field list, levels, grid, sha256 of every file, licence, attribution

Grid: 181 rows from +90 to -90, 360 columns from lon 0 eastwards, 1 degree apart (meta.grid).
The files go to the rolling release "cloud-layers-gfs-latest" (meta.json last).
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_winds_aloft import thin  # noqa: E402

BASE = "https://noaa-gfs-bdp-pds.s3.amazonaws.com"
LAYER_STEPS = list(range(6, 49, 6))
PROFILE_STEPS = list(range(0, 49, 6))
PROFILE_LEVELS = [1000, 975, 950, 925, 900, 850, 800, 750, 700, 650, 600, 550, 500, 450, 400, 350, 300, 250, 200,
                  150, 100]
MISSING = 65535
ATTRIBUTION = "Contains modified NOAA NCEP GFS data (CC0). Not endorsed by NOAA."

# (name in the meta, GRIB variable, GRIB level text, kind); kind: "ave" = 6-h average, "inst" = instantaneous
LAYER_FIELDS = [
    ("lowBase", "PRES", "low cloud bottom level", "ave"),
    ("lowTop", "PRES", "low cloud top level", "ave"),
    ("midBase", "PRES", "middle cloud bottom level", "ave"),
    ("midTop", "PRES", "middle cloud top level", "ave"),
    ("highBase", "PRES", "high cloud bottom level", "ave"),
    ("highTop", "PRES", "high cloud top level", "ave"),
    ("convBase", "PRES", "convective cloud bottom level", "inst"),
    ("convTop", "PRES", "convective cloud top level", "inst"),
    ("ceiling", "HGT", "cloud ceiling", "inst"),
    ("lowCover", "LCDC", "low cloud layer", "ave"),
    ("midCover", "MCDC", "middle cloud layer", "ave"),
    ("highCover", "HCDC", "high cloud layer", "ave"),
]


def pressure_altitude_hft(pa: np.ndarray) -> np.ndarray:
    """Pressure in Pa -> ISA pressure altitude in hundreds of feet (NaN where pressure is missing or not physical)."""
    hpa = np.where((pa > 500) & (pa < 110000), pa / 100.0, np.nan)
    with np.errstate(invalid="ignore", divide="ignore"):
        tropo = (1 - (hpa / 1013.25) ** 0.190263) * 145366.45
        strato = 36089.24 + 20805.8 * np.log(226.32 / hpa)
        ft = np.where(hpa >= 226.32, tropo, strato)
    return ft / 100.0


def to_u16(values: np.ndarray, hi: int = 1000) -> np.ndarray:
    """Rounded, clipped to 0..hi, NaN -> MISSING."""
    out = np.full(values.shape, MISSING, dtype=np.uint16)
    ok = np.isfinite(values)
    out[ok] = np.clip(np.rint(values[ok]), 0, hi).astype(np.uint16)
    return out


def encode_layers(fields: dict[str, np.ndarray]) -> bytes:
    """fields[name] = 1-degree grid in GRIB units (Pa, m, %) with NaN for no cloud -> raw uint16 bytes."""
    planes = []
    for name, var, _, _ in LAYER_FIELDS:
        v = fields[name]
        if var == "PRES":
            planes.append(to_u16(pressure_altitude_hft(v)))
        elif var == "HGT":
            ok = np.isfinite(v) & (v > -500) & (v < 20000)          # GFS uses ~20 km and above for "no ceiling"
            planes.append(to_u16(np.where(ok, v / 0.3048 / 100.0, np.nan)))
        else:
            planes.append(to_u16(v, hi=100))
    return np.stack(planes).tobytes(order="C")


def decode_layers(raw: bytes, rows: int = 181, cols: int = 360) -> np.ndarray:
    return np.frombuffer(raw, dtype=np.uint16).reshape(len(LAYER_FIELDS), rows, cols).copy()


def encode_profile(fields: dict[int, np.ndarray]) -> bytes:
    planes = [np.clip(np.rint(np.nan_to_num(fields[lv], nan=0.0)), 0, 100) for lv in PROFILE_LEVELS]
    return np.stack(planes).astype(np.uint8).tobytes(order="C")


def decode_profile(raw: bytes, rows: int = 181, cols: int = 360) -> np.ndarray:
    return np.frombuffer(raw, dtype=np.uint8).reshape(len(PROFILE_LEVELS), rows, cols).copy()


def parse_idx(text: str) -> list[dict]:
    """GFS .idx lines 'n:offset:d=YYYYMMDDHH:VAR:LEVEL:FCST:' -> records with offset and length (None = to EOF)."""
    recs = []
    for line in text.splitlines():
        parts = line.split(":")
        if len(parts) < 6:
            continue
        recs.append({"offset": int(parts[1]), "var": parts[3], "level": parts[4], "fcst": parts[5]})
    for a, b in zip(recs, recs[1:]):
        a["length"] = b["offset"] - a["offset"]
    if recs:
        recs[-1]["length"] = None
    return recs


def select(recs: list[dict], step: int) -> dict[tuple, dict]:
    """Records we need for one step, keyed ('layer', name) or ('profile', hPa)."""
    out = {}
    for r in recs:
        if step in LAYER_STEPS:
            for name, var, level, kind in LAYER_FIELDS:
                if r["var"] != var or r["level"] != level:
                    continue
                is_ave = "ave" in r["fcst"]
                if (kind == "ave") == is_ave and ("layer", name) not in out:
                    out[("layer", name)] = r
        if r["var"] == "TCDC" and r["level"].endswith(" mb") and "ave" not in r["fcst"]:
            lv = int(r["level"].split()[0])
            if lv in PROFILE_LEVELS:
                out[("profile", lv)] = r
    return out


def url(run: datetime, step: int, ext: str = "") -> str:
    d, h = run.strftime("%Y%m%d"), run.strftime("%H")
    return f"{BASE}/gfs.{d}/{h}/atmos/gfs.t{h}z.pgrb2.0p25.f{step:03d}{ext}"


def session():
    import requests
    from requests.adapters import HTTPAdapter
    from urllib3.util.retry import Retry

    s = requests.Session()
    s.headers["User-Agent"] = "flighttempo-data cloud-layers (github.com/julienvergouts-code/flighttempo-data)"
    retry = Retry(total=6, backoff_factor=10, status_forcelist=[429, 500, 502, 503, 504],
                  allowed_methods=["GET", "HEAD"], raise_on_status=False)
    s.mount("https://", HTTPAdapter(max_retries=retry, pool_maxsize=16))
    return s


def latest_run(s, now: datetime | None = None) -> datetime:
    now = now or datetime.now(timezone.utc)
    run = now.replace(minute=0, second=0, microsecond=0, hour=now.hour - now.hour % 6)
    for _ in range(8):
        if s.head(url(run, PROFILE_STEPS[-1], ".idx"), timeout=30).status_code == 200:
            return run
        run -= timedelta(hours=6)
    raise RuntimeError("no complete GFS run found in the last 48 h")


def fetch_fields(s, run: datetime):
    """Returns (layers[step][name], profile[step][hPa]) on the 1-degree grid, NaN where GFS has no value."""
    import pygrib

    jobs = []
    for step in PROFILE_STEPS:
        r = s.get(url(run, step, ".idx"), timeout=60)
        r.raise_for_status()
        sel = select(parse_idx(r.text), step)
        need = len(PROFILE_LEVELS) + (len(LAYER_FIELDS) if step in LAYER_STEPS else 0)
        if len(sel) != need:
            missing = [f[0] for f in LAYER_FIELDS if ("layer", f[0]) not in sel] if step in LAYER_STEPS else []
            missing += [lv for lv in PROFILE_LEVELS if ("profile", lv) not in sel]
            raise RuntimeError(f"f{step:03d}: {len(sel)} of {need} fields in the index, missing {missing}")
        jobs += [(step, key, rec) for key, rec in sel.items()]

    def get(job):
        step, key, rec = job
        end = "" if rec["length"] is None else rec["offset"] + rec["length"] - 1
        resp = s.get(url(run, step), headers={"Range": f"bytes={rec['offset']}-{end}"}, timeout=120)
        if resp.status_code != 206:
            raise RuntimeError(f"f{step:03d} {key}: HTTP {resp.status_code}")
        g = pygrib.fromstring(resp.content)
        lats, lons = g.latlons()
        vals = np.ma.filled(np.ma.asarray(g.values, dtype=np.float64), np.nan)
        vals[np.abs(vals) > 1e19] = np.nan                       # GRIB "missing" without a bitmap
        grid, _ = thin(vals, lats, lons)
        return step, key, grid

    layers = {s_: {} for s_ in LAYER_STEPS}
    profile = {s_: {} for s_ in PROFILE_STEPS}
    with ThreadPoolExecutor(16) as pool:
        for step, (kind, name), grid in pool.map(get, jobs):
            (layers if kind == "layer" else profile)[step][name] = grid
    return layers, profile


def write(out: Path, run: datetime, layers: dict, profile: dict) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    files = []

    def put(name, raw, step, kind):
        data = gzip.compress(raw, compresslevel=9, mtime=0)
        (out / name).write_bytes(data)
        files.append({"file": name, "kind": kind, "step": step,
                      "validUtc": (run + timedelta(hours=step)).isoformat(),
                      "sizeBytes": len(data), "sha256": hashlib.sha256(data).hexdigest()})

    for step in LAYER_STEPS:
        put(f"layers_f{step:03d}.bin.gz", encode_layers(layers[step]), step, "layers")
    for step in PROFILE_STEPS:
        put(f"profile_f{step:03d}.bin.gz", encode_profile(profile[step]), step, "profile")
    fl = pressure_altitude_hft(np.array([lv * 100.0 for lv in PROFILE_LEVELS]))
    meta = {
        "schema": 1,
        "model": "NOAA NCEP GFS 0.25 deg, thinned to 1 deg",
        "runUtc": run.isoformat(),
        "generatedAtUtc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "layerFields": [{"index": i, "name": n, "unit": ("percent" if v not in ("PRES", "HGT")
                                                        else "hundreds of ft MSL (model height)" if v == "HGT"
                                                        else "hundreds of ft ISA pressure altitude (FL)"),
                         "timing": "6 h average before valid time" if k == "ave" else "instantaneous"}
                        for i, (n, v, _, k) in enumerate(LAYER_FIELDS)],
        "missingValue": MISSING,
        "profileLevels": [{"index": i, "hPa": lv, "flightLevel": int(round(f))}
                          for i, (lv, f) in enumerate(zip(PROFILE_LEVELS, fl))],
        "encoding": {"layers": "uint16 [field][lat][lon] row-major", "profile": "uint8 [level][lat][lon] row-major, percent"},
        "grid": {"rows": 181, "cols": 360, "lat0": 90.0, "dlat": -1.0, "lon0": 0.0, "dlon": 1.0},
        "files": files,
        "license": "CC0 1.0 (NOAA Open Data Dissemination)",
        "licenseUrl": "https://creativecommons.org/publicdomain/zero/1.0/",
        "attribution": ATTRIBUTION,
    }
    (out / "meta.json").write_text(json.dumps(meta, indent=1) + "\n", encoding="utf-8")
    return meta


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    s = session()
    run = latest_run(s)
    layers, profile = fetch_fields(s, run)
    meta = write(a.out, run, layers, profile)
    print(json.dumps({"runUtc": meta["runUtc"], "files": len(meta["files"]),
                      "bytes": sum(f["sizeBytes"] for f in meta["files"])}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
