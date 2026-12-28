#!/usr/bin/env python3
"""Register the South Korea (MOLIT) snapshot datasets in navigation_manifest.json; unregister them if the files are gone."""
from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / "navigation" / "korea_molit"
MANIFEST = ROOT / "navigation_manifest.json"
RAW_MAIN = "https://raw.githubusercontent.com/julienvergouts-code/flighttempo-data/main/"
DATASETS = (("korea_molit_fixes", "fixes.csv", "koreaFixes", "fixes"),
            ("korea_molit_navaids", "navaids.csv", "koreaNavaids", "radio navigation aids"),
            ("korea_molit_airway_segments", "airway_segments.csv", "koreaAirwaySegments", "route segments"))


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
        in_cycle = date.fromisoformat(meta["snapshotDate"]) <= today
        relative = f"navigation/korea_molit/{name}"
        entry = {"id": dataset_id, "path": relative, "available": in_cycle,
                 "recordCount": meta["files"][name]["recordCount"], "sizeBytes": len(raw),
                 "sha256": meta["files"][name]["sha256"], "coverage": f"South Korea, yearly snapshot (not current AIRAC): {what}",
                 "sourceProvider": meta["provider"], "sourceUrl": meta["sourceUrl"],
                 "sourceTag": f"KR_MOLIT_{meta['snapshotDate']}", "license": meta["license"],
                 "licenseStatus": meta["licenseStatus"],
                 "commercialUseAllowed": True, "attribution": meta["attribution"],
                 "dataCycle": meta["snapshotDate"], "effectiveDate": meta["snapshotDate"], "provenanceVerification": "source_snapshot",
                 "downloadPurpose": "reference_only", "operationallyAvailable": False,
                 "status": "present_reference_dataset" if in_cycle else "not_published_source_cycle_not_yet_effective"}
        if in_cycle:
            entry["downloadUrl"] = RAW_MAIN + relative
        datasets.append(entry)
        manifest["capabilities"][flag] = in_cycle
        manifest.setdefault("statistics", {})[flag] = entry["recordCount"]
    manifest["datasets"] = datasets
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    register()
