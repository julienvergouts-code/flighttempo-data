"""Fetch the weather and imagery layers for the 3D globe viewer.

Outputs (in --out, default viewer/globe/):
  clouds.png       GFS low/mid/high cloud cover (R/G/B, 0-255 = 0-100 %), equirectangular, lon -180..180, lat 90..-90
  wind250.png      GFS 250 hPa wind: R = u+128, G = v+128 (m/s), B = speed (m/s)
  bluemarble.jpg   NASA Blue Marble shaded relief + bathymetry (GIBS WMS, static)
  satellite.jpg    NASA GIBS VIIRS true colour mosaic of the previous UTC day
  weather_meta.json  cycle, valid time, sources and licences

Sources: NOAA GFS (US Government work, public domain) from the NOAA Open Data
Dissemination bucket on AWS; NASA EOSDIS GIBS imagery (NASA open data policy,
attribution requested). Anything that fails is reported and left out; the page
copes with missing layers.
"""
import argparse
import datetime as dt
import io
import json
import sys
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np
from PIL import Image

AWS = "https://noaa-gfs-bdp-pds.s3.amazonaws.com"
GIBS = "https://gibs.earthdata.nasa.gov/wms/epsg4326/best/wms.cgi"
FIELDS = {
    "low": ":LCDC:low cloud layer:",
    "mid": ":MCDC:middle cloud layer:",
    "high": ":HCDC:high cloud layer:",
    "u250": ":UGRD:250 mb:",
    "v250": ":VGRD:250 mb:",
}
UA = {"User-Agent": "flighttempo-data globe builder (github.com/julienvergouts-code/flighttempo-data)"}


