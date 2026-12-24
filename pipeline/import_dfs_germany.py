#!/usr/bin/env python3
"""FlightTempo IFR reference importer: German waypoints, navaids and airways from the DFS digital data sets.

Source: https://aip.dfs.de/datasets/ (AIXM 5.1), fetched through the documented REST interface that DFS provides for
automatic retrieval. The DFS terms of use list the data sets used here (Routes, Navaids, Waypoints) as CC BY 4.0,
commercial use included, with DFS credited. Airport, runway and other aerodrome data sets are CC BY-NC and are not used;
aerodrome reference points inside the waypoint file (type OTHER:ADHP) are left out for the same reason.

Rules, as for the FAA and SIA importers: only the cycle in force; every download is checked against the SHA-512 published
by DFS; a segment whose end has no published position is rejected, never guessed; nothing is written until all is checked.
Planning practice only, not an approved navigation database.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import math
import re
import sys
import time
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fetch_faa_nasr_ifr as nasr  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "navigation" / "dfs_germany"
PAGE = "https://aip.dfs.de/datasets/"
API = PAGE + "rest/"
USER_AGENT = "FlightTempo-data/1.0 (+https://github.com/julienvergouts-code/flighttempo-data)"
DATASETS = {"waypoints": "ED Waypoints", "navaids": "ED Navaids", "routes": "ED Routes"}
FIX_TYPES = {"ICAO", "DESIGNED", "TERMINAL"}
NAVAID_TYPES = {"VORTAC": "VORTAC", "VOR_DME": "VOR/DME", "NDB_DME": "NDB/DME", "TACAN": "TACAN", "VOR": "VOR", "NDB": "NDB", "DME": "DME"}
IDENT = re.compile(r"[A-Z0-9]{2,5}")
# How a route names a point that is not in the German files, e.g. a border point of a neighbouring state.
FOREIGN = re.compile(r"urn:aixm:(DesignatedPoint|Navaid)\(.*?aixm:designator=([A-Z0-9]+);.*?gml:pos=([\d.-]+) ([\d.-]+)\)")
USAGE_COLUMNS = ["airway_id", "segment_seq", "from_ident", "to_ident", "lower_limit", "upper_limit", "status", "times",
                 "source", "cycle_effective"]
MINIMUM = {"fixes.csv": 1500, "navaids.csv": 50, "airway_segments.csv": 1200, "airway_usage.csv": 1500}
MAX_REJECTED_RATE = 0.03
MAX_CURVE_ERROR_NM = 0.2
LICENCE = "CC BY 4.0"
LICENCE_URL = "https://creativecommons.org/licenses/by/4.0/"
ATTRIBUTION = "© DFS Deutsche Flugsicherung GmbH, licensed under CC BY 4.0. Converted and filtered by FlightTempo."
log = logging.getLogger("dfs-germany")


class DfsError(RuntimeError):
    """Anything that must stop publication."""


def get(url: str) -> bytes:
    import requests
    for attempt in range(3):
        try:
            r = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=120)
            r.raise_for_status()
            return r.content
        except requests.RequestException as exc:
            if attempt == 2:
                raise DfsError(f"{url}: {exc}") from exc
            time.sleep(10 * (attempt + 1))
    raise AssertionError


def select(meta: dict, today: date, datasets: dict[str, str] | None = None) -> tuple[date, dict[str, tuple[str, str]]]:
    """(effective date, {key: (url, sha512)}) of the newest AIRAC amendment already in force."""
    dated = [(datetime.strptime(a["AmdtNumeric"], "%Y%m%d").date(), a) for a in meta["Amdts"] if a["Amdt"] != 9999]
    current = [x for x in dated if x[0] <= today]
    if not current:
        raise DfsError("no amendment in force")
    effective, amdt = max(current, key=lambda x: x[0])
    if today > nasr.cycle_expiry(effective):
        raise DfsError(f"newest amendment {effective} has expired")
    files = {}
    items = [i for group in amdt["Metadata"]["datasets"] for i in group.get("items", [])]
    for key, name in (datasets or DATASETS).items():
        releases = [r for i in items if i["name"] == name for r in i["releases"] if r["type"].startswith("AIXM")]
        if len(releases) != 1:
            raise DfsError(f"{name}: expected one AIXM release, found {len(releases)}")
        r = releases[0]
        if r["effectiveDate"] != effective.isoformat() or r["checksum"]["type"] != "sha512":
            raise DfsError(f"{name}: unexpected release {r['effectiveDate']}")
        files[key] = (f"{API}{amdt['Amdt']}/{r['filename']}", r["checksum"]["value"])
    return effective, files


# --------------------------------------------------------------------------- AIXM

def local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def child(e, *names):
    for name in names:
        e = next((x for x in e if local(x.tag) == name), None) if e is not None else None
    return e


def text(e, *names) -> str:
    e = child(e, *names)
    return (e.text or "").strip() if e is not None else ""


def attr(e, name: str) -> str:
    return next((v for k, v in e.attrib.items() if local(k) == name), "") if e is not None else ""


def features(xml: bytes) -> dict[str, dict[str, ET.Element]]:
    """{feature type: {uuid: its time slice}}"""
    out: dict = defaultdict(dict)
    for member in ET.fromstring(xml):
        if len(member) and (slice_ := child(member[0], "timeSlice")) is not None and len(slice_):
            out[local(member[0].tag)][text(member[0], "identifier")] = slice_[0]
    return out


def position(ts) -> tuple[float, float] | None:
    where = child(ts, "location")
    pos = text(where[0], "pos") if where is not None and len(where) else ""
    if not pos:
        return None
    lat, lon = (float(x) for x in pos.split())
    return round(lat, 6), round(lon, 6)


def feet(e) -> int | None:
    if e is None or not (e.text or "").strip().isdigit():
        return None
    return int(e.text) * (100 if attr(e, "uom") == "FL" else 1)


def limit(e) -> str:
    """As published: FL195, 5000 ft MSL."""
    value = (e.text or "").strip() if e is not None else ""
    if not value:
        return ""
    return f"FL{int(value):03d}" if attr(e, "uom") == "FL" and value.isdigit() else f"{value} {attr(e, 'uom').lower()}".strip()


def nm(a, b) -> float:
    la, lb = math.radians(a[0]), math.radians(b[0])
    h = math.sin((lb - la) / 2) ** 2 + math.cos(la) * math.cos(lb) * math.sin(math.radians(b[1] - a[1]) / 2) ** 2
    return 2 * 3440.065 * math.asin(math.sqrt(h))


def parse_fixes(points: dict, used: set, border: dict, source: str, cycle: str) -> list[dict]:
    rows = {}
    for uid, ts in points.items():
        ident, kind, at = text(ts, "designator").upper(), text(ts, "type"), position(ts)
        if not at or not IDENT.fullmatch(ident) or not (kind in FIX_TYPES or (uid in used and kind != "OTHER:ADHP")):
            continue
        rows[(ident, *at)] = {"ident": ident, "latitude": at[0], "longitude": at[1], "state_code": "DE", "icao_region_code": "ED",
                              "fix_use": "TERMINAL" if kind == "TERMINAL" else "", "source": source, "cycle_effective": cycle}
    for uid, (ident, at, kind) in border.items():
        if kind == "WP" and uid in used:
            rows[(ident, *at)] = {"ident": ident, "latitude": at[0], "longitude": at[1], "state_code": "", "icao_region_code": "",
                                  "fix_use": "", "source": source, "cycle_effective": cycle}
    return [rows[k] for k in sorted(rows)]


def parse_navaids(data: dict, source: str, cycle: str) -> list[dict]:
    """One row per station; ILS, localizer and marker facilities are not part of this layer."""
    equipment = {uid: ts for kind in ("VOR", "DME", "NDB", "TACAN") for uid, ts in data.get(kind, {}).items()}
    order = list(NAVAID_TYPES)
    stations: list[dict] = []
    ils = {text(ts, "designator").upper() for ts in data["Navaid"].values() if text(ts, "type").startswith(("ILS", "LOC"))}
    for ts in sorted(data["Navaid"].values(), key=lambda t: order.index(text(t, "type")) if text(t, "type") in order else 99):
        kind, ident, at = text(ts, "type"), text(ts, "designator").upper(), position(ts)
        if kind not in NAVAID_TYPES or not at or not IDENT.fullmatch(ident) or ident in ils:
            continue
        if any(s["ident"] == ident and nm((s["latitude"], s["longitude"]), at) < 2 for s in stations):
            continue  # the VOR or DME half of a station already listed
        parts = [equipment[u] for c in ts if local(c.tag) == "navaidEquipment"
                 if (u := attr(child(c, "NavaidComponent", "theNavaidEquipment"), "href").rsplit(":", 1)[-1]) in equipment]
        freq = next((f"{text(p, 'frequency')} {attr(child(p, 'frequency'), 'uom').replace('HZ', 'Hz').replace('K', 'k')}"
                     for p in parts if text(p, "frequency")), "")
        channel = next((text(p, "channel") for p in parts if text(p, "channel")), "")
        elevation = next((v for p in parts if (loc := child(p, "location")) is not None and len(loc) and (v := text(loc[0], "elevation"))), "")
        state = {text(a, "operationalStatus") for p in parts for c in p if local(c.tag) == "availability" for a in c}
        stations.append({"ident": ident, "type": NAVAID_TYPES[kind], "name": text(ts, "name"), "latitude": at[0], "longitude": at[1],
                         "elevation_ft": str(round(float(elevation))) if elevation else "",
                         "frequency": " ".join(x for x in (freq, f"Ch {channel}" if channel else "") if x),
                         "state_code": "DE", "country_code": "DE", "status": "/".join(sorted(state - {""})), "source": source,
                         "cycle_effective": cycle})
    return sorted(stations, key=lambda r: (r["ident"], r["type"], r["latitude"]))


def chain(segments: list[dict]) -> list[dict]:
    """Segments of one airway in travel order. Separate parts follow each other."""
    left, out = list(segments), []
    while left:
        ends = {s["b"] for s in left}
        here = min((s for s in left if s["a"] not in ends), key=lambda s: (s["from"], s["to"]), default=left[0])
        while here:
            left.remove(here)
            out.append(here)
            here = next((s for s in left if s["a"] == here["b"]), None)
    return out


def usage(ts) -> list[dict]:
    """Direction, levels, status and times of a segment, as published."""
    out = []
    for c in ts:
        if local(c.tag) != "availability" or not len(c):
            continue
        a = c[0]
        times = " ".join(dict.fromkeys(re.sub(r"\s+", " ", (x.text or "").strip()) for x in a.iter()
                                       if local(x.tag) == "note" and (x.text or "").strip()))
        layers = [x[0] for x in a if local(x.tag) == "levels" and len(x)]
        for layer in layers or [None]:
            out.append({"direction": text(a, "direction"), "status": text(a, "status").replace("OTHER:", ""), "times": times,
                        "lower": limit(child(layer, "lowerLimit")) if layer is not None else "",
                        "upper": limit(child(layer, "upperLimit")) if layer is not None else ""})
    return out


def border_points(routes: dict, known: dict) -> dict:
    """{uuid: (ident, position, kind)} for segment ends DFS describes only inside the route file."""
    out = {}
    for ts in routes["RouteSegment"].values():
        for e in ts.iter():
            uid = attr(e, "href").rsplit(":", 1)[-1]
            if local(e.tag).startswith("pointChoice") and uid not in known and (m := FOREIGN.match(attr(e, "title"))):
                out[uid] = (m[2], (round(float(m[3]), 6), round(float(m[4]), 6)), "WP" if m[1] == "DesignatedPoint" else "NAVAID")
    return out


def parse_airways(routes: dict, known: dict, source: str, cycle: str) -> tuple[list[dict], list[dict], Counter, set]:
    names, facts, used = {}, Counter(), set()
    for uid, ts in routes["Route"].items():
        names[uid] = ("".join(text(ts, k) for k in ("designatorPrefix", "designatorSecondLetter", "designatorNumber", "multipleIdentifier")),
                      text(ts, "designatorSecondLetter"), text(ts, "locationDesignator"))
    by_route = defaultdict(list)
    for ts in routes["RouteSegment"].values():
        facts["segments"] += 1
        route = attr(child(ts, "routeFormed"), "href").rsplit(":", 1)[-1]
        curve = [float(x) for e in ts.iter() if local(e.tag) == "posList" for x in (e.text or "").split()]
        seg = {"ts": ts}
        for side, short, at in (("start", "a", curve[:2]), ("end", "b", curve[-2:])):
            point = next((x for x in ts.iter() if local(x.tag) == side for x in x.iter() if local(x.tag).startswith("pointChoice")), None)
            uid = attr(point, "href").rsplit(":", 1)[-1]
            drawn = (round(at[0], 6), round(at[1], 6)) if len(at) == 2 else None
            if uid in known:
                ident, where, kind = known[uid]
                if drawn and nm(where, drawn) > MAX_CURVE_ERROR_NM:
                    facts["position_conflict"] += 1
                    break
            else:
                ident, where, kind = "", None, ""
            if not where or not IDENT.fullmatch(ident):
                facts["end_unknown"] += 1
                break
            seg.update({short: uid, "from" if short == "a" else "to": ident, short + "at": where, short + "kind": kind})
        else:
            if route in names and names[route][0]:
                by_route[route].append(seg)
                used |= {seg["a"], seg["b"]}
                continue
            facts["route_unknown"] += 1
        facts["rejected"] += 1
    rows, use = [], []
    for route in sorted(by_route, key=lambda r: (names[r][0], names[r][2], r)):
        name, letter, place = names[route]
        for seq, s in enumerate(chain(by_route[route]), 1):
            low = feet(child(s["ts"], "lowerLimit"))
            rows.append({"airway_id": name, "airway_location": place, "airway_family": letter, "segment_seq": seq,
                         "from_ident": s["from"], "from_kind": s["akind"], "from_latitude": s["aat"][0], "from_longitude": s["aat"][1],
                         "to_ident": s["to"], "to_kind": s["bkind"], "to_latitude": s["bat"][0], "to_longitude": s["bat"][1],
                         "distance_nm": f"{nm(s['aat'], s['bat']):.1f}", "mag_course": "", "min_enroute_alt_ft": "" if low is None else low,
                         "source": source, "cycle_effective": cycle})
            for u in usage(s["ts"]):
                ends = (s["from"], s["to"]) if u["direction"] == "FORWARD" else (s["to"], s["from"]) if u["direction"] == "BACKWARD" else None
                if ends is None:
                    facts["usage_without_direction"] += 1
                    continue
                use.append({"airway_id": name, "segment_seq": seq, "from_ident": ends[0], "to_ident": ends[1], "lower_limit": u["lower"],
                            "upper_limit": u["upper"], "status": u["status"], "times": u["times"], "source": source, "cycle_effective": cycle})
    return rows, use, facts, used


def build(effective: date, xml: dict[str, bytes]) -> tuple[dict[str, tuple[list, list]], Counter]:
    source, cycle = f"DFS_AIXM_{effective}", effective.isoformat()
    data = {k: features(v) for k, v in xml.items()}
    points, navs = data["waypoints"]["DesignatedPoint"], data["navaids"]
    known = {u: (text(t, "designator").upper(), at, "WP") for u, t in points.items() if (at := position(t))}
    known.update({u: (text(t, "designator").upper(), at, "NAVAID") for u, t in navs["Navaid"].items() if (at := position(t))})
    border = border_points(data["routes"], known)
    known.update(border)
    segments, use, facts, used = parse_airways(data["routes"], known, source, cycle)
    facts["border_points"] = len(border)
    tables = {"fixes.csv": (nasr.FIX_COLUMNS, parse_fixes(points, used, border, source, cycle)),
              "navaids.csv": (nasr.NAVAID_COLUMNS, parse_navaids(navs, source, cycle)),
              "airway_segments.csv": (nasr.SEGMENT_COLUMNS, segments), "airway_usage.csv": (USAGE_COLUMNS, use)}
    return tables, facts


def check(tables: dict, facts: Counter, minimum: dict = MINIMUM) -> None:
    for name, (_, rows) in tables.items():
        if len(rows) < minimum[name]:
            raise DfsError(f"{name}: only {len(rows)} rows, expected at least {minimum[name]}")
        for r in rows:
            for lat, lon in (("latitude", "longitude"), ("from_latitude", "from_longitude"), ("to_latitude", "to_longitude")):
                if lat in r and not (44 <= r[lat] <= 60 and 0 <= r[lon] <= 20):
                    raise DfsError(f"{name}: position outside central Europe: {r}")
    if facts["rejected"] > MAX_REJECTED_RATE * max(1, facts["segments"]):
        raise DfsError(f"too many airway segments rejected: {dict(facts)}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", type=Path, default=OUT_DIR)
    ap.add_argument("--force", action="store_true", help="import even when this cycle is already stored")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    today = datetime.now(timezone.utc).date()
    effective, files = select(json.loads(get(API)), today)
    old = json.loads((a.out / "meta.json").read_text(encoding="utf-8")) if (a.out / "meta.json").is_file() else {}
    checksums = {k: v[1] for k, v in files.items()}
    if not a.force and old.get("sourceSha512") == checksums:
        log.info("cycle %s already stored", effective)
        return 0
    xml = {}
    for key, (url, digest) in files.items():
        xml[key] = get(url)
        if hashlib.sha512(xml[key]).hexdigest() != digest:
            raise DfsError(f"{url}: checksum does not match the one DFS publishes")
        time.sleep(1)
    tables, facts = build(effective, xml)
    check(tables, facts)
    a.out.mkdir(parents=True, exist_ok=True)
    described = {}
    for name, (columns, rows) in tables.items():
        raw = nasr.csv_bytes(columns, rows)
        (a.out / name).write_bytes(raw)
        described[name] = {"recordCount": len(rows), "sizeBytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
    meta = {"schema": 1, "provider": "DFS Deutsche Flugsicherung GmbH", "sourceUrl": PAGE, "effectiveDate": effective.isoformat(),
            "expiryDate": nasr.cycle_expiry(effective).isoformat(), "license": LICENCE, "licenseUrl": LICENCE_URL,
            "licenseStatus": "verified_open_license_commercial_reuse", "attribution": ATTRIBUTION,
            "alterations": "Converted from AIXM 5.1 to CSV. Left out: aerodrome points, ILS and marker facilities, unnamed points, "
                           "and airway segments without a published position at both ends.",
            "sourceFiles": {k: v[0].rsplit("/", 1)[-1] for k, v in files.items()}, "sourceSha512": checksums,
            "facts": dict(sorted(facts.items())), "files": described,
            "notice": "Planning practice only, not for operational use."}
    (a.out / "meta.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"effective": meta["effectiveDate"], "facts": meta["facts"], "files": {k: v["recordCount"] for k, v in described.items()}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
