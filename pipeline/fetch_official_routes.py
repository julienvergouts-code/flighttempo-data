#!/usr/bin/env python3
"""Official city-pair routes, from the authorities that publish them.

  faa_preferred_routes.csv        FAA NASR group PFR: preferred IFR routes, tower en route control (TEC), North American routes
  faa_coded_departure_routes.csv  FAA NASR group CDR: coded departure routes, the pre-agreed ALTERNATIVES ATC may assign
  aip_routes.csv                  hand-made, from state AIPs (source of truth: data/official_routes_aip.json)
  aip_route_points.csv            every point of those routes in order, with its official coordinates, source and date

Routes are copied as published and never completed by guessing. ``unknown_elements`` lists the parts of a route that are
in none of our current datasets; ``legacy_only_elements`` those found only in the 2012 FlightGear set.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import logging
import math
import re
import sys
import tempfile
import zipfile
from datetime import date, datetime, timedelta, timezone
from io import TextIOWrapper
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fetch_faa_nasr_ifr as nasr  # noqa: E402
from fetch_faa_nasr_ifr import http  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "navigation" / "official_routes"
AIP_JSON = ROOT / "data" / "official_routes_aip.json"
POINTS_JSON = ROOT / "data" / "aip_waypoints.json"
POINTS_FILE = "aip_waypoints.csv"
ROUTE_POINTS_FILE = "aip_route_points.csv"
ROUTE_POINT_COLUMNS = ["from", "to", "route_no", "seq", "ident", "latitude", "longitude", "airway_from_previous",
                       "distance_from_previous_nm", "printed_distance_nm", "printed_coordinates", "source", "edition", "source_link"]
MAX_LEG_ERROR_NM = 0.3  # printed against computed leg length: catches a misread coordinate
log = logging.getLogger("official_routes")

COLUMNS = ["from", "to", "from_id", "to_id", "route", "route_type", "route_no", "min_fl", "max_fl", "conditions", "coverage",
           "unknown_elements", "legacy_only_elements", "source", "source_link", "effective_date", "licence"]
FAA_FILES = {"PFR": "faa_preferred_routes.csv", "CDR": "faa_coded_departure_routes.csv"}
AIP_FILE = "aip_routes.csv"
MIN_ROWS = {"PFR": 9000, "CDR": 25000}
ICAO_CODES = "icao"
FAA_LICENCE = "US_PUBLIC_DOMAIN"
AIP_LICENCE = "STATE_AIP_PERSONAL_USE_ONLY"
PFR_TYPES = {"H": "HIGH", "L": "LOW", "TEC": "TOWER_EN_ROUTE", "NAR": "NORTH_AMERICAN_ROUTE"}  # other codes stay as published
COORDINATE = re.compile(r"^\d{2,6}[NS]\d{3,7}[EW]$|^\d{4}[NSEW]$|^\d{4}/\d{4,5}$")
RADIAL = re.compile(r"^([A-Z]{2,5})\d{3}(?:\d{3})?$")


def rows_of(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


class Reference:
    """What our own datasets know, to flag route elements they do not."""

    def __init__(self, root: Path = ROOT):
        nav = root / "navigation"
        self.points, self.airways, self.procedures = set(), set(), set()
        self.legacy_points, self.legacy_airways = set(), set()
        for folder in ("faa_nasr", "sia_france", "sia_overseas", "dfs_germany", "ofma"):
            for name in ("fixes.csv", "navaids.csv", "airway_segments.csv"):
                path = nav / folder / name
                for row in rows_of(path) if path.is_file() else ():
                    self.points |= {row[k].strip().upper() for k in ("ident", "from_ident", "to_ident") if row.get(k)}
                    if row.get("airway_id"):
                        self.airways.add(row["airway_id"].strip().upper())
        for name in ("sids/sids.csv", "stars/stars.csv"):
            path = root / "procedures" / name
            if path.is_file():
                with path.open(encoding="utf-8-sig") as f:
                    lines = [x for x in f if not x.startswith("#")]
                self.procedures |= {r["procedure_id"].strip().upper() for r in csv.DictReader(lines) if r.get("procedure_id")}
        path = nav / "official_routes" / POINTS_FILE
        if path.is_file():
            self.points |= {r["ident"].upper() for r in rows_of(path)}
        path = nav / "waypoints" / "flightgear_fixes.csv"
        if path.is_file():
            self.legacy_points = {r["ident"].upper() for r in rows_of(path)}
        path = nav / "airways" / "flightgear_airway_segments.csv"
        if path.is_file():
            for r in rows_of(path):
                self.legacy_airways |= set(json.loads(r["airway_names_json"] or "[]"))

    def check(self, route: str) -> tuple[list[str], list[str]]:
        unknown, legacy = [], []
        for t in dict.fromkeys(route.upper().split()):
            t = t.strip("*+.,")
            radial = RADIAL.match(t)
            if not t or t == "DCT" or COORDINATE.match(t) or t in self.points or t in self.airways or t in self.procedures \
                    or (radial and radial.group(1) in self.points):
                continue
            (legacy if t in self.legacy_points or t in self.legacy_airways else unknown).append(t)
        return unknown, legacy


def airport_codes(path: Path = ROOT / "navigation" / "airports" / "ourairports_airports.csv") -> dict:
    """{(country, FAA or IATA id): ICAO}; ambiguous ids are left out rather than guessed."""
    found: dict = {}
    published = set()
    for r in rows_of(path):
        icao = (r.get("source_icao_code") or "").upper()
        if len(icao) != 4 or not icao.isalpha() or r.get("source_type") in ("closed", "heliport"):
            continue
        published.add(icao)
        country = "US" if r["country"] in ("PR", "VI", "GU", "AS", "MP") else r["country"]
        for key in {(r.get("source_local_code") or "").upper(), (r.get("source_iata_code") or "").upper()} - {""}:
            found.setdefault((country, key), set()).add(icao)
    codes = {k: next(iter(v)) for k, v in found.items() if len(v) == 1}
    codes[ICAO_CODES] = published  # ids that are already ICAO codes
    return codes


def to_icao(codes: dict, country: str, ident: str) -> str:
    ident = ident.strip().upper()
    return ident if ident in codes.get(ICAO_CODES, ()) else codes.get((country, ident), "")


def altitude_limits(text: str) -> tuple[str, str]:
    """('110-170') -> 110, 170; 'AOB 100' -> '', 100; 'AOA 180' -> 180, ''. Anything else stays in the conditions."""
    text = text.strip().upper()
    if m := re.fullmatch(r"(?:FL)?(\d{2,3})\s*-\s*(?:FL)?(\d{2,3})", text):
        return str(int(m[1])), str(int(m[2]))
    if m := re.fullmatch(r"AOB\s*(?:FL)?(\d{2,3})", text):
        return "", str(int(m[1]))
    if m := re.fullmatch(r"AOA\s*(?:FL)?(\d{2,3})", text):
        return str(int(m[1])), ""
    return "", ""


def parse_pfr(rows: list[dict], codes: dict, ref: Reference, link: str, effective: str) -> list[dict]:
    out = []
    for r in rows:
        route = " ".join(r["ROUTE_STRING"].split())
        if not route:
            continue
        low, high = altitude_limits(r["ALT_DESCRIP"])
        conditions = [x for x in (
            f"altitude {r['ALT_DESCRIP']}" if r["ALT_DESCRIP"] and not (low or high) else "",
            f"area {r['SPECIAL_AREA_DESCRIP']}" if r["SPECIAL_AREA_DESCRIP"] else "",
            r["AIRCRAFT"], f"hours {r['HOURS']} UTC" if r["HOURS"] else "", r["ROUTE_DIR_DESCRIP"]) if x]
        unknown, legacy = ref.check(route)
        # A North American route covers the part between an inland point and the coast, not the whole flight.
        partial = r["PFR_TYPE_CODE"] == "NAR"
        out.append({"from": to_icao(codes, r["ORIGIN_COUNTRY_CODE"], r["ORIGIN_ID"]),
                    "to": to_icao(codes, r["DSTN_COUNTRY_CODE"], r["DSTN_ID"]),
                    "from_id": r["ORIGIN_ID"], "to_id": r["DSTN_ID"], "route": route,
                    "route_type": PFR_TYPES.get(r["PFR_TYPE_CODE"], r["PFR_TYPE_CODE"]), "route_no": r["ROUTE_NO"],
                    "min_fl": low, "max_fl": high, "conditions": "; ".join(conditions),
                    "coverage": "partial" if partial else "full", "unknown_elements": " ".join(unknown),
                    "legacy_only_elements": " ".join(legacy), "source": "FAA_NASR_PFR", "source_link": link,
                    # the date the FAA states in the row, which can be older than the package it comes in
                    "effective_date": r["EFF_DATE"].replace("/", "-") or effective, "licence": FAA_LICENCE})
    return sorted(out, key=lambda x: (x["from_id"], x["to_id"], x["route_type"], int(x["route_no"] or 0), x["route"]))


def parse_cdr(rows: list[dict], ref: Reference, link: str, effective: str) -> list[dict]:
    out = []
    for r in rows:
        parts = r["Route String"].split()
        if parts and parts[0] == r["Orig"]:
            parts = parts[1:]
        if parts and parts[-1] == r["Dest"]:
            parts = parts[:-1]
        if not parts:
            continue
        route = " ".join(parts)
        conditions = ["ATC reroute option, not a default route"]
        if r["CoordReq"] == "Y":
            conditions.append("coordination required")
        if r["Play"]:
            conditions.append(f"playbook {r['Play']}")
        if r["NavEqp"]:
            conditions.append(f"FAA navigation equipment code {r['NavEqp']}")
        unknown, legacy = ref.check(route)
        out.append({"from": r["Orig"], "to": r["Dest"], "from_id": r["Orig"], "to_id": r["Dest"], "route": route,
                    "route_type": "CODED_DEPARTURE_ROUTE", "route_no": r["RCode"], "min_fl": "", "max_fl": "",
                    "conditions": "; ".join(conditions), "coverage": "full", "unknown_elements": " ".join(unknown),
                    "legacy_only_elements": " ".join(legacy), "source": "FAA_NASR_CDR", "source_link": link,
                    "effective_date": effective, "licence": FAA_LICENCE})
    return sorted(out, key=lambda x: (x["from"], x["to"], x["route_no"]))


def aip_order(data: dict) -> list[tuple[int, dict]]:
    """[(route_no, route)]: numbered per city pair in the order of the source file, so files can be joined."""
    seen: dict = {}
    out = []
    for r in data["routes"]:
        pair = (r["from"], r["to"])
        seen[pair] = seen.get(pair, 0) + 1
        out.append((seen[pair], r))
    return sorted(out, key=lambda x: (x[1]["from"], x[1]["to"], x[0]))


def nautical_miles(a: tuple[float, float], b: tuple[float, float]) -> float:
    """WGS-84 mid-latitude distance; good to well under 0.1 NM on legs of this length."""
    lat = math.radians((a[0] + b[0]) / 2)
    dlat = (b[0] - a[0]) * (111132.954 - 559.822 * math.cos(2 * lat) + 1.175 * math.cos(4 * lat))
    dlon = (b[1] - a[1]) * (111412.84 * math.cos(lat) - 93.5 * math.cos(3 * lat))
    return math.hypot(dlat, dlon) / 1852


def route_points(data: dict, points: dict) -> list[dict]:
    """Every point of every AIP route. Raises when the legs do not add up to the route or a point has no official position."""
    known = {p["ident"]: p for p in points["points"]}
    out = []
    for number, r in aip_order(data):
        name = f"{r['from']}-{r['to']} {r['route']}"
        legs = r["legs"]
        if " ".join([legs[0]["points"][0]] + [f"{x['airway']} {x['points'][-1]}" for x in legs]) != r["route"] \
                or any(a["points"][-1] != b["points"][0] for a, b in zip(legs, legs[1:])):
            raise ValueError(f"{name}: the legs do not follow the route")
        rows, before = [], None
        for leg in legs:
            printed = leg.get("distancesNm")
            if printed and len(printed) != len(leg["points"]) - 1:
                raise ValueError(f"{name}: {leg['airway']} needs one distance per leg")
            for i, ident in enumerate(leg["points"]):
                if ident not in known:
                    raise ValueError(f"{name}: {ident} has no official coordinates")
                if rows and i == 0:
                    continue  # the point shared with the previous airway
                p = known[ident]
                here = decimal(p["coordinates"])
                nm = nautical_miles(before, here) if before else None
                if printed and nm is not None and abs(nm - printed[i - 1]) > MAX_LEG_ERROR_NM \
                        and ident not in leg.get("distanceMismatch", {}):
                    raise ValueError(f"{name}: {ident} is {nm:.1f} NM from the previous point, the AIP prints {printed[i - 1]}")
                rows.append({"from": r["from"], "to": r["to"], "route_no": str(number), "seq": str(len(rows) + 1), "ident": ident,
                             "latitude": here[0], "longitude": here[1], "airway_from_previous": leg["airway"] if before else "",
                             "distance_from_previous_nm": f"{nm:.1f}" if before else "",
                             "printed_distance_nm": str(printed[i - 1]) if printed and before else "", "printed_coordinates": p["coordinates"],
                             "source": p["source"], "edition": p["edition"], "source_link": p["url"]})
                before = here
        out += rows
    return out


def parse_aip(data: dict, ref: Reference) -> list[dict]:
    out = []
    for number, r in aip_order(data):
        if r["coverage"] not in ("full", "partial") or not r["sources"] or not r["checked"]:
            raise ValueError(f"incomplete AIP route {r.get('from')}-{r.get('to')}")
        # An airway whose every point is listed with official coordinates is no longer unknown (route_points checks them).
        listed = {leg["airway"] for leg in r["legs"]}
        unknown, legacy = ([t for t in found if t not in listed] for found in ref.check(r["route"]))
        out.append({"from": r["from"], "to": r["to"], "from_id": r["from"], "to_id": r["to"], "route": r["route"],
                    "route_type": "AIP", "route_no": str(number), "min_fl": str(r.get("minFl") or ""), "max_fl": str(r.get("maxFl") or ""),
                    "conditions": "; ".join(r.get("conditions", []) + [f"checked {r['checked']}"]), "coverage": r["coverage"],
                    "unknown_elements": " ".join(unknown), "legacy_only_elements": " ".join(legacy),
                    "source": "; ".join(s["title"] for s in r["sources"]), "source_link": " ".join(s["url"] for s in r["sources"]),
                    "effective_date": r["effectiveDate"], "licence": AIP_LICENCE})
    return out


DMS = re.compile(r"^(\d{2})(\d{2})(\d{2}(?:\.\d+)?)([NS]) (\d{3})(\d{2})(\d{2}(?:\.\d+)?)([EW])$")


def decimal(printed: str) -> tuple[float, float]:
    m = DMS.match(printed)
    if not m or int(m[2]) > 59 or float(m[3]) >= 60 or int(m[6]) > 59 or float(m[7]) >= 60:
        raise ValueError(f"not an AIP coordinate: {printed!r}")
    lat = int(m[1]) + int(m[2]) / 60 + float(m[3]) / 3600
    lon = int(m[5]) + int(m[6]) / 60 + float(m[7]) / 3600
    if lat > 90 or lon > 180:
        raise ValueError(f"out of range: {printed!r}")
    return round(-lat if m[4] == "S" else lat, 6), round(-lon if m[8] == "W" else lon, 6)


def parse_points(data: dict) -> list[dict]:
    """Hand-made AIP waypoints, in the column layout of the other fix files."""
    out = []
    for p in data["points"]:
        if not re.fullmatch(r"[A-Z]{5}", p["ident"]) or not p["url"].startswith("https://") or not p["edition"]:
            raise ValueError(f"incomplete waypoint {p}")
        lat, lon = decimal(p["coordinates"])
        out.append({"ident": p["ident"], "latitude": lat, "longitude": lon, "state_code": "", "icao_region_code": "",
                    "fix_use": p["usedBy"], "source": f"{p['source']}_{p['edition']}", "cycle_effective": p["edition"]})
    if len({(p["ident"], p["latitude"], p["longitude"]) for p in out}) != len(out):
        raise ValueError("duplicate waypoint")
    return sorted(out, key=lambda p: p["ident"])


def write_points(out: Path, name: str, columns: list[str], rows: list[dict]) -> dict:
    data = nasr.csv_bytes(columns, rows)
    path = out / name
    if not path.is_file() or path.read_bytes() != data:
        nasr.atomic_write(path, data)
    return {"recordCount": len(rows), "sizeBytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def zip_rows(path: Path, member: str) -> list[dict]:
    with zipfile.ZipFile(path) as z:
        name = next(n for n in z.namelist() if n.rsplit("/", 1)[-1].upper() == member.upper())
        with z.open(name) as f:
            return [{k: (v or "").strip() for k, v in r.items() if k}
                    for r in csv.DictReader(TextIOWrapper(f, encoding="utf-8-sig", errors="replace", newline=""))]


def write_csv(path: Path, rows: list[dict]) -> dict:
    data = nasr.csv_bytes(COLUMNS, rows)
    if not path.is_file() or path.read_bytes() != data:
        nasr.atomic_write(path, data)
    return {"recordCount": len(rows), "sizeBytes": len(data), "sha256": hashlib.sha256(data).hexdigest(),
            "cityPairs": len({(r["from_id"], r["to_id"]) for r in rows}),
            "routesWithUnknownElements": sum(1 for r in rows if r["unknown_elements"]),
            "routesWithLegacyOnlyElements": sum(1 for r in rows if r["legacy_only_elements"]),
            "routesWithoutIcaoPair": sum(1 for r in rows if not (r["from"] and r["to"]))}


def run_faa(effective: date, out: Path, ref: Reference) -> dict:
    page = nasr.CYCLE_PAGE.format(date=effective.isoformat())
    html = http.get(page)
    html.raise_for_status()
    files, codes = {}, airport_codes()
    with tempfile.TemporaryDirectory() as td:
        parsed = {}
        for group, member in (("PFR", "PFR_BASE.csv"), ("CDR", "CDR.csv")):
            m = re.search(rf'href="([^"]+_{group}_CSV\.zip)"', html.text, re.I)
            if not m:
                raise nasr.NasrError(f"{page}: no {group}_CSV archive")
            target = Path(td) / f"{group}.zip"
            http.download_to(requests_join(page, m[1]), target)
            rows = zip_rows(target, member)
            parsed[group] = parse_pfr(rows, codes, ref, page, effective.isoformat()) if group == "PFR" \
                else parse_cdr(rows, ref, page, effective.isoformat())
            if len(parsed[group]) < MIN_ROWS[group]:
                raise nasr.NasrError(f"{group}: only {len(parsed[group])} routes; not replacing the file")
        for group, rows in parsed.items():  # write only when both parsed
            files[FAA_FILES[group]] = write_csv(out / FAA_FILES[group], rows)
    return {"files": files, "effectiveDate": effective.isoformat(),
            "expiryDate": nasr.cycle_expiry(effective).isoformat(), "sourceUrl": page}


def requests_join(base: str, link: str) -> str:
    from urllib.parse import urljoin
    return urljoin(base, link)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", type=Path, default=OUT_DIR)
    ap.add_argument("--aip-only", action="store_true", help="rebuild only the hand-made AIP file (no network)")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    routes, waypoints = (json.loads(p.read_text(encoding="utf-8")) for p in (AIP_JSON, POINTS_JSON))
    ordered = route_points(routes, waypoints)  # raises before anything is written
    points = write_points(a.out, POINTS_FILE, nasr.FIX_COLUMNS, parse_points(waypoints))  # first: routes are checked against them
    ref = Reference()
    meta_path = a.out / "meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else {}
    before = json.dumps(meta, sort_keys=True)
    aip = write_csv(a.out / AIP_FILE, parse_aip(routes, ref))
    meta["aip"] = {"files": {AIP_FILE: aip, POINTS_FILE: points,
                             ROUTE_POINTS_FILE: write_points(a.out, ROUTE_POINTS_FILE, ROUTE_POINT_COLUMNS, ordered)}}
    if not a.aip_only:
        first = nasr.cycle_effective_on_or_before(datetime.now(timezone.utc).date())
        error = None
        for effective in (first, first - timedelta(days=nasr.CYCLE_DAYS)):
            try:
                meta["faa"] = run_faa(effective, a.out, ref)
                break
            except Exception as exc:
                error = exc
                log.warning("cycle %s failed: %s", effective, exc)
        else:
            raise nasr.NasrError(f"no usable cycle: {error}")
    if json.dumps(meta, sort_keys=True) != before:
        nasr.atomic_write(meta_path, (json.dumps(meta, indent=1) + "\n").encode())
    print(json.dumps(meta, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