def http(url, headers=None, timeout=180):
    req = urllib.request.Request(url, headers={**UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(), r.headers.get("Content-Type", "")


def cycles(now):
    base = now.replace(minute=0, second=0, microsecond=0)
    base -= dt.timedelta(hours=base.hour % 6)
    for k in range(10):
        yield base - dt.timedelta(hours=6 * k)


def parse_idx(text):
    rows = []
    for line in text.splitlines():
        parts = line.split(":")
        if len(parts) > 2 and parts[1].isdigit():
            rows.append((int(parts[1]), line))
    return rows


def fetch_field(stem, rows, i):
    import pygrib  # noqa: imported here so the imagery part still runs without it

    start = rows[i][0]
    end = rows[i + 1][0] - 1 if i + 1 < len(rows) else ""
    raw, _ = http(f"{AWS}/{stem}", headers={"Range": f"bytes={start}-{end}"})
    msg = pygrib.fromstring(raw)
    a = np.asarray(msg.values, dtype=np.float32)
    lats = msg.latlons()[0][:, 0]
    if lats[0] < lats[-1]:
        a = a[::-1]
    return np.roll(a, a.shape[1] // 2, axis=1)  # 0..360 -> -180..180


def gfs(now, fhour, res):
    for c in cycles(now):
        stem = f"gfs.{c:%Y%m%d}/{c:%H}/atmos/gfs.t{c:%H}z.pgrb2.{res}.f{fhour:03d}"
        try:
            idx, _ = http(f"{AWS}/{stem}.idx", timeout=60)
        except Exception as e:  # not published yet
            print(f"GFS {c:%Y-%m-%d %HZ} f{fhour:03d} {res}: no index ({e})")
            continue
        rows = parse_idx(idx.decode())
        grids = {}
        for key, pat in FIELDS.items():
            hit = [i for i, (_, line) in enumerate(rows) if pat in line]
            if not hit:
                raise RuntimeError(f"{key} not in {stem}.idx")
            a = grids[key] = fetch_field(stem, rows, hit[0])
            print(f"  {key}: {a.shape} min {np.nanmin(a):.1f} max {np.nanmax(a):.1f}")
        return c, grids, stem, rows
    raise RuntimeError("no recent GFS cycle found")


VOL_DZ_KM, VOL_NZ, VOL_COLS = 0.5, 28, 4          # 0-14 km in 0.5 km slices, atlas 4 slices wide
CONDENSATE = {"CLMR": 1.0, "ICMR": 1.0, "SNMR": 0.5}  # cloud water, cloud ice, snow (weighted)


def half_res(a):
    """0.25 deg -> 0.5 deg keeping the larger value (thin cloud is not averaged away)."""
    rows = np.maximum(a[:-1:2], a[1::2])
    rows = np.vstack([rows, a[-1:]])
    return np.maximum(rows[:, 0::2], rows[:, 1::2])


def cloud_volume(stem, rows, out):
    """3D cloud condensate on a regular altitude grid, from GFS isobaric levels and their geopotential height."""
    from concurrent.futures import ThreadPoolExecutor
    import re

    levels = {}
    for i, (_, line) in enumerate(rows):
        m = re.search(r":(CLMR|ICMR|SNMR|HGT):(\d+) mb:", line)
        if m and 150 <= int(m.group(2)) <= 1000:
            levels.setdefault(int(m.group(2)), {})[m.group(1)] = i
    use = sorted(p for p, v in levels.items() if "HGT" in v and "CLMR" in v and "ICMR" in v)
    if len(use) < 8:
        raise RuntimeError(f"only {len(use)} pressure levels with cloud water, ice and height")

    def level(p):
        v = levels[p]
        q = sum(w * half_res(np.nan_to_num(fetch_field(stem, rows, v[k]))) for k, w in CONDENSATE.items() if k in v)
        return p, half_res(fetch_field(stem, rows, v["HGT"])), np.maximum(q, 0)

    with ThreadPoolExecutor(8) as ex:
        got = sorted(ex.map(level, use), key=lambda r: -r[0])   # surface (1000 mb) first, height increasing
    hgt = np.stack([g[1] for g in got])            # (L, ny, nx) metres
    lq = np.log10(np.stack([g[2] for g in got]) + 1e-9)
    L, ny, nx = hgt.shape
    vol = np.zeros((VOL_NZ, ny, nx), np.uint8)
    for k in range(VOL_NZ):
        z = (k + 0.5) * VOL_DZ_KM * 1000
        j = np.clip((hgt <= z).sum(0) - 1, 0, L - 2)
        h0 = np.take_along_axis(hgt, j[None], 0)[0]
        h1 = np.take_along_axis(hgt, j[None] + 1, 0)[0]
        t = np.clip((z - h0) / np.maximum(h1 - h0, 1), 0, 1)
        v = np.take_along_axis(lq, j[None], 0)[0] * (1 - t) + np.take_along_axis(lq, j[None] + 1, 0)[0] * t
        vol[k] = np.clip((v + 6) / 3 * 255, 0, 255).round().astype(np.uint8)   # 0 = 1e-6 kg/kg or less, 255 = 1e-3
    rows_n = -(-VOL_NZ // VOL_COLS)
    atlas = np.zeros((rows_n * ny, VOL_COLS * nx), np.uint8)
    for k in range(VOL_NZ):
        r, c = divmod(k, VOL_COLS)
        atlas[r * ny:(r + 1) * ny, c * nx:(c + 1) * nx] = vol[k]
    Image.fromarray(atlas, "L").save(out / "clouds3d.png", optimize=True)
    filled = (vol > 50).mean()
    print(f"clouds3d.png: {L} levels {use[0]}-{use[-1]} mb -> {VOL_NZ} x {ny} x {nx}, {filled:.1%} cloudy voxels")
    return {"file": "clouds3d.png", "nx": nx, "ny": ny, "nz": VOL_NZ, "cols": VOL_COLS, "dzKm": VOL_DZ_KM,
            "topKm": VOL_NZ * VOL_DZ_KM, "pressureLevelsMb": use,
            "encoding": "value/255*3 - 6 = log10(condensate kg/kg); condensate = cloud water + cloud ice + 0.5 x snow; "
                        "slices bottom-up, atlas row-major, 0.5 deg grid lon -180..180, lat 90..-90; "
                        "heights from GFS geopotential height of each pressure level"}


def gibs(layer, w, h, time=None):
    q = dict(SERVICE="WMS", REQUEST="GetMap", VERSION="1.3.0", LAYERS=layer, STYLES="", CRS="EPSG:4326",
             BBOX="-90,-180,90,180", WIDTH=w, HEIGHT=h, FORMAT="image/jpeg")
    if time:
        q["TIME"] = time
    body, ctype = http(GIBS + "?" + urllib.parse.urlencode(q), timeout=300)
    if not ctype.startswith("image/"):
        raise RuntimeError(f"{layer}: {ctype} {body[:200]!r}")
    return Image.open(io.BytesIO(body)).convert("RGB")


def imagery(layers, time, out, name):
    for layer in layers:
        for w, h in ((4096, 2048), (2048, 1024)):
            try:
                im = gibs(layer, w, h, time)
                arr = np.asarray(im.reduce(8))
                if (arr.max(axis=2) > 20).mean() < 0.2:
                    raise RuntimeError("image is mostly empty")
                im.save(out / name, quality=85, optimize=True)
                print(f"{name}: {layer} {w}x{h} {time or ''}")
                return {"layer": layer, "width": w, "height": h, "date": time}
            except Exception as e:
                print(f"{name}: {layer} {w}x{h} failed: {e}")
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(Path(__file__).resolve().parents[1] / "viewer/globe"))
    ap.add_argument("--fhour", type=int, default=6)
    ap.add_argument("--skip-bluemarble", action="store_true")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    now = dt.datetime.now(dt.timezone.utc)
    meta = {"generatedAt": now.isoformat(timespec="seconds"), "layers": {}, "errors": []}

    try:
        try:
            cyc, g, stem, rows = gfs(now, a.fhour, "0p25")
            res = 0.25
        except Exception as e:
            print(f"0p25 failed ({e}); trying 1p00")
            cyc, g, stem, rows = gfs(now, a.fhour, "1p00")
            res = 1.0
        rgb = np.stack([g["low"], g["mid"], g["high"]], -1)
        Image.fromarray(np.clip(np.nan_to_num(rgb) * 2.55, 0, 255).round().astype(np.uint8)).save(out / "clouds.png", optimize=True)
        u, v = np.nan_to_num(g["u250"]), np.nan_to_num(g["v250"])
        w = np.stack([u + 128, v + 128, np.hypot(u, v)], -1)
        Image.fromarray(np.clip(w, 0, 255).round().astype(np.uint8)).save(out / "wind250.png", optimize=True)
        valid = cyc + dt.timedelta(hours=a.fhour)
        meta["layers"]["gfs"] = {
            "source": "NOAA GFS (NCEP), NOAA Open Data Dissemination on AWS",
            "licence": "US Government work, public domain",
            "cycle": cyc.isoformat(timespec="minutes"), "forecastHour": a.fhour,
            "validTime": valid.isoformat(timespec="minutes"),
            "cloudNote": f"cloud cover is the 0-{a.fhour} h average ending at the valid time",
            "resolutionDeg": res, "files": ["clouds.png", "wind250.png"],
            "encoding": {"clouds.png": "R low, G mid, B high cloud cover, value/2.55 = %",
                         "wind250.png": "R = u+128, G = v+128 (m/s, 250 hPa), B = speed m/s"},
        }
        try:
            if res == 0.25:
                meta["layers"]["gfs"]["volume"] = cloud_volume(stem, rows, out)
                meta["layers"]["gfs"]["files"].append("clouds3d.png")
        except Exception as e:
            print(f"3D cloud volume failed: {e}")
            meta["errors"].append(f"clouds3d: {e}")
    except Exception as e:
        print(f"GFS failed: {e}")
        meta["errors"].append(f"gfs: {e}")

    if not a.skip_bluemarble:
        bm = imagery(["BlueMarble_ShadedRelief_Bathymetry", "BlueMarble_NextGeneration"], None, out, "bluemarble.jpg")
        if bm:
            meta["layers"]["bluemarble"] = {**bm, "source": "NASA Blue Marble via NASA EOSDIS GIBS", "licence": "NASA open data, attribution requested"}
        else:
            meta["errors"].append("bluemarble: all requests failed")

    sat = None
    for back in (1, 2, 3):
        day = (now - dt.timedelta(days=back)).strftime("%Y-%m-%d")
        sat = imagery(["VIIRS_SNPP_CorrectedReflectance_TrueColor", "VIIRS_NOAA20_CorrectedReflectance_TrueColor",
                       "MODIS_Terra_CorrectedReflectance_TrueColor"], day, out, "satellite.jpg")
        if sat:
            break
    if sat:
        meta["layers"]["satellite"] = {**sat, "source": "NASA EOSDIS GIBS / Worldview", "licence": "NASA open data, attribution requested"}
    else:
        meta["errors"].append("satellite: all requests failed")

    (out / "weather_meta.json").write_text(json.dumps(meta, indent=1))
    print(json.dumps(meta, indent=1))
    return 0 if "gfs" in meta["layers"] else 1


if __name__ == "__main__":
    sys.exit(main())
