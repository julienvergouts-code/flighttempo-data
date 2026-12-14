#!/usr/bin/env python3
"""Register worldwide cloud cover (ECMWF IFS open data, CC BY 4.0) in navigation_manifest.json.

Total, low, medium and high cloud cover (share of sky covered at each grid point) change twice a day and live on the
rolling release "cloud-cover-latest"; the manifest points at a small descriptor in the repo, like the winds layer.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "navigation_manifest.json"
RAW_MAIN = "https://raw.githubusercontent.com/julienvergouts-code/flighttempo-data/main/"
RELEASE = "https://github.com/julienvergouts-code/flighttempo-data/releases/download/cloud-cover-latest/"
DATASET_ID, CAP, REL = "cloud_cover_ecmwf", "cloudCoverEcmwf", "weather/cloud_cover/cloud_cover_ecmwf.json"
ATTRIBUTION = ("Contains modified ECMWF open data (IFS), licensed under CC BY 4.0 "
               "(https://creativecommons.org/licenses/by/4.0/).")

DESCRIPTOR = {
    "id": DATASET_ID,
    "label": "Cloud cover worldwide, total/low/medium/high (ECMWF IFS)",
    "liveUrl": RELEASE + "meta.json",
    "fileBaseUrl": RELEASE,
    "format": "meta.json + one gzip uint8 file per forecast step (cloud_fNNN.bin.gz); layout in meta.encoding/grid",
    "refreshMinutes": 720,
    "maxAgeMinutes": 1800,
    "types": "0 total, 1 low, 2 medium, 3 high cover, each in percent (0 to 100) of the sky at the point",
    "steps": "0 to 48 h every 6 h from the run time",
    "rules": [
        "Download meta.json, then each file it lists; accept a file only if its sha256 matches; keep the last good set.",
        "Value at a point: bilinear between the 4 surrounding 1-degree grid points (wrap longitude).",
        "Between steps: linearly in time. Cover is a share of the sky, not a cloud layer with a height.",
        "Treat the data as stale when generatedAtUtc is older than maxAgeMinutes; never extrapolate past the last step.",
        "Show the attribution wherever the cloud cover is used.",
        "Planning only: not an approved meteorological source for flight operations.",
    ],
    "source": "ECMWF open data (IFS 0.25 deg, surface cloud cover fields)",
    "sourceUrl": "https://www.ecmwf.int/en/forecasts/datasets/open-data",
    "license": "CC BY 4.0 (ECMWF open data, with the ECMWF Terms of Use)",
    "licenseUrl": "https://creativecommons.org/licenses/by/4.0/",
    "termsUrl": "https://apps.ecmwf.int/datasets/licences/general",
    "attribution": ATTRIBUTION,
}


def register(manifest_path: Path = MANIFEST, root: Path = ROOT) -> dict:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    path = root / REL
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(DESCRIPTOR, indent=1) + "\n", encoding="utf-8")
    entry = {
        "id": DATASET_ID, "path": REL, "downloadUrl": RAW_MAIN + REL, "liveUrl": DESCRIPTOR["liveUrl"],
        "available": True, "liveData": True, "sizeBytes": path.stat().st_size,
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "format": "descriptor JSON pointing at live gridded cloud cover files",
        "sourceProvider": "ECMWF", "sourceUrl": DESCRIPTOR["sourceUrl"],
        "coverage": "Worldwide, 1-degree grid, total/low/medium/high cover, 0 to 48 h",
        "license": DESCRIPTOR["license"], "licenseUrl": DESCRIPTOR["licenseUrl"],
        "licenseStatus": "verified_open_license_commercial_reuse", "commercialUseAllowed": True,
        "attribution": ATTRIBUTION,
        "usageConditions": ["Credit ECMWF as in the attribution and say the data were modified (thinned, re-encoded).",
                            "Do not imply ECMWF endorsement.", "Planning only."],
        "dataCycle": "live_12_hours", "effectiveDate": "", "expiryDate": "",
        "provenanceVerification": "provider_open_licence_statement", "operationallyAvailable": False,
        "downloadPurpose": "planning_awareness_only",
    }
    datasets = manifest.setdefault("datasets", [])
    for i, d in enumerate(datasets):
        if d.get("id") == DATASET_ID:
            datasets[i] = entry
            break
    else:
        datasets.append(entry)
    manifest.setdefault("capabilities", {})[CAP] = True
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"registered {DATASET_ID}")
    return entry


if __name__ == "__main__":
    register()
