#!/usr/bin/env python3
"""Learn observed airport-to-airport flight paths from the ADSB.lol daily archive.

Simple method, no navigation graph and no airway data (none of the legacy 2012 navigation set is used):
  1. read airline-style readsb traces from the daily archive (HTTP range reads, nothing stored),
  2. cut each trace into complete flights (take-off to landing, both ends seen on the ground),
  3. name origin and destination from the airports in OurAirports (public domain),
  4. resample the flight to a point every 20 NM and group paths of the same airport pair that stay within
     12 NM of each other on average,
  5. count flights per group. One group is one observed route; more flights means more trust.

Published per group: airport pair, flight count, the first path seen, its length, the last day seen, and the
corridor built from every flight in the group: mean centreline, half-width covering 90 % of the flights, median
cruise level, top-of-climb and top-of-descent distances, and how many flights each airline (3-letter ICAO
operator code) flew in it.
Never published: aircraft id, registration, full callsign, per-point timestamps or the raw trace.
Evidence of what aircraft flew, not a filed route, a clearance or proof that an airway was used.
"""
from __future__ import annotations

import argparse
import resource
import csv
import gzip
import hashlib
import io
import json
import math
import os
import sys
import tarfile
import tempfile
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
import adsb_taxi  # noqa: E402

OUT_DIR = ROOT / "routes" / "observed"
AIRPORTS_CSV = ROOT / "navigation" / "airports" / "ourairports_airports.csv"
EARTH_NM = 3440.065
ANCHOR_RADIUS_NM = 8.0
MIN_LEG_NM = 150.0
MIN_CRUISE_FT = 20000
PRIORITY_MIN_LEG_NM, PRIORITY_MIN_CRUISE_FT = 80.0, 10000  # for pairs asked for by name (EDDB-LKPR is 139 NM)
MAX_DETOUR = 1.6          # path length / great-circle distance
RESAMPLE_NM = 20.0
SIGNATURE_POINTS = 32
CLUSTER_NM = 12.0
MAX_CLUSTERS_PER_PAIR = 6
MAX_GAP_SECONDS = 1200
MAX_SAMPLES = 100000
STAT_KEEP = 60            # per-flight values kept per route for the medians/percentiles
MIN_FLIGHTS_FOR_WIDTH = 3
MIN_HALF_WIDTH_NM = 2.0
STEP_HOLD_S, STEP_MIN_FT, STEP_BAND_FT = 300, 1000, 200   # a level held 5 min, 1,000 ft or more above the previous one
STEP_CRUISE_WINDOW_FT = 8000   # lower levels held in climb or descent are level-offs, not cruise
STEP_PLACE_WINDOW, STEP_MIN_FLIGHTS = 0.10, 3   # flights agree when within 10 % of the route, same level
ARCHIVE_SLICES = 8        # spread each day's reading over the traces (256 folders by the last two address digits)
PRIORITY_TYPES = {"large_airport", "medium_airport"}
PACK_NAME = "observed_routes.json.gz"  # full state (with internal stats); the app reads the regional packs
REGIONS = {  # by the first letter of the ORIGIN airport's ICAO code
    "EUR": "ELB", "NAM": "KCP", "CAR": "MT", "SAM": "S", "AFR": "DFGH", "MEA": "O", "SAS": "V",
    "EAS": "RZ", "SEA_OC": "WYNA", "CIS": "U",
}


def region_of(origin: str) -> str:
    first = origin[:1].upper()
    return next((r for r, letters in REGIONS.items() if first in letters), "OTHER")
ATTRIBUTION = "Contains information from ADSB.lol, made available under the Open Database License (ODbL) 1.0."
LICENSE_URL = "https://opendatacommons.org/licenses/odbl/1-0/"
SOURCE_URL = "https://github.com/adsblol"


def dist_nm(a, b) -> float:
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    dp, dl = p2 - p1, math.radians(b[1] - a[1])
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_NM * math.asin(min(1.0, math.sqrt(h)))


def lerp(a, b, f):
    """Point a fraction f of the way from a to b, crossing the antimeridian the short way."""
    dlon = b[1] - a[1]
    if dlon > 180:
        dlon -= 360
    elif dlon < -180:
        dlon += 360
    lon = a[1] + dlon * f
    lon = (lon + 180) % 360 - 180
    return (a[0] + (b[0] - a[0]) * f, lon)


