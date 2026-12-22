#!/usr/bin/env python3
"""Register worldwide winds/temperatures aloft (ECMWF open data, CC BY 4.0) in navigation_manifest.json.

The data change twice a day and live on the rolling release "winds-aloft-latest"; the manifest points at a small
descriptor in the repo, like the SIGMET layers.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "navigation_manifest.json"
RAW_MAIN = "https://raw.githubusercontent.com/julienvergouts-code/flighttempo-data/main/"
RELEASE = "https://github.com/julienvergouts-code/flighttempo-data/releases/download/winds-aloft-latest/"
DATASET_ID, CAP, REL = "winds_aloft_ecmwf", "windsAloftEcmwf", "weather/winds_aloft/winds_aloft_ecmwf.json"
ATTRIBUTION = ("Contains modified ECMWF open data (IFS), licensed under CC BY 4.0 "
               "(https://creativecommons.org/licenses/by/4.0/).")

DESCRIPTOR = {
    "id": DATASET_ID,
    "label": "Winds and temperatures aloft, worldwide (ECMWF IFS)",
    "liveUrl": RELEASE + "meta.json",
    "fileBaseUrl": RELEASE,
    "format": "meta.json + one gzip int8 file per forecast step (winds_fNNN.bin.gz); layout in meta.encoding/grid",
    "refreshMinutes": 720,
    "maxAgeMinutes": 1800,
    "levels": "850, 700, 600, 500, 400, 300, 250, 200, 150 hPa (about FL050, FL100, FL140, FL180, FL240, FL300, FL340, FL390, FL450)",
    "steps": "0 to 48 h every 6 h from the run time",
    "rules": [
        "Download meta.json, then each file it lists; accept a file only if its sha256 matches; keep the last good set.",
        "Value at a point: bilinear between the 4 surrounding 1-degree grid points (wrap longitude).",
        "Take the number and order of levels from meta.levels (lowest altitude first); do not hard-code them: FL140 was added on 2026-12-22.",
        "Between levels: interpolate linearly in isaPressureAltitudeFt; between steps: linearly in time.",
        "u, v are the wind TO east/north in units of 2 kt: speed = 2*hypot(u, v) kt, direction FROM = "
        "(270 - atan2(v, u) in degrees) mod 360.",
        "Treat the data as stale when generatedAtUtc is older than maxAgeMinutes; never extrapolate past the last step.",
        "Show the attribution wherever the winds are used.",
        "Planning only: not an approved meteorological source for flight operations.",
    ],
    "source": "ECMWF open data (IFS 0.25 deg, pressure levels)",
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
        "format": "descriptor JSON pointing at live gridded wind files",
        "sourceProvider": "ECMWF", "sourceUrl": DESCRIPTOR["sourceUrl"],
        "coverage": "Worldwide, 1-degree grid, FL050 to FL450, 0 to 48 h",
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
