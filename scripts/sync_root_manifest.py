#!/usr/bin/env python3
"""Keep manifest.json, the inventory of the repository, in line with navigation_manifest.json (what the app downloads).

Only the FAA procedure cycles change by themselves; everything else in manifest.json is written by its own job.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAIRS = {"faa-cifp-sids": "sids", "faa-cifp-stars": "stars", "faa-cifp-approaches": "approaches"}


def sync(root: Path = ROOT) -> list[str]:
    path = root / "manifest.json"
    inventory = json.loads(path.read_text(encoding="utf-8"))
    app = {d["id"]: d for d in json.loads((root / "navigation_manifest.json").read_text(encoding="utf-8"))["datasets"]}
    changed = []
    for d in inventory["datasets"]:
        source = app.get(PAIRS.get(d["id"], ""))
        if not source:
            continue
        new = {"airacCycle": source.get("dataCycle") or source.get("airacCycle") or d.get("airacCycle"),
               "effectiveDate": source.get("effectiveDate"), "expiryDate": source.get("expiryDate"),
               "path": source.get("path") or d["path"], "sha256": source.get("sha256")}
        if any(d.get(k) != v for k, v in new.items()):
            d.update(new)
            changed.append(d["id"])
    if changed:
        path.write_text(json.dumps(inventory, indent=2) + "\n", encoding="utf-8")
    return changed


if __name__ == "__main__":
    print("manifest.json updated:", ", ".join(sync()) or "nothing to change")
