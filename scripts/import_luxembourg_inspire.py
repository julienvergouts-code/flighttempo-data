#!/usr/bin/env python3
"""Luxembourg designated points and VOR/DME from the INSPIRE air transport network files on data.public.lu (CC0).

No update cycle is stated, so this is a dated snapshot, not current AIRAC data. Run by hand to refresh.
Localiser and ILS units are left out; the files give no frequencies.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import sys
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
import fetch_faa_nasr_ifr as nasr  # noqa: E402

OUT = ROOT / "navigation" / "luxembourg_inspire"
API = "https://data.public.lu/api/1/datasets/{}/"
DATASETS = {"air": "684c1ab59bab58fe214c9ca3", "ground": "684c17e1538a706a91b6e9ce"}
USER_AGENT = "FlightTempo-Data-Maintenance/1.0"
STATION_TYPES = ("VOR", "VOR-DME", "VORTAC", "TACAN", "NDB")


def laea_to_wgs84(northing: float, easting: float) -> tuple[float, float]:
    """Inverse of EPSG:3035 (Lambert azimuthal equal area, GRS80). These files give northing first."""
    a, f = 6378137.0, 1 / 298.257222101
    e2 = f * (2 - f)
    e = math.sqrt(e2)
    lat0, lon0 = math.radians(52), math.radians(10)

    def q(phi):
        s = math.sin(phi)
        return (1 - e2) * (s / (1 - e2 * s * s) - math.log((1 - e * s) / (1 + e * s)) / (2 * e))

    qp = q(math.pi / 2)
    rq = a * math.sqrt(qp / 2)
    beta0 = math.asin(q(lat0) / qp)
    d = a * math.cos(lat0) / (math.sqrt(1 - e2 * math.sin(lat0) ** 2) * rq * math.cos(beta0))
    x, y = easting - 4321000.0, northing - 3210000.0
    rho = math.hypot(x / d, d * y)
    if rho == 0:
        return 52.0, 10.0
    c = 2 * math.asin(rho / (2 * rq))
    beta = math.asin(math.cos(c) * math.sin(beta0) + d * y * math.sin(c) * math.cos(beta0) / rho)
    lon = lon0 + math.atan2(x * math.sin(c),
                            d * rho * math.cos(beta0) * math.cos(c) - d * d * y * math.sin(beta0) * math.sin(c))
    lat = (beta + (e2 / 3 + 31 * e2 ** 2 / 180 + 517 * e2 ** 3 / 5040) * math.sin(2 * beta)
           + (23 * e2 ** 2 / 360 + 251 * e2 ** 3 / 3780) * math.sin(4 * beta)
           + (761 * e2 ** 3 / 45360) * math.sin(6 * beta))
    return round(math.degrees(lat), 6), round(math.degrees(lon), 6)


def features(raw: bytes, kind: str):
    """(designator, (lat, lon), navaid type) of every point feature of one kind."""
    tag = lambda e: e.tag.split("}")[1]
    root = ET.fromstring(raw)
    for member in root:
        if not len(member) or tag(member[0]) != kind:
            continue
        name, position, station = "", None, ""
        for element in member[0].iter():
            if tag(element) == "designator":
                name = (element.text or "").strip()
            elif tag(element) == "pos":
                position = laea_to_wgs84(*(float(v) for v in element.text.split()[:2]))
            elif tag(element) == "navaidType":
                station = next(iter(element.attrib.values()), "").rsplit("/", 1)[-1]
        if name and position:
            yield name, position, station


def build(air: bytes, ground: bytes, snapshot: str) -> dict[str, list[dict]]:
    source = f"LU_ANA_{snapshot}"
    fixes = [{"ident": i, "latitude": lat, "longitude": lon, "state_code": "LU", "icao_region_code": "EL",
              "fix_use": "", "source": source, "cycle_effective": snapshot}
             for i, (lat, lon), _ in features(air, "DesignatedPoint")]
    navaids = [{"ident": i, "type": kind, "name": i, "latitude": lat, "longitude": lon, "elevation_ft": "",
                "frequency": "", "state_code": "LU", "country_code": "LU", "status": "", "source": source,
                "cycle_effective": snapshot}
               for i, (lat, lon), kind in features(ground, "Navaid") if kind in STATION_TYPES]
    return {"fixes.csv": sorted(fixes, key=lambda r: r["ident"]), "navaids.csv": sorted(navaids, key=lambda r: r["ident"])}


def download(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=120) as response:
        return response.read(20 * 1024 * 1024)


def run(out: Path = OUT) -> None:
    raw, snapshot = {}, ""
    for name, dataset in DATASETS.items():
        info = json.loads(download(API.format(dataset)))
        if info.get("license") != "cc-zero":
            raise ValueError(f"{name}: licence is no longer CC0: {info.get('license')}")
        url = next(r["url"] for r in info["resources"] if r["format"] == "gml")
        raw[name] = download(url)
        if b"EPSG/0/3035" not in raw[name]:
            raise ValueError(f"{name}: unexpected coordinate system")
        snapshot = max(snapshot, info["last_update"][:10])
    tables = build(raw["air"], raw["ground"], snapshot)
    if len(tables["fixes.csv"]) < 50 or not tables["navaids.csv"]:
        raise ValueError(f"too few rows: {[(k, len(v)) for k, v in tables.items()]}")
    out.mkdir(parents=True, exist_ok=True)
    files = {}
    for name, rows in tables.items():
        buffer = io.StringIO(newline="")
        columns = nasr.FIX_COLUMNS if name == "fixes.csv" else nasr.NAVAID_COLUMNS
        writer = csv.DictWriter(buffer, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
        data = buffer.getvalue().encode("utf-8")
        (out / name).write_bytes(data)
        files[name] = {"recordCount": len(rows), "sha256": hashlib.sha256(data).hexdigest()}
    meta = {"provider": "Administration de la navigation aerienne / Geoportail (Luxembourg)",
            "sourceUrl": "https://data.public.lu/", "license": "CC0", "licenseStatus": "verified_commercial_open_licence",
            "attribution": "Source: data.public.lu (Luxembourg), CC0.", "snapshotDate": snapshot, "files": files}
    (out / "meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    print({k: v["recordCount"] for k, v in files.items()}, snapshot)


if __name__ == "__main__":
    run()
