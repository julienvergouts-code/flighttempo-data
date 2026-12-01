#!/usr/bin/env python3
"""Navaids (VOR, DME, NDB, TACAN) from the OFMA OFMX packages, in the shared navaid CSV schema.

Licence: OFMA General Users License (GUL, 2015-03-06). Clause 3.1 grants a worldwide, royalty-free licence
to extract, re-use, build derivative databases and distribute, and "explicitly include[s] commercial use".
Conditions kept by this pipeline and by the app: attribution (GUL 4.2), communicate alterations of the data
to OFMA within 15 days (4.3), offer recipients the same licence and add no restrictions (4.5), never present
it as a primary navigation source (OFMA FAQ).

Inputs: the region packages the VFR import already downloaded and recorded (data/ofma_source_archives/*.zip
with their sha256 in data/ofma_ofmx_vfr_points_meta.json); anything missing or with a different checksum is
downloaded again through the same official publication service.

Outputs: navigation/ofma/navaids.csv (columns of pipeline/fetch_faa_nasr_ifr.NAVAID_COLUMNS) + meta.json.
Co-located VOR+DME become VOR-DME, VOR+TACAN become VORTAC, NDB+DME become NDB-DME (same ident within 1 km).
A navaid that appears in several regional packages is kept once.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
import fetch_faa_nasr_ifr as nasr  # noqa: E402
import import_ofma_ofmx_vfr_points as ofmx  # noqa: E402
import xml.etree.ElementTree as ET  # noqa: E402

OUT_DIR = ROOT / "navigation" / "ofma"
VFR_META = ROOT / "data" / "ofma_ofmx_vfr_points_meta.json"
GRACE_DAYS = 7
MIN_NAVAIDS = 300
MAX_DROP = 0.25
ATTRIBUTION = "Contains information from the open flightmaps database, see www.openflightmaps.org"
LICENSE = "OFMA General Users License"
LICENSE_URL = "https://www.openflightmaps.org/live/downloads/20150306-GUL.pdf"
ICAO_PREFIX_COUNTRY = {
    "ED": "DE", "ET": "DE", "LO": "AT", "LS": "CH", "LF": "FR", "EB": "BE", "EH": "NL", "EL": "LU", "EK": "DK",
    "ES": "SE", "EF": "FI", "EN": "NO", "EP": "PL", "LK": "CZ", "LZ": "SK", "LH": "HU", "LJ": "SI", "LD": "HR",
    "LI": "IT", "LM": "MT", "LG": "GR", "LB": "BG", "LR": "RO", "LY": "RS", "LQ": "BA", "LW": "MK", "LA": "AL",
    "LU": "MD", "UK": "UA", "EY": "LT", "EV": "LV", "EE": "EE", "EI": "IE", "EG": "GB", "LE": "ES", "LP": "PT",
    "LC": "CY", "LT": "TR", "FA": "ZA", "FY": "NA", "FB": "BW", "FV": "ZW", "FQ": "MZ", "FD": "SZ", "FX": "LS",
}
KINDS = {"vor": "VOR", "dme": "DME", "ndb": "NDB", "tcn": "TACAN"}
DUPLICATE_KM = 0.5  # the same station published twice (two packages, or two records with slightly different coordinates)
RUNWAY_DME = re.compile(r"\s(0[1-9]|[12]\d|3[0-6])[LRC]?$")  # "LYON SAINT EXUPERY 35L": an ILS DME, not en-route
MERGES = {frozenset({"VOR", "DME"}): "VOR-DME", frozenset({"VOR", "TACAN"}): "VORTAC",
          frozenset({"VOR", "DME", "TACAN"}): "VORTAC", frozenset({"NDB", "DME"}): "NDB-DME"}


def airac_window(airac: str) -> tuple[str, str]:
    n = (2000 + int(airac[:2]) - 2026) * 13 + int(airac[2:]) - 1
    start = ofmx.AIRAC_ANCHOR + timedelta(days=28 * n)
    return start.isoformat(), (start + timedelta(days=27 + GRACE_DAYS)).isoformat()


def _number(value: str) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _uid(node):
    return next((c for c in node if ofmx.local_name(c).endswith("uid")
                 and ofmx.local_name(c)[:-3] == ofmx.local_name(node)), None)


def frequency(kind: str, node) -> str:
    if kind == "VOR" or kind == "NDB":
        value, unit = ofmx.text(node, "valFreq"), ofmx.text(node, "uomFreq").upper()
        if not value:
            return ""
        return f"{value} {'kHz' if unit == 'KHZ' else 'MHz' if unit == 'MHZ' else unit}".strip()
    channel = ofmx.text(node, "codeChannel")
    return f"Ch {channel}" if channel else ""


def elevation_ft(node) -> str:
    value, unit = _number(ofmx.text(node, "valElev")), ofmx.text(node, "uomDistVer").upper()
    if value is None:
        return ""
    return str(int(round(value / 0.3048))) if unit == "M" else str(int(round(value)))


def parse_navaids(xml: bytes, package_region: str) -> list[dict]:
    """Every VOR/DME/NDB/TACAN element of one OFMX package, before co-location merging."""
    root = ET.fromstring(xml)
    out = []
    for node in root.iter():
        name = ofmx.local_name(node)
        if name not in KINDS:
            continue
        uid = _uid(node)
        if uid is None:
            continue
        kind = KINDS[name]
        if kind == "VOR" and ofmx.text(node, "codeType").upper() == "VOT":
            continue  # test VOR
        ident = ofmx.text(uid, "codeId").upper()
        lat_s, lon_s = ofmx.text(uid, "geoLat"), ofmx.text(uid, "geoLong")
        if not ident or not lat_s or not lon_s:
            continue
        try:
            lat, lon = ofmx.parse_coord(lat_s), ofmx.parse_coord(lon_s)
        except ValueError:
            continue
        if not (-90 <= lat <= 90 and -180 <= lon <= 180) or (lat == 0 and lon == 0):
            continue
        feature_region = ofmx.clean(uid.attrib.get("region") or node.attrib.get("region")).upper()
        out.append({"kind": kind, "ident": ident, "name": ofmx.text(node, "txtName") or ident,
                    "lat": round(lat, 6), "lon": round(lon, 6), "frequency": frequency(kind, node),
                    "elevation_ft": elevation_ft(node), "feature_region": feature_region,
                    "package_region": package_region})
    return out


def km(a: dict, b: dict) -> float:
    p1, p2 = math.radians(a["lat"]), math.radians(b["lat"])
    dl = math.radians(b["lon"] - a["lon"])
    h = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 12742.0 * math.asin(min(1.0, math.sqrt(h)))


def _home(e: dict) -> bool:
    """Published by the package of its own region (preferred over a neighbour's copy)."""
    return bool(e["feature_region"]) and e["feature_region"][:2] == e["package_region"]


def dedupe(elements: list[dict]) -> list[dict]:
    """Keep each station once: same kind and ident within DUPLICATE_KM is the same station.

    Runway DMEs (ILS/DME, named after the runway) are dropped: they are approach aids, not en-route navaids.
    """
    kept: dict[tuple, list[dict]] = {}
    for e in elements:
        if e["kind"] == "DME" and RUNWAY_DME.search(e["name"].strip()):
            continue
        same = kept.setdefault((e["kind"], e["ident"]), [])
        for i, k in enumerate(same):
            if km(k, e) <= DUPLICATE_KM:
                if _home(e) and not _home(k):
                    same[i] = e
                break
        else:
            same.append(e)
    return [e for group in kept.values() for e in group]


def merge(elements: list[dict], cycle_effective: str, airac: str) -> list[dict]:
    """De-duplicate across packages, then merge co-located VOR/DME/TACAN/NDB with the same ident."""
    by_ident: dict[str, list[dict]] = {}
    for e in dedupe(elements):
        by_ident.setdefault(e["ident"], []).append(e)
    rows = []
    for ident, items in by_ident.items():
        used = set()
        for i, a in enumerate(items):
            if i in used:
                continue
            group = [a]
            # Nearest partner of each other kind within 1 km (a VOR takes its own DME, not a neighbour's).
            partners = sorted((km(a, items[j]), j) for j in range(i + 1, len(items))
                              if j not in used and items[j]["kind"] != a["kind"])
            for distance, j in partners:
                b = items[j]
                if distance <= 1.0 and b["kind"] not in {g["kind"] for g in group}:
                    group.append(b)
                    used.add(j)
            kinds = frozenset(g["kind"] for g in group)
            kind = MERGES.get(kinds, a["kind"]) if len(kinds) > 1 else a["kind"]
            primary = next((g for g in group if g["kind"] in ("VOR", "NDB")), group[0])
            freqs = [primary["frequency"]] + [g["frequency"] for g in group if g is not primary and g["frequency"]]
            region = primary["feature_region"] or primary["package_region"]
            country = ICAO_PREFIX_COUNTRY.get(region[:2], "")
            rows.append({
                "ident": ident, "type": kind, "name": primary["name"], "latitude": primary["lat"],
                "longitude": primary["lon"], "elevation_ft": primary["elevation_ft"],
                "frequency": " ".join(f for f in freqs if f), "state_code": country, "country_code": country,
                "status": "OPERATIONAL", "source": f"OFMA_OFMX_{airac}", "cycle_effective": cycle_effective,
            })
    rows.sort(key=lambda r: (r["country_code"], r["ident"], r["type"], r["latitude"], r["longitude"]))
    return rows


def package_bytes(source: dict, recorded: dict, airac: str) -> tuple[bytes, str]:
    """The region package from the VFR run's archive when its checksum matches, else a fresh download."""
    archive = ofmx.ARCHIVES / f"{source['region'].lower()}.zip"
    rec = recorded.get(source["region"])
    if rec and archive.is_file():
        raw = archive.read_bytes()
        if hashlib.sha256(raw).hexdigest() == rec.get("sha256") and rec.get("cycle") == airac:
            return raw, rec["downloadUrl"]
    url, *_ = ofmx.resolve_ofmx_source(source, airac)
    raw, _ = ofmx.fetch(url)
    return raw, url


def run(out_dir: Path = OUT_DIR, config: Path = ofmx.CONFIG, vfr_meta: Path = VFR_META) -> int:
    cfg = json.loads(Path(config).read_text(encoding="utf-8"))
    airac = ofmx.current_airac() if cfg.get("airac") == "auto" else str(cfg.get("airac"))
    effective, expiry = airac_window(airac)
    recorded = {}
    if Path(vfr_meta).is_file():
        recorded = {s["region"]: s for s in json.loads(Path(vfr_meta).read_text(encoding="utf-8")).get("sources", [])}
    elements, sources_meta, errors = [], [], []
    for source in cfg.get("regions", []):
        ofmx.validate_source(source)
        try:
            raw, url = package_bytes(source, recorded, airac)
            found = parse_navaids(ofmx.xml_from_zip(raw, source), source["region"])
        except Exception as exc:  # noqa: BLE001  keep the other regions, report the failure
            errors.append(f"{source['region']}: {exc}")
            continue
        elements.extend(found)
        sources_meta.append({"region": source["region"], "regionName": source.get("regionName", ""), "downloadUrl": url,
                             "packageSha256": hashlib.sha256(raw).hexdigest(), "elements": len(found)})
    rows = merge(elements, effective, airac)
    meta_path = out_dir / "meta.json"
    previous = None
    if meta_path.is_file():
        previous = json.loads(meta_path.read_text(encoding="utf-8")).get("files", {}).get("navaids.csv", {}).get("recordCount")
    if len(rows) < MIN_NAVAIDS:
        raise SystemExit(f"only {len(rows)} OFMA navaids (minimum {MIN_NAVAIDS}); errors: {errors}")
    if previous and len(rows) < previous * (1 - MAX_DROP):
        raise SystemExit(f"{len(rows)} OFMA navaids vs {previous} published; refusing a sudden drop; errors: {errors}")
    buf = io.StringIO(newline="")
    w = csv.DictWriter(buf, fieldnames=nasr.NAVAID_COLUMNS, lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    data = buf.getvalue().encode("utf-8")
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "navaids.csv").write_bytes(data)
    by_type, by_country = {}, {}
    for r in rows:
        by_type[r["type"]] = by_type.get(r["type"], 0) + 1
        by_country[r["country_code"] or "??"] = by_country.get(r["country_code"] or "??", 0) + 1
    meta = {
        "generatedAtUtc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "airac": airac, "effectiveDate": effective, "expiryDate": expiry, "graceDays": GRACE_DAYS,
        "license": LICENSE, "licenseUrl": LICENSE_URL, "licenseStatus": "commercial_use_permitted_subject_to_OFMA_GUL",
        "commercialUseAllowed": True, "attribution": ATTRIBUTION,
        "licenseNotes": ("GUL 3.1 explicitly permits commercial use, extraction, derivative databases and distribution. "
                         "Conditions: attribution (4.2); alterations communicated to OFMA within 15 days (4.3); if app "
                         "users can alter OFMA data, give them a direct way to contribute it (4.4); recipients get the "
                         "same licence, no sub-licensing, no added restrictions (4.5). Not a primary navigation source."),
        "transformations": ["co-located VOR+DME/TACAN and NDB+DME merged into one row",
                            "duplicates across regional packages removed", "test VORs (VOT) dropped",
                            "runway (ILS) DMEs dropped",
                            "elevation converted to feet; coordinates to decimal degrees"],
        "files": {"navaids.csv": {"recordCount": len(rows), "sha256": hashlib.sha256(data).hexdigest(),
                                  "sizeBytes": len(data)}},
        "countsByType": dict(sorted(by_type.items())), "countsByCountry": dict(sorted(by_country.items())),
        "sources": sources_meta, "errors": errors,
    }
    meta_path.write_text(json.dumps(meta, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: meta[k] for k in ("airac", "effectiveDate", "expiryDate", "countsByType", "countsByCountry", "errors")},
                     indent=1))
    return 0


def main(argv=None) -> int:
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    return run()


if __name__ == "__main__":
    sys.exit(main())
