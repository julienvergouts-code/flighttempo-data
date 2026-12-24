#!/usr/bin/env python3
"""German SIDs and STARs from the DFS digital data set "ED Procedure" (AIXM 5.1, CC BY 4.0), with a position on every fix.

Same rules as import_dfs_germany.py. DFS names the fix a leg ends on in ``startPoint``; ``endPoint`` is used when that is
the only one given. The reading is checked on every run: the length DFS publishes for a straight (TF) leg must match the
distance between its two fixes. A procedure with a leg or fix that cannot be read is left out, never completed by guess.
DFS publishes many procedures without any route (no fix on any leg): these are listed by name in meta.json.
Courses are TRUE bearings. DFS states that its procedure data can be incomplete. Planning practice only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import sys
import time
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import import_dfs_germany as dfs  # noqa: E402

ROOT = dfs.ROOT
OUT_DIR = ROOT / "procedures" / "europe" / "germany"
FILENAME = "sid_star_legs.csv"
DATASETS = {"procedures": "ED Procedure", "waypoints": "ED Waypoints", "navaids": "ED Navaids"}
KINDS = {"StandardInstrumentDeparture": ("SID", "DepartureLeg"), "StandardInstrumentArrival": ("STAR", "ArrivalLeg")}
TRANSITIONS = {"RWY": "RUNWAY", "COMMON": "COMMON", "EN_ROUTE": "EN_ROUTE", "": "COMMON"}
COLUMNS = ["airport_icao", "procedure_type", "procedure_id", "rnav", "transition_type", "transition_id", "runways", "seq",
           "path_terminator", "fix_ident", "fix_latitude", "fix_longitude", "fly_over", "course_true_deg", "distance_nm",
           "turn_direction", "altitude_interpretation", "lower_alt_ft", "upper_alt_ft", "speed_limit_kt", "source",
           "cycle_effective"]
MINIMUM = {"SID": 350, "STAR": 120}
MAX_WITHOUT_ROUTE_RATE = 0.6
MAX_REJECTED_RATE = 0.03
MAX_LENGTH_MISMATCH_RATE = 0.01
LENGTH_TOLERANCE_NM = 0.3
XLINK = "{http://www.w3.org/1999/xlink}"
log = logging.getLogger("dfs-procedures")


def find_all(e, name: str) -> list:
    return [x for x in e.iter() if dfs.local(x.tag) == name]


def positions(*files: bytes) -> dict[str, tuple[str, tuple[float, float]]]:
    out = {}
    for xml in files:
        for members in dfs.features(xml).values():
            for uid, ts in members.items():
                if (at := dfs.position(ts)):
                    out[uid] = (dfs.text(ts, "designator").upper(), at)
    return out


def leg_fix(leg, known: dict) -> tuple[str, tuple[float, float] | None] | None:
    """(ident, position) of the fix the leg ends on; None for a leg without fix; position None if it cannot be resolved."""
    for side in ("startPoint", "endPoint"):
        holder = dfs.child(leg, side)
        choice = next((x for x in holder.iter() if dfs.local(x.tag).startswith("pointChoice")), None) if holder is not None else None
        if choice is None:
            continue
        uid = choice.get(XLINK + "href", "").rsplit(":", 1)[-1]
        if uid in known:
            return known[uid]
        if (m := dfs.FOREIGN.match(choice.get(XLINK + "title", ""))):  # border point of a neighbouring state
            return m[2], (round(float(m[3]), 6), round(float(m[4]), 6))
        return "", None
    return None


def length_nm(leg) -> float | None:
    e = dfs.child(leg, "length")
    if e is None or not (e.text or "").strip():
        return None
    value, unit = float(e.text), e.get("uom", "")
    return value if unit in ("NM", "[nmi_i]") else value / 1.852 if unit == "KM" else None


def leg_row(leg, fix) -> dict:
    speed = dfs.child(leg, "speedLimit")
    return {
        "path_terminator": dfs.text(leg, "legTypeARINC"),
        "fix_ident": fix[0] if fix else "", "fix_latitude": fix[1][0] if fix else "", "fix_longitude": fix[1][1] if fix else "",
        "fly_over": next((x.text or "" for x in find_all(leg, "flyOver")), ""),
        "course_true_deg": f"{float(dfs.text(leg, 'course')):.1f}" if dfs.text(leg, "course") else "",
        "distance_nm": f"{length_nm(leg):.2f}" if length_nm(leg) is not None else "",
        "turn_direction": dfs.text(leg, "turnDirection"),
        "altitude_interpretation": dfs.text(leg, "altitudeInterpretation"),
        "lower_alt_ft": dfs.feet(dfs.child(leg, "lowerLimitAltitude")) or "",
        "upper_alt_ft": dfs.feet(dfs.child(leg, "upperLimitAltitude")) or "",
        "speed_limit_kt": round(float(speed.text)) if speed is not None and speed.get("uom") == "KT" and speed.text else "",
    }


def build(effective: date, xml: dict[str, bytes]) -> tuple[list[dict], Counter, list[str]]:
    known = positions(xml["waypoints"], xml["navaids"])
    data = dfs.features(xml["procedures"])
    source, cycle = f"DFS_AIXM_{effective.isoformat()}", effective.isoformat()
    rows, facts, without_route = [], Counter(), []
    for feature, (kind, leg_type) in KINDS.items():
        legs = data.get(leg_type, {})
        for ts in data.get(feature, {}).values():
            facts[f"{kind}_published"] += 1
            airport = dfs.child(ts, "airportHeliport")
            icao = airport.get(XLINK + "title", "") if airport is not None else ""
            name = dfs.text(ts, "designator").upper()
            own, problem, checked, mismatched = [], "" if icao and name else "unnamed", 0, 0
            for holder in (x for x in ts if dfs.local(x.tag) == "flightTransition" and len(x)):
                t = holder[0]
                ttype = TRANSITIONS.get(dfs.text(t, "type"))
                if ttype is None:
                    problem = "unknown_transition_type"
                    break
                runways = " ".join(sorted({x.get(XLINK + "title", "") for x in find_all(t, "runway")} - {""}))
                ordered = sorted((x for x in t if dfs.local(x.tag) == "transitionLeg"),
                                 key=lambda x: int(next((s.text for s in find_all(x, "seqNumberARINC")), "0") or 0))
                previous = None
                for item in ordered:
                    ref = next(iter(find_all(item, "theSegmentLeg")), None)
                    leg = legs.get(ref.get(XLINK + "href", "").rsplit(":", 1)[-1]) if ref is not None else None
                    if leg is None:
                        problem = "leg_missing"
                        break
                    fix = leg_fix(leg, known)
                    if fix and fix[1] is None:
                        problem = "fix_unresolved"
                        break
                    here, length = (fix[1] if fix else None), length_nm(leg)
                    if dfs.text(leg, "legTypeARINC") == "TF" and previous and here and length is not None:
                        checked += 1
                        mismatched += abs(dfs.nm(previous, here) - length) > LENGTH_TOLERANCE_NM
                    previous = here
                    own.append({"airport_icao": icao, "procedure_type": kind, "procedure_id": name,
                                "rnav": dfs.text(ts, "RNAV"), "transition_type": ttype,
                                "transition_id": dfs.text(t, "transitionId"), "runways": runways,
                                "seq": int(next((s.text for s in find_all(item, "seqNumberARINC")), "0") or 0),
                                **leg_row(leg, fix), "source": source, "cycle_effective": cycle})
                if problem:
                    break
            if not problem and not any(r["fix_ident"] for r in own):
                facts["without_route"] += 1
                without_route.append(f"{icao} {kind} {name}")
                continue
            facts["tf_legs_checked"] += checked
            facts["tf_length_mismatch"] += mismatched
            if problem:
                facts[f"rejected_{problem}"] += 1
                continue
            facts[f"{kind}_stored"] += 1
            rows.extend(own)
    rows.sort(key=lambda r: (r["airport_icao"], r["procedure_type"], r["procedure_id"], r["runways"],
                             r["transition_type"], r["transition_id"], r["seq"]))
    return rows, facts, sorted(without_route)


def check(facts: Counter) -> None:
    for kind, minimum in MINIMUM.items():
        if facts[f"{kind}_stored"] < minimum:
            raise dfs.DfsError(f"only {facts[f'{kind}_stored']} {kind}s read, expected at least {minimum}")
    published = facts["SID_published"] + facts["STAR_published"]
    rejected = sum(v for k, v in facts.items() if k.startswith("rejected_"))
    if facts["without_route"] > published * MAX_WITHOUT_ROUTE_RATE:
        raise dfs.DfsError(f"too many procedures without a route: {dict(facts)}")
    if rejected > published * MAX_REJECTED_RATE:
        raise dfs.DfsError(f"{rejected} of {published} procedures could not be read: {dict(facts)}")
    if facts["tf_length_mismatch"] > facts["tf_legs_checked"] * MAX_LENGTH_MISMATCH_RATE:
        raise dfs.DfsError(f"leg lengths do not match the fixes: {dict(facts)}")


def meta_for(effective: date, files: dict, facts: Counter, described: dict, without_route: list[str]) -> dict:
    return {"schema": 1, "provider": "DFS Deutsche Flugsicherung GmbH", "sourceUrl": dfs.PAGE,
            "effectiveDate": effective.isoformat(), "expiryDate": dfs.nasr.cycle_expiry(effective).isoformat(),
            "license": dfs.LICENCE, "licenseUrl": dfs.LICENCE_URL, "licenseStatus": "verified_open_license_commercial_reuse",
            "attribution": dfs.ATTRIBUTION,
            "alterations": "Converted from AIXM 5.1 to CSV with the position of each fix. SIDs and STARs only.",
            "sourceFiles": {k: v[0].rsplit("/", 1)[-1] for k, v in files.items()},
            "sourceSha512": {k: v[1] for k, v in files.items()}, "facts": dict(sorted(facts.items())), "files": described,
            "publishedWithoutRoute": without_route,
            "notice": "DFS states that procedure data can be incomplete. Planning practice only, not for operational use."}


def download(files: dict) -> dict[str, bytes]:
    xml = {}
    for key, (url, digest) in files.items():
        xml[key] = dfs.get(url)
        if hashlib.sha512(xml[key]).hexdigest() != digest:
            raise dfs.DfsError(f"{url}: checksum does not match the one DFS publishes")
        time.sleep(1)
    return xml


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=OUT_DIR)
    ap.add_argument("--force", action="store_true", help="import even when this cycle is already stored")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    effective, files = dfs.select(json.loads(dfs.get(dfs.API)), datetime.now(timezone.utc).date(), DATASETS)
    old = json.loads((a.out / "meta.json").read_text(encoding="utf-8")) if (a.out / "meta.json").is_file() else {}
    if not a.force and old.get("sourceSha512") == {k: v[1] for k, v in files.items()}:
        log.info("cycle %s already stored", effective)
        return 0
    rows, facts, without_route = build(effective, download(files))
    check(facts)
    a.out.mkdir(parents=True, exist_ok=True)
    raw = dfs.nasr.csv_bytes(COLUMNS, rows)
    (a.out / FILENAME).write_bytes(raw)
    described = {FILENAME: {"recordCount": len(rows), "sizeBytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}}
    (a.out / "meta.json").write_text(json.dumps(meta_for(effective, files, facts, described, without_route), indent=1, ensure_ascii=False) + "\n",
                                     encoding="utf-8")
    print(json.dumps({"effective": effective.isoformat(), "rows": len(rows), "facts": dict(sorted(facts.items()))}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
