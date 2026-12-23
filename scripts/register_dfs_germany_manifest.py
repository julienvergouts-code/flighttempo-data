#!/usr/bin/env python3
"""Register the German DFS datasets in navigation_manifest.json (CC BY 4.0, commercial use allowed, DFS credited).

Each is ``available`` only inside its AIRAC window; missing files unregister the dataset.
"""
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
sys.path.insert(0, str(ROOT / "scripts"))
import import_dfs_germany as dfs  # noqa: E402
import register_sia_france_manifest as fr  # noqa: E402

NAV_DIR = ROOT / "navigation" / "dfs_germany"
MANIFEST = ROOT / "navigation_manifest.json"
NAV_DATASETS = (
    ("dfs_germany_fixes", "fixes.csv", dfs.nasr.FIX_COLUMNS, "dfsGermanyFixes", "Germany: en-route and terminal waypoints"),
    ("dfs_germany_navaids", "navaids.csv", dfs.nasr.NAVAID_COLUMNS, "dfsGermanyNavaids", "Germany: VOR, DME, NDB and TACAN"),
    ("dfs_germany_airway_segments", "airway_segments.csv", dfs.nasr.SEGMENT_COLUMNS, "dfsGermanyAirwaySegments",
     "Airways more than half inside German airspace, plus some DFS adds"),
    ("dfs_germany_airway_usage", "airway_usage.csv", dfs.USAGE_COLUMNS, "dfsGermanyAirwayUsage",
     "Direction, levels, status (OPEN, CDR1, COND) and times of each German airway segment"),
)


def register(today: date | None = None, nav_dir: Path = NAV_DIR, manifest_path: Path = MANIFEST) -> list[dict]:
    today = today or datetime.now(timezone.utc).date()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    datasets = manifest.setdefault("datasets", [])
    meta_path = nav_dir / "meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else None
    registered = []
    for dataset_id, filename, columns, key, coverage in NAV_DATASETS:
        path = nav_dir / filename
        if meta is None or not path.is_file() or filename not in meta["files"]:
            fr._drop(manifest, dataset_id, key)
            datasets = manifest["datasets"]
            continue
        raw = path.read_bytes()
        reader = csv.DictReader(io.StringIO(raw.decode("utf-8"), newline=""))
        count, declared = sum(1 for _ in reader), meta["files"][filename]
        if reader.fieldnames != columns or not count or declared["recordCount"] != count \
                or declared["sha256"] != hashlib.sha256(raw).hexdigest():
            raise ValueError(f"{filename}: does not match meta.json")
        in_cycle = date.fromisoformat(meta["effectiveDate"]) <= today <= date.fromisoformat(meta["expiryDate"])
        entry = {"id": dataset_id, "recordCount": count, **fr._common(meta, in_cycle, f"navigation/dfs_germany/{filename}", raw)}
        entry.update(coverage=coverage, sourceProvider=meta["provider"], sourceTag=f"DFS_AIXM_{meta['effectiveDate']}",
                     licenseUrl=meta["licenseUrl"], commercialUseAllowed=True, alterations=meta["alterations"])
        fr._put(datasets, entry)
        manifest.setdefault("statistics", {})[key] = count
        manifest.setdefault("capabilities", {})[key] = in_cycle
        registered.append(entry)
        print(f"Registered {dataset_id}: {count} records, available={in_cycle}")
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if not registered:
        print("DFS Germany data absent: nothing registered")
    return registered


if __name__ == "__main__":
    register()
