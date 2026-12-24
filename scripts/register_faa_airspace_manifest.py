#!/usr/bin/env python3
"""Register the FAA airspace pack in navigation_manifest.json (US public domain); available only inside its AIRAC window."""
from __future__ import annotations

import hashlib
import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import register_sia_france_manifest as fr  # noqa: E402

INDEX = ROOT / "airspace" / "faa" / "index.json"
MANIFEST = ROOT / "navigation_manifest.json"


def register(today: date | None = None, index_path: Path = INDEX, manifest_path: Path = MANIFEST) -> list[dict]:
    today = today or datetime.now(timezone.utc).date()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest.setdefault("datasets", [])
    registered = []
    if not index_path.is_file():
        fr._drop(manifest, "faa_airspace", "faaAirspace")
    else:
        raw = index_path.read_bytes()
        index = json.loads(raw)
        for region in index["regions"]:
            if hashlib.sha256((index_path.parent / region["file"]).read_bytes()).hexdigest() != region["sha256"]:
                raise ValueError(f"{region['file']}: does not match index.json")
        count = sum(r["featureCount"] for r in index["regions"])
        if not count:
            raise ValueError("FAA airspace index lists no airspaces")
        live = date.fromisoformat(index["effectiveDate"]) <= today <= date.fromisoformat(index["expiryDate"])
        meta = {**index, "licenseStatus": "public_domain"}
        entry = {"id": "faa_airspace", "recordCount": count, "regionCount": len(index["regions"]),
                 "regionBytes": sum(r["sizeBytes"] for r in index["regions"]),
                 **fr._common(meta, live, "airspace/faa/index.json", raw)}
        entry.update(sourceProvider="FAA", sourceTag=f"FAA_NASR_{index['effectiveDate']}", licenseUrl=index["licenseUrl"],
                     commercialUseAllowed=True, alterations=index["alterations"],
                     coverage="United States: class B, C and D, restricted, prohibited and warning areas, MOAs")
        fr._put(manifest["datasets"], entry)
        manifest.setdefault("statistics", {})["faaAirspaces"] = count
        manifest.setdefault("capabilities", {})["faaAirspace"] = live
        registered.append(entry)
        print(f"Registered faa_airspace: {count} records, available={live}")
    manifest["generatedAtUtc"] = datetime.now(timezone.utc).isoformat()
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return registered


if __name__ == "__main__":
    register()
