#!/usr/bin/env python3
"""South Korea fixes, navaids and route segments from MOLIT's open data files on data.go.kr.

The files are published once a year ("no restriction on scope of use"), so this is a dated snapshot, not current
AIRAC data, and nothing is scheduled. Download the CSVs by hand and pass their folder:

    https://www.data.go.kr/data/15122874/fileData.do  FIX     -> fix.csv
    https://www.data.go.kr/data/15129124/fileData.do  NAVAID  -> nav.csv
    https://www.data.go.kr/data/15122908/fileData.do  routes  -> awy.csv

Only these data sets are used, never the Korean AIP, which needs permission for commercial use.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
import fetch_faa_nasr_ifr as nasr  # noqa: E402

OUT = ROOT / "navigation" / "korea_molit"
REFERENCE = ROOT / "navigation" / "navaids" / "navaids.csv"  # OurAirports, to catch wrong station positions
SNAPSHOT = "2025-08-25"
NAVAID_TYPES = {"VOR": "VOR", "VOR_DME": "VOR-DME", "VORTAC": "VORTAC", "TACAN": "TACAN"}
MINIMUM = {"fixes.csv": 600, "navaids.csv": 20, "airway_segments.csv": 250}


def read(path: Path) -> list[dict]:
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp949")
    return [{k.strip(): (v or "").strip() for k, v in r.items()} for r in csv.DictReader(io.StringIO(text))]


def position(value: str) -> tuple[float, float]:
    """'332815N 1271953E' or '345812.7183N 1262300.5335E' -> decimal degrees."""
    found = re.fullmatch(r"(\d{2})(\d{2})(\d{2}(?:\.\d+)?)([NS])\s*(\d{3})(\d{2})(\d{2}(?:\.\d+)?)([EW])",
                         value.strip())
    if not found:
        raise ValueError(f"unreadable coordinate: {value!r}")
    d1, m1, s1, ns, d2, m2, s2, ew = found.groups()
    lat = int(d1) + int(m1) / 60 + float(s1) / 3600
    lon = int(d2) + int(m2) / 60 + float(s2) / 3600
    return round(lat if ns == "N" else -lat, 6), round(lon if ew == "E" else -lon, 6)


def nm(a, b) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 3440.065 * math.asin(math.sqrt(h))


def chain(pieces: list[tuple]) -> list[tuple]:
    """Order undirected (from, to, data) pieces end to end, starting at a free end."""
    rest, ordered = sorted(pieces, key=lambda p: p[:2]), []
    while rest:
        uses = defaultdict(int)
        for a, b, _ in rest:
            uses[a] += 1
            uses[b] += 1
        first = next((p for p in rest if uses[p[0]] == 1 or uses[p[1]] == 1), rest[0])
        rest.remove(first)
        a, b, data = first
        if uses[b] == 1 and uses[a] != 1:
            a, b = b, a
        ordered.append((a, b, data))
        while True:
            following = next((p for p in rest if b in p[:2]), None)
            if not following:
                break
            rest.remove(following)
            a, b, data = b, following[1] if following[0] == b else following[0], following[2]
            ordered.append((a, b, data))
    return ordered


def located(rows: list[dict], unreadable: list[str]):
    """(row, position) pairs; a mistyped coordinate is reported and the row left out, never guessed."""
    for r in rows:
        try:
            yield r, position(r["좌표"])
        except ValueError:
            unreadable.append(f"{r['식별자']} {r['좌표']}")


def korean_stations(path: Path = REFERENCE) -> dict[str, list[tuple]]:
    out = defaultdict(list)
    with path.open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            if r["iso_country"] == "KR":
                out[r["ident"]].append((float(r["latitude_deg"]), float(r["longitude_deg"])))
    return out


def build(folder: Path, reference: dict | None = None) -> tuple[dict[str, list[dict]], int, list[str]]:
    reference = korean_stations() if reference is None else reference
    source = f"KR_MOLIT_{SNAPSHOT}"
    fixes, navaids, points, unreadable = [], {}, {}, []
    for r, (lat, lon) in located(read(folder / "fix.csv"), unreadable):
        ident = r["식별자"]
        if " " in ident or ident in points:  # "D5 KIP" names repeat at different places; exact repeats once
            continue
        points[ident] = (lat, lon, "FIX")
        fixes.append({"ident": ident, "latitude": lat, "longitude": lon, "state_code": "KR",
                      "icao_region_code": "RK", "fix_use": "", "source": source, "cycle_effective": SNAPSHOT})
    stations = [r for r in read(folder / "nav.csv") if r["유형"] in NAVAID_TYPES]
    for r, (lat, lon) in located(stations, unreadable):
        kind, ident = NAVAID_TYPES[r["유형"]], r["식별자"]
        if ident in navaids:
            continue
        known = reference.get(ident, [])
        if known and all(nm((lat, lon), p) > 5 for p in known):
            unreadable.append(f"{ident} {r['좌표']} (contradicts the reference position)")
            continue
        points[ident] = (lat, lon, "NAVAID")
        name = r["항행시설명"].replace(" VOR/DME", "").replace(" VORTAC", "")
        navaids[ident] = {"ident": ident, "type": kind, "name": name, "latitude": lat, "longitude": lon,
                          "elevation_ft": "", "frequency": "", "state_code": "KR", "country_code": "KR",
                          "status": "", "source": source, "cycle_effective": SNAPSHOT}
    for ident, known in reference.items():  # route ends the official files leave out or misplace
        points.setdefault(ident, (round(known[0][0], 6), round(known[0][1], 6), "NAVAID"))
    routes, skipped = defaultdict(list), 0
    for r in read(folder / "awy.csv"):
        a, b = r["시작지점"], r["종료지점"]
        if a not in points or b not in points:
            skipped += 1  # a border point the fix file does not list
            continue
        routes[r["항로명"]].append((a, b, r))
    segments = []
    for airway in sorted(routes):
        for seq, (a, b, r) in enumerate(chain(routes[airway]), 1):
            pa, pb = points[a], points[b]
            floor = r["하위제한고도"]
            if floor.isdigit() and r["하위제한고도단위"] == "FL":
                floor = str(int(floor) * 100)
            segments.append({"airway_id": airway, "airway_location": "KR", "airway_family": airway[:1],
                             "segment_seq": seq, "from_ident": a, "from_kind": pa[2], "from_latitude": pa[0],
                             "from_longitude": pa[1], "to_ident": b, "to_kind": pb[2], "to_latitude": pb[0],
                             "to_longitude": pb[1], "distance_nm": round(nm(pa[:2], pb[:2]), 1), "mag_course": "",
                             "min_enroute_alt_ft": floor if floor.isdigit() else "", "source": source,
                             "cycle_effective": SNAPSHOT})
    return {"fixes.csv": sorted(fixes, key=lambda r: r["ident"]),
            "navaids.csv": [navaids[k] for k in sorted(navaids)], "airway_segments.csv": segments}, skipped, unreadable


def run(folder: Path, out: Path = OUT) -> None:
    tables, skipped, unreadable = build(folder)
    columns = {"fixes.csv": nasr.FIX_COLUMNS, "navaids.csv": nasr.NAVAID_COLUMNS,
               "airway_segments.csv": nasr.SEGMENT_COLUMNS}
    for name, rows in tables.items():
        if len(rows) < MINIMUM[name]:
            raise ValueError(f"{name}: only {len(rows)} rows (minimum {MINIMUM[name]})")
    out.mkdir(parents=True, exist_ok=True)
    files = {}
    for name, rows in tables.items():
        buffer = io.StringIO(newline="")
        writer = csv.DictWriter(buffer, fieldnames=columns[name], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
        raw = buffer.getvalue().encode("utf-8")
        (out / name).write_bytes(raw)
        files[name] = {"recordCount": len(rows), "sha256": hashlib.sha256(raw).hexdigest()}
    meta = {"provider": "MOLIT Air Traffic Center (Republic of Korea)", "sourceUrl": "https://www.data.go.kr/",
            "license": "data.go.kr: no restriction on scope of use", "licenseStatus": "verified_commercial_open_licence",
            "attribution": "Source: Ministry of Land, Infrastructure and Transport, Republic of Korea (data.go.kr).",
            "snapshotDate": SNAPSHOT, "files": files, "rowsLeftOutUnreadable": unreadable, "routeSegmentsLeftOut": skipped}
    (out / "meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    print({k: v["recordCount"] for k, v in files.items()}, "route segments skipped:", skipped, "unreadable:", unreadable)


if __name__ == "__main__":
    run(Path(sys.argv[1]))
