#!/usr/bin/env python3
"""Fixes, navaids, ATS routes and airspace from the SIA overseas eAIPs.

Same free SIA product ("ZIP eAIP complet", Licence Ouverte) and the same live licence check as the
metropolitan France import (scripts/import_sia_france_enr.py), whose page parsers are reused unchanged.

Regions and where their current folder is announced:
  CAR-SAM-NAM  Antilles (Guadeloupe, Martinique, Saint-Barthelemy, Saint-Martin), Guyane, Saint-Pierre-et-Miquelon
  PAC-N        Nouvelle-Caledonie, Wallis-et-Futuna
  PAC-P        Polynesie francaise
  RUN          Reunion, Mayotte, Iles Eparses
  <issue>/<REGION>/home.html  ->  init('<STATE>','YYYY','MM','DD','<amendment>')  ->  <REGION>/AIRAC-YYYY-MM-DD/

Outputs
  navigation/sia_overseas/{fixes,navaids,airway_segments}.csv (shared schemas) + meta.json
  airspace/sia_overseas/<REGION>.json.gz + index.json (same pack schema as airspace/sia)

Overseas AIPs change only when amended, but every 28-day SIA issue republishes them; the datasets therefore
carry the current issue's validity window and fail closed if this import stops running. Unnamed route points
(published as symbols on FIR boundaries) get their ICAO coordinate name, e.g. 1500S14831W.
"""
from __future__ import annotations

import gzip
import hashlib
import io
import json
import re
import sys
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))
import fetch_faa_nasr_ifr as nasr  # noqa: E402
import fetch_sia_eaip_procedure_data as sia  # noqa: E402
import import_sia_france_enr as enr  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
NAV_DIR = ROOT / "navigation" / "sia_overseas"
AIRSPACE_DIR = ROOT / "airspace" / "sia_overseas"
REGIONS = ("CAR-SAM-NAM", "PAC-N", "PAC-P", "RUN")
REGION_NAMES = {
    "CAR-SAM-NAM": "Antilles, Guyane, Saint-Pierre-et-Miquelon",
    "PAC-N": "Nouvelle-Caledonie, Wallis-et-Futuna",
    "PAC-P": "Polynesie francaise",
    "RUN": "Reunion, Mayotte, Iles Eparses",
}
INIT = re.compile(r"init\('([^']+)'\s*,\s*'(\d{4})'\s*,\s*'(\d{2})'\s*,\s*'(\d{2})'\s*,\s*'(\d+)'\)")
NAV_PAGES = ("FR-ENR-4.4-fr-FR.html", "FR-ENR-4.1-fr-FR.html", "FR-ENR-3.2-fr-FR.html")
MIN_COUNTS = {"fixes": 20, "navaids": 3, "airway_segments": 10, "airspace": 3}
MAX_DROP = 0.30
ATTRIBUTION = ("Source : SIA / DGAC, eAIP {regions}, Licence Ouverte. Donnees retraitees par FlightTempo "
               "(points sans nom renommes par leurs coordonnees, geometrie simplifiee). Edition SIA {cycle}.")
ALTERATIONS = enr.ALTERATIONS + " Unnamed route points (published as symbols) renamed with their ICAO coordinate name."


class OverseasError(Exception):
    pass


def territory(region: str, lat: float, lon: float) -> tuple[str, str]:
    """(ISO country code, ICAO region prefix) of a point in an overseas AIP."""
    if region == "PAC-P":
        return "PF", "NT"
    if region == "PAC-N":
        return ("WF", "NL") if (lon < -170 or lon > 179.5) else ("NC", "NW")
    if region == "RUN":
        return ("YT", "FM") if (lat > -14.0 and lon < 46.5) else ("RE", "FM")
    if 2.0 <= lat <= 6.5 and -55.5 <= lon <= -51.0:
        return "GF", "SO"
    if 46.0 <= lat <= 47.5 and -57.0 <= lon <= -55.5:
        return "PM", "LF"
    if 17.8 <= lat <= 18.0 and -63.0 <= lon <= -62.7:
        return "BL", "TF"
    if 18.0 < lat <= 18.2 and -63.2 <= lon <= -62.9:
        return "MF", "TF"
    if 14.3 <= lat <= 15.0 and -61.3 <= lon <= -60.7:
        return "MQ", "TF"
    return "GP", "TF"


