#!/usr/bin/env python3
"""Build navigation.db(.gz): the single SQLite database the FlightTempo app installs (schema 1).

The layout, value conventions and checks follow the app's own reader (NavigationDatabaseManager.kt) and the
database built into the app (AIRAC 2611, 2026-11-17): see docs/navigation_db.md. The app swaps the whole file,
so every table keeps at least the coverage of the built-in database; only the AIRAC parts are replaced.

Tables and sources:
  airports    airports/airports.csv (OurAirports + runways + airportsdata time zones)
  runways     navigation/runways/runways_parsed.csv (OurAirports)
  waypoints   FAA NASR fixes, SIA France, SIA overseas (is_verified_airac = 1)
              + a few waypoints read by hand in state AIPs (1; personal mode only)
              + FlightGear 2012 fixes not near a verified fix of the same name (0; personal mode only)
  navaids     OurAirports worldwide, with FAA NASR, SIA France, SIA overseas and OFMA replacing the station they
              describe (same ident within 5 km) and adding the ones OurAirports lacks
  airways     FAA NASR, SIA France, SIA overseas route segments
  procedures  FAA CIFP SIDs and STARs (current cycle) and approaches (the last cycle published, see docs),
              SIA France and DFS Germany SIDs and STARs
  layers, airspace, vfr_points  see navdb_layers.py

Mode: "personal" may include personal-use-only sources (FlightGear 2012 fixes, hand-read AIP waypoints); "commercial" leaves them out.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
import re
import shutil
import sqlite3
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import navdb_layers  # noqa: E402
csv.field_size_limit(10**8)
SCHEMA_VERSION = 1
# Coverage of the database built into the app (AIRAC 2611): a published database must not have fewer rows.
BUILT_IN_ROWS = {"airports": 29747, "runways": 47124, "waypoints": 114984, "navaids": 11008, "airways": 15716,
                 "procedures": 192512}
NAVAID_TYPES = {"NDB", "VOR-DME", "VORTAC", "TACAN", "VOR", "DME", "NDB-DME"}
TYPE_MAP = {"VOR/DME": "VOR-DME", "NDB/DME": "NDB-DME", "MARINE NDB": "NDB"}
HIGH_FAMILIES = {"J", "Q"}

SCHEMA = """
CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE airports (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  iata TEXT NOT NULL, icao TEXT NOT NULL, time_zone TEXT NOT NULL, name TEXT NOT NULL,
  latitude REAL NOT NULL, longitude REAL NOT NULL, elevation_ft INTEGER,
  runway_pair TEXT NOT NULL, runway_heading_deg INTEGER, max_runway_ft INTEGER,
  airport_type TEXT NOT NULL, iso_country TEXT NOT NULL, spatial_cell INTEGER NOT NULL);
CREATE TABLE runways (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  airport_icao TEXT NOT NULL, runway_pair TEXT NOT NULL, le_ident TEXT NOT NULL, he_ident TEXT NOT NULL,
  le_heading_deg REAL, he_heading_deg REAL, length_ft INTEGER NOT NULL, width_ft INTEGER NOT NULL,
  surface TEXT NOT NULL, lighted INTEGER NOT NULL, closed INTEGER NOT NULL,
  le_lat REAL, le_lon REAL, he_lat REAL, he_lon REAL);
CREATE TABLE waypoints (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  fix_id TEXT NOT NULL, name TEXT NOT NULL, latitude REAL NOT NULL, longitude REAL NOT NULL,
  region TEXT NOT NULL, source TEXT NOT NULL, is_verified_airac INTEGER NOT NULL, spatial_cell INTEGER NOT NULL);
CREATE TABLE navaids (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ident TEXT NOT NULL, name TEXT NOT NULL, type TEXT NOT NULL, frequency_khz INTEGER,
  latitude REAL NOT NULL, longitude REAL NOT NULL, elevation_ft INTEGER,
  iso_country TEXT NOT NULL, usage_type TEXT NOT NULL, associated_airport TEXT NOT NULL, spatial_cell INTEGER NOT NULL);
