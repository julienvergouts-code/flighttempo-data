#!/usr/bin/env python3
"""Decide whether a fresh navigation.db build is worth publishing, and write its descriptor.

  decide      prints publish=true|false (for $GITHUB_OUTPUT). A build is published when nothing is published yet,
              when the AIRAC cycle changed, or when its inputs changed and the published one is 7+ days old.
              The app downloads ~23 MB per new version, so unchanged or day-to-day trivial rebuilds are not offered.
  descriptor  writes navigation/navigation_db.json (the manifest's sqliteDatabase entry) for the uploaded asset.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DESCRIPTOR = ROOT / "navigation" / "navigation_db.json"
REPO = "julienvergouts-code/flighttempo-data"
RELEASE_TAG = "navdb"
REFRESH_DAYS = 7


def decide(report: dict, descriptor: dict | None, today: date, force: bool = False) -> tuple[bool, str]:
    if force:
        return True, "forced"
    if not descriptor:
        return True, "nothing published yet"
    if descriptor.get("airacCycle") != report["airacCycle"]:
        return True, f"AIRAC {descriptor.get('airacCycle')} -> {report['airacCycle']}"
    if descriptor.get("licenseMode") != report["mode"]:
        return True, "licence mode changed"
    if descriptor.get("inputsSha256") == report["inputsSha256"]:
        return False, "inputs unchanged"
    age = (today - datetime.strptime(str(descriptor["version"]), "%Y%m%d").date()).days
    if age >= REFRESH_DAYS:
        return True, f"inputs changed, published build is {age} days old"
    return False, f"inputs changed but the published build is only {age} days old"


def asset_name(report: dict) -> str:
    return f"navigation-{report['version']}-{report['mode']}.db.gz"


def descriptor_for(report: dict, validity: dict) -> dict:
    return {
        "schemaVersion": 1, "version": report["version"], "airacCycle": report["airacCycle"],
        "builtAtUtc": report["builtAtUtc"], "rtreeEnabled": report["rtreeEnabled"],
        "file": "navigation/navigation.db",
        "compressedFile": f"https://github.com/{REPO}/releases/download/{RELEASE_TAG}/{asset_name(report)}",
        "sha256": report["sha256"], "sizeBytes": report["sizeBytes"],
        "compressedSha256": report["compressedSha256"], "compressedSizeBytes": report["compressedSizeBytes"],
        # Extra fields: ignored by the app, kept for people and checks.
        "licenseMode": report["mode"], "effectiveDate": validity.get("effectiveDate"),
        "expiryDate": validity.get("expiryDate"), "procedureCycles": report["procedureCycles"],
        "rows": report["rows"], "sources": {"waypoints": report["waypointSources"],
                                             "navaids": report["navaidSources"], "airways": report["airwaySources"]},
        "inputsSha256": report["inputsSha256"],
        "note": ("Personal-use build: includes FlightGear 2012 fixes (unverified, is_verified_airac = 0)."
                 if report["mode"] == "personal" else "Commercial build: no personal-use sources."),
        "operationalUse": False,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=("decide", "descriptor"))
    ap.add_argument("--report", type=Path, required=True)
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args(argv)
    report = json.loads(a.report.read_text(encoding="utf-8"))
    current = json.loads(DESCRIPTOR.read_text(encoding="utf-8")) if DESCRIPTOR.is_file() else None
    if a.action == "decide":
        publish, why = decide(report, current, date.today(), a.force)
        print(f"publish={'true' if publish else 'false'}")
        print(f"asset={asset_name(report)}")
        print(f"reason={why}", file=sys.stderr)
        return 0
    meta = json.loads((ROOT / "navigation" / "faa_nasr" / "meta.json").read_text(encoding="utf-8"))
    DESCRIPTOR.write_text(json.dumps(descriptor_for(report, meta), indent=1) + "\n", encoding="utf-8")
    print(f"wrote {DESCRIPTOR.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
