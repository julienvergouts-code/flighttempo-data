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


def gfs(now, fhour, res):
    import pygrib  # noqa: imported here so the imagery part still runs without it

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
            i = hit[0]
            start = rows[i][0]
            end = rows[i + 1][0] - 1 if i + 1 < len(rows) else ""
            raw, _ = http(f"{AWS}/{stem}", headers={"Range": f"bytes={start}-{end}"})
            msg = pygrib.fromstring(raw)
            a = np.asarray(msg.values, dtype=np.float32)
            lats = msg.latlons()[0][:, 0]
            if lats[0] < lats[-1]:
                a = a[::-1]
            grids[key] = np.roll(a, a.shape[1] // 2, axis=1)  # 0..360 -> -180..180
            print(f"  {key}: {a.shape} min {np.nanmin(a):.1f} max {np.nanmax(a):.1f}")
        return c, grids
    raise RuntimeError("no recent GFS cycle found")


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
            cyc, g = gfs(now, a.fhour, "0p25")
            res = 0.25
        except Exception as e:
            print(f"0p25 failed ({e}); trying 1p00")
            cyc, g = gfs(now, a.fhour, "1p00")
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
