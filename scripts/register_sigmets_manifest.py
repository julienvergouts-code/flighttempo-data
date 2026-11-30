#!/usr/bin/env python3
"""Register the live SIGMET layers (NOAA/NWS AWC) in navigation_manifest.json.

The SIGMET files change every 30 minutes, so they live on the rolling GitHub release
``weather-hazards-latest`` instead of in git. The manifest points each dataset at a small descriptor
in the repo (path + checksum, like terrain_world's index), and the descriptor gives the live URL,
refresh interval, staleness limit, schema and licence.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "navigation_manifest.json"
RAW_MAIN = "https://raw.githubusercontent.com/julienvergouts-code/flighttempo-data/main/"
RELEASE = "https://github.com/julienvergouts-code/flighttempo-data/releases/download/weather-hazards-latest/"
AWC_DISCLAIMER = "https://www.weather.gov/disclaimer"

PROPERTIES = {
    "id": "issuer-series-validFrom", "source": "awc_airsigmet | awc_isigmet",
    "kind": "SIGMET | CONVECTIVE_SIGMET | AIRMET", "issuer": "ICAO code of the issuing watch office",
    "series": "SIGMET series/number", "firId": "FIR ICAO code (international only)", "firName": "FIR name",
    "hazard": "TS | TURB | ICE | VA | TC | MTW | DS | SS | RDOACT | IFR | MTN_OBSC | other raw code",
    "hazardRaw": "hazard as published", "qualifier": "e.g. SEV, EMBD, OBSC, FRQ (international)",
    "severity": "US numeric severity when given", "baseFt": "lower limit, feet MSL (null = surface or not given)",
    "topFt": "upper limit, feet MSL (null = not given)", "validFrom": "ISO 8601 UTC", "validTo": "ISO 8601 UTC",
    "movementDirDeg": "US: degrees", "movementDir": "international: compass text",
    "movementKt": "knots", "change": "NC | WKN | INTSF (international)", "raw": "full SIGMET text",
    "lonUnwrapped": "true when longitudes run past +/-180 (date-line crossing kept continuous)",
}

SPECS = {
    "sigmets_us": {
        "file": "sigmets_us.geojson",
        "label": "SIGMETs issued by US meteorological watch offices",
        "coverage": ("Contiguous US convective and non-convective SIGMETs, Alaska and Hawaii, and the US-run oceanic "
                     "FIRs (New York, Miami, Houston, Oakland, Anchorage Oceanic)."),
        "license": "Public domain (NOAA/NWS information)",
        "licenseUrl": AWC_DISCLAIMER,
        "licenseStatus": "public_domain",
        "commercialUseAllowed": True,
        "attribution": "Source: NOAA/NWS Aviation Weather Center (aviationweather.gov).",
        "usageConditions": [
            "Do not imply NOAA/NWS endorsement or use the NWS name or logo as branding.",
            "Do not present modified SIGMETs as official government information.",
            "Show each SIGMET's validity time.",
        ],
        "extra": {},
    },
    "sigmets_international": {
        "file": "sigmets_international.geojson",
        "label": "SIGMETs issued by other states' meteorological watch offices",
        "coverage": "Worldwide SIGMETs (thunderstorms, turbulence, icing, volcanic ash, tropical cyclones ...) "
                    "outside the US-issued set, as relayed by the NOAA/NWS Aviation Weather Center.",
        "license": ("Issued by national meteorological watch offices under ICAO Annex 3 and relayed openly by NOAA/NWS "
                    "AWC; the issuing states do not state reuse terms for commercial products"),
        "licenseUrl": AWC_DISCLAIMER,
        "licenseStatus": "opmet_foreign_issuers_personal_use_only",
        "commercialUseAllowed": False,
        "attribution": "Source: national meteorological watch offices, via NOAA/NWS Aviation Weather Center.",
        "usageConditions": [
            "Personal-use tier: hide in any paid or public release until commercial reuse is confirmed.",
            "Show each SIGMET's validity time and issuing office.",
        ],
        "extra": {
            "personalUseOnly": True,
            "usage": "personal",
            "usageScopeNote": "Test-phase layer. Switch off (usage scope) before any paid or public release.",
            "status": "personal_use_only",
        },
    },
}


def descriptor(dataset_id: str, spec: dict) -> dict:
    return {
        "id": dataset_id,
        "label": spec["label"],
        "liveUrl": RELEASE + spec["file"],
        "metaUrl": RELEASE + "sigmets_meta.json",
        "format": "GeoJSON FeatureCollection (RFC 7946 geometry; Polygon, MultiPolygon, LineString, Point or null)",
        "refreshMinutes": 30,
        "maxAgeMinutes": 90,
        "rules": [
            "Download liveUrl when online; keep the last good copy for offline use.",
            "Hide any feature whose validTo is in the past.",
            "Treat the whole file as stale when generatedAtUtc is older than maxAgeMinutes.",
            "Features with null geometry apply to the whole FIR named in firId/firName.",
        ],
        "properties": PROPERTIES,
        "source": "NOAA/NWS Aviation Weather Center data API",
        "sourceUrl": "https://aviationweather.gov/data/api/",
        "coverage": spec["coverage"],
        "license": spec["license"],
        "licenseUrl": spec["licenseUrl"],
        "attribution": spec["attribution"],
        "usageConditions": spec["usageConditions"],
    }


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def register(manifest_path: Path = MANIFEST, root: Path = ROOT) -> None:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    datasets = manifest.setdefault("datasets", [])
    for dataset_id, spec in SPECS.items():
        rel = f"weather/sigmets/{dataset_id}.json"
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(descriptor(dataset_id, spec), indent=1) + "\n", encoding="utf-8")
        entry = {
            "id": dataset_id,
            "path": rel,
            "downloadUrl": RAW_MAIN + rel,
            "liveUrl": RELEASE + spec["file"],
            "available": True,
            "liveData": True,
            "sizeBytes": path.stat().st_size,
            "sha256": sha256(path),
            "format": "descriptor JSON pointing at a live GeoJSON file",
            "sourceProvider": "NOAA/NWS Aviation Weather Center",
            "sourceUrl": "https://aviationweather.gov/data/api/",
            "coverage": spec["coverage"],
            "license": spec["license"],
            "licenseUrl": spec["licenseUrl"],
            "licenseStatus": spec["licenseStatus"],
            "commercialUseAllowed": spec["commercialUseAllowed"],
            "attribution": spec["attribution"],
            "usageConditions": spec["usageConditions"],
            "dataCycle": "live_30_minutes",
            "effectiveDate": "",
            "expiryDate": "",
            "provenanceVerification": "provider_public_domain_statement" if spec["commercialUseAllowed"]
            else "openly_published_terms_not_stated",
            "operationallyAvailable": False,
            "downloadPurpose": "planning_awareness_only",
        }
        entry.update(spec["extra"])
        for i, d in enumerate(datasets):
            if d.get("id") == dataset_id:
                datasets[i] = entry
                break
        else:
            datasets.append(entry)
    caps = manifest.setdefault("capabilities", {})
    caps["sigmetsUs"] = True
    caps["sigmetsInternational"] = True
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print("registered sigmets_us and sigmets_international")


if __name__ == "__main__":
    register()
