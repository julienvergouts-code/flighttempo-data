#!/usr/bin/env python3
"""Register the transition altitude table (data/transition_altitudes.json) in navigation_manifest.json."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "navigation_manifest.json"
PATH = "data/transition_altitudes.json"
RAW_MAIN = "https://raw.githubusercontent.com/julienvergouts-code/flighttempo-data/main/"
DATASET_ID = "transition_altitudes"


def entry(data_path: Path) -> dict:
    raw = data_path.read_bytes()
    data = json.loads(raw)
    return {
        "id": DATASET_ID,
        "path": PATH,
        "downloadUrl": RAW_MAIN + PATH,
        "available": True,
        "recordCount": len(data["countries"]),
        "sizeBytes": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "format": "JSON, one record per state or territory with per-aerodrome exceptions",
        "sourceProvider": "State AIPs (ENR 1.7, AD 2) and secondary references, compiled by hand",
        "sourceUrl": "https://github.com/julienvergouts-code/flighttempo-data/blob/main/docs/transition_altitudes.md",
        "coverage": "Transition altitude by state or territory, with per-aerodrome exceptions where it varies. Every row carries a status (confirmed_aip, listed_aip, reference, see_chart) and, where known, its source page and edition.",
        "statusCounts": data["statusCounts"],
        "license": "Facts compiled from state AIPs and secondary references; commercial reuse of the compiled table has not been reviewed",
        "licenseStatus": "state_aip_facts_personal_use_only",
        "commercialUseAllowed": False,
        "attribution": "Transition altitudes compiled from state AIPs and secondary references. Planning information only: verify on the chart.",
        "usageConditions": [
            "Planning only. Show the value with 'verify on chart', never as an operational altitude.",
            "Show the row status: only confirmed_aip rows were read on an official page.",
            "Personal-use tier: hide in any paid or public release until reuse of the compiled table is reviewed.",
        ],
        "dataCycle": "manual_updates",
        "effectiveDate": "",
        "expiryDate": "",
        "provenanceVerification": "partly_read_on_official_aip_pages",
        "operationallyAvailable": False,
        "downloadPurpose": "planning_awareness_only",
        "personalUseOnly": True,
        "usage": "personal",
        "usageScopeNote": "Switch off (usage scope) before any paid or public release.",
        "status": "personal_use_only",
    }


def register(manifest_path: Path = MANIFEST, data_path: Path = ROOT / PATH) -> bool:
    if not data_path.is_file():
        print("transition_altitudes: no data file, nothing to register")
        return False
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    datasets = manifest.setdefault("datasets", [])
    new = entry(data_path)
    for i, d in enumerate(datasets):
        if d.get("id") == DATASET_ID:
            datasets[i] = new
            break
    else:
        datasets.append(new)
    manifest.setdefault("capabilities", {})["transitionAltitudes"] = True
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"transition_altitudes: {new['recordCount']} rows registered")
    return True


if __name__ == "__main__":
    register()