def coordinate_name(lat: float, lon: float) -> str:
    """ICAO flight-plan coordinate designator, e.g. 1500S14831W (degrees and whole minutes)."""
    la, lo = round(abs(lat) * 60), round(abs(lon) * 60)
    return f"{la // 60:02d}{la % 60:02d}{'N' if lat >= 0 else 'S'}{lo // 60:03d}{lo % 60:02d}{'E' if lon >= 0 else 'W'}"


def named(ident: str) -> bool:
    return bool(re.fullmatch(r"[A-Z0-9]{2,7}", (ident or "").strip().upper()))


def region_folder(issue_root: str, region: str, getter) -> dict | None:
    home = getter(f"{issue_root}/{region}/home.html")
    m = INIT.search(home or "")
    if not m:
        return None
    state, y, mo, d, amendment = m.groups()
    return {"region": region, "state": state, "folderDate": f"{y}-{mo}-{d}", "amendment": int(amendment),
            "base": f"{issue_root}/{region}/AIRAC-{y}-{mo}-{d}"}


def localise(region: str, folder_date: str, tables: dict[str, list[dict]]) -> dict[str, list[dict]]:
    src = f"SIA_eAIP_{region}_{folder_date}"
    out: dict[str, list[dict]] = {}
    fixes = []
    for r in tables.get("fixes", []):
        if not named(r["ident"]):
            continue
        country, prefix = territory(region, float(r["latitude"]), float(r["longitude"]))
        fixes.append({**r, "state_code": country, "icao_region_code": prefix, "source": src,
                      "cycle_effective": folder_date})
    out["fixes"] = fixes
    navaids = []
    for r in tables.get("navaids", []):
        country, _ = territory(region, float(r["latitude"]), float(r["longitude"]))
        navaids.append({**r, "state_code": country, "country_code": country, "source": src,
                        "cycle_effective": folder_date})
    out["navaids"] = navaids
    segments = []
    for s in tables.get("airway_segments", []):
        s = {**s, "airway_location": region, "source": src, "cycle_effective": folder_date}
        for end in ("from", "to"):
            if not named(s[f"{end}_ident"]):
                s[f"{end}_ident"] = coordinate_name(float(s[f"{end}_latitude"]), float(s[f"{end}_longitude"]))
                s[f"{end}_kind"] = "coordinate"
        segments.append(s)
    out["airway_segments"] = segments
    return out


def pack(region: str, features: list[dict], issue: dict) -> bytes:
    body = {"schema": 1, "region": region, "source": f"SIA eAIP {region}", "license": "SIA Licence Ouverte",
            "licenseUrl": sia.OPEN_LICENSE_URL, "attribution": ATTRIBUTION.format(regions=region, cycle=issue["cycle"]),
            "usage": "commercial_allowed_with_attribution", "alterations": ALTERATIONS,
            "effectiveDate": issue["effectiveDate"], "expiryDate": issue["expiryDate"], "features": features}
    raw = json.dumps(body, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0, compresslevel=9) as gz:
        gz.write(raw)
    return buf.getvalue()


def previous_counts(meta_path: Path) -> dict:
    try:
        return json.loads(meta_path.read_text(encoding="utf-8")).get("regionCounts", {})
    except (OSError, ValueError):
        return {}


def check(region: str, kind: str, count: int, previous: dict) -> None:
    if count < MIN_COUNTS[kind]:
        raise OverseasError(f"{region} {kind}: only {count} (minimum {MIN_COUNTS[kind]}); page layout may have changed")
    prev = previous.get(region, {}).get(kind)
    if prev and prev >= 20 and count < prev * (1 - MAX_DROP):
        raise OverseasError(f"{region} {kind}: {count} vs {prev} published; refusing a sudden drop")


