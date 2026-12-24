#!/usr/bin/env python3
"""US airspace from the FAA 28-day NASR subscription (US government work, public domain).

Two sources inside the subscription: the class airspace shapefile (class B and C kept as TMA, class D as CTR; class E left
out) and the special use airspace AIXM files (restricted R, prohibited P, warning areas as D, MOAs as OTHER; alert and
national security areas left out). Boundaries are simplified to about 0.03 NM. Holes and subtracted parts cannot be drawn
in the pack format: the area is shown whole and its name ends in "(exclusions not shown)". An area whose limits or shape
cannot be read is left out and counted. Same pack format as the other airspace packs. Planning practice only.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import logging
import math
import re
import shutil
import struct
import sys
import tempfile
import urllib.request
import zipfile
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "scripts"))
import publish_faa_cifp_procedures as cycles  # noqa: E402
import sia_enr_parse as geo  # noqa: E402

ROOT = HERE.parent
OUT_DIR = ROOT / "airspace" / "faa"
URL = "https://nfdc.faa.gov/webContent/28DaySub/28DaySubscription_Effective_{}.zip"
SOURCE = "https://www.faa.gov/air_traffic/flight_info/aeronav/aero_data/NASR_Subscription/"
USER_AGENT = cycles.USER_AGENT
SHAPE = "Additional_Data/Shape_Files/Class_Airspace"
SAA_OUTER = "Additional_Data/AIXM/SAA-AIXM_5_Schema/SaaSubscriberFile.zip"
SAA_INNER = "Saa_Sub_File.zip"
LICENCE = "US Government Public Domain (FAA)"
SIMPLIFY_NM = 0.03
MAX_GAP_NM = 0.5
ARC_STEP_DEG = 3.0
RADIUS_NM = {"NM": 1.0, "[nmi_i]": 1.0, "MI": 0.868976, "FT": 1 / 6076.12}
MINIMUM = {"class": 1100, "special": 900}
MAX_REJECTED_RATE = 0.03
log = logging.getLogger("faa-airspace")


class AirspaceError(RuntimeError):
    """Stops publication."""


class Unreadable(ValueError):
    """One area that cannot be read."""


def local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def nm(a, b) -> float:
    lat = math.radians((a[0] + b[0]) / 2)
    return 60 * math.hypot(a[0] - b[0], ((a[1] - b[1] + 180) % 360 - 180) * math.cos(lat))


def simplify(points: list, tolerance: float = SIMPLIFY_NM) -> list:
    """Douglas-Peucker on a closed ring of (lat, lon)."""
    if len(points) < 5:
        return points
    slim = [points[0]]
    for p in points[1:-1]:
        if nm(slim[-1], p) >= tolerance / 2:
            slim.append(p)
    slim.append(points[-1])
    k = math.cos(math.radians(slim[0][0]))
    xy = [(60 * ((p[1] - slim[0][1] + 180) % 360 - 180) * k, 60 * (p[0] - slim[0][0])) for p in slim]
    keep = {0, len(slim) - 1}
    stack = [(0, len(slim) - 1)]
    while stack:
        a, b = stack.pop()
        (ax, ay), (bx, by) = xy[a], xy[b]
        dx, dy = bx - ax, by - ay
        length = math.hypot(dx, dy)
        best, at = tolerance, None
        for i in range(a + 1, b):
            x, y = xy[i]
            dist = abs(dy * (x - ax) - dx * (y - ay)) / length if length > 1e-9 else math.hypot(x - ax, y - ay)
            if dist > best:
                best, at = dist, i
        if at is not None:
            keep.add(at)
            stack += [(a, at), (at, b)]
    return [slim[i] for i in sorted(keep)]


def feature(ident: str, kind: str, name: str, cls: str, lower: dict, upper: dict, points: list) -> dict:
    ring = []
    for lat, lon in simplify(points):
        p = [round(lat, 5), round(lon, 5)]
        if not ring or ring[-1] != p:
            ring.append(p)
    if ring and ring[0] != ring[-1]:
        ring.append(ring[0])
    if len(ring) < 4:
        raise Unreadable("degenerate")
    lats, lons = [p[0] for p in ring], [p[1] for p in ring]
    return {"id": ident, "type": kind, "name": name, "class": cls, "lower": lower, "upper": upper, "rings": [ring],
            "bbox": [min(lats), min(lons), max(lats), max(lons)]}


# --------------------------------------------------------------------------- class airspace (shapefile)

def read_dbf(data: bytes) -> list[dict]:
    count, header, width = struct.unpack("<IHH", data[4:12])
    fields = [(data[o:o + 11].split(b"\0")[0].decode(), data[o + 16]) for o in range(32, header - 1, 32)]
    rows = []
    for i in range(count):
        o, row = header + i * width + 1, {}
        for name, length in fields:
            row[name] = data[o:o + length].decode("latin-1").strip()
            o += length
        rows.append(row)
    return rows


def read_shp(stream):
    """Yield each polygon record as a list of parts, each a list of (lat, lon)."""
    stream.read(100)
    while head := stream.read(8):
        body = stream.read(struct.unpack(">I", head[4:])[0] * 2)
        if struct.unpack("<i", body[:4])[0] not in (5, 15, 25):
            yield []
            continue
        parts, total = struct.unpack("<ii", body[36:44])
        starts = list(struct.unpack(f"<{parts}i", body[44:44 + 4 * parts])) + [total]
        base = 44 + 4 * parts
        out = []
        for a, b in zip(starts, starts[1:]):
            values = struct.unpack(f"<{2 * (b - a)}d", body[base + 16 * a:base + 16 * b])
            out.append(list(zip(values[1::2], values[::2])))
        yield out


def clockwise(points: list) -> bool:
    """Outer rings in a shapefile run clockwise, holes the other way."""
    return sum((b[1] - a[1]) * (b[0] + a[0]) for a, b in zip(points, points[1:])) > 0


def class_limit(row: dict, side: str) -> dict:
    value, unit, code = row.get(f"{side}_VAL", ""), row.get(f"{side}_UOM", ""), row.get(f"{side}_CODE", "")
    if not value.isdigit() or unit != "FT" or code not in ("MSL", "SFC"):
        raise Unreadable("limit")
    ground = "AGL" if int(value) else "GND"  # GND is the surface, AGL a height above it
    return {"ft": int(value), "ref": ground if code == "SFC" else "MSL"}


def class_airspace(rows: list[dict], shapes) -> tuple[list[dict], Counter]:
    features, facts = [], Counter()
    for number, (row, parts) in enumerate(zip(rows, shapes, strict=True)):
        cls = row.get("CLASS", "")
        if cls not in ("B", "C", "D"):
            facts["left_out_class"] += 1
            continue
        facts["class_wanted"] += 1
        outers = [p for p in parts if clockwise(p)]
        name = row.get("NAME", "") + (" (exclusions not shown)" if len(outers) < len(parts) else "")
        try:
            if not outers:
                raise Unreadable("no_geometry")
            lower, upper = class_limit(row, "LOWER"), class_limit(row, "UPPER")
            own = [feature(f"faa-c{number}-{i}", "CTR" if cls == "D" else "TMA", name, cls, lower, upper, p)
                   for i, p in enumerate(outers)]
        except Unreadable as exc:
            facts[f"class_rejected_{exc}"] += 1
            continue
        features.extend(own)
    return features, facts


# --------------------------------------------------------------------------- special use airspace (AIXM)

def special_type(name: str) -> str:
    if (m := re.match(r"([RPW])-", name)):
        return {"R": "R", "P": "P", "W": "D"}[m[1]]
    return "OTHER" if re.search(r"\bMOA\b", name) else ""


def find(e, name: str):
    return next((x for x in e.iter() if local(x.tag) == name), None)


def text(e, name: str) -> str:
    x = find(e, name)
    return (x.text or "").strip() if x is not None else ""


def positions(e) -> list[tuple[float, float]]:
    """(lat, lon) of every pos/posList below; the files use CRS84, which is longitude first."""
    out = []
    for x in e.iter():
        if local(x.tag) in ("pos", "posList"):
            v = [float(n) for n in (x.text or "").split()]
            out.extend(zip(v[1::2], v[::2]))
    return out


def arc(segment) -> list[tuple[float, float]]:
    centre = positions(segment)
    radius = find(segment, "radius")
    if len(centre) != 1 or radius is None or radius.get("uom") not in RADIUS_NM:
        raise Unreadable("arc")
    distance = float(radius.text) * RADIUS_NM[radius.get("uom")]
    start, end = float(text(segment, "startAngle") or 0), float(text(segment, "endAngle") or 360)
    steps = max(2, int(abs(end - start) / ARC_STEP_DEG) + 1)
    # CRS84 angles run counterclockwise from east; a compass bearing is 90 minus that.
    return [geo._destination(centre[0], (90 - (start + (end - start) * i / steps)) % 360, distance)
            for i in range(steps + 1)]


def ring(volume) -> list[tuple[float, float]]:
    surface = find(volume, "horizontalProjection")
    if surface is None:
        raise Unreadable("no_geometry")
    holders = [x for x in surface.iter() if local(x.tag) == "exterior"]
    if len(holders) != 1:
        raise Unreadable("patches")
    pieces = []
    for x in holders[0].iter():
        if local(x.tag) == "segments":
            pieces.extend(x)
        elif local(x.tag) == "LinearRing":
            pieces.append(x)
    points: list = []
    for piece in pieces:
        kind = local(piece.tag)
        if kind in ("LinearRing", "LineStringSegment", "GeodesicString"):
            part = positions(piece)
        elif kind in ("ArcByCenterPoint", "CircleByCenterPoint"):
            part = arc(piece)
        else:
            raise Unreadable(f"segment_{kind}")
        if points and part and nm(points[-1], part[0]) > MAX_GAP_NM:
            raise Unreadable("gap")
        points.extend(part)
    if not points or nm(points[-1], points[0]) > MAX_GAP_NM:
        raise Unreadable("not_closed")
    return points


def special_limit(volume, side: str) -> dict:
    value = next((x for x in volume if local(x.tag) == f"{side}Limit"), None)
    ref = next(((x.text or "").strip() for x in volume if local(x.tag) == f"{side}LimitReference"), "")
    raw = (value.text or "").strip() if value is not None else ""
    if raw in ("GND", "SFC"):
        return {"ft": 0, "ref": "GND"}
    if raw == "UNL":
        return {"ft": 99999, "ref": "UNL"}
    if not raw.isdigit():
        raise Unreadable("limit")
    if value.get("uom") == "FL":
        return {"ft": int(raw) * 100, "ref": "FL"}
    if value.get("uom") != "FT" or ref not in ("MSL", "SFC", "STD"):
        raise Unreadable("limit")
    ground = "AGL" if int(raw) else "GND"
    return {"ft": int(raw), "ref": {"SFC": ground, "STD": "FL"}.get(ref, "MSL")}


def special_airspace(documents) -> tuple[list[dict], Counter]:
    features, facts = [], Counter()
    seen, numbers = set(), Counter()  # the source repeats some airspaces; publish each shape once, under a unique id
    for document in documents:
        for ts in (x for x in ET.fromstring(document).iter() if local(x.tag) == "AirspaceTimeSlice"):
            name = next(((x.text or "").strip() for x in ts if local(x.tag) == "name"), "")
            kind = special_type(name)
            if not kind:
                facts["left_out_special"] += 1
                continue
            facts["special_wanted"] += 1
            components = [x[0] for x in ts if local(x.tag) == "geometryComponent" and len(x)]
            solid = [c for c in components if text(c, "operation") in ("", "BASE", "UNION")]
            shown = name + (" (exclusions not shown)" if len(solid) < len(components) else "")
            uid = hashlib.sha256(name.encode()).hexdigest()[:16]
            try:
                if not solid:
                    raise Unreadable("no_geometry")
                own = []
                for i, component in enumerate(solid):
                    volume = find(component, "AirspaceVolume")
                    if volume is None:
                        raise Unreadable("no_geometry")
                    own.append(feature(f"faa-s{uid}-{i}", kind, shown, "", special_limit(volume, "lower"),
                                       special_limit(volume, "upper"), ring(volume)))
            except Unreadable as exc:
                facts[f"special_rejected_{exc}"] += 1
                continue
            for part in own:
                shape = json.dumps([part[k] for k in ("name", "lower", "upper", "rings")])
                if shape in seen:
                    facts["special_repeats_dropped"] += 1
                    continue
                seen.add(shape)
                part["id"] = f"faa-s{uid}-{numbers[uid]}"
                numbers[uid] += 1
                features.append(part)
    return features, facts


# --------------------------------------------------------------------------- publish

def check(classes: list, special: list, facts: Counter) -> None:
    for group, found in (("class", classes), ("special", special)):
        rejected = sum(v for k, v in facts.items() if k.startswith(f"{group}_rejected_"))
        if len(found) < MINIMUM[group] or rejected > facts[f"{group}_wanted"] * MAX_REJECTED_RATE:
            raise AirspaceError(f"{group} airspace not published: {len(found)} features, {dict(facts)}")


def write(out_dir: Path, features: list[dict], facts: Counter, effective: date, archive_sha: str) -> None:
    features = sorted(features, key=lambda f: f["id"])
    head = {"schema": 1, "region": "US", "source": URL.format(effective.isoformat()), "license": LICENCE,
            "licenseUrl": SOURCE, "attribution": "Source: FAA NASR. Converted and simplified by FlightTempo.",
            "usage": "reference_only",
            "alterations": "Converted from the FAA class airspace shapefile and special use AIXM; boundaries simplified to "
                           "about 0.03 NM; class E, alert and national security areas left out; holes and exclusions not drawn.",
            "effectiveDate": effective.isoformat(), "expiryDate": cycles.cycle_expiry(effective).isoformat()}
    buffer = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=buffer, mtime=0) as gz:
        gz.write(json.dumps({**head, "features": features}, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    pack = buffer.getvalue()
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "US.json.gz").write_bytes(pack)
    index = {k: v for k, v in head.items() if k not in ("region", "source", "usage")}
    index.update(format="FlightTempo FAA airspace packs", provider="FAA", sourceUrl=head["source"],
                 commercialUseAllowed=True, operationalUse=False, sourceSha256=archive_sha,
                 parseStats=dict(sorted(facts.items())),
                 regions=[{"region": "US", "file": "US.json.gz", "featureCount": len(features), "sizeBytes": len(pack),
                           "sha256": hashlib.sha256(pack).hexdigest(), "types": dict(Counter(f["type"] for f in features))}])
    (out_dir / "index.json").write_text(json.dumps(index, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def convert(archive: Path) -> tuple[list, list, Counter]:
    with zipfile.ZipFile(archive) as z:
        with z.open(SHAPE + ".shp") as shp:
            classes, facts = class_airspace(read_dbf(z.read(SHAPE + ".dbf")), read_shp(shp))
        with zipfile.ZipFile(io.BytesIO(z.read(SAA_OUTER))) as outer, \
                zipfile.ZipFile(io.BytesIO(outer.read(SAA_INNER))) as inner:
            special, more = special_airspace(inner.read(n) for n in sorted(inner.namelist()) if n.endswith(".xml"))
    return classes, special, facts + more


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=OUT_DIR)
    ap.add_argument("--zip", type=Path, help="use a downloaded subscription zip of the cycle in force")
    ap.add_argument("--force", action="store_true", help="import even when this cycle is already stored")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    effective = cycles.cycle_effective_on_or_before(datetime.now(timezone.utc).date())
    old = json.loads((a.out / "index.json").read_text(encoding="utf-8")) if (a.out / "index.json").is_file() else {}
    if not a.force and old.get("effectiveDate") == effective.isoformat():
        log.info("cycle %s already stored", effective)
        return 0
    with tempfile.TemporaryDirectory(prefix="faa-airspace-") as tmp:
        archive = a.zip
        if archive is None:
            archive = Path(tmp) / "nasr.zip"
            request = urllib.request.Request(URL.format(effective.isoformat()), headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(request, timeout=300) as response, archive.open("wb") as handle:
                shutil.copyfileobj(response, handle, 1 << 20)
        with archive.open("rb") as handle:
            digest = hashlib.file_digest(handle, "sha256").hexdigest()
        classes, special, facts = convert(archive)
    check(classes, special, facts)
    write(a.out, classes + special, facts, effective, digest)
    print(json.dumps({"effective": effective.isoformat(), "class": len(classes), "special": len(special),
                      "facts": dict(sorted(facts.items()))}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
