#!/usr/bin/env python3
"""Register the official city-pair route files (navigation/official_routes) in navigation_manifest.json."""
from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "navigation_manifest.json"
FOLDER = "navigation/official_routes"
RAW_MAIN = "https://raw.githubusercontent.com/julienvergouts-code/flighttempo-data/main/"
FAA = {
    "official_routes_faa_preferred": ("faa_preferred_routes.csv", "officialRoutesFaaPreferred",
                                      "FAA preferred IFR routes, tower en route control and North American routes, by city pair"),
    "official_routes_faa_cdr": ("faa_coded_departure_routes.csv", "officialRoutesFaaCdr",
                                "FAA coded departure routes: alternatives ATC may assign, not default routes"),
}
AIP_ID = "official_routes_aip"
POINTS_ID = "aip_waypoints"
ROUTE_POINTS_ID = "official_routes_aip_points"
CDR_ID = "official_routes_faa_cdr"


def entry(dataset_id: str, filename: str, coverage: str, declared: dict, root: Path) -> dict:
    path = f"{FOLDER}/{filename}"
    raw = (root / path).read_bytes()
    if hashlib.sha256(raw).hexdigest() != declared["sha256"]:
        raise ValueError(f"{filename} does not match meta.json")
    return {"id": dataset_id, "path": path, "recordCount": declared["recordCount"], "sizeBytes": len(raw),
            "sha256": declared["sha256"], **{k: declared[k] for k in ("cityPairs", "routesWithUnknownElements") if k in declared},
            "coverage": coverage,
            "downloadPurpose": "planning_awareness_only", "operationallyAvailable": False,
            "provenanceVerification": "source_snapshot"}


def register(manifest_path: Path = MANIFEST, root: Path = ROOT, today: date | None = None) -> list[str]:
    today = today or datetime.now(timezone.utc).date()
    meta = json.loads((root / FOLDER / "meta.json").read_text(encoding="utf-8"))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    datasets, caps = manifest.setdefault("datasets", []), manifest.setdefault("capabilities", {})
    new = []
    faa = meta.get("faa")
    if faa:
        nasr = json.loads((root / "navigation" / "faa_nasr" / "meta.json").read_text(encoding="utf-8"))
        current = faa["effectiveDate"] <= today.isoformat() <= faa["expiryDate"]
        for dataset_id, (filename, cap, coverage) in FAA.items():
            e = entry(dataset_id, filename, coverage, faa["files"][filename], root)
            e.update({"available": current, "sourceProvider": "FAA Aeronautical Information Services / NASR",
                      "sourceUrl": faa["sourceUrl"], "license": nasr["license"], "licenseStatus": nasr["licenseStatus"],
                      "attribution": nasr["attribution"], "dataCycle": faa["effectiveDate"],
                      "effectiveDate": faa["effectiveDate"], "expiryDate": faa["expiryDate"],
                      "status": "present_reference_dataset" if current else "not_published_source_cycle_expired"})
            e["optionalDownload"] = dataset_id == CDR_ID  # large, and alternatives only: fetch it when the user asks
            if current:
                e["downloadUrl"] = RAW_MAIN + e["path"]
            caps[cap] = current
            new.append(e)
    hand_made = [entry(AIP_ID, "aip_routes.csv", "City-pair routes read by hand in state AIPs; see source and conditions per row",
                       meta["aip"]["files"]["aip_routes.csv"], root),
                 entry(POINTS_ID, "aip_waypoints.csv", "The few waypoints those routes need that no open source gives us, "
                       "with the coordinates the AIP prints", meta["aip"]["files"]["aip_waypoints.csv"], root),
                 entry(ROUTE_POINTS_ID, "aip_route_points.csv", "Every point of those routes in order, with official "
                       "coordinates, source and date", meta["aip"]["files"]["aip_route_points.csv"], root)]
    for e in hand_made:
        e.update({"available": True, "downloadUrl": RAW_MAIN + e["path"], "sourceProvider": "State AIPs, compiled by hand",
                  "sourceUrl": "https://github.com/julienvergouts-code/flighttempo-data/blob/main/docs/official_routes.md",
                  "license": "Facts read in state AIPs; commercial reuse has not been reviewed",
                  "licenseStatus": "state_aip_facts_personal_use_only", "commercialUseAllowed": False, "personalUseOnly": True,
                  "usage": "personal", "usageScopeNote": "Switch off (usage scope) before any paid or public release.",
                  "attribution": "Read in the state AIPs named in each row. Planning information only.",
                  "dataCycle": "manual_updates", "effectiveDate": "", "expiryDate": "", "status": "personal_use_only"})
    caps["officialRoutesAip"] = caps["aipWaypoints"] = caps["officialRoutesAipPoints"] = True
    new += hand_made
    for e in new:
        at = next((i for i, d in enumerate(datasets) if d.get("id") == e["id"]), None)
        if at is None:
            datasets.append(e)
        else:
            datasets[at] = e
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("registered", ", ".join(f"{e['id']} ({e['recordCount']})" for e in new))
    return [e["id"] for e in new]


if __name__ == "__main__":
    register()