def run(nav_dir: Path = NAV_DIR, airspace_dir: Path = AIRSPACE_DIR, getter=enr.http_get,
        today: date | None = None) -> int:
    catalog = getter(sia.CATALOG_URL)
    if catalog is None:
        print("SIA catalogue not reachable: skipped cleanly, nothing published")
        return 0
    ex = sia.TextExtractor()
    ex.feed(catalog)
    issue = sia.select_current_issue(sia.parse_catalog_issues(ex.text), today)
    lic = getter(sia.OPEN_LICENSE_URL)
    if lic is None:
        print("SIA licence page not reachable: skipped cleanly, nothing published")
        return 0
    lx = sia.TextExtractor()
    lx.feed(lic)
    verification = sia.verify_sia_commercial_reuse(ex.text, lx.text, issue)  # raises if no longer commercial-safe
    issue_root = sia.issue_base_url(issue).rsplit("/FRANCE/", 1)[0]
    meta_path = nav_dir / "meta.json"
    previous = previous_counts(meta_path)
    tables: dict[str, list[dict]] = {"fixes": [], "navaids": [], "airway_segments": []}
    packs, regions_meta, region_counts = {}, [], {}
    for region in REGIONS:
        folder = region_folder(issue_root, region, getter)
        if folder is None:
            raise OverseasError(f"{region}: current folder not announced in home.html")
        pages = {}
        for page in NAV_PAGES + tuple(p for p, _ in enr.AIRSPACE_PAGES):
            text = getter(f"{folder['base']}/html/eAIP/{page}")
            if text is not None:
                pages[page] = text
        local = localise(region, folder["folderDate"], enr.build_tables(pages, folder["folderDate"]))
        features, stats = enr.build_airspace(pages)
        for f in features:
            f["id"] = f"{region}:{f['id']}"
        counts = {k: len(v) for k, v in local.items()} | {"airspace": len(features)}
        for kind, count in counts.items():
            check(region, kind, count, previous)
        for kind, rows in local.items():
            tables[kind].extend(rows)
        packs[region] = (pack(region, features, issue), features)
        region_counts[region] = counts
        regions_meta.append({**{k: folder[k] for k in ("region", "state", "folderDate", "amendment")},
                             "name": REGION_NAMES[region], "sourceUrl": f"{folder['base']}/html/eAIP/",
                             "counts": counts, "airspaceParseStats": stats})
        print(f"{region}: folder {folder['folderDate']} (AMDT {folder['amendment']}): {counts}")

    files_meta = {}
    for kind, (filename, columns) in {"fixes": ("fixes.csv", nasr.FIX_COLUMNS),
                                      "navaids": ("navaids.csv", nasr.NAVAID_COLUMNS),
                                      "airway_segments": ("airway_segments.csv", nasr.SEGMENT_COLUMNS)}.items():
        rows = sorted(tables[kind], key=lambda r: (r.get("source", ""), r.get("ident", r.get("airway_id", "")),
                                                   str(r.get("segment_seq", ""))))
        data = enr.csv_bytes(columns, rows)
        enr.atomic_write(nav_dir / filename, data)
        files_meta[filename] = {"recordCount": len(rows), "sha256": hashlib.sha256(data).hexdigest(), "sizeBytes": len(data)}
    regions_list = ", ".join(REGIONS)
    meta = {"source": f"SIA eAIP overseas ENR ({regions_list})", "provider": "SIA / DGAC",
            "sourceUrl": f"{issue_root}/", "license": "SIA Licence Ouverte (commercial reuse with attribution)",
            "licenseStatus": "verified_commercial_open_licence", "licenseVerification": verification,
            "attribution": ATTRIBUTION.format(regions=regions_list, cycle=issue["cycle"]), "alterations": ALTERATIONS,
            "cycle": issue["cycle"], "effectiveDate": issue["effectiveDate"], "expiryDate": issue["expiryDate"],
            "validityNote": ("Overseas AIPs change only when amended; each SIA issue republishes them. The window is the "
                             "current SIA issue's, so the data fails closed if this import stops running."),
            "generatedAtUtc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "regions": regions_meta, "regionCounts": region_counts, "files": files_meta}
    enr.atomic_write(meta_path, (json.dumps(meta, indent=1, ensure_ascii=False) + "\n").encode("utf-8"))

    index_regions = []
    for region, (data, features) in packs.items():
        enr.atomic_write(airspace_dir / f"{region}.json.gz", data)
        index_regions.append({"region": region, "file": f"{region}.json.gz", "featureCount": len(features),
                              "sizeBytes": len(data), "sha256": hashlib.sha256(data).hexdigest(),
                              "types": dict(Counter(f["type"] for f in features))})
    index = {"schema": 1, "format": "FlightTempo SIA overseas airspace packs", "provider": "SIA / DGAC",
             "license": "SIA Licence Ouverte", "licenseUrl": sia.OPEN_LICENSE_URL,
             "attribution": ATTRIBUTION.format(regions=regions_list, cycle=issue["cycle"]), "commercialUseAllowed": True,
             "alterations": ALTERATIONS, "effectiveDate": issue["effectiveDate"], "expiryDate": issue["expiryDate"],
             "operationalUse": False, "regions": index_regions}
    enr.atomic_write(airspace_dir / "index.json", (json.dumps(index, indent=1, ensure_ascii=False) + "\n").encode("utf-8"))
    print(json.dumps({k: v["recordCount"] for k, v in files_meta.items()} |
                     {"airspace": sum(r["featureCount"] for r in index_regions)}))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(run())
    except OverseasError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