CREATE TABLE airways (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  airway_id TEXT NOT NULL, seq INTEGER NOT NULL, from_fix TEXT NOT NULL, to_fix TEXT NOT NULL,
  min_alt_ft INTEGER NOT NULL, max_alt_ft INTEGER NOT NULL, source TEXT NOT NULL);
CREATE TABLE procedures (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  airport_icao TEXT NOT NULL, proc_type TEXT NOT NULL, procedure_id TEXT NOT NULL, route_type TEXT NOT NULL,
  transition_id TEXT NOT NULL, seq INTEGER NOT NULL, fix_id TEXT NOT NULL, path_terminator TEXT NOT NULL,
  alt_desc TEXT NOT NULL, alt1 TEXT NOT NULL, speed_limit_kt INTEGER, source TEXT NOT NULL);
"""
RTREE = """
CREATE VIRTUAL TABLE airports_rtree  USING rtree(id, min_lat, max_lat, min_lon, max_lon);
CREATE VIRTUAL TABLE waypoints_rtree USING rtree(id, min_lat, max_lat, min_lon, max_lon);
CREATE VIRTUAL TABLE navaids_rtree   USING rtree(id, min_lat, max_lat, min_lon, max_lon);
"""
INDEXES = """
CREATE INDEX idx_airports_iata ON airports(iata);
CREATE INDEX idx_airports_icao ON airports(icao);
CREATE INDEX idx_airports_lat_lon ON airports(latitude, longitude);
CREATE INDEX idx_airports_spatial ON airports(spatial_cell, latitude, longitude);
CREATE INDEX idx_airways_from_to ON airways(from_fix, to_fix, airway_id);
CREATE INDEX idx_airways_id_seq ON airways(airway_id, seq);
CREATE INDEX idx_airways_to_from ON airways(to_fix, from_fix, airway_id);
CREATE INDEX idx_navaids_ident ON navaids(ident);
CREATE INDEX idx_navaids_lat_lon ON navaids(latitude, longitude);
CREATE INDEX idx_navaids_spatial ON navaids(spatial_cell, latitude, longitude);
CREATE INDEX idx_procedures_lookup ON procedures(airport_icao, proc_type, procedure_id, transition_id, seq);
CREATE INDEX idx_runways_airport ON runways(airport_icao, closed, length_ft DESC);
CREATE INDEX idx_waypoints_fix_id ON waypoints(fix_id);
CREATE INDEX idx_waypoints_lat_lon ON waypoints(latitude, longitude);
CREATE INDEX idx_waypoints_spatial ON waypoints(spatial_cell, latitude, longitude);
"""


class BuildError(RuntimeError):
    pass


def spatial_cell(lat: float, lon: float) -> int:
    return math.floor((lat + 90) * 2) * 1000 + math.floor((lon + 180) * 2)


def km(a, b) -> float:
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    dl = math.radians(b[1] - a[1])
    h = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 12742.0 * math.asin(min(1.0, math.sqrt(h)))


def rows(path: Path) -> list[dict]:
    """CSV rows; '#version' / '#columns' preamble lines are understood (airports.csv carries its header there)."""
    with path.open(encoding="utf-8", newline="") as f:
        lines = f.read().splitlines()
    header, body = None, []
    for line in lines:
        if line.startswith("#columns,"):
            header = next(csv.reader([line[len("#columns,"):]]))
        elif line.startswith("#"):
            continue
        else:
            body.append(line)
    reader = csv.DictReader(body, fieldnames=header) if header else csv.DictReader(body)
    return list(reader)


def num(v, cast=float):
    try:
        if v is None or str(v).strip() == "":
            return None
        return cast(float(v))
    except ValueError:
        return None


def text(v) -> str:
    return "" if v is None else str(v).strip()


def source_cycle(path: Path) -> str:
    with path.open(encoding="utf-8") as f:
        first = f.readline().strip()
    return first.split(",", 1)[1] if first.startswith("#version,") else ""


# --- airports and runways -------------------------------------------------------------------------------------

def airports(root: Path) -> list[tuple]:
    out = []
    for r in rows(root / "airports" / "airports.csv"):
        lat, lon = num(r.get("latitude")), num(r.get("longitude"))
        if lat is None or lon is None:
            continue
        heading = num(r.get("runwayHeadingDeg"), int)
        lengths = [num(x, int) for x in text(r.get("allRunwayLengthsFt")).split("|")]
        lengths = [x for x in lengths if x]
        out.append((text(r.get("iata")), text(r.get("icao")), text(r.get("timeZone")), text(r.get("name")), lat, lon,
                    num(r.get("elevationFt"), int), text(r.get("runwayPair")),
                    heading if heading is not None and heading >= 0 else None, max(lengths) if lengths else None,
                    text(r.get("airportType")), text(r.get("isoCountry")), spatial_cell(lat, lon)))
    return out


def runways(root: Path) -> list[tuple]:
    out = []
    for r in rows(root / "navigation" / "runways" / "runways_parsed.csv"):
        out.append((text(r["airport_icao"]), text(r["runway_pair"]), text(r["le_ident"]), text(r["he_ident"]),
                    num(r.get("le_heading_degT")), num(r.get("he_heading_degT")),
                    num(r.get("length_ft"), int) or 0, num(r.get("width_ft"), int) or 0, text(r.get("surface")),
                    num(r.get("lighted"), int) or 0, num(r.get("source_closed"), int) or 0,
                    num(r.get("source_le_latitude_deg")), num(r.get("source_le_longitude_deg")),
                    num(r.get("source_he_latitude_deg")), num(r.get("source_he_longitude_deg"))))
    return out


# --- waypoints ------------------------------------------------------------------------------------------------

AIRAC_FIX_FILES = (("navigation/faa_nasr/fixes.csv", "FAA_NASR"), ("navigation/sia_france/fixes.csv", "SIA_FRANCE"),
                   ("navigation/sia_overseas/fixes.csv", "SIA_OVERSEAS"), ("navigation/dfs_germany/fixes.csv", "DFS_GERMANY"),
                   ("navigation/lfv_sweden/fixes.csv", "LFV_SWEDEN"))

# yearly official snapshots: newer than the 2012 set, but not current AIRAC data
SNAPSHOT_FIX_FILES = (("navigation/korea_molit/fixes.csv", "KOREA_MOLIT"),
                      ("navigation/luxembourg_inspire/fixes.csv", "LUXEMBOURG"))

AIP_WAYPOINTS = "navigation/official_routes/aip_waypoints.csv"


class Grid:
    """Points by 1-degree cell, for 'same name nearby' checks."""

    def __init__(self):
        self.cells = defaultdict(list)

    def add(self, key: str, lat: float, lon: float, value=None):
        self.cells[(key, math.floor(lat), math.floor(lon))].append((lat, lon, value))

    def near(self, key: str, lat: float, lon: float, radius_km: float):
        for dla in (-1, 0, 1):
            for dlo in (-1, 0, 1):
                for la, lo, value in self.cells.get((key, math.floor(lat) + dla, math.floor(lon) + dlo), ()):
                    if km((lat, lon), (la, lo)) <= radius_km:
                        yield value if value is not None else (la, lo)


def waypoints(root: Path, mode: str) -> tuple[list[tuple], dict]:
    out, grid, counts = [], Grid(), defaultdict(int)
    for rel, label in AIRAC_FIX_FILES:
        path = root / rel
        if not path.is_file():
            raise BuildError(f"missing AIRAC fixes: {rel}")
        for r in rows(path):
            lat, lon = num(r["latitude"]), num(r["longitude"])
            ident = text(r["ident"])
            if lat is None or lon is None or not ident:
                continue
            if any(True for _ in grid.near(ident, lat, lon, 1.0)):
                continue  # the same point published twice (e.g. a French fix in both files)
            grid.add(ident, lat, lon)
            out.append((ident, ident, lat, lon, text(r.get("icao_region_code")), text(r.get("source")) or label, 1,
                        spatial_cell(lat, lon)))
            counts[label] += 1
    for rel, label in SNAPSHOT_FIX_FILES:
        path = root / rel
        for r in rows(path) if path.is_file() else ():
            lat, lon, ident = num(r["latitude"]), num(r["longitude"]), text(r["ident"])
            if any(True for _ in grid.near(ident, lat, lon, 20.0)):
                continue
            grid.add(ident, lat, lon)
            out.append((ident, ident, lat, lon, text(r["icao_region_code"]), text(r["source"]), 0, spatial_cell(lat, lon)))
            counts[label] += 1
    if mode == "personal":
        path = root / AIP_WAYPOINTS  # hand-made from state AIPs, before the 2012 set so the current position wins
        for r in rows(path) if path.is_file() else ():
            lat, lon, ident = num(r["latitude"]), num(r["longitude"]), text(r["ident"])
            if any(True for _ in grid.near(ident, lat, lon, 1.0)):
                continue
            grid.add(ident, lat, lon)
            out.append((ident, ident, lat, lon, text(r.get("icao_region_code")), text(r["source"]), 1, spatial_cell(lat, lon)))
            counts["STATE_AIP"] += 1
        path = root / "navigation" / "waypoints" / "flightgear_fixes.csv"
        for r in rows(path):
            lat, lon = num(r["latitude"]), num(r["longitude"])
            ident = text(r["ident"])
            if lat is None or lon is None or not ident or (lat == 0 and lon == 0):
                continue
            if any(True for _ in grid.near(ident, lat, lon, 20.0)):
                continue  # an AIRAC fix of that name is nearby: keep only the current one
            grid.add(ident, lat, lon)
            out.append((ident, text(r.get("printed_name")) or ident, lat, lon, text(r.get("region_code")),
                        "FLIGHTGEAR_2012", 0, spatial_cell(lat, lon)))
            counts["FLIGHTGEAR_2012"] += 1
    return out, dict(counts)


def add_terminal_fixes(points: list[tuple], stations: list[tuple], fixes: list[tuple], region: str = "ED") -> int:
    """Append procedure fixes that no waypoint or navaid of that name already covers."""
    # an unverified (2012) point of that name next to a current fix gives way to the current position
    current = Grid()
    for ident, lat, lon, _ in fixes:
        current.add(ident, lat, lon)
    points[:] = [p for p in points if p[6] == 1 or not any(True for _ in current.near(p[0], p[2], p[3], 20.0))]
    grid, added = Grid(), 0
    for p in points:
        grid.add(p[0], p[2], p[3])
    for n in stations:
        grid.add(n[0], n[4], n[5])
    for ident, lat, lon, source in fixes:
        if any(True for _ in grid.near(ident, lat, lon, 2.0)):
            continue
        grid.add(ident, lat, lon)
        points.append((ident, ident, lat, lon, region, source, 1, spatial_cell(lat, lon)))
        added += 1
    return added


# --- navaids --------------------------------------------------------------------------------------------------

FREQ = re.compile(r"(\d+(?:\.\d+)?)\s*(MHz|kHz)?", re.I)


def frequency_khz(value: str, kind: str) -> int | None:
    m = FREQ.search(text(value))
    if not m:
        return None
    v, unit = float(m.group(1)), (m.group(2) or "").lower()
    if unit == "mhz" or (not unit and kind != "NDB" and v < 200):
        return int(round(v * 1000))
    return int(round(v))


AIRAC_NAVAID_FILES = (("navigation/faa_nasr/navaids.csv", "FAA_NASR"), ("navigation/sia_france/navaids.csv", "SIA_FRANCE"),
                      ("navigation/sia_overseas/navaids.csv", "SIA_OVERSEAS"),
                      ("navigation/dfs_germany/navaids.csv", "DFS_GERMANY"),
                      ("navigation/lfv_sweden/navaids.csv", "LFV_SWEDEN"),
                      ("navigation/korea_molit/navaids.csv", "KOREA_MOLIT"),
                      ("navigation/luxembourg_inspire/navaids.csv", "LUXEMBOURG"), ("navigation/ofma/navaids.csv", "OFMA"))


def navaids(root: Path) -> tuple[list[tuple], dict]:
    base = []
    grid = Grid()
    for i, r in enumerate(rows(root / "navigation" / "navaids" / "navaids.csv")):
        lat, lon = num(r["latitude_deg"]), num(r["longitude_deg"])
        if lat is None or lon is None:
            continue
        row = {"ident": text(r["ident"]), "name": text(r["name"]), "type": text(r["type"]),
               "freq": num(r.get("frequency_khz"), int), "lat": lat, "lon": lon,
               "elev": num(r.get("elevation_ft"), int), "country": text(r.get("iso_country")),
               "usage": text(r.get("usage_type")), "airport": text(r.get("associated_airport")),
               "replaced": False}
        base.append(row)
        grid.add(row["ident"], lat, lon, row)
    added, airac_grid, counts = [], Grid(), defaultdict(int)
    for rel, label in AIRAC_NAVAID_FILES:  # priority order: the first source wins for one station
        path = root / rel
        if not path.is_file():
            raise BuildError(f"missing AIRAC navaids: {rel}")
        for r in rows(path):
            kind = TYPE_MAP.get(text(r["type"]), text(r["type"]))
            lat, lon = num(r["latitude"]), num(r["longitude"])
            ident = text(r["ident"])
            if kind not in NAVAID_TYPES or lat is None or lon is None or not ident:
                continue
            if any(True for _ in airac_grid.near(ident, lat, lon, 2.0)):
                continue
            airac_grid.add(ident, lat, lon)
            match = next((b for b in grid.near(ident, lat, lon, 5.0) if not b["replaced"]), None)
            if match:
                match["replaced"] = True
            added.append({"ident": ident, "name": text(r["name"]) or (match or {}).get("name", "") or ident,
                          "type": kind, "freq": frequency_khz(r.get("frequency", ""), kind) or (match or {}).get("freq"), "lat": lat, "lon": lon,
                          "elev": num(r.get("elevation_ft"), int),
                          "country": text(r.get("country_code")) or (match or {}).get("country", ""),
                          "usage": (match or {}).get("usage", ""), "airport": (match or {}).get("airport", "")})
            counts[label] += 1
    kept = [b for b in base if not b["replaced"] and b["type"] in NAVAID_TYPES]
    counts["OURAIRPORTS"] = len(kept)
    out = [(n["ident"], n["name"], n["type"], n["freq"], n["lat"], n["lon"], n["elev"], n["country"], n["usage"],
            n["airport"], spatial_cell(n["lat"], n["lon"])) for n in kept + added]
    return out, dict(counts)


# --- airways --------------------------------------------------------------------------------------------------

AIRWAY_FILES = (("navigation/faa_nasr/airway_segments.csv", "FAA_NASR"), ("navigation/sia_france/airway_segments.csv", "SIA_FRANCE"),
                ("navigation/sia_overseas/airway_segments.csv", "SIA_OVERSEAS"),
                ("navigation/dfs_germany/airway_segments.csv", "DFS_GERMANY"),
                ("navigation/lfv_sweden/airway_segments.csv", "LFV_SWEDEN"),
                ("navigation/korea_molit/airway_segments.csv", "KOREA_MOLIT"))


def airway_limits(r: dict) -> tuple[int, int]:
    """Integer feet, never NULL. MEA when published; otherwise the airway's stratum."""
    family = text(r.get("airway_family")).upper()
    us = text(r.get("airway_location")) in {"C", "A", "H"}
    # J and Q mean high level in the US only; elsewhere Q is an ordinary RNAV letter.
    high = (us and family in HIGH_FAMILIES) or text(r.get("airway_id")).upper().startswith("U")
    mea = num(r.get("min_enroute_alt_ft"), int)
    if high:
        return max(mea or 0, 18000), 60000
    return (mea or (1200 if us else 2000)), (17999 if us else 60000)


