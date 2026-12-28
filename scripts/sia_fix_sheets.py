#!/usr/bin/env python3
"""Waypoint positions for French SID/STAR legs, from the aerodrome's numbered DATA sheets.

The leg tables (DATA SID / DATA STAR) name waypoints only. The same aerodrome's "DATA 01", "DATA 02"... sheets list
each name with its coordinates, or with "REF ENR x" for a point published in the en-route part of the AIP. A leg
is linked only through its own aerodrome's sheets; anything else stays unlinked and is reported.
"""
from __future__ import annotations

import csv
import io
import re
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENR_DIRS = ("navigation/sia_france", "navigation/sia_overseas")

_ANGLE = r"(\d{{1,3}})\s*°\s*(\d{{2}})\s*['’′]\s*(\d{{2}}(?:[.,]\d+)?)\s*(?:''|\"|”|″|’’)?\s*([{0}])"
_POSITION = re.compile(_ANGLE.format("NS") + r"\s*" + _ANGLE.format("EW"))
_MARKER = re.compile(r"^(?:\(cid:\d+\)|[^A-Za-z0-9(])+\s*")  # change arrows before the name
_SEE_AERODROME = re.compile(r"^([A-Z0-9]{2,7})\b.*?\bREF\s+AD\s*2\s+([A-Z]{4})\b")
_IDENT = re.compile(r"^([A-Z0-9]{2,7})\b")
_SPACED = re.compile(r"^([A-Z]{2}) (\d{3})\b")  # "PB 253" is PB253
_ENROUTE = re.compile(r"^\S+(\s+\S+){0,3}?\s+REF\s+(AIP\s+)?ENR\b", re.IGNORECASE)
# listed with its RNAV/SID/IAC ticks but no position (Reunion sheets): an en-route point
_TICKS_ONLY = re.compile(r"^[A-Z]{3,5}(\s+X)+$")


def normalise(ident: str) -> str:
    return _SPACED.sub(r"\1\2", ident.strip())


def _degrees(d: str, m: str, s: str, hemisphere: str) -> float:
    value = int(d) + int(m) / 60 + float(s.replace(",", ".")) / 3600
    return round(-value if hemisphere in "SW" else value, 6)


def parse_sheet_text(text: str) -> tuple[dict[str, set], set]:
    """({ident: {(lat, lon)}}, {idents the sheet refers to the en-route section for})."""
    positions, references = defaultdict(set), set()
    for line in text.splitlines():
        line = normalise(_MARKER.sub("", line.strip()))
        ident = _IDENT.match(line)
        if not ident:
            continue
        found = _POSITION.search(line)
        if found:
            g = found.groups()
            positions[ident.group(1)].add((_degrees(*g[:4]), _degrees(*g[4:])))
        elif _ENROUTE.match(line) or _TICKS_ONLY.match(line):
            references.add(ident.group(1))
    return dict(positions), references


def aerodrome_references(text: str) -> dict[str, str]:
    """{ident: aerodrome} for "BOV REF AD2 LFOB.19": the position is in that aerodrome's sheets."""
    out = {}
    for line in text.splitlines():
        found = _SEE_AERODROME.match(normalise(_MARKER.sub("", line.strip())))
        if found:
            out[found.group(1)] = found.group(2)
    return out


def read_sheet(path: Path) -> tuple[dict[str, set], set, dict[str, str]]:
    import pdfplumber
    with pdfplumber.open(path) as pdf:
        text = "\n".join(page.extract_text() or "" for page in pdf.pages)
    return (*parse_sheet_text(text), aerodrome_references(text))


def enr_points(root: Path = ROOT) -> dict[str, set]:
    out = defaultdict(set)
    for folder in ENR_DIRS:
        for name in ("fixes.csv", "navaids.csv"):
            path = root / folder / name
            if not path.is_file():
                continue
            with path.open(encoding="utf-8-sig", newline="") as handle:
                for r in csv.DictReader(handle):
                    out[r["ident"]].add((float(r["latitude"]), float(r["longitude"])))
    return dict(out)


def link(csv_path: Path, sheets: dict[str, list[tuple[dict, set]]], enroute: dict[str, set]) -> dict:
    """Fill fix_latitude/fix_longitude in the leg CSV. `sheets` maps airport -> [read_sheet() results]."""
    with csv_path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        fields, rows = reader.fieldnames, list(reader)
    positions, references = defaultdict(set), defaultdict(set)
    elsewhere = {}
    for airport, results in sheets.items():
        for found, refs, *other in results:
            for ident, target in (other[0] if other else {}).items():
                elsewhere[airport, ident] = target
            for ident, places in found.items():
                positions[airport, ident] |= places
            references[airport] |= refs
    counts, unresolved = defaultdict(int), defaultdict(set)
    for row in rows:
        airport, ident = row["airport_icao"], normalise(row["waypoint_ident"])
        if ident in ("", "-") or re.fullmatch(r"RW\d\d[LRC]?", ident):
            continue
        places, how = positions.get((airport, ident), set()), "linked_sia_aerodrome_data_sheet"
        if not places and (airport, ident) in elsewhere:
            # the other aerodrome's sheet may itself only point to the en-route section
            target = elsewhere[airport, ident]
            places = positions.get((target, ident)) or (enroute.get(ident, set()) if ident in references[target] else set())
            how = "linked_sia_referenced_aerodrome_sheet"
        if not places and ident in references[airport]:
            places, how = enroute.get(ident, set()), "linked_sia_enroute_reference"
        # two different published positions for one name: do not choose between them
        if places and max(p[0] for p in places) - min(p[0] for p in places) < 0.001 \
                and max(p[1] for p in places) - min(p[1] for p in places) < 0.001:
            row["fix_latitude"], row["fix_longitude"] = (str(v) for v in sorted(places)[0])
            row["fix_resolution"] = how
            counts[how] += 1
        else:
            counts["unresolved"] += 1
            unresolved[airport].add(ident)
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=fields)
    writer.writeheader()
    writer.writerows(rows)
    csv_path.write_bytes(buffer.getvalue().encode("utf-8"))
    return {"legCounts": dict(sorted(counts.items())),
            "unresolvedWaypoints": {a: sorted(v) for a, v in sorted(unresolved.items())}}
