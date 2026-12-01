#!/usr/bin/env python3
"""Register the SIA overseas ENR datasets (verified-commercial tier, SIA Licence Ouverte).

  sia_overseas_fixes, sia_overseas_navaids, sia_overseas_airway_segments  (navigation/sia_overseas/*.csv)
  sia_overseas_airspace                                                   (airspace/sia_overseas/index.json + packs)
Each is ``available`` only inside the current SIA issue window; missing files unregister the dataset.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
sys.path.insert(0, str(ROOT / "scripts"))
import fetch_faa_nasr_ifr as nasr  # noqa: E402
import register_sia_france_manifest as fr  # noqa: E402

NAV_DIR = ROOT / "navigation" / "sia_overseas"
AIRSPACE_INDEX = ROOT / "airspace" / "sia_overseas" / "index.json"
MANIFEST = ROOT / "navigation_manifest.json"
REGIONS_TEXT = ("French overseas AIPs: Polynesie francaise (PAC-P), Nouvelle-Caledonie and Wallis-et-Futuna (PAC-N), "
                "Antilles, Guyane and Saint-Pierre-et-Miquelon (CAR-SAM-NAM), Reunion and Mayotte (RUN)")
NAV_DATASETS = (
    ("sia_overseas_fixes", "fixes.csv", nasr.FIX_COLUMNS, "siaOverseasFixes", "significant points (ENR 4.4)"),
    ("sia_overseas_navaids", "navaids.csv", nasr.NAVAID_COLUMNS, "siaOverseasNavaids", "radio navigation aids (ENR 4.1)"),
    ("sia_overseas_airway_segments", "airway_segments.csv", nasr.SEGMENT_COLUMNS, "siaOverseasAirwaySegments",
     "ATS route segments (ENR 3.2)"),
)


def register(today: date | None = None, nav_dir: Path = NAV_DIR, airspace_index: Path = AIRSPACE_INDEX,
             manifest_path: Path = MANIFEST) -> list[dict]:
    today = today or datetime.now(timezone.utc).date()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    datasets = manifest.setdefault("datasets", [])
    stats = manifest.setdefault("statistics", {})
    caps = manifest.setdefault("capabilities", {})
    registered: list[dict] = []
    meta_path = nav_dir / "meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else None
    for dataset_id, filename, columns, key, what in NAV_DATASETS:
        path = nav_dir / filename
        if meta is None or not path.is_file() or filename not in meta.get("files", {}):
            fr._drop(manifest, dataset_id, key)
            continue
        raw = path.read_bytes()
        reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""))
        if reader.fieldnames != columns:
            raise ValueError(f"{filename}: unexpected header {reader.fieldnames}")
        rows = list(reader)
        declared = meta["files"][filename]
        if declared["sha256"] != hashlib.sha256(raw).hexdigest() or declared["recordCount"] != len(rows) or not rows:
            raise ValueError(f"{filename}: does not match meta.json")
        for r in rows:
            for lat, lon in (("latitude", "longitude"), ("from_latitude", "from_longitude"), ("to_latitude", "to_longitude")):
                if lat in r and not (-90 <= float(r[lat]) <= 90 and -180 <= float(r[lon]) <= 180):
                    raise ValueError(f"{filename}: invalid coordinate {r}")
        in_cycle = date.fromisoformat(meta["effectiveDate"]) <= today <= date.fromisoformat(meta["expiryDate"])
        entry = {"id": dataset_id, "recordCount": len(rows),
                 **fr._common(meta, in_cycle, f"navigation/sia_overseas/{filename}", raw)}
        entry["coverage"] = f"{REGIONS_TEXT}: {what}"
        entry["sourceProvider"] = "SIA / DGAC (France, overseas AIPs)"
        entry["alterations"] = meta.get("alterations", "")
        entry["regions"] = [{k: r[k] for k in ("region", "folderDate", "amendment")} for r in meta.get("regions", [])]
        fr._put(datasets, entry)
        stats[key] = len(rows)
        caps[key] = in_cycle
        registered.append(entry)

    if airspace_index.is_file():
        raw = airspace_index.read_bytes()
        index = json.loads(raw)
        count = sum(r["featureCount"] for r in index["regions"])
        for region in index["regions"]:
            pack = (airspace_index.parent / region["file"]).read_bytes()
            if hashlib.sha256(pack).hexdigest() != region["sha256"]:
                raise ValueError(f"{region['file']}: does not match index.json")
        in_cycle = date.fromisoformat(index["effectiveDate"]) <= today <= date.fromisoformat(index["expiryDate"])
        entry = {"id": "sia_overseas_airspace", "recordCount": count, "regionCount": len(index["regions"]),
                 "regionBytes": sum(r["sizeBytes"] for r in index["regions"]),
                 **fr._common({"sourceUrl": "https://www.sia.aviation-civile.gouv.fr/produits-numeriques-en-libre-disposition/eaip.html",
                               "effectiveDate": index["effectiveDate"], "expiryDate": index["expiryDate"],
                               "license": index["license"], "licenseStatus": "verified_commercial_open_licence",
                               "attribution": index["attribution"]}, in_cycle, "airspace/sia_overseas/index.json", raw)}
        entry["coverage"] = f"{REGIONS_TEXT}: CTA/TMA/CTR and P/R/D zones (ENR 2.1, 2.2, 5.1); polygons only"
        entry["sourceProvider"] = "SIA / DGAC (France, overseas AIPs)"
        entry["alterations"] = index["alterations"]
        fr._put(datasets, entry)
        stats["siaOverseasAirspaces"] = count
        caps["siaOverseasAirspace"] = in_cycle
        registered.append(entry)
    else:
        fr._drop(manifest, "sia_overseas_airspace", "siaOverseasAirspace")
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    for e in registered:
        print(f"Registered {e['id']}: {e['recordCount']} records, available={e['available']}")
    if not registered:
        print("SIA overseas data absent: nothing registered")
    return registered


if __name__ == "__main__":
    register()
