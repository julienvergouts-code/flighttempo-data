#!/usr/bin/env python3
"""Airport time zones from airportsdata (MIT licence).

airportsdata (https://github.com/mborsetti/airportsdata) lists about 28,000 airports with the IANA
time zone (tz database name) of each one. The MIT licence allows commercial use and redistribution
as long as the copyright and permission notice travels with the data; the notice is copied to
LICENSES/airportsdata-MIT.txt and named in the manifest entry.

Outputs
  navigation/airports/airport_timezones.csv        one row per airport, IANA zone in ``timeZone``
  navigation/airports/airport_timezones_meta.json  source version, counts, checksum

Run with the airportsdata package installed (``pip install airportsdata``) or pass ``--csv`` and
``--version`` to read a local copy of its airports.csv.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "navigation/airports/airport_timezones.csv"
META = ROOT / "navigation/airports/airport_timezones_meta.json"
LICENSE_OUT = ROOT / "LICENSES/airportsdata-MIT.txt"
SOURCE_URL = "https://github.com/mborsetti/airportsdata"

# output column -> airportsdata column
COLUMNS = [
    ("icao", "icao"), ("iata", "iata"), ("lid", "lid"), ("name", "name"), ("city", "city"),
    ("subdivision", "subd"), ("country", "country"), ("latitude", "lat"), ("longitude", "lon"),
    ("elevationFt", "elevation"), ("timeZone", "tz"),
]
MIN_RECORDS = 20000


def package_source() -> tuple[Path, Path | None, str]:
    from importlib import metadata

    import airportsdata  # noqa: F401  (installed by the workflow)

    pkg = Path(airportsdata.__file__).parent
    version = metadata.version("airportsdata")
    licence = None
    for f in metadata.files("airportsdata") or []:
        if f.name.upper().startswith("LICENSE"):
            licence = Path(f.locate())
            break
    return pkg / "airports.csv", licence, version


def known_zone(name: str) -> bool:
    try:
        ZoneInfo(name)
        return True
    except Exception:
        return False


def convert(source_csv: Path) -> tuple[list[dict], int]:
    rows, dropped = [], 0
    with source_csv.open(encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            tz = (r.get("tz") or "").strip()
            icao = (r.get("icao") or "").strip().upper()
            if not icao or not tz or not known_zone(tz):
                dropped += 1
                continue
            out = {o: (r.get(s) or "").strip() for o, s in COLUMNS}
            out["icao"], out["iata"] = icao, out["iata"].upper()
            rows.append(out)
    rows.sort(key=lambda x: x["icao"])
    return rows, dropped


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", help="local airportsdata airports.csv (instead of the installed package)")
    ap.add_argument("--version", default="local", help="source version label when --csv is used")
    ap.add_argument("--license-file", help="local airportsdata LICENSE file when --csv is used")
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--meta", default=str(META))
    ap.add_argument("--license-out", default=str(LICENSE_OUT))
    a = ap.parse_args(argv)

    if a.csv:
        source_csv, licence, version = Path(a.csv), Path(a.license_file) if a.license_file else None, a.version
    else:
        source_csv, licence, version = package_source()
    rows, dropped = convert(source_csv)
    if len(rows) < MIN_RECORDS:
        raise SystemExit(f"airportsdata gave only {len(rows)} usable airports; refusing to publish")

    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=[o for o, _ in COLUMNS], lineterminator="\n")
        w.writeheader()
        w.writerows(rows)

    lic_out = Path(a.license_out)
    if licence and licence.is_file():
        lic_out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(licence, lic_out)
    elif not lic_out.is_file():
        raise SystemExit("airportsdata licence notice not found; it must ship with the data")

    meta = {
        "source": "airportsdata",
        "sourceUrl": SOURCE_URL,
        "sourceVersion": version,
        "license": "MIT",
        "licenseNoticePath": "LICENSES/airportsdata-MIT.txt",
        "recordCount": len(rows),
        "droppedWithoutValidTimeZone": dropped,
        "countries": len({r["country"] for r in rows}),
        "timeZones": len({r["timeZone"] for r in rows}),
        "generatedAtUtc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "sha256": sha256(out),
        "sizeBytes": out.stat().st_size,
    }
    Path(a.meta).write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(meta, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
