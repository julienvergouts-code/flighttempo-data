#!/usr/bin/env python3
"""Observed taxi-out and taxi-in minutes per airport and local hour, from the same ADSB.lol traces as the routes.

Taxi-out runs from the first ground movement after parking to lift-off; taxi-in from touchdown to the last movement before
parking. An event counts only when the standstill at the gate end and the airborne sample at the runway end were both seen,
with no long gap between. Everything else is dropped, never estimated. Only airport, local hour and a minute count are kept.
Receivers miss some ground movement, so figures can read short: evidence, not a schedule.
"""
from __future__ import annotations

import csv
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

ROOT = Path(__file__).resolve().parents[1]
ZONES = ROOT / "navigation" / "airports" / "airport_timezones.csv"
MOVING_KT = 2.0
PARKED_S = 900          # a standstill this long (or a silence this long) separates two movements
MAX_GAP_S = 180         # longest silence allowed inside a taxi
MAX_RUNWAY_GAP_S = 120  # longest silence allowed between the last ground and first airborne sample, and the reverse
MIN_MINUTES, MAX_MINUTES = 2.0, 90.0
AIRPORT_RADIUS_NM = 5.0
MIN_SAMPLES = 5
NO_ZONE = "x"


def load_zones(path: Path = ZONES) -> dict[str, str]:
    if not path.is_file():
        return {}
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return {r["icao"]: r["timeZone"] for r in csv.DictReader(handle) if r.get("timeZone")}


def local_hour(t: float, zone: str | None) -> str:
    if zone:
        try:
            return f"{datetime.fromtimestamp(t, ZoneInfo(zone)).hour:02d}"
        except (ZoneInfoNotFoundError, ValueError):
            pass
    return NO_ZONE


def still(p: dict) -> bool:
    return p["gs"] is not None and p["gs"] < MOVING_KT


def parks(segment: list[dict]) -> list[tuple[int, int]]:
    """(first, last) index of every standstill of PARKED_S or more."""
    out, start = [], None
    for i, p in enumerate(segment + [None]):
        if p is not None and still(p):
            start = i if start is None else start
        else:
            if start is not None and segment[i - 1]["t"] - segment[start]["t"] >= PARKED_S:
                out.append((start, i - 1))
            start = None
    return out


def without_gaps(points: list[dict]) -> bool:
    return all(b["t"] - a["t"] <= MAX_GAP_S for a, b in zip(points, points[1:]))


def taxi_out(segment: list[dict], liftoff: dict, turnaround: bool) -> tuple[float, float] | None:
    """(start time, minutes) for ground samples that end at ``liftoff``; None if the start was not seen."""
    found = parks(segment)
    if turnaround and not found:
        return None  # the arrival's taxi-in cannot be told apart from this departure's taxi-out
    after = found[-1][1] + 1 if found else 0
    first = next((i for i in range(after, len(segment)) if segment[i]["gs"] is not None and not still(segment[i])), None)
    if first is None or first == 0 or not still(segment[first - 1]):
        return None
    if not without_gaps(segment[first:]) or liftoff["t"] - segment[-1]["t"] > MAX_RUNWAY_GAP_S:
        return None
    start = segment[first]["t"]
    return start, (liftoff["t"] - start) / 60


def taxi_in(segment: list[dict], airborne: dict, turnaround: bool) -> tuple[float, float] | None:
    """(touchdown time, minutes) for ground samples that start after ``airborne``; None if the stop was not seen."""
    found = parks(segment)
    if turnaround and not found:
        return None
    before = found[0][0] if found else len(segment)
    moving = [i for i in range(before) if segment[i]["gs"] is not None and not still(segment[i])]
    if not moving:
        return None
    last = moving[-1]
    if last + 1 >= len(segment) or not still(segment[last + 1]):
        return None
    if not without_gaps(segment[:last + 2]) or segment[0]["t"] - airborne["t"] > MAX_RUNWAY_GAP_S:
        return None
    return segment[0]["t"], (segment[last + 1]["t"] - segment[0]["t"]) / 60


def events(points: list[dict], index, zones: dict[str, str]) -> list[tuple[str, str, str, int]]:
    """(airport, "out" or "in", local hour, whole minutes) for one aircraft's trace."""
    found = []
    runs: list[tuple[int, int]] = []  # ground stretches [first, last], split at silences of PARKED_S and more
    for i, p in enumerate(points):
        if not p["ground"]:
            continue
        if runs and runs[-1][1] == i - 1 and p["t"] - points[i - 1]["t"] <= PARKED_S:
            runs[-1] = (runs[-1][0], i)
        else:
            runs.append((i, i))
    for first, last in runs:
        segment = points[first:last + 1]
        before = points[first - 1] if first and not points[first - 1]["ground"] else None
        after = points[last + 1] if last + 1 < len(points) and not points[last + 1]["ground"] else None
        for kind, edge, neighbour, other, measure in (("out", segment[-1], after, before, taxi_out),
                                                      ("in", segment[0], before, after, taxi_in)):
            if neighbour is None:
                continue
            result = measure(segment, neighbour, other is not None)
            if result is None or not MIN_MINUTES <= result[1] <= MAX_MINUTES:
                continue
            airport = index.nearest(edge["lat"], edge["lon"], AIRPORT_RADIUS_NM)
            if airport:
                found.append((airport, kind, local_hour(result[0], zones.get(airport)), round(result[1])))
    return found


def add(store: dict, found: list[tuple[str, str, str, int]]) -> int:
    for airport, kind, hour, minutes in found:
        bins = store.setdefault(airport, {}).setdefault(kind, {}).setdefault(hour, {})
        bins[str(minutes)] = bins.get(str(minutes), 0) + 1
    return len(found)


def stats(bins: dict[str, int]) -> dict | None:
    """Count, median and 75th percentile of a minute histogram; None below MIN_SAMPLES."""
    values = sorted(int(m) for m, n in bins.items() for _ in range(n))
    if len(values) < MIN_SAMPLES:
        return None
    n = len(values)
    median = (values[(n - 1) // 2] + values[n // 2]) / 2
    return {"n": n, "median": median, "p75": values[-(-3 * n // 4) - 1]}


def merged(hours: dict) -> dict[str, int]:
    total: dict[str, int] = {}
    for bins in hours.values():
        for m, n in bins.items():
            total[m] = total.get(m, 0) + n
    return total


def table(store: dict, days: list[str], attribution: str) -> dict:
    airports = {}
    for airport, kinds in sorted(store.items()):
        entry = {}
        for kind, hours in sorted(kinds.items()):
            if (overall := stats(merged(hours))) is None:
                continue
            by_hour = {h: s for h, b in sorted(hours.items()) if h != NO_ZONE and (s := stats(b))}
            entry[kind] = {**overall, "byLocalHour": by_hour}
        if entry:
            airports[airport] = entry
    return {"schema": 1, "format": "FlightTempo observed taxi times (ADS-B)", "license": "ODbL 1.0",
            "attribution": attribution, "generatedAtUtc": datetime.now(timezone.utc).isoformat(),
            "days": sorted(set(days)), "unit": "minutes", "minimumSamples": MIN_SAMPLES,
            "notice": "Observed from ADS-B ground reception; can read short where coverage is poor. Reference only.",
            "airports": airports}


def event_count(store: dict) -> int:
    return sum(n for kinds in store.values() for hours in kinds.values() for bins in hours.values() for n in bins.values())