def airways(root: Path) -> tuple[list[tuple], dict]:
    out, counts = [], defaultdict(int)
    for rel, label in AIRWAY_FILES:
        path = root / rel
        if not path.is_file():
            raise BuildError(f"missing airways: {rel}")
        for r in rows(path):
            lo, hi = airway_limits(r)
            out.append((text(r["airway_id"]), num(r["segment_seq"], int) or 0, text(r["from_ident"]),
                        text(r["to_ident"]), lo, hi, text(r.get("source")) or label))
            counts[label] += 1
    return out, dict(counts)


# --- procedures -----------------------------------------------------------------------------------------------

PROCEDURE_FILES = (("procedures/sids/sids.csv", "SID"), ("procedures/stars/stars.csv", "STAR"),
                   ("procedures/approaches/approaches.csv", "APPROACH"))


def procedures(root: Path) -> tuple[list[tuple], dict]:
    out, cycles = [], {}
    for rel, kind in PROCEDURE_FILES:
        path = root / rel
        cycles[kind] = source_cycle(path)
        for r in rows(path):
            out.append((text(r["airport_icao"]), kind, text(r["procedure_id"]), text(r["route_type"]),
                        text(r["transition_id"]), num(r["seq"], int) or 0, text(r["fix_id"]),
                        text(r["path_terminator"]), text(r["alt_desc"]), text(r["alt1"]),
                        num(r.get("speed_limit_kt"), int), text(r.get("source"))))
    return out, cycles


