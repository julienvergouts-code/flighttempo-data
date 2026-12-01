#!/usr/bin/env python3
"""Register the EUROCONTROL FRA points descriptor (personal-use tier; the app downloads from eurocontrol.int)."""
from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "navigation_manifest.json"
REL = "navigation/eurocontrol/fra_points_source.json"
RAW_MAIN = "https://raw.githubusercontent.com/julienvergouts-code/flighttempo-data/main/"
DATASET_ID, CAP = "eurocontrol_fra_points", "eurocontrolFraPoints"


def register(today: date | None = None, root: Path = ROOT, manifest_path: Path = MANIFEST) -> dict | None:
    today = today or datetime.now(timezone.utc).date()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    datasets = manifest.setdefault("datasets", [])
    path = root / REL
    if not path.is_file():
        manifest["datasets"] = [d for d in datasets if d.get("id") != DATASET_ID]
        manifest.setdefault("capabilities", {})[CAP] = False
        manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print("eurocontrol_fra_points: no descriptor, unregistered")
        return None
    raw = path.read_bytes()
    desc = json.loads(raw)
    ecac = next(s for s in desc["sources"] if s["area"] == "ECAC")["current"]
    rows = int(ecac.get("rowCount") or 0)  # ECAC carries the coordinates; MUAC adds relevance for its own area
    rows_by_area = {s["area"]: (s["current"] or {}).get("rowCount", 0) for s in desc["sources"]}
    in_cycle = bool(desc.get("effectiveDate")) and \
        date.fromisoformat(desc["effectiveDate"]) <= today <= date.fromisoformat(desc["expiryDate"])
    entry = {
        "id": DATASET_ID, "path": REL, "available": in_cycle,
        "descriptorOnly": True, "accessMode": desc["accessMode"],
        "sizeBytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
        "sourceRowCount": rows, "sourceRowCountsByArea": rows_by_area, "sourceAirac": ecac.get("airac"),
        "sourceProvider": "EUROCONTROL", "sourceUrl": next(s for s in desc["sources"] if s["area"] == "ECAC")["publicationPage"],
        "coverage": "Free Route Airspace significant points (entry, exit, intermediate, arrival/departure connecting) "
                    "for the ECAC area and Maastricht UAC",
        "license": desc["license"], "licenseStatus": "eurocontrol_publication_personal_use_only",
        "commercialUseAllowed": False, "personalUseOnly": True, "usage": "personal",
        "usageScopeNote": "Test-phase layer. The app downloads the workbook itself; switch off before any paid or public release.",
        "attribution": desc["attribution"],
        "dataCycle": ecac.get("airac") or ecac.get("effectiveDate"),
        "effectiveDate": desc.get("effectiveDate") or "", "expiryDate": desc.get("expiryDate") or "",
        "provenanceVerification": "source_checksum_recorded_daily", "downloadPurpose": "planning_reference_only",
        "operationallyAvailable": False, "status": "personal_use_only",
    }
    if in_cycle:
        entry["downloadUrl"] = RAW_MAIN + REL
    for i, d in enumerate(datasets):
        if d.get("id") == DATASET_ID:
            datasets[i] = entry
            break
    else:
        datasets.append(entry)
    manifest.setdefault("capabilities", {})[CAP] = in_cycle
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"eurocontrol_fra_points: AIRAC {entry['sourceAirac']}, {rows} source rows, available={in_cycle}")
    return entry


if __name__ == "__main__":
    register()
