"""Extra layers of navigation.db: state-AIP SID/STARs, airspace and VFR points.

SID/STARs go into the existing ``procedures`` table with the FAA CIFP conventions. Airspace and VFR points go into
new tables, listed with their licence and attribution in ``layers``. Only sources that allow commercial reuse are read.
"""
from __future__ import annotations

import csv
import gzip
import json
import re
import sys
import zlib
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sia_fix_sheets  # noqa: E402

FRANCE_LEGS = "procedures/europe/france/sid_star_legs.csv"
GERMANY_LEGS = "procedures/europe/germany/sid_star_legs.csv"
AIRSPACE_LAYERS = ("faa", "sia", "sia_overseas", "dfs_germany", "lfv_sweden", "ofma")
VFR_LAYERS = (("faa_vfr", "data/vfr_points.csv", "FAA", "US Government Public Domain (FAA)", "Source: FAA"),
              ("ofma_vfr", "data/ofma_ofmx_vfr_points.csv", "open flightmaps", "OFMA General Users License",
               "Contains information from the open flightmaps database, see www.openflightmaps.org"))

LAYER_SCHEMA = """
CREATE TABLE layers (
  layer TEXT PRIMARY KEY, table_name TEXT NOT NULL, provider TEXT NOT NULL, license TEXT NOT NULL,
  attribution TEXT NOT NULL, effective_date TEXT NOT NULL, row_count INTEGER NOT NULL);
CREATE TABLE airspace (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  layer TEXT NOT NULL, airspace_id TEXT NOT NULL, type TEXT NOT NULL, class TEXT NOT NULL, name TEXT NOT NULL,
  lower_ft INTEGER, lower_ref TEXT NOT NULL, upper_ft INTEGER, upper_ref TEXT NOT NULL, approx INTEGER NOT NULL,
  min_lat REAL NOT NULL, max_lat REAL NOT NULL, min_lon REAL NOT NULL, max_lon REAL NOT NULL,
  rings_zlib BLOB NOT NULL);
CREATE TABLE vfr_points (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  layer TEXT NOT NULL, code TEXT NOT NULL, name TEXT NOT NULL, icao TEXT NOT NULL, kind TEXT NOT NULL,
  latitude REAL NOT NULL, longitude REAL NOT NULL);
CREATE INDEX idx_airspace_bbox ON airspace(min_lat, max_lat, min_lon, max_lon);
CREATE INDEX idx_vfr_points_lat_lon ON vfr_points(latitude, longitude);
"""


def _rows(path: Path) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(line for line in f if not line.startswith("#")))


def _value(v) -> str:
    v = "" if v is None else str(v).strip()
    return "" if v in {"-", "‐"} else v


def _altitude(v) -> str:
    v = _value(v)
    return f"{int(float(v)):05d}" if re.fullmatch(r"\d+(\.\d+)?", v) else v


def _constraint(lower, upper) -> tuple[str, str]:
    """(alt_desc, alt1). The table holds one altitude, so a window keeps its floor."""
    lower, upper = _altitude(lower), _altitude(upper)
    if lower:
        return ("" if lower == upper else "+"), lower
    return ("-", upper) if upper else ("", "")


def _speed(v):
    v = _value(v)
    return int(float(v)) if re.fullmatch(r"\d+(\.\d+)?", v) else None


def _number(v) -> float:
    try:
        return float(v)
    except ValueError:
        return 0.0


def _procedure_rows(groups: dict) -> list[tuple]:
    """groups: (airport, type, procedure, route_type, transition, document) -> legs in order."""
    out, seen = [], defaultdict(list)
    for (airport, kind, proc, route, transition, _), legs in sorted(groups.items()):
        same = seen[(airport, kind, proc, route, transition)]
        if legs in same:
            continue  # the same sheet published for two runways
        same.append(legs)
        label = transition if len(same) == 1 else f"{transition}-{len(same)}"
        for n, (fix, terminator, alt_desc, alt1, speed, source) in enumerate(legs, 1):
            out.append((airport, kind, proc, route, label, n * 10, fix, terminator, alt_desc, alt1, speed, source))
    return out


def germany_procedures(root: Path) -> list[tuple]:
    codes = {"SID": {"RUNWAY": "4", "COMMON": "5", "ENROUTE": "6"},
             "STAR": {"ENROUTE": "4", "COMMON": "5", "RUNWAY": "6"}}
    groups = defaultdict(list)
    path = root / GERMANY_LEGS
    for r in sorted(_rows(path), key=lambda r: _number(r["seq"])) if path.is_file() else ():
        kind, ttype = r["procedure_type"], r["transition_type"]
        route = codes[kind].get(ttype, "5")
        runways = r["runways"].split() if ttype == "RUNWAY" else []
        for transition in [f"RW{x}" for x in runways] or [r["transition_id"] or "ALL"]:
            alt = _constraint(r["lower_alt_ft"], r["upper_alt_ft"])
            groups[(r["airport_icao"], kind, r["procedure_id"], route, transition,
                    f"{r['transition_id']}|{r['runways']}")].append(
                (_value(r["fix_ident"]), r["path_terminator"], *alt, _speed(r["speed_limit_kt"]), r["source"]))
    return _procedure_rows(groups)