# --- build ----------------------------------------------------------------------------------------------------

def airac_cycle(root: Path) -> str:
    meta = json.loads((root / "navigation" / "faa_nasr" / "meta.json").read_text(encoding="utf-8"))
    for key in ("airacCycle", "airac", "cycle"):
        v = text(meta.get(key))
        if re.fullmatch(r"\d{4}", v):
            return v
    eff = text(meta.get("effectiveDate") or meta.get("cycleEffective"))
    if not eff:
        raise BuildError("cannot tell the AIRAC cycle of the FAA NASR data")
    sys.path.insert(0, str(ROOT / "scripts"))
    from build_eurocontrol_fra_descriptor import airac_of  # noqa: E402
    return airac_of(datetime.strptime(eff[:10], "%Y-%m-%d").date())


def input_files(root: Path, mode: str) -> list[Path]:
    rels = ["airports/airports.csv", "navigation/runways/runways_parsed.csv", "navigation/navaids/navaids.csv"]
    rels += [r for r, _ in AIRAC_FIX_FILES + SNAPSHOT_FIX_FILES + AIRAC_NAVAID_FILES + AIRWAY_FILES + PROCEDURE_FILES]
    if mode == "personal":
        rels += [r for r in (AIP_WAYPOINTS,) if (root / r).is_file()] + ["navigation/waypoints/flightgear_fixes.csv"]
    return [root / r for r in rels] + navdb_layers.input_files(root)


