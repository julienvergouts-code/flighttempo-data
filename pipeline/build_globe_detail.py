"""Detail tiles for the 3D globe: 5 x 5 degree blocks along the flight legs.

Each block gets
  detail/h_<id>.png  400 x 400 heights (about 1.4 km), 16 bit in red/green, value = metres + 500
  detail/i_<id>.jpg  1024 x 1024 NASA Blue Marble imagery (about 540 m per pixel) from NASA EOSDIS GIBS
and detail/index.json lists them. Blocks with no land are skipped (the base globe is enough over open sea).

Terrain: Copernicus GLO-30 derived FTTR tiles (400 cells per degree) from the terrain-world-v1 block zips.
"""
import argparse
import io
import json
import math
import sys
import zipfile
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
import terrain_tiles as tt  # noqa: E402
from build_globe_weather import gibs  # noqa: E402
from pack_terrain_blocks import block_id, block_origin, tile_coords  # noqa: E402

DEG = 5          # detail block size
OUT_CELLS = 400  # heights per block side
IMG_PX = 1024
BUFFER_DEG = 1.0


def blocks_for_legs(legs) -> list[tuple[int, int]]:
    need = set()
    for leg in legs:
        for lat, lon in leg["p"]:
            cl = max(0.2, math.cos(math.radians(lat)))
            for dlat in (-BUFFER_DEG, 0, BUFFER_DEG):
                for dlon in (-BUFFER_DEG / cl, 0, BUFFER_DEG / cl):
                    la, lo = lat + dlat, ((lon + dlon + 180) % 360) - 180
                    if -60 <= la < 84:
                        need.add((math.floor(la / DEG) * DEG, math.floor(lo / DEG) * DEG))
    return sorted(need)


def terrain_zips_for(blocks) -> list[str]:
    names = set()
    for la0, lo0 in blocks:
        for la in range(la0, la0 + DEG):
            for lo in range(lo0, lo0 + DEG):
                names.add(f"terrain-{block_id(*block_origin(la, lo))}.zip")
    return sorted(names)


class TileSource:
    def __init__(self, src: Path):
        self.src, self.cache = src, {}

    def tile(self, lat0, lon0):
        name = self.src / f"terrain-{block_id(*block_origin(lat0, lon0))}.zip"
        if name not in self.cache:
            idx = {}
            if name.exists():
                zf = zipfile.ZipFile(name)
                for n in zf.namelist():
                    if n.endswith(".fttr"):
                        idx[tile_coords(Path(n).name)] = (zf, n)
            self.cache[name] = idx
        hit = self.cache[name].get((lat0, lon0))
        if not hit:
            return None
        return tt.decode_tile(hit[0].read(hit[1]))[2]


def block_heights(src: TileSource, la0, lo0):
    n = tt.CELLS
    mosaic = np.zeros((DEG * n, DEG * n), np.float32)
    found = False
    for i in range(DEG):            # rows north -> south
        for j in range(DEG):
            g = src.tile(la0 + DEG - 1 - i, lo0 + j)
            if g is not None:
                found = True
                mosaic[i * n:(i + 1) * n, j * n:(j + 1) * n] = g
    if not found:
        return None
    f = mosaic.shape[0] // OUT_CELLS
    return mosaic.reshape(OUT_CELLS, f, OUT_CELLS, f).mean(axis=(1, 3))


def png_rgb16(m: np.ndarray, path: Path):
    v = np.clip(np.rint(m).astype(np.int32) + 500, 0, 65535)
    rgb = np.zeros(m.shape + (3,), np.uint8)
    rgb[..., 0], rgb[..., 1] = v >> 8, v & 255
    Image.fromarray(rgb, "RGB").save(path, optimize=True)


def block_image(la0, lo0):
    q_bbox = f"{la0},{lo0},{la0 + DEG},{lo0 + DEG}"
    import urllib.parse
    from build_globe_weather import GIBS, http
    for layer in ("BlueMarble_NextGeneration", "BlueMarble_ShadedRelief_Bathymetry"):
        q = dict(SERVICE="WMS", REQUEST="GetMap", VERSION="1.3.0", LAYERS=layer, STYLES="", CRS="EPSG:4326",
                 BBOX=q_bbox, WIDTH=IMG_PX, HEIGHT=IMG_PX, FORMAT="image/jpeg")
        try:
            body, ctype = http(GIBS + "?" + urllib.parse.urlencode(q), timeout=180)
            if ctype.startswith("image/"):
                return Image.open(io.BytesIO(body)).convert("RGB"), layer
            print(f"  {layer}: {ctype} {body[:120]!r}")
        except Exception as e:
            print(f"  {layer}: {e}")
    return None, None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(ROOT / "viewer/globe/globe_data.json"))
    ap.add_argument("--src", help="folder with terrain-*.zip blocks")
    ap.add_argument("--out", default=str(ROOT / "viewer/globe/detail"))
    ap.add_argument("--list-zips", action="store_true")
    a = ap.parse_args()
    legs = json.load(open(a.data))["legs"]
    blocks = blocks_for_legs(legs)
    if a.list_zips:
        print("\n".join(terrain_zips_for(blocks)))
        return 0
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    src = TileSource(Path(a.src))
    index = []
    for la0, lo0 in blocks:
        bid = f"{'N' if la0 >= 0 else 'S'}{abs(la0):02d}{'E' if lo0 >= 0 else 'W'}{abs(lo0):03d}"
        h = block_heights(src, la0, lo0)
        if h is None or h.max() <= 0:
            continue
        img, layer = block_image(la0, lo0)
        if img is None:
            print(f"{bid}: no imagery, skipped")
            continue
        png_rgb16(h, out / f"h_{bid}.png")
        img.save(out / f"i_{bid}.jpg", quality=82, optimize=True)
        index.append({"id": bid, "lat0": la0, "lon0": lo0, "deg": DEG, "maxM": int(h.max()), "imagery": layer})
        print(f"{bid}: max {int(h.max())} m, {layer}")
    (out / "index.json").write_text(json.dumps({"deg": DEG, "cells": OUT_CELLS, "imagePx": IMG_PX, "heightOffset": 500,
        "sources": {"terrain": "Copernicus GLO-30 (via FlightTempo FTTR tiles), mean of 5 x 5 cells",
                    "imagery": "NASA Blue Marble Next Generation via NASA EOSDIS GIBS"}, "blocks": index}, indent=0))
    print(f"{len(index)} of {len(blocks)} blocks written")
    return 0 if index else 1


if __name__ == "__main__":
    sys.exit(main())
