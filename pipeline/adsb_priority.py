#!/usr/bin/env python3
"""Look for chosen city pairs in an ADSB.lol archive day before the general sample.

A trace file is named by aircraft address, so a pair cannot be looked up directly. The same archive also holds position
snapshots of every aircraft (heatmap/*.bin.ttf, gzip). One pass over the archive reads those snapshots and notes where
each trace file lies; aircraft seen low near A and later low near B are then the only traces that need opening.

Aircraft addresses are used in memory only. The report holds counts and reasons, never an aircraft or callsign.
"""
from __future__ import annotations

import gzip
import io
import json
import tarfile
import time
from collections import Counter
from pathlib import Path

import adsb_archive as arch
import adsb_observed_routes as m

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "data" / "adsb_priority_pairs.json"
REPORT_NAME = "priority_report.json"
STREAM_BLOCK_BYTES = 8 * 1024 * 1024
MARKER = 0x0E7F7C9D        # readsb heatmap: a row that starts a new time slice
NEAR_NM, LOW_FT = 15.0, 6000
KEEP_DAYS = 14
HEATMAP_BLOCK_ROWS = 250_000


def load_config(path: Path = CONFIG) -> tuple[list[tuple[str, str]], int]:
    cfg = json.loads(path.read_text(encoding="utf-8"))
    directed = []
    for pair in cfg["pairs"]:
        a, b = pair.upper().split("-")
        directed += [d for d in ((a, b), (b, a)) if d not in directed]
    return directed, int(cfg.get("targetFlights", 5))


def flights_known(pairs: dict, a: str, b: str) -> int:
    return sum(c["samples"] for c in pairs.get(f"{a}-{b}", []))


