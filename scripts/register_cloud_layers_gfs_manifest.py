#!/usr/bin/env python3
"""Register worldwide cloud bases, tops and vertical cloud profile (NOAA GFS, CC0) in navigation_manifest.json.

The data change four times a day and live on the rolling release "cloud-layers-gfs-latest"; the manifest points at a
small descriptor in the repo, like the winds and cloud cover layers.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "navigation_manifest.json"
RAW_MAIN = "https://raw.githubusercontent.com/julienvergouts-code/flighttempo-data/main/"
RELEASE = "https://github.com/julienvergouts-code/flighttempo-data/releases/download/cloud-layers-gfs-latest/"
DATASET_ID, CAP, REL = "cloud_layers_gfs", "cloudLayersGfs", "weather/cloud_layers/cloud_layers_gfs.json"
ATTRIBUTION = "Contains modified NOAA NCEP GFS data (CC0). Not endorsed by NOAA."

DESCRIPTOR = {
    "id": DATASET_ID,
    "label": "Cloud bases, tops and vertical profile, worldwide (NOAA GFS)",
    "liveUrl": RELEASE + "meta.json",
    "fileBaseUrl": RELEASE,
    "format": "meta.json + per step layers_fNNN.bin.gz (uint16 bases/tops/cover) and profile_fNNN.bin.gz (uint8 cover on 21 levels)",
    "refreshMinutes": 360,
    "maxAgeMinutes": 1800,
    "layers": "low/middle/high base and top, convective base and top (FL, ISA pressure altitude), ceiling (ft MSL), low/middle/high cover (%); 65535 = none",
    "profile": "cloud cover (%) on 21 pressure levels 1000-100 hPa, listed with their flight level in meta.profileLevels",
    "steps": "layers 6 to 48 h, profile 0 to 48 h, every 6 h from the run time",
    "rules": [
        "Download meta.json, then each file it lists; accept a file only if its sha256 matches; keep the last good set.",
        "Cover values (layer cover and profile): bilinear between the 4 surrounding 1-degree grid points (wrap longitude).",
        "Bases and tops: take the nearest grid point, do not average a base with a missing value; between steps use the nearer step.",
        "VSD slice: sample the profile along the route; a level with cover >= 50 % is drawn as cloud, 20-50 % as scattered.",
        "Label everything as a model estimate (GFS); METAR bases stay the only observed bases.",
        "Treat the data as stale when generatedAtUtc is older than maxAgeMinutes; never extrapolate past the last step.",
        "Show the attribution wherever the cloud data are used.",
        "Planning only: not an approved meteorological source for flight operations.",
    ],
    "source": "NOAA NCEP GFS 0.25 deg (pgrb2), via NOAA Open Data Dissemination on AWS",
    "sourceUrl": "https://registry.opendata.aws/noaa-gfs-bdp-pds/",
    "license": "CC0 1.0 (NOAA Open Data Dissemination)",
    "licenseUrl": "https://creativecommons.org/publicdomain/zero/1.0/",
    "termsUrl": "https://registry.opendata.aws/noaa-gfs-bdp-pds/",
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
        "format": "descriptor JSON pointing at live gridded cloud layer files",
        "sourceProvider": "NOAA NCEP", "sourceUrl": DESCRIPTOR["sourceUrl"],
        "coverage": "Worldwide, 1-degree grid, cloud bases/tops and 21-level cover profile, 0 to 48 h",
        "license": DESCRIPTOR["license"], "licenseUrl": DESCRIPTOR["licenseUrl"],
        "licenseStatus": "verified_open_license_commercial_reuse", "commercialUseAllowed": True,
        "attribution": ATTRIBUTION,
        "usageConditions": ["Do not state or imply endorsement by or affiliation with NOAA.",
                            "Do not present the data as original, unaltered NOAA data (they are thinned and re-encoded).",
                            "Planning only."],
        "dataCycle": "live_6_hours", "effectiveDate": "", "expiryDate": "",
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
