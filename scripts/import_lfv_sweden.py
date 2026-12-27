#!/usr/bin/env python3
"""Swedish fixes, navaids and RNAV route segments from LFV's Digital AIM WFS (CC BY 4.0).

Writes navigation/lfv_sweden/{fixes,navaids,airway_segments}.csv (the shared FAA NASR schemas)
plus meta.json. Nothing is written if the licence statement is gone or a layer shrinks.
No SID or STAR layer is published by this service.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
import fetch_faa_nasr_ifr as nasr  # noqa: E402

OUT = ROOT / "navigation" / "lfv_sweden"
WFS = "https://daim.lfv.se/geoserver/wfs?service=WFS&version=2.0.0&request="
LICENCE_MARKER = "creativecommons.org/licenses/by/4.0"
ATTRIBUTION = "Source: LFV (Luftfartsverket) Digital AIM, CC BY 4.0. Converted by FlightTempo."
ANCHOR = date(2026, 11, 26)  # a known AIRAC effective date
FIX_LAYERS = (("WPT", "WPT"), ("DNPT", "DESIGNATED POINT"), ("VFRH", "VFR HOLDING"))
NAVAID_LAYERS = (("VOR", "VOR"), ("DMEV", "VOR-DME"), ("DME", "DME"), ("NDB", "NDB"))
MINIMUM = {"fixes.csv": 1000, "navaids.csv": 100, "airway_segments.csv": 300}


def get(url: str) -> bytes:
    request = Request(url, headers={"User-Agent": "FlightTempo-Data-Maintenance/1.0"})
    with urlopen(request, timeout=120) as response:
        return response.read(50_000_000)


def layer(name: str, getter) -> list[dict]:
    url = f"{WFS}GetFeature&typeNames=mais:{name}&outputFormat=application/json&srsName=EPSG:4326"
    features = json.loads(getter(url))["features"]
    if not features:
        raise ValueError(f"LFV layer {name} is empty")
    return features


def nm(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 3440.065 * math.asin(math.sqrt(h))


def feet(limit: str | None) -> str:
    text = (limit or "").strip().upper()
    if text.startswith("FL"):
        return str(int(text[2:].strip()) * 100)
    return text if text.isdigit() else ""


def country(lat: float, lon: float) -> str:
    return "DK" if 54.9 < lat < 55.4 and 14.6 < lon < 15.3 else "SE"  # Bornholm is in the Swedish AIP


def build(getter, cycle: str) -> dict[str, list[dict]]:
    source = f"LFV_DAIM_{cycle}"
    fixes, navaids, points = [], [], {}
    for name, use in FIX_LAYERS:
        for f in layer(name, getter):
            ident, (lon, lat) = f["properties"]["NAMEOFPOINT"].strip(), f["geometry"]["coordinates"][:2]
            points.setdefault(ident, []).append((lat, lon, "FIX"))
            fixes.append({"ident": ident, "latitude": round(lat, 6), "longitude": round(lon, 6),
                          "state_code": country(lat, lon), "icao_region_code": "ES", "fix_use": use,
                          "source": source, "cycle_effective": cycle})
    for name, kind in NAVAID_LAYERS:
        for f in layer(name, getter):
            p, (lon, lat) = f["properties"], f["geometry"]["coordinates"][:2]
            ident = p["NAMEOFPOINT"].strip()
            points.setdefault(ident, []).append((lat, lon, "NAVAID"))
            location = (p.get("LOCATION") or "").strip()
            navaids.append({"ident": ident, "type": kind,
                            "name": ident if location.endswith(f" {ident}") or not location else location,
                            "latitude": round(lat, 6), "longitude": round(lon, 6), "elevation_ft": "",
                            "frequency": (p.get("FREQ") or "").strip(), "state_code": country(lat, lon),
                            "country_code": country(lat, lon), "status": "", "source": source,
                            "cycle_effective": cycle})

    routes = defaultdict(list)
    for f in layer("REG", getter):
        p, line = f["properties"], f["geometry"]["coordinates"]
        ends = [(line[0][1], line[0][0]), (line[-1][1], line[-1][0])]
        routes[p["NAMEOFLINE"].strip()].append((p["FROMPNT"].strip(), ends[0], p["TOPNT"].strip(), ends[1], p))
    segments = []
    for airway in sorted(routes):
        rest, ordered = sorted(routes[airway], key=lambda s: (s[0], s[2])), []
        while rest:  # chain the unordered pieces end to end
            ends = {s[2] for s in rest}
            piece = next((s for s in rest if s[0] not in ends), rest[0])
            while piece:
                rest.remove(piece)
                ordered.append(piece)
                piece = next((s for s in rest if s[0] == piece[2]), None)
        for seq, (a, pa, b, pb, p) in enumerate(ordered, 1):
            kind = lambda ident, at: next((k for la, lo, k in points.get(ident, ()) if nm(at, (la, lo)) < 1), "FIX")
            segments.append({"airway_id": airway, "airway_location": "SE", "airway_family": airway[0],
                             "segment_seq": seq, "from_ident": a, "from_kind": kind(a, pa),
                             "from_latitude": round(pa[0], 6), "from_longitude": round(pa[1], 6),
                             "to_ident": b, "to_kind": kind(b, pb), "to_latitude": round(pb[0], 6),
                             "to_longitude": round(pb[1], 6), "distance_nm": round(nm(pa, pb), 1),
                             "mag_course": "", "min_enroute_alt_ft": feet(p.get("LOWER")), "source": source,
                             "cycle_effective": cycle})
    key = lambda r: (r["ident"], r["latitude"], r["longitude"])
    return {"fixes.csv": sorted(fixes, key=key), "navaids.csv": sorted(navaids, key=key),
            "airway_segments.csv": segments}


def run(out: Path = OUT, getter=get, today: date | None = None) -> None:
    today = today or datetime.now(timezone.utc).date()
    capabilities = getter(f"{WFS}GetCapabilities").decode("utf-8", "replace")
    if LICENCE_MARKER not in capabilities:
        raise ValueError("LFV service no longer states CC BY 4.0; nothing published")
    effective = ANCHOR + timedelta(days=28 * ((today - ANCHOR).days // 28))
    tables = build(getter, effective.isoformat())
    columns = {"fixes.csv": nasr.FIX_COLUMNS, "navaids.csv": nasr.NAVAID_COLUMNS,
               "airway_segments.csv": nasr.SEGMENT_COLUMNS}
    files = {}
    for name, rows in tables.items():
        if len(rows) < MINIMUM[name]:
            raise ValueError(f"{name}: only {len(rows)} rows (minimum {MINIMUM[name]})")
        buffer = io.StringIO(newline="")
        writer = csv.DictWriter(buffer, fieldnames=columns[name], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
        raw = buffer.getvalue().encode("utf-8")
        files[name] = (raw, {"recordCount": len(rows), "sha256": hashlib.sha256(raw).hexdigest()})
    out.mkdir(parents=True, exist_ok=True)
    for name, (raw, _) in files.items():
        (out / name).write_bytes(raw)
    meta = {"provider": "LFV (Luftfartsverket)", "sourceUrl": "https://daim.lfv.se/geoserver/wfs",
            "license": "Creative Commons Attribution 4.0", "licenseStatus": "verified_commercial_open_licence",
            "licenseUrl": "https://creativecommons.org/licenses/by/4.0/", "attribution": ATTRIBUTION,
            "effectiveDate": effective.isoformat(), "expiryDate": (effective + timedelta(days=27)).isoformat(),
            "files": {name: info for name, (_, info) in files.items()}}
    (out / "meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    print({name: info["recordCount"] for name, (_, info) in files.items()})


if __name__ == "__main__":
    run()
