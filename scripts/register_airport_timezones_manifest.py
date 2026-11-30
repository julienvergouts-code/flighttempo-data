#!/usr/bin/env python3
"""Register the airport time-zone table (airportsdata, MIT) in navigation_manifest.json."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "navigation_manifest.json"
PATH = "navigation/airports/airport_timezones.csv"
META = ROOT / "navigation/airports/airport_timezones_meta.json"
RAW_MAIN = "https://raw.githubusercontent.com/julienvergouts-code/flighttempo-data/main/"
ATTRIBUTION = ("Airport time zones: airportsdata, Copyright (c) 2020- Mike Borsetti; includes data from "
               "mwgg/Airports, Copyright (c) 2014 mwgg. MIT License, notice in LICENSES/airportsdata-MIT.txt.")


def entry(meta: dict) -> dict:
    return {
        "id": "airport_timezones",
        "path": PATH,
        "downloadUrl": RAW_MAIN + PATH,
        "available": True,
        "recordCount": meta["recordCount"],
        "sizeBytes": meta["sizeBytes"],
        "sha256": meta["sha256"],
        "sourceProvider": "airportsdata (Mike Borsetti), fork of mwgg/Airports",
        "sourceUrl": meta.get("sourceUrl", "https://github.com/mborsetti/airportsdata"),
        "sourceVersion": meta.get("sourceVersion", ""),
        "coverage": "About 28,000 airports worldwide with their IANA time zone (tz database name)",
        "fields": ["icao", "iata", "lid", "name", "city", "subdivision", "country", "latitude",
                   "longitude", "elevationFt", "timeZone"],
        "license": "MIT",
        "licenseUrl": "https://github.com/mborsetti/airportsdata/blob/main/LICENSE",
        "licenseStatus": "verified_open_license_commercial_reuse",
        "commercialUseAllowed": True,
        "attribution": ATTRIBUTION,
        "licenseNoticePath": "LICENSES/airportsdata-MIT.txt",
        "licenseNoticeUrl": RAW_MAIN + "LICENSES/airportsdata-MIT.txt",
        "dataCycle": "weekly_snapshot",
        "effectiveDate": "",
        "expiryDate": "",
        "provenanceVerification": "package_license_file",
        "operationallyAvailable": False,
        "usageNote": ("Look the zone up by ICAO code and convert with the platform time-zone library "
                      "(java.time ZoneId), which applies daylight saving. Never store fixed UTC offsets."),
    }


def register(manifest_path: Path = MANIFEST, meta_path: Path = META) -> bool:
    if not meta_path.is_file():
        print("airport_timezones: no meta file yet, nothing to register")
        return False
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    datasets = manifest.setdefault("datasets", [])
    new = entry(meta)
    for i, d in enumerate(datasets):
        if d.get("id") == new["id"]:
            datasets[i] = new
            break
    else:
        datasets.append(new)
    manifest.setdefault("capabilities", {})["airportTimeZones"] = True
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"airport_timezones: {meta['recordCount']} airports registered")
    return True


if __name__ == "__main__":
    register()
