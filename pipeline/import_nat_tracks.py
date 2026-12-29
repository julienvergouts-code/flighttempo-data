#!/usr/bin/env python3
"""North Atlantic Organised Track System messages from the FAA's public NMS feed -> navigation/nat_tracks/tracks.json.

Reference layer only. The tracks are issued by the Shanwick and Gander oceanic centres and distributed by the FAA;
no licence that allows commercial redistribution has been found, so the layer is personal use only.
Each track carries its validity window; a reader must not show a track outside it.
"""
from __future__ import annotations

import csv
import json
import math
import re
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FEED = "https://nms.aim.faa.gov/datanat/nat.json"
OUT = ROOT / "navigation" / "nat_tracks" / "tracks.json"
USER_AGENT = "FlightTempo-Data-Maintenance/1.0"
MAX_BYTES = 2 * 1024 * 1024

# current official fixes first; the 2012 set only places the eastern entry points nothing current has
CURRENT_FIXES = ("navigation/faa_nasr/fixes.csv", "navigation/sia_france/fixes.csv")
OLD_FIXES = ("navigation/waypoints/flightgear_fixes.csv",)

# 2012 positions compared by hand with the Irish AIP ENR 4.4 (edition valid from 26 November 2026) on 29 December 2026.
# Only the names are kept here; the coordinates remain the 2012 set's.
CHECKED_2012 = frozenset("""
ADARA AGORI ATSUR BEDRA BEGID BEXET BILTO BIMGO DINIM DOGAL ELSOX EMPER EPUNA ETARI EVBAK GISTI
GOMUP GUNSO KESIX KOGAD KOKIB LASNO LEKVA LIMRI MALOT MOGLO NEBIN NERTU NETKI OLGON OMOKO OSBOX
PIKIL RESNO RILED RODEL SOMAX SOVED SUNOT TOBOR VENER XETBO
""".split())
WRONG_2012 = frozenset({"TAMEL"})  # hundreds of NM from the published position: better left unplaced

_COORD = re.compile(r"^(\d{2}|\d{4})/(\d{2}|\d{4})$")
_NAME = re.compile(r"^[A-Z]{5}$")
_TRACK = re.compile(r"^([A-Z]) (.+)$")
_POINT = re.compile(r"^(?:[A-Z]{5}|(?:\d{2}|\d{4})/(?:\d{2}|\d{4}))$")


def degrees(text: str) -> float:
    return int(text[:2]) + (int(text[2:]) / 60 if len(text) == 4 else 0.0)


def nm(a, b) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 3440.065 * math.asin(math.sqrt(h))


def parse_tracks(text: str) -> list[dict]:
    """Track letter, point tokens and level lines from one (joined) NAT message."""
    tracks, current, in_points = [], None, False
    for line in (part.strip().rstrip("-").strip() for part in text.replace("\r", "").split("\n")):
        track = _TRACK.match(line)
        if track and all(_POINT.match(t) for t in track.group(2).split()) and len(track.group(2).split()) > 1:
            current = {"track": track.group(1), "points": track.group(2).split(),
                       "eastLevels": [], "westLevels": [], "europeRoutes": "", "northAmericaRoutes": ""}
            tracks.append(current)
            in_points = True
        elif in_points and line and all(_POINT.match(t) for t in line.split()):
            current["points"] += line.split()  # long track wrapped onto the next line
        elif current:
            in_points = False
            for prefix, key in (("EAST LVLS", "eastLevels"), ("WEST LVLS", "westLevels")):
                if line.startswith(prefix):
                    current[key] = [int(v) for v in re.findall(r"\b\d{3}\b", line)]
            for prefix, key in (("EUR RTS", "europeRoutes"), ("NAR", "northAmericaRoutes")):
                if line.startswith(prefix):
                    current[key] = line[len(prefix):].strip()
            if line.startswith(("REMARKS", "END OF")):
                current = None
    return tracks


def read_fixes(root: Path, paths: tuple[str, ...]) -> dict[str, list[tuple]]:
    out: dict[str, list[tuple]] = {}
    for rel in paths:
        path = root / rel
        if not path.is_file():
            continue
        with path.open(encoding="utf-8-sig", newline="") as handle:
            for r in csv.DictReader(handle):
                r = {k.lower(): v for k, v in r.items()}
                ident = r.get("ident") or r.get("waypoint_identifier") or r.get("name")
                lat, lon = r.get("latitude") or r.get("latitude_deg"), r.get("longitude") or r.get("longitude_deg")
                if ident and lat and lon:
                    out.setdefault(ident, []).append((float(lat), float(lon)))
    return out