def inputs_sha256(root: Path, mode: str) -> str:
    """Fingerprint of everything the database is built from (decides whether a new build is worth publishing)."""
    h = hashlib.sha256(f"schema{SCHEMA_VERSION}:{mode}".encode())
    for path in input_files(root, mode):
        h.update(path.relative_to(root).as_posix().encode())
        h.update(hashlib.sha256(path.read_bytes()).digest())
    return h.hexdigest()


def build(root: Path, out_dir: Path, mode: str, version: int | None = None, built_at: str | None = None,
          enforce_coverage: bool = True) -> dict:
    now = datetime.now(timezone.utc).replace(microsecond=0)
    version = version or int(now.strftime("%Y%m%d"))
    built_at = built_at or now.isoformat().replace("+00:00", "Z")
    cycle = airac_cycle(root)
    tables = {"airports": airports(root), "runways": runways(root)}
    tables["waypoints"], wp_counts = waypoints(root, mode)
    tables["navaids"], nav_counts = navaids(root)
    terminal = add_terminal_fixes(tables["waypoints"], tables["navaids"], navdb_layers.germany_fixes(root))
    wp_counts["DFS_GERMANY_PROCEDURES"] = terminal
    wp_counts["SIA_FRANCE_PROCEDURES"] = add_terminal_fixes(
        tables["waypoints"], tables["navaids"], navdb_layers.france_fixes(root), "LF")
    tables["airways"], awy_counts = airways(root)
    tables["procedures"], proc_cycles = procedures(root)
    faa_procedures = len(tables["procedures"])
    extra = navdb_layers.extra_layers(root)
    tables["procedures"] += extra["procedures"]
    counts = {k: len(v) for k, v in tables.items()}
    # coverage is judged on the FAA legs alone: other states' legs must not hide a shrunken US import
    base = dict(counts, procedures=faa_procedures)
    short = {k: (base[k], BUILT_IN_ROWS[k]) for k in base if base[k] < BUILT_IN_ROWS[k]}
    if enforce_coverage and short:
        raise BuildError(f"smaller than the database built into the app: {short}")

    out_dir.mkdir(parents=True, exist_ok=True)
    db = out_dir / "navigation.db"
    db.unlink(missing_ok=True)
    con = sqlite3.connect(db)
    con.execute("PRAGMA page_size = 4096")
    con.execute("PRAGMA user_version = 0")
    con.executescript(SCHEMA)
    try:
        con.executescript(RTREE)
        rtree = True
    except sqlite3.OperationalError:
        rtree = False
    cols = {"airports": 13, "runways": 15, "waypoints": 8, "navaids": 11, "airways": 7, "procedures": 12}
    names = {
        "airports": "iata,icao,time_zone,name,latitude,longitude,elevation_ft,runway_pair,runway_heading_deg,"
                    "max_runway_ft,airport_type,iso_country,spatial_cell",
        "runways": "airport_icao,runway_pair,le_ident,he_ident,le_heading_deg,he_heading_deg,length_ft,width_ft,"
                   "surface,lighted,closed,le_lat,le_lon,he_lat,he_lon",
        "waypoints": "fix_id,name,latitude,longitude,region,source,is_verified_airac,spatial_cell",
        "navaids": "ident,name,type,frequency_khz,latitude,longitude,elevation_ft,iso_country,usage_type,"
                   "associated_airport,spatial_cell",
        "airways": "airway_id,seq,from_fix,to_fix,min_alt_ft,max_alt_ft,source",
        "procedures": "airport_icao,proc_type,procedure_id,route_type,transition_id,seq,fix_id,path_terminator,"
                      "alt_desc,alt1,speed_limit_kt,source",
    }
    for table, data in tables.items():
        con.executemany(f"INSERT INTO {table} ({names[table]}) VALUES ({','.join('?' * cols[table])})", data)
    con.executescript(navdb_layers.LAYER_SCHEMA)
    for table in ("layers", "airspace", "vfr_points"):
        data = extra[table]
        if data:
            columns = [c[1] for c in con.execute(f"PRAGMA table_info({table})") if c[1] != "id"]
            con.executemany(f"INSERT INTO {table} ({','.join(columns)}) VALUES ({','.join('?' * len(columns))})", data)
            counts[table] = len(data)
    if rtree:
        for table, lat_col in (("airports", 4), ("waypoints", 2), ("navaids", 4)):
            con.execute(f"INSERT INTO {table}_rtree SELECT id, latitude, latitude, longitude, longitude FROM {table}")
    meta = {"schema_version": str(SCHEMA_VERSION), "db_version": str(version), "airac_cycle": cycle,
            "built_at_utc": built_at, "rtree_enabled": "1" if rtree else "0", "license_mode": mode,
            "source": "julienvergouts-code/flighttempo-data",
            **{f"{k}_count": str(v) for k, v in counts.items()},
            "procedure_cycles": json.dumps(proc_cycles, sort_keys=True)}
    con.executemany("INSERT INTO metadata (key, value) VALUES (?, ?)", sorted(meta.items()))
    con.executescript(INDEXES)
    con.commit()
    con.execute("ANALYZE")
    con.commit()
    con.execute("VACUUM")
    con.close()

    raw = db.read_bytes()
    gz = out_dir / "navigation.db.gz"
    with db.open("rb") as src, gzip.GzipFile(gz, "wb", compresslevel=9, mtime=0) as dst:
        shutil.copyfileobj(src, dst, 1 << 20)
    gz_raw = gz.read_bytes()
    report = {"inputsSha256": inputs_sha256(root, mode), "airacCycle": cycle, "version": version, "builtAtUtc": built_at, "rtreeEnabled": rtree, "mode": mode,
              "rows": counts, "builtInRows": BUILT_IN_ROWS, "waypointSources": wp_counts, "navaidSources": nav_counts,
              "airwaySources": awy_counts, "layers": {r[0]: r[6] for r in extra["layers"]},
              "procedureCycles": proc_cycles,
              "sha256": hashlib.sha256(raw).hexdigest(), "sizeBytes": len(raw),
              "compressedSha256": hashlib.sha256(gz_raw).hexdigest(), "compressedSizeBytes": len(gz_raw)}
    verify(db, report)
    return report