def read_heatmap(blob: bytes, airports: dict[str, tuple[float, float]], seen: dict) -> int:
    """Add to seen[airport][hex] = [first, last time low near it] from one snapshot file; returns positions read."""
    import numpy as np
    raw = gzip.decompress(blob) if blob[:2] == b"\x1f\x8b" else blob
    rows = np.frombuffer(raw, dtype="<i4", count=len(raw) // 16 * 4).reshape(-1, 4)  # a view, no copy
    marks = np.flatnonzero(rows[:, 0] == MARKER)
    if not len(marks):
        raise ValueError("no time slices in heatmap file")
    hi, lo = rows[marks, 1].astype(np.uint32).astype(np.float64), rows[marks, 2].astype(np.uint32).astype(np.float64)
    times = (hi * 4294967296.0 + lo) / 1000.0
    read = 0
    for start in range(int(marks[0]), len(rows), HEATMAP_BLOCK_ROWS):  # in blocks: whole-file copies set the memory peak
        block = rows[start:start + HEATMAP_BLOCK_ROWS]
        slot = np.searchsorted(marks, np.arange(start, start + len(block)), side="right") - 1
        alt = (block[:, 3] & 0xFFFF).astype(np.uint16).astype(np.int16).astype(np.int32)
        ok = (block[:, 0] != MARKER) & (np.abs(block[:, 1].astype(np.int64)) <= 90_000_000) & \
            ((block[:, 0] & (1 << 24)) == 0) & ((alt == -123) | (alt * 25 <= LOW_FT))
        lat, lon, hexes, slot = block[ok, 1] / 1e6, block[ok, 2] / 1e6, block[ok, 0] & 0xFFFFFF, slot[ok]
        read += int(ok.sum())
        for icao, (la, lo_) in airports.items():
            box = np.abs(lat - la) <= NEAR_NM / 60
            dlon = (lon - lo_ + 180) % 360 - 180
            box &= np.hypot((lat - la) * 60, dlon * 60 * np.cos(np.radians(la))) <= NEAR_NM
            here = seen.setdefault(icao, {})
            for h, s in zip(hexes[box].tolist(), slot[box].tolist()):
                t = times[s]
                old = here.get(h)
                here[h] = [min(old[0], t), max(old[1], t)] if old else [t, t]
    return read


def index_archive(raw, airports: dict) -> tuple[dict, dict, dict]:
    """One pass: seen (see read_heatmap), traces {hex: (offset, size)}, and facts about the pass."""
    seen: dict = {a: {} for a in airports}
    traces, facts = {}, {"heatmaps": 0, "heatmapErrors": 0}
    old = raw.CACHE_BLOCK_BYTES
    raw.CACHE_BLOCK_BYTES = STREAM_BLOCK_BYTES
    raw.cache.clear()
    try:
        raw.seek(0)
        with tarfile.open(fileobj=raw, mode="r:") as tar:
            while (member := tar.next()) is not None:
                tar.members = []  # keep memory flat
                name = member.name.replace("\\", "/")
                base = name.rsplit("/", 1)[-1].lower()
                if member.isfile() and base.startswith("trace_full_") and "~" not in base:
                    traces[int(base[11:17], 16)] = (member.offset_data, member.size)
                    facts["tracesStart"] = min(facts.get("tracesStart", member.offset), member.offset)
                    facts["tracesEnd"] = max(facts.get("tracesEnd", 0), member.offset_data + member.size)
                elif member.isfile() and "/heatmap/" in "/" + name and ".bin" in base:
                    try:
                        read_heatmap(tar.extractfile(member).read(), airports, seen)
                        facts["heatmaps"] += 1
                    except (OSError, EOFError, ValueError):
                        facts["heatmapErrors"] += 1
    finally:
        raw.CACHE_BLOCK_BYTES = old
        raw.cache.clear()
    facts["traces"] = len(traces)
    return seen, traces, facts


def load_trace(raw, where: tuple[int, int]) -> dict | None:
    offset, size = where
    if not 0 < size <= arch.MAX_TRACE_MEMBER_BYTES:
        return None
    old = raw.CACHE_BLOCK_BYTES
    raw.CACHE_BLOCK_BYTES = 128 * 1024
    raw.cache.clear()
    try:
        raw.seek(offset)
        data = raw.read(size)
    finally:
        raw.CACHE_BLOCK_BYTES = old
        raw.cache.clear()
    try:
        if data[:2] == b"\x1f\x8b":
            data = gzip.GzipFile(fileobj=io.BytesIO(data)).read(arch.MAX_TRACE_MEMBER_BYTES + 1)
        doc = json.loads(data)
    except (OSError, EOFError, ValueError):
        return None
    return doc if isinstance(doc, dict) else None


def why_incomplete(points: list[dict], a: tuple[float, float], b: tuple[float, float], index, pair) -> str | None:
    """Why an aircraft seen near A then near B gave no complete A-B flight. None when it did not fly A-B directly."""
    def near(p, at):
        return m.dist_nm((p["lat"], p["lon"]), at) <= NEAR_NM and (p["ground"] or (p["alt"] is not None and p["alt"] <= LOW_FT))
    best = None
    last_a = None
    for i, p in enumerate(points):
        if near(p, a):
            last_a = i
        elif near(p, b) and last_a is not None:
            best = (last_a, i)
            last_a = None
        elif p["ground"] and last_a is not None:
            last_a = None        # landed somewhere else first
    if best is None:
        return None
    i, j = best
    leg = points[i:j + 1]
    gap = max((q["t"] - p["t"] for p, q in zip(leg, leg[1:])), default=0)
    if gap > m.MAX_GAP_SECONDS:
        return "gap_in_coverage"
    if not any(p["ground"] and near(p, a) for p in points[max(0, i - 200):i + 1]):
        return "no_ground_signal_at_origin"
    if not any(p["ground"] and near(p, b) for p in points[j:j + 400]):
        return "no_ground_signal_at_destination"
    for flight in m.complete_flights(points):
        if flight["air"][0]["t"] <= points[j]["t"] and flight["air"][-1]["t"] >= points[i]["t"]:
            _, reason = m.flight_to_route(flight, index, frozenset({pair}))
            if reason:
                return reason
    return "failed_quality_checks"


def search(raw, index, pairs: dict, day: str, directed: list, target: int, coords: dict, rejected: Counter) -> dict:
    """Search one archive day. Adds complete flights to ``pairs``; returns the day's results and the aircraft read."""
    started = time.monotonic()
    wanted = [d for d in directed if flights_known(pairs, *d) < target]
    results = {f"{a}-{b}": {"status": "already_known", "flightsKnown": flights_known(pairs, a, b)}
               for a, b in directed if (a, b) not in wanted}
    unknown = [d for d in wanted if d[0] not in coords or d[1] not in coords]
    for a, b in unknown:
        results[f"{a}-{b}"] = {"status": "unknown_airport"}
    wanted = [d for d in wanted if d not in unknown]
    if not wanted:
        return {"results": results, "read": set(), "facts": {}, "flights": 0, "seconds": 0}
    seen, traces, facts = index_archive(raw, {x: coords[x] for d in wanted for x in d})
    if not facts["heatmaps"]:
        raise RuntimeError("no readable position snapshots in the archive")
    relaxed = frozenset(wanted)
    candidates = {(a, b): [h for h, t in seen[a].items() if h in seen[b] and t[0] < seen[b][h][1]] for a, b in wanted}
    reasons = {d: Counter() for d in wanted}
    read, flights, before = set(), 0, {d: flights_known(pairs, *d) for d in wanted}
    for h in sorted({h for hs in candidates.values() for h in hs}):
        doc = load_trace(raw, traces[h]) if h in traces else None
        if doc is None:
            continue
        read.add(h)
        flights += m.process_document(doc, index, pairs, day, rejected, relaxed)
        points = m.read_points(doc)  # dropped after this aircraft: keeping every track until the end wastes memory
        for d in wanted:
            if h in candidates[d] and (reason := why_incomplete(points, coords[d[0]], coords[d[1]], index, d)):
                reasons[d][reason] += 1
    for a, b in wanted:
        found = max(0, flights_known(pairs, a, b) - before[(a, b)])
        why = reasons[(a, b)]
        entry = {"status": "found" if found else "incomplete_track" if why else "not_flown_or_not_seen",
                 "completeFlights": found, "aircraftSeenAtOrigin": len(seen[a]),
                 "aircraftSeenAtDestination": len(seen[b]), "aircraftSeenAtBoth": len(candidates[(a, b)])}
        if why and not found:
            entry["whyIncomplete"] = dict(sorted(why.items()))
        results[f"{a}-{b}"] = entry
    return {"results": results, "read": read, "facts": facts, "flights": flights,
            "seconds": round(time.monotonic() - started)}


def update_report(path: Path, day: str, results: dict, pairs: dict, target: int, detail: str = "") -> dict:
    """Merge a day into the report: per direction the running totals, plus the last days' detail."""
    old = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    days = {**old.get("days", {}), day: {"results": results, **({"detail": detail} if detail else {})}}
    days = dict(sorted(days.items())[-KEEP_DAYS:])
    summary = {}
    for key, r in results.items():
        s = dict(old.get("pairs", {}).get(key, {"daysSearched": 0}))
        if r["status"] in ("found", "incomplete_track", "not_flown_or_not_seen"):
            s["daysSearched"] += 1
        s.update({"flightsKnown": flights_known(pairs, *key.split("-")), "lastStatus": r["status"], "lastDay": day})
        summary[key] = s
    report = {"schema": 1, "targetFlights": target,
              "searchedWithoutCompleteTrack": sorted(k for k, s in summary.items()
                                                     if s["daysSearched"] and not s["flightsKnown"]),
              "statusKey": {
                  "found": "at least one complete flight was added that day",
                  "incomplete_track": "aircraft flew it, but receivers missed part of the flight (see whyIncomplete)",
                  "not_flown_or_not_seen": "no direct flight in the archive that day; a low aircraftSeen count means poor "
                                           "receiver coverage at that airport rather than no flights",
                  "already_known": "the target number of flights is reached, no longer searched",
                  "search_failed": "the priority search could not run that day; the general sample still ran"},
              "pairs": summary, "days": days,
              "attribution": m.ATTRIBUTION}
    m.atomic_write(path, (json.dumps(report, indent=1) + "\n").encode("utf-8"))
    return report
