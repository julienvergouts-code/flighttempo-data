#!/usr/bin/env python3
"""German airspace from the DFS digital data set "ED Airspace StrokedBorders" (AIXM 5.1, CC BY 4.0).

Kept: CTR, class C and D areas (as TMA), restricted and danger areas, RMZ, TMZ and ATZ. Everything else is counted and left
out. Arcs and circles become polylines; an arc must join its neighbouring segments, or the airspace is left out. A union of
several parts gives one feature per part. Same pack format as the SIA France packs. Planning practice only.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import logging
import sys
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "scripts"))
import import_dfs_germany as dfs  # noqa: E402
import import_dfs_procedures as proc  # noqa: E402
import sia_enr_parse as geo  # noqa: E402

OUT_DIR = dfs.ROOT / "airspace" / "dfs_germany"
DATASETS = {"airspace": "ED Airspace StrokedBorders"}
MINIMUM = 300
MAX_REJECTED_RATE = 0.03
MAX_GAP_NM = 0.5
ARC_STEP_DEG = 3.0
XLINK = proc.XLINK
log = logging.getLogger("dfs-airspace")


class Unreadable(ValueError):
    pass


def kind_of(ts) -> str:
    kind, local_type = dfs.text(ts, "type"), dfs.text(ts, "localType")
    if kind in ("CTR", "CTR_P"):
        return "CTR"
    if kind == "CLASS":
        return "TMA" if class_of(ts) in ("C", "D") else ""
    if kind in ("R", "OTHER:R_AMC"):
        return "R"
    if kind in ("D", "D_OTHER", "OTHER:D_AMC"):
        return "D"
    if kind == "P":
        return "P"
    return local_type if kind == "RAS" and local_type in ("RMZ", "TMZ", "ATZ") else ""


def class_of(ts) -> str:
    return next((x.text or "" for x in proc.find_all(ts, "classification") if not len(x)), "")


def limit(volume, side: str) -> dict:
    value = dfs.child(volume, f"{side}Limit")
    ref = dfs.text(volume, f"{side}LimitReference")
    raw = (value.text or "").strip() if value is not None else ""
    if raw in ("GND", "SFC", "FLOOR"):
        return {"ft": 0, "ref": "GND"}
    if raw in ("UNL", "CEILING"):
        return {"ft": 99999, "ref": "UNL"}
    if not raw.isdigit():
        raise Unreadable("limit")
    if value.get("uom") == "M" and ref == "SFC":
        return {"ft": round(int(raw) * 3.28084), "ref": "AGL" if int(raw) else "GND"}
    if value.get("uom") == "FL":
        return {"ft": int(raw) * 100, "ref": "FL"}
    if value.get("uom") != "FT" or ref not in ("MSL", "SFC", "STD"):
        raise Unreadable("limit")
    ground = "AGL" if int(raw) else "GND"  # GND is the surface, AGL a height above it
    return {"ft": int(raw), "ref": {"SFC": ground, "STD": "FL"}.get(ref, "MSL")}


def pairs(segment) -> list[tuple[float, float]]:
    out = []
    for c in segment:
        if dfs.local(c.tag) in ("pos", "posList"):
            v = [float(x) for x in (c.text or "").split()]
            out.extend(zip(v[::2], v[1::2]))
    return out


def radius_nm(segment) -> float:
    e = dfs.child(segment, "radius")
    unit = e.get("uom", "")
    factor = {"[nmi_i]": 1.0, "NM": 1.0, "km": 1 / 1.852, "KM": 1 / 1.852, "m": 1 / 1852, "M": 1 / 1852}.get(unit)
    if factor is None:
        raise Unreadable("radius_unit")
    return float(e.text) * factor


def ring(volume) -> list[list[float]]:
    surface = dfs.child(volume, "horizontalProjection")
    if surface is None:
        raise Unreadable("no_geometry")
    if proc.find_all(surface, "interior"):
        raise Unreadable("hole")
    points: list[tuple[float, float]] = []
    exterior = proc.find_all(surface, "exterior")
    if len(exterior) != 1:
        raise Unreadable("patches")
    for segment in (s for holder in proc.find_all(exterior[0], "segments") for s in holder):
        name = dfs.local(segment.tag)
        if name in ("GeodesicString", "LineStringSegment"):
            part = pairs(segment)
        elif name in ("ArcByCenterPoint", "CircleByCenterPoint"):
            centre, radius = pairs(segment)[0], radius_nm(segment)
            start = float(dfs.text(segment, "startAngle") or 0)
            end = float(dfs.text(segment, "endAngle") or 360)
            steps = max(2, int(abs(end - start) / ARC_STEP_DEG) + 1)
            part = [geo._destination(centre, (start + (end - start) * i / steps) % 360, radius) for i in range(steps + 1)]
        else:
            raise Unreadable(f"segment_{name}")
        if points and part and dfs.nm(points[-1], part[0]) > MAX_GAP_NM:
            raise Unreadable("gap")
        points.extend(part)
    if points and dfs.nm(points[-1], points[0]) > MAX_GAP_NM:
        raise Unreadable("not_closed")
    out: list[list[float]] = []
    for lat, lon in points:
        p = [round(lat, 6), round(lon, 6)]
        if not out or out[-1] != p:
            out.append(p)
    if out and out[0] != out[-1]:
        out.append(out[0])
    if len(out) < 4:
        raise Unreadable("degenerate")
    return out


def volumes(ts, airspaces: dict, missing: list, seen: frozenset = frozenset()) -> list:
    """The volumes an airspace is made of, following unions of other airspaces.

    A part added to the base that DFS does not publish (the piece across the border) is noted in ``missing``.
    """
    out = []
    for component in (x for x in ts if dfs.local(x.tag) == "geometryComponent" and len(x)):
        part = component[0]
        if dfs.text(part, "operation") not in ("", "BASE", "UNION"):
            raise Unreadable("subtraction")
        for volume in (v[0] for v in part if dfs.local(v.tag) == "theAirspaceVolume" and len(v)):
            ref = next(iter(proc.find_all(volume, "theAirspace")), None)
            if ref is None:
                out.append(volume)
                continue
            uid = ref.get(XLINK + "href", "").rsplit(":", 1)[-1]
            if uid not in airspaces and dfs.text(part, "operation") == "UNION":
                missing.append(uid)
                continue
            if uid not in airspaces or uid in seen:
                raise Unreadable("reference")
            out.extend(volumes(airspaces[uid], airspaces, missing, seen | {uid}))
    return out


def build(xml: bytes) -> tuple[list[dict], Counter]:
    airspaces = dfs.features(xml).get("Airspace", {})
    features, facts = [], Counter()
    for uid, ts in airspaces.items():
        facts["published"] += 1
        kind = kind_of(ts)
        if not kind:
            facts["left_out_type"] += 1
            continue
        facts["wanted"] += 1
        try:
            missing: list = []
            parts = volumes(ts, airspaces, missing)
            if not parts:
                raise Unreadable("no_geometry")
            name = dfs.text(ts, "name") or dfs.text(ts, "designator")
            if missing:
                name += " (German part only)"
            own = []
            for i, volume in enumerate(parts):
                points = ring(volume)
                lats, lons = [p[0] for p in points], [p[1] for p in points]
                own.append({"id": f"dfs-{uid}" + (f"-{i + 1}" if len(parts) > 1 else ""), "type": kind,
                            "name": name, "class": class_of(ts),
                            "lower": limit(volume, "lower"), "upper": limit(volume, "upper"), "rings": [points],
                            "bbox": [min(lats), min(lons), max(lats), max(lons)]})
        except Unreadable as exc:
            facts[f"rejected_{exc}"] += 1
            continue
        facts["german_part_only"] += bool(missing)
        features.extend(own)
    features.sort(key=lambda f: f["id"])
    return features, facts


def check(features: list[dict], facts: Counter) -> None:
    rejected = sum(v for k, v in facts.items() if k.startswith("rejected_"))
    if len(features) < MINIMUM or rejected > facts["wanted"] * MAX_REJECTED_RATE:
        raise dfs.DfsError(f"airspace not published: {len(features)} features, {dict(facts)}")


def write(out_dir: Path, features: list[dict], facts: Counter, effective: date, files: dict) -> None:
    head = {"schema": 1, "region": "DE", "source": dfs.PAGE, "license": dfs.LICENCE, "licenseUrl": dfs.LICENCE_URL,
            "attribution": dfs.ATTRIBUTION, "usage": "reference_only",
            "alterations": "Converted from AIXM 5.1; arcs and circles approximated by polylines; unions split into parts; "
                           "class E and G, sector, information and sporting areas left out. Where DFS does not publish the "
                           "part across the border, only the German part is shown and the name says so.",
            "effectiveDate": effective.isoformat(), "expiryDate": dfs.nasr.cycle_expiry(effective).isoformat()}
    buffer = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=buffer, mtime=0) as gz:
        gz.write(json.dumps({**head, "features": features}, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    pack = buffer.getvalue()
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "DE.json.gz").write_bytes(pack)
    index = {k: v for k, v in head.items() if k not in ("region", "source", "usage")}
    index.update(format="FlightTempo DFS Germany airspace packs", provider="DFS Deutsche Flugsicherung GmbH",
                 sourceUrl=dfs.PAGE, commercialUseAllowed=True, operationalUse=False,
                 sourceSha512={k: v[1] for k, v in files.items()}, parseStats=dict(sorted(facts.items())),
                 regions=[{"region": "DE", "file": "DE.json.gz", "featureCount": len(features), "sizeBytes": len(pack),
                           "sha256": hashlib.sha256(pack).hexdigest(), "types": dict(Counter(f["type"] for f in features))}])
    (out_dir / "index.json").write_text(json.dumps(index, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=OUT_DIR)
    ap.add_argument("--force", action="store_true", help="import even when this cycle is already stored")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    effective, files = dfs.select(json.loads(dfs.get(dfs.API)), datetime.now(timezone.utc).date(), DATASETS)
    old = json.loads((a.out / "index.json").read_text(encoding="utf-8")) if (a.out / "index.json").is_file() else {}
    if not a.force and old.get("sourceSha512") == {k: v[1] for k, v in files.items()}:
        log.info("cycle %s already stored", effective)
        return 0
    features, facts = build(proc.download(files)["airspace"])
    check(features, facts)
    write(a.out, features, facts, effective, files)
    print(json.dumps({"effective": effective.isoformat(), "features": len(features),
                      "types": dict(Counter(f["type"] for f in features)), "facts": dict(sorted(facts.items()))}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
