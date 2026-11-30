#!/usr/bin/env python3
"""SIGMETs from the NOAA/NWS Aviation Weather Center (aviationweather.gov) data API, as GeoJSON.

Two outputs, split by who issued each SIGMET, because the reuse terms differ:

  sigmets_us.geojson             issued by US meteorological watch offices (KKCI Kansas City, PHFO Honolulu,
                                 PAWU Anchorage ...): NWS information, public domain (weather.gov/disclaimer),
                                 usable for any lawful purpose without implying NOAA/NWS endorsement.
  sigmets_international.geojson  issued by other states' meteorological watch offices and relayed by AWC.
                                 Openly published, but the issuing states do not state commercial reuse terms,
                                 so FlightTempo keeps them on the personal-use tier until that is confirmed.
  sigmets_meta.json              counts, sources, generation time, fetch problems

Every feature keeps the raw SIGMET text and its validity window; consumers must hide features whose
``validTo`` has passed and should treat the whole file as stale when ``generatedAtUtc`` is more than
90 minutes old. Longitudes may run past +/-180 where a SIGMET crosses the date line (AWC keeps them
continuous); ``lonUnwrapped`` marks those features.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

AWC = "https://aviationweather.gov/api/data"
US_URL = f"{AWC}/airsigmet?format=json"
INTL_URL = f"{AWC}/isigmet?format=json"
USER_AGENT = "flighttempo-data SIGMET import (github.com/julienvergouts-code/flighttempo-data)"
US_ISSUERS = {"KKCI", "PHFO", "PAWU", "PGUM", "TJSJ"}
HAZARDS = {
    "CONVECTIVE": "TS", "TS": "TS", "TSGR": "TS", "TURB": "TURB", "ICE": "ICE", "VA": "VA", "ASH": "VA",
    "TC": "TC", "MTW": "MTW", "DS": "DS", "SS": "SS", "RDOACT": "RDOACT", "RDOACT CLD": "RDOACT",
    "IFR": "IFR", "MTN OBSCN": "MTN_OBSC", "MT OBSC": "MTN_OBSC",
}
SKIP_US_TYPES = {"OUTLOOK"}
NOTICE_US = ("SIGMETs issued by US meteorological watch offices, from the NOAA/NWS Aviation Weather Center "
             "(aviationweather.gov). Public domain NWS information; not official when modified; no NOAA/NWS "
             "endorsement implied. Check the validity time of every SIGMET.")
NOTICE_INTL = ("SIGMETs issued by national meteorological watch offices, relayed by the NOAA/NWS Aviation Weather "
               "Center (aviationweather.gov). Commercial reuse terms of the issuing states are not stated; "
               "FlightTempo uses them on the personal-use tier only. Check the validity time of every SIGMET.")


def is_us_issuer(icao: str) -> bool:
    icao = (icao or "").upper()
    return icao in US_ISSUERS or (len(icao) == 4 and icao.startswith("K"))


def iso(epoch) -> str | None:
    try:
        return datetime.fromtimestamp(int(epoch), timezone.utc).isoformat().replace("+00:00", "Z")
    except (TypeError, ValueError, OverflowError):
        return None


def to_int(value) -> int | None:
    try:
        return int(round(float(value)))
    except (TypeError, ValueError):
        return None


def hazard_code(raw: str) -> str:
    raw = (raw or "").strip().upper()
    return HAZARDS.get(raw, raw.replace(" ", "_") or "UNKNOWN")


def _points(seq) -> list[list[float]]:
    pts = []
    for c in seq or []:
        try:
            pts.append([round(float(c["lon"]), 4), round(float(c["lat"]), 4)])
        except (KeyError, TypeError, ValueError):
            continue
    return pts


def _ring(pts: list[list[float]]) -> list[list[float]] | None:
    if len(pts) < 3:
        return None
    if pts[0] != pts[-1]:
        pts = pts + [pts[0]]
    return pts if len(pts) >= 4 else None


def geometry(geom: str | None, coords) -> dict | None:
    """AWC coords -> GeoJSON geometry. AREAS (list of lists) -> MultiPolygon."""
    geom = (geom or "AREA").upper()
    if not coords:
        return None
    if isinstance(coords[0], list):
        rings = [r for r in (_ring(_points(part)) for part in coords) if r]
        if not rings:
            return None
        return {"type": "Polygon", "coordinates": [rings[0]]} if len(rings) == 1 else \
            {"type": "MultiPolygon", "coordinates": [[r] for r in rings]}
    pts = _points(coords)
    if not pts:
        return None
    if len(pts) == 1 or geom == "POINT":
        return {"type": "Point", "coordinates": pts[0]}
    if geom == "LINE" or (geom not in ("AREA", "POLYGON") and pts[0] != pts[-1]):
        return {"type": "LineString", "coordinates": pts}
    ring = _ring(pts)
    return {"type": "Polygon", "coordinates": [ring]} if ring else {"type": "LineString", "coordinates": pts}


def _lons(coords):
    if coords and isinstance(coords[0], (int, float)):
        yield coords[0]
        return
    for part in coords or []:
        yield from _lons(part)


def unwrapped(geom: dict | None) -> bool:
    return bool(geom) and any(abs(x) > 180 for x in _lons(geom["coordinates"]))


def feature(props: dict, geom: dict | None) -> dict:
    props["lonUnwrapped"] = unwrapped(geom)
    return {"type": "Feature", "id": props["id"], "geometry": geom, "properties": props}


def from_us(item: dict) -> dict | None:
    kind = (item.get("airSigmetType") or "SIGMET").upper()
    if kind in SKIP_US_TYPES:
        return None
    hazard_raw = (item.get("hazard") or "").upper()
    if kind == "SIGMET" and hazard_raw == "CONVECTIVE":
        kind = "CONVECTIVE_SIGMET"
    lows = [v for v in (to_int(item.get("altitudeLow1")), to_int(item.get("altitudeLow2"))) if v is not None]
    highs = [v for v in (to_int(item.get("altitudeHi1")), to_int(item.get("altitudeHi2"))) if v is not None]
    issuer = (item.get("icaoId") or "").upper()
    series = str(item.get("seriesId") or item.get("alphaChar") or "")
    props = {
        "id": f"{issuer}-{series}-{item.get('validTimeFrom')}",
        "source": "awc_airsigmet", "kind": kind, "issuer": issuer, "series": series,
        "firId": None, "firName": None,
        "hazard": hazard_code(hazard_raw), "hazardRaw": hazard_raw, "qualifier": None,
        "severity": to_int(item.get("severity")),
        "baseFt": min(lows) if lows else None, "topFt": max(highs) if highs else None, "altitudeRef": "MSL",
        "validFrom": iso(item.get("validTimeFrom")), "validTo": iso(item.get("validTimeTo")),
        "movementDirDeg": to_int(item.get("movementDir")), "movementKt": to_int(item.get("movementSpd")),
        "change": None, "raw": item.get("rawAirSigmet") or "",
    }
    return feature(props, geometry("AREA", item.get("coords")))


def from_intl(item: dict) -> dict:
    issuer = (item.get("icaoId") or "").upper()
    series = str(item.get("seriesId") or "")
    hazard_raw = (item.get("hazard") or "").upper()
    props = {
        "id": f"{issuer}-{series.replace(' ', '')}-{item.get('validTimeFrom')}",
        "source": "awc_isigmet", "kind": "SIGMET", "issuer": issuer, "series": series,
        "firId": item.get("firId"), "firName": item.get("firName"),
        "hazard": hazard_code(hazard_raw), "hazardRaw": hazard_raw, "qualifier": item.get("qualifier"),
        "severity": None,
        "baseFt": to_int(item.get("base")), "topFt": to_int(item.get("top")), "altitudeRef": "MSL",
        "validFrom": iso(item.get("validTimeFrom")), "validTo": iso(item.get("validTimeTo")),
        "movementDirDeg": None, "movementDir": item.get("dir"), "movementKt": to_int(item.get("spd")),
        "change": item.get("chng"), "raw": item.get("rawSigmet") or "",
    }
    return feature(props, geometry(item.get("geom"), item.get("coords")))


def split(us_items: list, intl_items: list) -> tuple[list, list]:
    """US domestic + US-issued international -> US file; everything else -> international file."""
    us, intl, seen = [], [], set()
    for f in [from_us(i) for i in us_items] + [from_intl(i) for i in intl_items]:
        if f is None:
            continue
        key = hashlib.sha1(" ".join(f["properties"]["raw"].split()).encode()).hexdigest() if f["properties"]["raw"] \
            else f["id"]
        if key in seen:
            continue
        seen.add(key)
        (us if is_us_issuer(f["properties"]["issuer"]) else intl).append(f)
    key = lambda f: (f["properties"]["hazard"], f["properties"]["issuer"], f["id"])
    return sorted(us, key=key), sorted(intl, key=key)


def fetch(url: str) -> list:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        body = r.read()
    if not body.strip():
        return []
    data = json.loads(body)
    if not isinstance(data, list):
        raise ValueError(f"unexpected payload from {url}: {type(data).__name__}")
    return data


def collection(features: list, notice: str, generated: str, tier: str) -> dict:
    return {"type": "FeatureCollection", "generatedAtUtc": generated, "tier": tier, "notice": notice,
            "source": "NOAA/NWS Aviation Weather Center data API", "sourceUrl": "https://aviationweather.gov/data/api/",
            "features": features}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--us-json", help="read the US airsigmet payload from a file instead of the API")
    ap.add_argument("--intl-json", help="read the international isigmet payload from a file instead of the API")
    a = ap.parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    generated = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    errors, payload = [], {}
    for name, url, local in (("us", US_URL, a.us_json), ("intl", INTL_URL, a.intl_json)):
        try:
            payload[name] = json.loads(Path(local).read_text()) if local else fetch(url)
        except Exception as e:  # keep the other feed
            errors.append(f"{name}: {e}")
            payload[name] = None
    if payload["us"] is None and payload["intl"] is None:
        print("both SIGMET feeds failed:", errors)
        return 1
    us, intl = split(payload["us"] or [], payload["intl"] or [])
    files = {}
    # A feed that failed leaves its previous file in place (it carries its own generatedAtUtc), so a
    # fetch problem never looks like "no SIGMETs". The US file also needs the international feed for
    # US-issued oceanic SIGMETs, so it is only rewritten when the US feed worked.
    for fname, feats, notice, tier, ok in (
            ("sigmets_us.geojson", us, NOTICE_US, "public_domain", payload["us"] is not None),
            ("sigmets_international.geojson", intl, NOTICE_INTL, "personal_use_only", payload["intl"] is not None)):
        if ok:
            p = out / fname
            p.write_text(json.dumps(collection(feats, notice, generated, tier), separators=(",", ":")), encoding="utf-8")
            files[fname] = {"features": len(feats), "sizeBytes": p.stat().st_size,
                            "hazards": dict(sorted({h: sum(1 for f in feats if f["properties"]["hazard"] == h)
                                                    for h in {f["properties"]["hazard"] for f in feats}}.items()))}
    meta = {"generatedAtUtc": generated, "sources": {"us": US_URL, "international": INTL_URL}, "files": files,
            "errors": errors, "maxAgeMinutes": 90}
    (out / "sigmets_meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    print(json.dumps(meta, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
