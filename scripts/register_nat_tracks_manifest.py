#!/usr/bin/env python3
"""Register the North Atlantic tracks reference layer (``nat_tracks``) in navigation_manifest.json.

No commercial redistribution licence is known, so it is only ``available`` while data/usage_scope.json
says 'personal', and it is never marked commercial.
"""
from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from commercial_rights import personal_scope_active  # noqa: E402

TRACKS = ROOT / "navigation" / "nat_tracks" / "tracks.json"
MANIFEST = ROOT / "navigation_manifest.json"
RAW_MAIN = "https://raw.githubusercontent.com/julienvergouts-code/flighttempo-data/main/"


def register(tracks_path: Path = TRACKS, manifest_path: Path = MANIFEST, scope_path: Path | None = None) -> dict | None:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    rest = [d for d in manifest.setdefault("datasets", []) if d.get("id") != "nat_tracks"]
    if not tracks_path.is_file():
        manifest["datasets"] = rest
        manifest.setdefault("capabilities", {})["natTracks"] = False
        manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return None
    raw = tracks_path.read_bytes()
    document = json.loads(raw)
    personal = personal_scope_active(scope_path) if scope_path else personal_scope_active()
    entry = {
        "id": "nat_tracks", "path": "navigation/nat_tracks/tracks.json", "available": personal,
        "recordCount": len(document["tracks"]), "sizeBytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
        "sourceProvider": "FAA NMS (Shanwick/Gander track messages)", "sourceUrl": document["sourceUrl"],
        "license": "No reuse licence found", "licenseStatus": "nat_messages_personal_use_only_commercial_unverified",
        "attribution": document["attribution"], "personalUseOnly": True, "commercialUseAllowed": False,
        "coverage": "North Atlantic organised tracks with validity times.", "dataCycle": None,
        "provenanceVerification": "source_snapshot", "downloadPurpose": "reference_only",
        "operationallyAvailable": False, "status": "personal_use_only" if personal else "blocked_scope_not_personal",
    }
    if personal:
        entry["downloadUrl"] = RAW_MAIN + "navigation/nat_tracks/tracks.json"
    manifest["datasets"] = rest + [entry]
    manifest.setdefault("capabilities", {})["natTracks"] = personal
    manifest.setdefault("statistics", {})["natTracks"] = len(document["tracks"])
    manifest["generatedAtUtc"] = datetime.now(timezone.utc).isoformat()
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Registered nat_tracks: {len(document['tracks'])} tracks, available={personal}")
    return entry


if __name__ == "__main__":
    register()
