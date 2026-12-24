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
import import_dfs_procedures as proc  # noqa: E402
import register_sia_france_manifest as fr  # noqa: E402

NAV_DIR = ROOT / "navigation" / "dfs_germany"
PROC_DIR = proc.OUT_DIR
AIRSPACE_INDEX = ROOT / "airspace" / "dfs_germany" / "index.json"
MANIFEST = ROOT / "navigation_manifest.json"
NAV_DATASETS = (
    ("dfs_germany_fixes", "fixes.csv", dfs.nasr.FIX_COLUMNS, "dfsGermanyFixes", "Germany: en-route and terminal waypoints"),
    ("dfs_germany_navaids", "navaids.csv", dfs.nasr.NAVAID_COLUMNS, "dfsGermanyNavaids", "Germany: VOR, DME, NDB and TACAN"),
    ("dfs_germany_airway_segments", "airway_segments.csv", dfs.nasr.SEGMENT_COLUMNS, "dfsGermanyAirwaySegments",
     "Airways more than half inside German airspace, plus some DFS adds"),
    ("dfs_germany_airway_usage", "airway_usage.csv", dfs.USAGE_COLUMNS, "dfsGermanyAirwayUsage",
     "Direction, levels, status (OPEN, CDR1, COND) and times of each German airway segment"),
)


def in_window(meta: dict, today: date) -> bool:
    return date.fromisoformat(meta["effectiveDate"]) <= today <= date.fromisoformat(meta["expiryDate"])


def extras(entry: dict, meta: dict, coverage: str) -> dict:
    entry.update(coverage=coverage, sourceProvider="DFS Deutsche Flugsicherung GmbH", sourceTag=f"DFS_AIXM_{meta['effectiveDate']}",
                 licenseUrl=meta["licenseUrl"], commercialUseAllowed=True, alterations=meta["alterations"])
    return entry


def register_procedures(manifest: dict, today: date, proc_dir: Path) -> list[dict]:
    path, meta_path = proc_dir / proc.FILENAME, proc_dir / "meta.json"
    keys = ("dfsGermanySids", "dfsGermanyStars")
    if not (path.is_file() and meta_path.is_file()):
        for key in keys:
            fr._drop(manifest, "dfs_germany_sid_star_legs", key)
        return []
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    raw = path.read_bytes()
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8"), newline=""))
    count, declared = sum(1 for _ in reader), meta["files"][proc.FILENAME]
    if reader.fieldnames != proc.COLUMNS or not count or declared["recordCount"] != count \
            or declared["sha256"] != hashlib.sha256(raw).hexdigest():
        raise ValueError(f"{proc.FILENAME}: does not match meta.json")
    live = in_window(meta, today)
    entry = {"id": "dfs_germany_sid_star_legs", "recordCount": count,
             **fr._common(meta, live, f"procedures/europe/germany/{proc.FILENAME}", raw)}
    extras(entry, meta, "Germany: SIDs and STARs that DFS publishes with a route; incomplete, see meta.json")
    fr._put(manifest["datasets"], entry)
    for key, kind in zip(keys, ("SID", "STAR")):
        manifest.setdefault("statistics", {})[key] = meta["facts"][f"{kind}_stored"]
        manifest.setdefault("capabilities", {})[key] = live
    return [entry]


def register_airspace(manifest: dict, today: date, index_path: Path) -> list[dict]:
    if not index_path.is_file():
        fr._drop(manifest, "dfs_germany_airspace", "dfsGermanyAirspace")
        return []
    raw = index_path.read_bytes()
    index = json.loads(raw)
    count = sum(r["featureCount"] for r in index["regions"])
    for region in index["regions"]:
        if hashlib.sha256((index_path.parent / region["file"]).read_bytes()).hexdigest() != region["sha256"]:
            raise ValueError(f"{region['file']}: does not match index.json")
    if not count:
        raise ValueError("DFS airspace index lists no airspaces")
    live = in_window(index, today)
    meta = {**index, "licenseStatus": "verified_open_license_commercial_reuse"}
    entry = {"id": "dfs_germany_airspace", "recordCount": count, "regionCount": len(index["regions"]),
             "regionBytes": sum(r["sizeBytes"] for r in index["regions"]),
             **fr._common(meta, live, "airspace/dfs_germany/index.json", raw)}
    extras(entry, meta, "Germany: CTR, class C and D areas, restricted and danger areas, RMZ, TMZ, ATZ")
    fr._put(manifest["datasets"], entry)
    manifest.setdefault("statistics", {})["dfsGermanyAirspaces"] = count
    manifest.setdefault("capabilities", {})["dfsGermanyAirspace"] = live
    return [entry]


def register(today: date | None = None, nav_dir: Path = NAV_DIR, manifest_path: Path = MANIFEST,
             proc_dir: Path = PROC_DIR, airspace_index: Path = AIRSPACE_INDEX) -> list[dict]:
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
    for entry in register_procedures(manifest, today, proc_dir) + register_airspace(manifest, today, airspace_index):
        registered.append(entry)
        print(f"Registered {entry['id']}: {entry['recordCount']} records, available={entry['available']}")
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if not registered:
        print("DFS Germany data absent: nothing registered")
    return registered


if __name__ == "__main__":
    register()