def verify(db: Path, report: dict) -> None:
    """The checks the app runs before installing, plus a spatial_cell sample."""
    raw = db.read_bytes()
    if not raw.startswith(b"SQLite format 3\x00"):
        raise BuildError("not an SQLite 3 file")
    con = sqlite3.connect(db)
    try:
        ok = con.execute("PRAGMA quick_check").fetchone()[0]
        if ok != "ok":
            raise BuildError(f"quick_check: {ok}")
        meta = dict(con.execute("SELECT key, value FROM metadata"))
        if int(meta["schema_version"]) != SCHEMA_VERSION:
            raise BuildError("schema_version must be 1")
        for table in ("airports", "waypoints"):
            if con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] <= 0:
                raise BuildError(f"{table} is empty")
        con.execute("SELECT COUNT(*) FROM procedures").fetchone()
        for table in ("airports", "waypoints", "navaids"):
            for lat, lon, cell in con.execute(f"SELECT latitude, longitude, spatial_cell FROM {table} "
                                              f"ORDER BY random() LIMIT 500"):
                if spatial_cell(lat, lon) != cell:
                    raise BuildError(f"{table}: spatial_cell mismatch at {lat},{lon}")
        if meta.get("rtree_enabled") == "1":
            con.execute("SELECT id FROM airports_rtree WHERE min_lat >= 49 AND max_lat <= 50 LIMIT 1").fetchall()
        bad = con.execute("SELECT COUNT(*) FROM navaids WHERE type NOT IN "
                          "('NDB','VOR-DME','VORTAC','TACAN','VOR','DME','NDB-DME')").fetchone()[0]
        if bad:
            raise BuildError(f"{bad} navaids with a type the app does not know")
    finally:
        con.close()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--mode", choices=("personal", "commercial"), default="personal")
    ap.add_argument("--out", type=Path, default=ROOT / "build" / "navigation_db")
    ap.add_argument("--version", type=int)
    ap.add_argument("--report", type=Path)
    a = ap.parse_args(argv)
    try:
        report = build(ROOT, a.out, a.mode, a.version)
    except BuildError as exc:
        print(f"navigation.db not built: {exc}", file=sys.stderr)
        return 1
    text_report = json.dumps(report, indent=1)
    print(text_report)
    if a.report:
        a.report.write_text(text_report + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