def load_airports(path: Path = AIRPORTS_CSV) -> list[tuple]:
    out = []
    with path.open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            ident = (row.get("icao") or row.get("ident") or "").strip().upper()
            kind = row.get("source_type") or ""
            if len(ident) != 4 or not ident.isalpha() or kind in ("heliport", "closed", "seaplane_base", "balloonport"):
                continue
            try:
                lat = float(row.get("latitude") or row.get("latitude_deg"))
                lon = float(row.get("longitude") or row.get("longitude_deg"))
            except (TypeError, ValueError):
                continue
            priority = kind in PRIORITY_TYPES or (row.get("source_scheduled_service") or "").lower() == "yes"
            out.append((ident, lat, lon, priority))
    return out


class AirportIndex:
    """Nearest-airport lookup on a 1 degree grid."""

    def __init__(self, airports):
        self.cells = defaultdict(list)
        for a in airports:
            self.cells[(math.floor(a[1]), math.floor(a[2]))].append(a)

    def nearest(self, lat: float, lon: float, radius_nm: float = ANCHOR_RADIUS_NM, priority_only: bool = False):
        """Nearest airport within the radius; an airline airport (large/medium or scheduled service) wins over a
        closer small field, since airline flights rarely use those."""
        best = None
        r = int(radius_nm / 60.0) + 1
        for dla in range(-r, r + 1):
            for dlo in range(-r - 1, r + 2):
                cell = (math.floor(lat) + dla, math.floor(lon) + dlo)
                for a in self.cells.get(cell, ()):
                    ident, la, lo = a[0], a[1], a[2]
                    prio = a[3] if len(a) > 3 else True
                    if priority_only and not prio:
                        continue
                    d = dist_nm((lat, lon), (la, lo))
                    key = (0 if prio else 1, d)
                    if d <= radius_nm and (best is None or key < best[0]):
                        best = (key, ident)
        return best[1] if best else None


def read_points(doc: dict) -> list[dict]:
    epoch = float(doc.get("timestamp", 0) or 0)
    pts = []
    for row in doc.get("trace", []) or []:
        if not isinstance(row, list) or len(row) < 3:
            continue
        try:
            sec, lat, lon = float(row[0]), float(row[1]), float(row[2])
        except (TypeError, ValueError):
            continue
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            continue
        flags = int(row[6]) if len(row) > 6 and isinstance(row[6], (int, float)) else 0
        alt = row[3] if len(row) > 3 else None
        on_ground = alt == "ground" or bool(flags & 2)
        alt_ft = float(alt) if isinstance(alt, (int, float)) and not isinstance(alt, bool) else None
        gs = row[4] if len(row) > 4 and isinstance(row[4], (int, float)) else None
        op = None
        if len(row) > 8 and isinstance(row[8], dict):
            cs = str(row[8].get("flight") or "").strip().upper()
            if len(cs) >= 4 and cs[:3].isalpha() and cs[3].isdigit():
                op = cs[:3]  # operator only; the flight number is never kept
        pts.append({"t": epoch + sec, "lat": lat, "lon": lon, "ground": on_ground, "alt": alt_ft, "gs": gs, "op": op})
    pts.sort(key=lambda p: p["t"])
    return pts


def complete_flights(points: list[dict]) -> list[dict]:
    """Airborne stretches that start after a ground sample and end before one (both ends seen on the ground)."""
    chunks, chunk = [], []
    for p in points:
        if chunk and p["t"] - chunk[-1]["t"] > MAX_GAP_SECONDS:
            chunks.append(chunk)
            chunk = []
        chunk.append(p)
    if chunk:
        chunks.append(chunk)
    flights = []
    for c in chunks:
        start = None
        for i, p in enumerate(c):
            if not p["ground"] and start is None:
                start = i
            elif p["ground"] and start is not None:
                air = c[start:i]
                if start > 0 and len(air) >= 10:
                    flights.append({"air": air, "before": c[max(0, start - 10):start], "after": c[i:i + 10]})
                start = None
    return flights


def anchor(window: list[dict], index: AirportIndex):
    votes = Counter()
    for p in window:
        if p["ground"]:
            ident = index.nearest(p["lat"], p["lon"])
            if ident:
                votes[ident] += 1
    if not votes:
        return None
    ident, n = votes.most_common(1)[0]
    if n >= 2:
        return ident
    # A single ground sample (sparse ground reception) is accepted only at an airline airport.
    return ident if n == 1 and index.nearest(*next((p["lat"], p["lon"]) for p in window if p["ground"]),
                                             priority_only=True) == ident else None


