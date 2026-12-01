#!/usr/bin/env python3
"""Register OFMA navaids (navigation/ofma/navaids.csv) in navigation_manifest.json (commercial tier, OFMA GUL)."""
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
import fetch_faa_nasr_ifr as nasr  # noqa: E402

NAV_DIR = ROOT / "navigation" / "ofma"
MANIFEST = ROOT / "navigation_manifest.json"
RAW_MAIN = "https://raw.githubusercontent.com/julienvergouts-code/flighttempo-data/main/"
DATASET_ID, CAP = "ofma_navaids", "ofmaNavaids"


def register(today: date | None = None, nav_dir: Path = NAV_DIR, manifest_path: Path = MANIFEST) -> dict | None:
    today = today or datetime.now(timezone.utc).date()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    datasets = manifest.setdefault("datasets", [])
    path, meta_path = nav_dir / "navaids.csv", nav_dir / "meta.json"
    if not path.is_file() or not meta_path.is_file():
        manifest["datasets"] = [d for d in datasets if d.get("id") != DATASET_ID]
        manifest.setdefault("capabilities", {})[CAP] = False
        manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print("ofma_navaids: no data, unregistered")
        return None
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    raw = path.read_bytes()
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8"), newline=""))
    if reader.fieldnames != nasr.NAVAID_COLUMNS:
        raise ValueError(f"navaids.csv: unexpected header {reader.fieldnames}")
    rows = list(reader)
    declared = meta["files"]["navaids.csv"]
    if declared["sha256"] != hashlib.sha256(raw).hexdigest() or declared["recordCount"] != len(rows):
        raise ValueError("navaids.csv does not match meta.json")
    in_cycle = date.fromisoformat(meta["effectiveDate"]) <= today <= date.fromisoformat(meta["expiryDate"])
    rel = "navigation/ofma/navaids.csv"
    entry = {
        "id": DATASET_ID, "path": rel, "available": in_cycle, "recordCount": len(rows),
        "sizeBytes": len(raw), "sha256": declared["sha256"],
        "sourceProvider": "OpenFlightMaps Association (OFMA)", "sourceUrl": "https://www.openflightmaps.org",
        "coverage": "VOR, DME, NDB and TACAN in the OFMA regions (much of Europe, plus South Africa and Namibia), incl. "
                    "neighbouring navaids published in each regional package",
        "license": meta["license"], "licenseUrl": meta["licenseUrl"], "licenseStatus": meta["licenseStatus"],
        "commercialUseAllowed": True, "attribution": meta["attribution"], "licenseNotes": meta["licenseNotes"],
        "alterations": meta["transformations"],
        "dataCycle": meta["airac"], "effectiveDate": meta["effectiveDate"], "expiryDate": meta["expiryDate"],
        "provenanceVerification": "source_snapshot", "downloadPurpose": "reference_only",
        "operationallyAvailable": False,
        "status": "present_reference_dataset" if in_cycle else "not_published_source_cycle_expired",
    }
    if in_cycle:
        entry["downloadUrl"] = RAW_MAIN + rel
    for i, d in enumerate(datasets):
        if d.get("id") == DATASET_ID:
            datasets[i] = entry
            break
    else:
        datasets.append(entry)
    manifest.setdefault("capabilities", {})[CAP] = in_cycle
    manifest.setdefault("statistics", {})[CAP] = len(rows)
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"ofma_navaids: {len(rows)} navaids registered (AIRAC {meta['airac']}, available={in_cycle})")
    return entry


if __name__ == "__main__":
    register()