def place(tokens: list[str], current: dict, old: dict) -> list[dict]:
    """Coordinates for each token. Oceanic coordinates are North/West. A named point must lie within
    600 NM of a neighbouring coordinate, so a namesake elsewhere in the world is never used."""
    points = []
    for token in tokens:
        found = _COORD.match(token)
        if found:
            points.append({"ident": token, "latitude": round(degrees(found[1]), 4),
                           "longitude": round(-degrees(found[2]), 4), "positionSource": "message_coordinates"})
        else:
            points.append({"ident": token, "latitude": None, "longitude": None, "positionSource": "unresolved"})
    for _ in range(2):  # a second pass places names next to other names
        for i, point in enumerate(points):
            if point["latitude"] is not None or not _NAME.match(point["ident"]):
                continue
            near = [(p["latitude"], p["longitude"]) for p in points[max(0, i - 2):i + 3] if p["latitude"] is not None]
            older = "2012_fix_checked_irish_aip_2026" if point["ident"] in CHECKED_2012 else "unverified_2012_fix"
            for source, table in (("current_official_fix", current), (older, old)):
                if table is old and point["ident"] in WRONG_2012:
                    continue
                fits = [c for c in table.get(point["ident"], []) if any(nm(c, n) <= 600 for n in near)]
                if fits:
                    point.update(latitude=round(fits[0][0], 6), longitude=round(fits[0][1], 6), positionSource=source)
                    break
    return points


def build(messages: list[dict], current: dict, old: dict, now: datetime) -> dict:
    groups: dict[str, list[dict]] = {}
    for message in messages:
        if message.get("transaction_type") == "NAT_TRACK":
            groups.setdefault(message["notam_number_formatted"], []).append(message)
    out = []
    for number, parts in sorted(groups.items()):
        parts.sort(key=lambda m: m.get("part_no") or 0)
        head = parts[0]
        end = datetime.fromisoformat(head["end_datetime"].replace("Z", "+00:00"))
        if end <= now:
            continue
        text = "\n".join(m["condition_message"] for m in parts)
        tmi = re.search(r"TMI IS (\d+[A-Z]?)", text)
        for track in parse_tracks(text):
            out.append({"message": number, "issuer": head["icao_id"], "tmi": tmi[1] if tmi else "",
                        "validFrom": head["start_datetime"], "validTo": head["end_datetime"],
                        **{k: v for k, v in track.items() if k != "points"},
                        "points": place(track["points"], current, old)})
        if not any(t["message"] == number for t in out):
            raise ValueError(f"{number}: no track could be read from the message")
    return {"source": "FAA NMS public NAT feed", "sourceUrl": FEED,
            "attribution": "North Atlantic track messages (Shanwick/Gander), via the FAA.",
            "commercialUseAllowed": False, "personalUseOnly": True, "operationallyAvailable": False,
            "notice": "Reference only. Do not show a track outside validFrom..validTo. Check the live message before use.",
            "tracks": out}


def fetch_messages() -> list[dict]:
    request = urllib.request.Request(FEED, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=60) as response:
        raw = response.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("NAT feed larger than expected")
    data = json.loads(raw)
    if not isinstance(data, list):
        raise ValueError("NAT feed is not a list of messages")
    return data


def run(root: Path = ROOT, out: Path = OUT) -> int:
    document = build(fetch_messages(), read_fixes(root, CURRENT_FIXES), read_fixes(root, OLD_FIXES),
                     datetime.now(timezone.utc))
    raw = json.dumps(document, indent=1) + "\n"
    if out.is_file() and out.read_text(encoding="utf-8") == raw:
        print("NAT tracks unchanged")
        return 0
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(raw, encoding="utf-8")
    unresolved = [p["ident"] for t in document["tracks"] for p in t["points"] if p["latitude"] is None]
    print(f"{len(document['tracks'])} NAT tracks written; unresolved points: {unresolved}")
    return 0


if __name__ == "__main__":
    sys.exit(run())