def edge_anchor(points: list[dict], index: AirportIndex):
    """Airline airport under the lowest of the first/last airborne samples, if it is below 3,000 ft."""
    low = [p for p in points if p["alt"] is not None and p["alt"] <= 3000]
    if not low:
        return None
    p = min(low, key=lambda q: q["alt"])
    return index.nearest(p["lat"], p["lon"], priority_only=True)


def path_length(pts) -> float:
    return sum(dist_nm(pts[i], pts[i + 1]) for i in range(len(pts) - 1))


def resample(pts, spacing_nm: float):
    """A point every ``spacing_nm`` along the path, plus the last point."""
    out = [tuple(pts[0])]
    acc, next_at = 0.0, spacing_nm
    for a, b in zip(pts, pts[1:]):
        seg = dist_nm(a, b)
        if seg <= 0:
            continue
        while next_at <= acc + seg:
            out.append(lerp(a, b, (next_at - acc) / seg))
            next_at += spacing_nm
        acc += seg
    if out[-1] != tuple(pts[-1]):
        out.append(tuple(pts[-1]))
    return out


def signature(pts, n: int = SIGNATURE_POINTS):
    """n points at equal fractions of the path length."""
    total = path_length(pts)
    if total <= 0 or len(pts) < 2:
        return [tuple(pts[0])] * n
    out, acc, j = [], 0.0, 0
    for k in range(n):
        target = total * k / (n - 1)
        while j < len(pts) - 2 and acc + dist_nm(pts[j], pts[j + 1]) < target:
            acc += dist_nm(pts[j], pts[j + 1])
            j += 1
        seg = dist_nm(pts[j], pts[j + 1]) or 1e-9
        out.append(lerp(pts[j], pts[j + 1], min(1.0, max(0.0, (target - acc) / seg))))
    return out


def route_distance(sig_a, sig_b) -> float:
    return sum(dist_nm(a, b) for a, b in zip(sig_a, sig_b)) / len(sig_a)


def flight_to_route(flight: dict, index: AirportIndex, relaxed=frozenset()):
    """Return ((origin, destination, path), None) for a usable flight, else (None, reason)."""
    air = flight["air"]
    origin = anchor(flight["before"], index) or edge_anchor(air[:5], index)
    destination = anchor(flight["after"], index) or edge_anchor(air[-5:], index)
    if not origin or not destination:
        return None, "airports_unresolved"
    if origin == destination:
        return None, "same_airport"
    latlon = [(p["lat"], p["lon"]) for p in air]
    direct = dist_nm(latlon[0], latlon[-1])
    asked = (origin, destination) in relaxed
    if direct < (PRIORITY_MIN_LEG_NM if asked else MIN_LEG_NM):
        return None, "short_leg"
    if max((p["alt"] or 0) for p in air) < (PRIORITY_MIN_CRUISE_FT if asked else MIN_CRUISE_FT):
        return None, "no_cruise"
    if path_length(latlon) > direct * MAX_DETOUR:
        return None, "detour_or_loop"
    path = [(round(a, 2), round(b, 2)) for a, b in resample(latlon, RESAMPLE_NM)]
    profile = vertical_profile(air)
    if profile:
        profile["steps"] = step_climbs(air)
    return (origin, destination, path, profile, operator(air)), None


def operator(air: list[dict]) -> str | None:
    ops = Counter(p["op"] for p in air if p.get("op"))
    return ops.most_common(1)[0][0] if ops else None