def germany_fixes(root: Path) -> list[tuple]:
    """(ident, lat, lon, source) for the leg fixes whose position DFS gives with the procedure."""
    out = {}
    path = root / GERMANY_LEGS
    for r in _rows(path) if path.is_file() else ():
        if r["fix_ident"] and r["fix_latitude"] and r["fix_longitude"]:
            out[(r["fix_ident"], float(r["fix_latitude"]), float(r["fix_longitude"]))] = r["source"]
    return [(*key, source) for key, source in sorted(out.items())]


def france_fixes(root: Path) -> list[tuple]:
    """(ident, lat, lon, source) for the French leg fixes linked to a position in the SIA sheets."""
    out = {}
    path = root / FRANCE_LEGS
    for r in _rows(path) if path.is_file() else ():
        if r["fix_latitude"] and r["fix_longitude"]:
            out[(sia_fix_sheets.normalise(r["waypoint_ident"]), float(r["fix_latitude"]), float(r["fix_longitude"]))] = \
                f"SIA_EAIP_{r['airac_effective_date']}"
    return [(*key, source) for key, source in sorted(out.items())]


def france_procedures(root: Path) -> list[tuple]:
    groups = defaultdict(list)
    path = root / FRANCE_LEGS
    for r in sorted(_rows(path), key=lambda r: _number(r["leg_number"])) if path.is_file() else ():
        terminator, proc = _value(r["path_terminator"]), r["procedure_identifier"].strip()
        if not terminator or proc == "HLDG":  # holding patterns are not SIDs or STARs
            continue
        selector = _value(r["procedure_selector"])
        found = re.search(r"RWY?([0-9][0-9A-Z-]*)", selector) or re.search(r"_RWY([0-9][0-9A-Z-]*)_", r["source_file"])
        transition = f"RW{found.group(1)}" if found else "ALL"
        alt = _constraint(r["minimum_altitude_raw"], r["maximum_altitude_raw"])
        groups[(r["airport_icao"], r["procedure_type"], proc, "5", transition, r["source_file"])].append(
            (sia_fix_sheets.normalise(_value(r["waypoint_ident"])), terminator, *alt, _speed(r["maximum_ias_kt"]),
             f"SIA_EAIP_{r['airac_effective_date']}"))
    return _procedure_rows(groups)


def _airspace(root: Path) -> tuple[list[tuple], list[tuple]]:
    out, layers = [], []
    for name in AIRSPACE_LAYERS:
        index_path = root / "airspace" / name / "index.json"
        if not index_path.is_file():
            continue
        index = json.loads(index_path.read_text(encoding="utf-8"))
        if index.get("commercialUseAllowed") is not True:
            continue
        count = 0
        for region in index["regions"]:
            with gzip.open(index_path.parent / region["file"]) as f:
                features = json.load(f)["features"]
            for x in features:
                lower, upper = x.get("lower") or {}, x.get("upper") or {}
                rings = zlib.compress(json.dumps(x["rings"], separators=(",", ":")).encode(), 9)
                out.append((name, x["id"], x.get("type") or "", x.get("class") or "", x.get("name") or "",
                            lower.get("ft"), lower.get("ref") or "", upper.get("ft"), upper.get("ref") or "",
                            int(bool(x.get("approx"))), x["bbox"][0], x["bbox"][2], x["bbox"][1], x["bbox"][3], rings))
                count += 1
        layers.append((f"airspace_{name}", "airspace", index.get("provider") or name, index.get("license") or "",
                       index.get("attribution") or "", index.get("effectiveDate") or "", count))
    # the airspace.layer column carries the same name as layers.layer
    return [(f"airspace_{r[0]}", *r[1:]) for r in out], layers


def _vfr_points(root: Path) -> tuple[list[tuple], list[tuple]]:
    out, layers = [], []
    for name, rel, provider, licence, attribution in VFR_LAYERS:
        path = root / rel
        if not path.is_file():
            continue
        rows = _rows(path)
        for r in rows:
            out.append((name, r.get("code") or "", r.get("name") or "", r.get("icao") or "",
                        r.get("kind") or r.get("role") or "", float(r["lat"]), float(r["lon"])))
        layers.append((name, "vfr_points", provider, licence, attribution,
                       (rows[0].get("updated_date") or rows[0].get("cycle") or "") if rows else "", len(rows)))
    return out, layers


def extra_layers(root: Path) -> dict:
    """{'procedures': rows to append, 'airspace': rows, 'vfr_points': rows, 'layers': rows}."""
    procedures, layers = [], []
    for name, reader, provider, licence, attribution in (
            ("procedures_france", france_procedures, "SIA / DGAC (France)", "Licence Ouverte",
             "Source: SIA / DGAC, eAIP France"),
            ("procedures_germany", germany_procedures, "DFS", "CC BY 4.0", "© DFS Deutsche Flugsicherung GmbH")):
        data = reader(root)
        procedures += data
        layers.append((name, "procedures", provider, licence, attribution,
                       data[0][11].rsplit("_", 1)[-1] if data else "", len(data)))
    airspace, airspace_layers = _airspace(root)
    vfr, vfr_layers = _vfr_points(root)
    return {"procedures": procedures, "airspace": airspace, "vfr_points": vfr,
            "layers": layers + airspace_layers + vfr_layers}


def input_files(root: Path) -> list[Path]:
    files = [root / FRANCE_LEGS, root / GERMANY_LEGS] + [root / rel for _, rel, *_ in VFR_LAYERS]
    for name in AIRSPACE_LAYERS:
        files += sorted((root / "airspace" / name).glob("*.json*"))
    return [f for f in files if f.is_file()]
