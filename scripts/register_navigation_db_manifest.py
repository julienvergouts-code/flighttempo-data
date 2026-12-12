#!/usr/bin/env python3
"""Put the published navigation.db.gz in navigation_manifest.json as the top-level ``sqliteDatabase`` entry.

The app reads exactly this entry (docs/navigation_db.md). The entry is removed when there is no descriptor, or when
the database was built for a personal-use mode while data/usage_scope.json is no longer personal: the app does
not filter by licence, so a personal database must never be offered to a commercial build.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from commercial_rights import personal_scope_active  # noqa: E402

DESCRIPTOR = ROOT / "navigation" / "navigation_db.json"
MANIFEST = ROOT / "navigation_manifest.json"


def register(descriptor_path: Path = DESCRIPTOR, manifest_path: Path = MANIFEST, personal: bool | None = None) -> dict | None:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    personal = personal_scope_active() if personal is None else personal
    entry = json.loads(descriptor_path.read_text(encoding="utf-8")) if descriptor_path.is_file() else None
    if entry and entry.get("licenseMode") == "personal" and not personal:
        entry = None
        print("navigation.db is a personal-use build and the scope is not personal: not offered")
    if entry:
        for key in ("file", "sha256"):
            if not entry.get(key):
                raise ValueError(f"navigation_db.json lacks {key}")
        manifest["sqliteDatabase"] = entry
        manifest.setdefault("capabilities", {})["sqliteNavigationDatabase"] = True
        print(f"sqliteDatabase: v{entry['version']} AIRAC {entry['airacCycle']} ({entry['licenseMode']})")
    else:
        manifest.pop("sqliteDatabase", None)
        manifest.setdefault("capabilities", {})["sqliteNavigationDatabase"] = False
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return entry


if __name__ == "__main__":
    register()
