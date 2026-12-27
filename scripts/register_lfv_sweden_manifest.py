#!/usr/bin/env python3
"""Register the LFV Sweden datasets in navigation_manifest.json; unregister them if the files are gone."""
from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / "navigation" / "lfv_sweden"
MANIFEST = ROOT / "navigation_manifest.json"
RAW_MAIN = "https://raw.githubusercontent.com/julienvergouts-code/flighttempo-data/main/"
DATASETS = (("lfv_sweden_fixes", "fixes.csv", "lfvSwedenFixes", "waypoints, designated and VFR holding points"),
            ("lfv_sweden_navaids", "navaids.csv", "lfvSwedenNavaids", "radio navigation aids"),
            ("lfv_sweden_airway_segments", "airway_segments.csv", "lfvSwedenAirwaySegments", "RNAV route segments"))


def register(today: date | None = None, nav_dir: Path = DIR, manifest_path: Path = MANIFEST) -> None:
    today = today or datetime.now(timezone.utc).date()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    datasets = [d for d in manifest.get("datasets", []) if d.get("id") not in {d[0] for d in DATASETS}]
    meta_path = nav_dir / "meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else None
    for dataset_id, name, flag, what in DATASETS:
        manifest.setdefault("capabilities", {})[flag] = False
        if meta is None:
            continue
        raw = (nav_dir / name).read_bytes()
        if hashlib.sha256(raw).hexdigest() != meta["files"][name]["sha256"]:
            raise ValueError(f"{name}: does not match meta.json")
        in_cycle = date.fromisoformat(meta["effectiveDate"]) <= today <= date.fromisoformat(meta["expiryDate"])
        relative = f"navigation/lfv_sweden/{name}"
        entry = {"id": dataset_id, "path": relative, "available": in_cycle,
                 "recordCount": meta["files"][name]["recordCount"], "sizeBytes": len(raw),
                 "sha256": meta["files"][name]["sha256"], "coverage": f"Sweden (LFV AIP): {what}",
                 "sourceProvider": meta["provider"], "sourceUrl": meta["sourceUrl"],
                 "sourceTag": f"LFV_DAIM_{meta['effectiveDate']}", "license": meta["license"],
                 "licenseUrl": meta["licenseUrl"], "licenseStatus": meta["licenseStatus"],
                 "commercialUseAllowed": True, "attribution": meta["attribution"],
                 "dataCycle": meta["effectiveDate"], "effectiveDate": meta["effectiveDate"],
                 "expiryDate": meta["expiryDate"], "provenanceVerification": "source_snapshot",
                 "downloadPurpose": "reference_only", "operationallyAvailable": False,
                 "status": "present_reference_dataset" if in_cycle else "not_published_source_cycle_expired"}
        if in_cycle:
            entry["downloadUrl"] = RAW_MAIN + relative
        datasets.append(entry)
        manifest["capabilities"][flag] = in_cycle
        manifest.setdefault("statistics", {})[flag] = entry["recordCount"]
    manifest["datasets"] = datasets
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    register()