def vertical_profile(air: list[dict]) -> dict | None:
    """Cruise level (median of the samples within 10 % of the highest) and distances to top of climb / from top
    of descent, in NM along the flown path."""
    alts = [p["alt"] for p in air if p["alt"] is not None]
    if not alts:
        return None
    top = max(alts)
    cruise = sorted(a for a in alts if a >= 0.9 * top)
    cruise_ft = cruise[len(cruise) // 2]
    near = [i for i, p in enumerate(air) if p["alt"] is not None and p["alt"] >= cruise_ft - 1500]
    along = [0.0]
    for a, b in zip(air, air[1:]):
        along.append(along[-1] + dist_nm((a["lat"], a["lon"]), (b["lat"], b["lon"])))
    return {"cruiseFt": int(round(cruise_ft / 100.0) * 100), "tocNm": round(along[near[0]]),
            "todNm": round(along[-1] - along[near[-1]])}


def step_climbs(air: list[dict]) -> list[list]:
    """[[fraction of the route flown, flight level], ...]: each new, higher cruise level held for at least 5 minutes.

    The first cruise level is not a step. Level-offs in the climb and descent, and climbs back to a level already
    flown, are not counted."""
    along, runs = [0.0], []   # runs: [level ft, start s, end s, NM flown at the start]
    for a, b in zip(air, air[1:]):
        along.append(along[-1] + dist_nm((a["lat"], a["lon"]), (b["lat"], b["lon"])))
    if along[-1] <= 0:
        return []
    for p, d in zip(air, along):
        if p["alt"] is None:
            continue
        level = int(round(p["alt"] / 1000.0)) * 1000
        if abs(p["alt"] - level) > STEP_BAND_FT:
            continue
        if runs and runs[-1][0] == level and p["t"] - runs[-1][2] <= MAX_GAP_SECONDS:
            runs[-1][2] = p["t"]
        else:
            runs.append([level, p["t"], p["t"], d])
    held = [r for r in runs if r[2] - r[1] >= STEP_HOLD_S]
    if not held:
        return []
    floor = max(r[0] for r in held) - STEP_CRUISE_WINDOW_FT
    steps, highest = [], None
    for level, _, _, d in held:
        if level < floor:
            continue
        if highest is not None and level >= highest + STEP_MIN_FT:
            steps.append([round(d / along[-1], 2), level // 100])
        highest = max(highest or 0, level)
    return steps


def common_steps(per_flight: list[list]) -> list[dict]:
    """Steps that at least 3 flights made to the same level at a similar place, in order along the route."""
    by_level = defaultdict(list)
    for steps in per_flight:
        for fraction, level in steps:
            by_level[level].append(fraction)
    out = []
    for level, places in by_level.items():
        places.sort()
        while len(places) >= STEP_MIN_FLIGHTS:
            groups = [[q for q in places[i:] if q - p <= STEP_PLACE_WINDOW + 1e-9] for i, p in enumerate(places)]
            best = max(groups, key=len)
            if len(best) < STEP_MIN_FLIGHTS:
                break
            out.append({"fraction": _median(best), "flightLevel": level, "flights": len(best)})
            places = [q for q in places if q < best[0] or q > best[-1]]
    return sorted(out, key=lambda s: (s["fraction"], s["flightLevel"]))


def _vec(p):
    la, lo = math.radians(p[0]), math.radians(p[1])
    return (math.cos(la) * math.cos(lo), math.cos(la) * math.sin(lo), math.sin(la))


def _latlon(v):
    x, y, z = v
    return (round(math.degrees(math.atan2(z, math.hypot(x, y))), 2), round(math.degrees(math.atan2(y, x)), 2))


def _push(values: list, value) -> None:
    values.append(value)
    del values[:-STAT_KEEP]


def _median(values):
    v = sorted(values)
    return v[len(v) // 2] if v else None


def _p90(values):
    v = sorted(values)
    return v[min(len(v) - 1, int(math.ceil(0.9 * len(v))) - 1)] if v else None


def update_corridor(c: dict, sig, profile: dict | None, op: str | None) -> None:
    """Fold one flight into the route's corridor: running-mean centreline (unit vectors, safe across the
    antimeridian), per-flight offset from it, vertical profile and operator count."""
    stats = c.setdefault("stats", {"offsetsNm": [], "cruiseFt": [], "tocNm": [], "todNm": []})
    centre = c.get("centreline")
    n = int(c.get("centreN", 0))
    if centre and len(centre) == len(sig):
        offsets = [dist_nm(a, b) for a, b in zip(centre, sig)]
        _push(stats["offsetsNm"], round(_p90(offsets), 1))
        mixed = []
        for a, b in zip(centre, sig):
            va, vb = _vec(a), _vec(b)
            mixed.append(_latlon(tuple((x * n + y) / (n + 1) for x, y in zip(va, vb))))
        c["centreline"], c["centreN"] = mixed, n + 1
    else:
        c["centreline"], c["centreN"] = [_latlon(_vec(p)) for p in sig], 1
    if profile:
        for k in ("cruiseFt", "tocNm", "todNm"):
            _push(stats[k], profile[k])
        if "steps" in profile:
            _push(stats.setdefault("steps", []), profile["steps"])
            found = common_steps(stats["steps"])
            if found:
                c["stepClimbs"], c["stepClimbsFrom"] = found, len(stats["steps"])
            else:
                c.pop("stepClimbs", None)
                c.pop("stepClimbsFrom", None)
    if op:
        ops = c.setdefault("operators", {})
        ops[op] = ops.get(op, 0) + 1
    width = _p90(stats["offsetsNm"]) if len(stats["offsetsNm"]) >= MIN_FLIGHTS_FOR_WIDTH - 1 else None
    c["halfWidthNm"] = None if width is None else round(max(MIN_HALF_WIDTH_NM, width), 1)
    if stats["cruiseFt"]:
        c["profile"] = {k: _median(stats[k]) for k in ("cruiseFt", "tocNm", "todNm")}


def add_route(pairs: dict, origin: str, destination: str, path, day: str,
              profile: dict | None = None, op: str | None = None) -> None:
    key = f"{origin}-{destination}"
    sig = signature(path)
    clusters = pairs.setdefault(key, [])
    for c in clusters:
        ref = c.get("centreline") or signature([tuple(p) for p in c["polyline"]])
        if route_distance(sig, [tuple(p) for p in ref]) <= CLUSTER_NM:
            if not c.get("centreline"):  # route learnt before corridors existed: start from its first path
                c["centreline"], c["centreN"] = [_latlon(_vec(p)) for p in ref], 1
            c["samples"] = min(MAX_SAMPLES, c["samples"] + 1)
            c["lastObserved"] = max(c["lastObserved"], day)
            update_corridor(c, sig, profile, op)
            return
    c = {"samples": 1, "polyline": [list(p) for p in path], "lengthNm": round(path_length(path)),
         "lastObserved": day}
    update_corridor(c, sig, profile, op)
    clusters.append(c)
    if len(clusters) > MAX_CLUSTERS_PER_PAIR:
        clusters.sort(key=lambda c: (-c["samples"], c["lastObserved"]))
        del clusters[MAX_CLUSTERS_PER_PAIR:]


def confidence(samples: int) -> str:
    return "HIGH" if samples >= 5 else "MEDIUM" if samples >= 3 else "LOW"


def process_document(doc: dict, index: AirportIndex, pairs: dict, day: str, rejected: Counter,
                     relaxed=frozenset(), taxi: dict | None = None, zones: dict | None = None) -> int:
    added = 0
    points = read_points(doc)
    if taxi is not None:
        adsb_taxi.add(taxi, adsb_taxi.events(points, index, zones or {}))
    for flight in complete_flights(points):
        route, reason = flight_to_route(flight, index, relaxed)
        if route is None:
            rejected[reason] += 1
            continue
        add_route(pairs, route[0], route[1], route[2], day, route[3], route[4])
        added += 1
    return added


def load_existing(out: Path) -> dict:
    pack = out / PACK_NAME
    if pack.is_file():
        body = json.loads(gzip.decompress(pack.read_bytes()))
        return {"processedDates": list(body.get("processedDates", [])), "pairs": body.get("pairs", {}),
                "dayCoverage": dict(body.get("dayCoverage", {})), "taxi": body.get("taxi", {}),
                "taxiDays": list(body.get("taxiDays", []))}
    return {"processedDates": [], "pairs": {}, "dayCoverage": {}, "taxi": {}, "taxiDays": []}


def pack_bytes(state: dict, pairs: dict | None = None, internal: bool = True) -> bytes:
    pairs = state["pairs"] if pairs is None else pairs
    strip = (lambda c: c) if internal else (lambda c: {k: v for k, v in c.items() if k not in ("stats", "centreN")})
    body = {"schema": 2, "source": "ADSB.lol globe_history", "license": "ODbL 1.0", "licenseUrl": LICENSE_URL,
            "attribution": ATTRIBUTION, "processedDates": sorted(set(state["processedDates"])),
            "dayCoverage": dict(sorted(state.get("dayCoverage", {}).items())),
            "privacy": "No aircraft identifiers, callsigns or timestamps are stored; operators are counted by their "
                       "3-letter ICAO airline code only.",
            "pairs": {k: [strip(c) for c in sorted(v, key=lambda c: (-c["samples"], c["lastObserved"]))]
                      for k, v in sorted(pairs.items())}}
    if internal:  # the full working state only; the app's regional packs carry no taxi data
        body["taxi"] = state.get("taxi", {})
        body["taxiDays"] = sorted(set(state.get("taxiDays", [])))
    raw = json.dumps(body, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0, compresslevel=9) as gz:
        gz.write(raw)
    return buf.getvalue()


def build_index(state: dict, pack: bytes) -> dict:
    clusters = [c for v in state["pairs"].values() for c in v]
    tiers = Counter(confidence(c["samples"]) for c in clusters)
    return {
        "schema": 2, "format": "FlightTempo observed routes (ADS-B)", "provider": "ADSB.lol",
        "license": "ODbL 1.0", "licenseUrl": LICENSE_URL, "attribution": ATTRIBUTION, "sourceUrl": SOURCE_URL,
        "file": PACK_NAME, "sizeBytes": len(pack), "sha256": hashlib.sha256(pack).hexdigest(),
        "airportPairs": len(state["pairs"]), "routeCount": len(clusters),
        "flightsCounted": sum(c["samples"] for c in clusters),
        "confidence": dict(tiers), "processedDates": sorted(set(state["processedDates"])),
        "processedDatesMeaning": "Days already sampled, never read twice so no flight is counted twice. Not a claim that the "
                                 "whole archive day was read: see dayCoverage (days sampled before coverage was recorded have no entry there).",
        "dayCoverage": dict(sorted(state.get("dayCoverage", {}).items())),
        "confidenceRule": "LOW 1-2 flights, MEDIUM 3-4, HIGH 5 or more flights in the group.",
        "method": "Complete flights (ground to ground) from airline-style traces; paths grouped within 12 NM mean separation.",
        "corridor": {"centreline": "mean of every flight in the route, 32 points at equal fractions of the path",
                     "halfWidthNm": "90th percentile of each flight's offset from the centreline (from 3 flights; min 2 NM)",
                     "profile": "median cruiseFt, tocNm (from origin) and todNm (to destination) along the flown path",
                     "stepClimbs": "only when at least 3 flights climbed to the same level within 10 % of the route: "
                                   "fraction of the route flown, flightLevel, flights; stepClimbsFrom = recent flights checked "
                                   "(at most 60, counted from 2026-12-22 on)",
                     "operators": "flights per 3-letter ICAO airline code",
                     "stats": "last 60 per-flight values behind the medians (internal)"},
        "corridorReady": sum(1 for c in clusters if c.get("halfWidthNm") is not None),
        "notice": "Observed ADS-B paths are evidence of flown tracks, not filed routes, clearances or proof of airway use. Reference data only.",
        "operationalUse": False, "legacyGraphUsed": False,
        "derivedDatabaseNote": "ODbL share-alike applies to a published derived database: keep this layer separate and offer it under ODbL.",
    }


def atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.replace(tmp, path)
    except Exception:
        Path(tmp).unlink(missing_ok=True)
        raise


def write_regions(state: dict, out: Path) -> list[dict]:
    """One app pack per origin region (no internal stats), so the app downloads only the area it flies."""
    by_region: dict[str, dict] = defaultdict(dict)
    for key, routes in state["pairs"].items():
        by_region[region_of(key.split("-", 1)[0])][key] = routes
    listed = []
    for region in sorted(by_region):
        pairs = by_region[region]
        data = pack_bytes(state, pairs, internal=False)
        name = f"regions/{region}.json.gz"
        atomic_write(out / name, data)
        listed.append({"region": region, "originLetters": REGIONS.get(region, ""), "file": name,
                       "airportPairs": len(pairs), "routeCount": sum(len(v) for v in pairs.values()),
                       "sizeBytes": len(data), "sha256": hashlib.sha256(data).hexdigest()})
    for stale in (out / "regions").glob("*.json.gz"):
        if stale.name[:-len(".json.gz")] not in by_region:
            stale.unlink()
    return listed


def write_outputs(state: dict, out: Path) -> dict:
    pack = pack_bytes(state)
    atomic_write(out / PACK_NAME, pack)
    index = build_index(state, pack)
    index["regions"] = write_regions(state, out)
    taxi = state.get("taxi", {})
    table = adsb_taxi.table(taxi, state.get("taxiDays", []), ATTRIBUTION)
    atomic_write(out / "taxi_times.json", (json.dumps(table, separators=(",", ":")) + "\n").encode("utf-8"))
    index["taxi"] = {"eventsCounted": adsb_taxi.event_count(taxi), "airportsWithEnoughData": len(table["airports"]),
                     "days": table["days"], "file": "taxi_times.json", "testPhase": True}
    index["regionRule"] = "A route is in the pack of its origin airport's region (first letter of its ICAO code)."
    atomic_write(out / "index.json", (json.dumps(index, indent=1, ensure_ascii=False) + "\n").encode("utf-8"))
    return index


def find_tar_header(raw, offset: int, scan_bytes: int = 8 * 1024 * 1024) -> int | None:
    """First valid ustar header at or after ``offset`` (512-byte aligned), within ``scan_bytes``."""
    pos = (offset + 511) // 512 * 512
    end = min(raw.total_size, pos + scan_bytes)
    while pos + 512 <= end:
        raw.seek(pos)
        block = raw.read(512)
        if len(block) == 512 and block[257:262] == b"ustar":
            try:
                stored = int(block[148:156].split(b"\0")[0].strip() or b"-1", 8)
            except ValueError:
                stored = -1
            if stored == sum(block[:148]) + 8 * 32 + sum(block[156:]):
                return pos
        pos += 512
    return None


def peak_memory_mb() -> int:
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024)


def day_coverage(stops: list[str], members: int, flights: int) -> dict:
    """How much of an archive day was read. Every day is a sample; ``partial`` means a slice missed its target
    because time ran out or the archive could not be read there."""
    return {"status": "partial" if any(s in ("time_limit", "read_error") for s in stops) else "sample_complete",
            "sliceStops": dict(sorted(Counter(stops).items())), "members": members, "flights": flights}


def scan_archive(date: str, index: AirportIndex, state: dict, max_flights: int, max_members: int, budget_s: float,
                 slices: int = ARCHIVE_SLICES, priority: tuple | None = None) -> dict:
    import requests
    import adsb_archive as arch
    session = requests.Session()
    session.headers.update({"User-Agent": "FlightTempo-observed-routes/1.0", "Accept": "application/vnd.github+json"})
    try:
        release, assets = arch.release_asset_specs(date, session)
    except RuntimeError as exc:
        return {"status": "no_archive", "detail": str(exc)}
    started, members, flights, rejected = time.monotonic(), 0, 0, Counter()
    stops: list[str] = []
    at_start = peak_memory_mb()
    zones, taxi = adsb_taxi.load_zones(), state.setdefault("taxi", {})
    taxi_before = adsb_taxi.event_count(taxi)
    with arch.HTTPRangeConcatReader(assets, session) as raw:
        done, first, last, report = set(), 0, raw.total_size, None
        if priority:
            import adsb_priority
            directed, target, coords = priority
            before = sum(c["samples"] for v in state["pairs"].values() for c in v)
            try:
                report = adsb_priority.search(raw, index, state["pairs"], date, directed, target, coords, rejected)
                done, flights = report["read"], report["flights"]
                # Sample only the part of the archive that holds traces, not the snapshots.
                first, last = report["facts"].get("tracesStart", first), report["facts"].get("tracesEnd", last)
            except Exception as exc:  # the general sample must still run
                if sum(c["samples"] for v in state["pairs"].values() for c in v) != before:
                    raise  # flights were already added: going on would count them twice
                print(f"::warning::priority search failed: {exc}")
                report = {"results": {f"{a}-{b}": {"status": "search_failed"} for a, b in directed}, "facts": {},
                          "flights": 0, "seconds": round(time.monotonic() - started), "detail": type(exc).__name__}
        after_priority = peak_memory_mb()
        for k in range(slices):
            # Folders are in no useful order, so each slice starts at an even fraction of the traces.
            left = slices - k
            flight_goal = flights + (max_flights - flights) // left
            member_goal = members + (max_members - members) // left
            deadline = time.monotonic() + (budget_s - (time.monotonic() - started)) / left
            start = find_tar_header(raw, first + (last - first) * k // slices)
            if start is None:
                stops.append("read_error")
                continue
            stop = None
            raw.seek(start)
            with tarfile.open(fileobj=raw, mode="r:") as tar:
                while members < member_goal and flights < flight_goal and time.monotonic() < deadline:
                    try:
                        member = tar.next()
                    except tarfile.TarError:
                        stop = "read_error"
                        break
                    if member is None:
                        stop = "archive_end"
                        break
                    name = member.name.replace("\\", "/").rsplit("/", 1)[-1].lower()
                    if not member.isfile() or not name.startswith("trace_full_") or not 0 < member.size <= arch.MAX_TRACE_MEMBER_BYTES:
                        continue
                    if done and "~" not in name and int(name[11:17], 16) in done:
                        continue  # already counted by the priority search
                    members += 1
                    doc, reason = arch.load_trace_member(tar, member)
                    if reason:
                        rejected[reason] += 1
                        continue
                    flights += process_document(doc, index, state["pairs"], date, rejected, taxi=taxi, zones=zones)
            stops.append(stop or ("flight_target" if flights >= flight_goal else
                                  "member_target" if members >= member_goal else "time_limit"))
        requests_made = raw.range_requests
    # The day stays in processedDates even when partial: reading it again would count its flights twice.
    state["processedDates"].append(date)
    state.setdefault("taxiDays", []).append(date)
    taxi_added = adsb_taxi.event_count(taxi) - taxi_before
    coverage = day_coverage(stops, members, flights)
    state.setdefault("dayCoverage", {})[date] = coverage
    if report:
        report = {k: v for k, v in report.items() if k != "read"}
    return {"status": "ok", "coverage": coverage, "priority": report, "release": release.get("tag_name"), "members": members, "flightsAdded": flights, "taxiEventsAdded": taxi_added,
            "rejected": dict(rejected), "seconds": round(time.monotonic() - started), "rangeRequests": requests_made,
            "peakMemoryMb": peak_memory_mb(),
            "peakMemoryByStageMb": {"stateLoaded": at_start, "afterPrioritySearch": after_priority, "end": peak_memory_mb()}}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--date", help="UTC archive day YYYY-MM-DD (default: 3 days ago)")
    ap.add_argument("--out", type=Path, default=OUT_DIR)
    ap.add_argument("--max-flights", type=int, default=400)
    ap.add_argument("--max-members", type=int, default=30000)
    ap.add_argument("--budget-minutes", type=float, default=70)
    ap.add_argument("--slices", type=int, default=ARCHIVE_SLICES, help="spread the reading over this many archive slices")
    ap.add_argument("--force", action="store_true", help="count the day again even if already processed")
    ap.add_argument("--no-priority", action="store_true", help="skip the priority city pairs")
    ap.add_argument("--priority-dry-run", action="store_true", help="only search the priority pairs and print; save nothing")
    a = ap.parse_args()
    day = a.date or (datetime.now(timezone.utc) - timedelta(days=3)).date().isoformat()
    state = load_existing(a.out)
    if day in state["processedDates"] and not a.force:
        print(f"{day} already processed; nothing to do")
        return 0
    airports = load_airports()
    index = AirportIndex(airports)
    priority = None
    if not a.no_priority:
        import adsb_priority
        directed, target = adsb_priority.load_config()
        priority = (directed, target, {x[0]: (x[1], x[2]) for x in airports})
    result = scan_archive(day, index, state, a.max_flights, a.max_members, a.budget_minutes * 60,
                          0 if a.priority_dry_run else a.slices, priority)
    if a.priority_dry_run:
        print(json.dumps(result["priority"], indent=1))
        return 0
    if result.get("priority"):
        p = result["priority"]
        report = adsb_priority.update_report(a.out / adsb_priority.REPORT_NAME, day, p["results"], state["pairs"], target,
                                             p.get("detail", ""))
        print("priority pairs searched but no complete track yet:", ", ".join(report["searchedWithoutCompleteTrack"]) or "none")
    print(json.dumps(result, indent=1))
    if result["status"] != "ok":
        print("archive not available for that day: skipped cleanly, nothing published")
        return 0
    if result["flightsAdded"] == 0:
        print("no usable flights found: nothing published")
        return 0
    print(json.dumps(write_outputs(state, a.out), indent=1)[:600])
    return 0


if __name__ == "__main__":
    sys.exit(main())
