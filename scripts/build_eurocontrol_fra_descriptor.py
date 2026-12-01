#!/usr/bin/env python3
"""Descriptor for the EUROCONTROL Free Route Airspace (FRA) points lists (ECAC area and Maastricht UAC).

EUROCONTROL publishes no reuse licence for these workbooks, so FlightTempo never copies or republishes them
(this repository is public). Instead this script records, every day, where the current workbook is, which
AIRAC it belongs to, its checksum, sheet and column layout and a row count, in
navigation/eurocontrol/fra_points_source.json. The app downloads the workbook directly from eurocontrol.int,
on the personal-use tier only, checks the checksum and reads the sheet with the column map. No point records
are written to the repository.
"""
from __future__ import annotations

import hashlib
import io
import json
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urljoin

sys.path.insert(0, str(Path(__file__).resolve().parent))
import monitor_eurocontrol_fra_sources as mon  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "navigation" / "eurocontrol" / "fra_points_source.json"
MONTHS = {m: i + 1 for i, names in enumerate((
    ("jan", "january"), ("feb", "february"), ("mar", "march"), ("apr", "april"), ("may",), ("jun", "june"),
    ("jul", "july"), ("aug", "august"), ("sep", "sept", "september"), ("oct", "october"), ("nov", "november"),
    ("dec", "december"))) for m in names}
DATE_IN_NAME = re.compile(r"(\d{1,2})[-_ ]?([a-z]{3,9})[-_ ]?(\d{4})")
AIRAC_IN_NAME = re.compile(r"(?:airac-)?(\d{4})-fra")
REQUIRED = {"ECAC": ("FRA Point", "FRA Point Latitude", "FRA Point Longitude"), "MUAC": ("FRA Point", "FRA Relevance")}
COORDINATE_COLUMNS = ("FRA Point Latitude", "FRA Point Longitude")
WINDOW_DAYS = 27
AIRAC_REFERENCE = date(2026, 1, 22)  # AIRAC 2601


def airac_of(day: date) -> str:
    """AIRAC identifier (YYNN) of the cycle in force on ``day``.

    Computed from the date because file names sometimes carry the wrong cycle number
    (e.g. "airac-2512 ... 25-december2025" is really 2513).
    """
    start = AIRAC_REFERENCE + timedelta(days=28 * ((day - AIRAC_REFERENCE).days // 28))
    first_of_year = AIRAC_REFERENCE + timedelta(days=28 * -((AIRAC_REFERENCE - date(start.year, 1, 1)).days // 28))
    return f"{start.year % 100:02d}{(start - first_of_year).days // 28 + 1:02d}"


def effective_from_name(href: str) -> date | None:
    name = Path(href).name.lower()
    tail = name.split("fra-points", 1)[-1]
    for m in DATE_IN_NAME.finditer(tail):
        day, month, year = m.groups()
        if month in MONTHS:
            try:
                return date(int(year), MONTHS[month], int(day))
            except ValueError:
                return None
    return None


def airac_from_name(href: str) -> str:
    m = AIRAC_IN_NAME.search(Path(href).name.lower())
    return m.group(1) if m else ""


def links(page_url: str, html: str) -> list[dict]:
    parser = mon.DownloadLinkParser()
    parser.feed(html)
    out = []
    for i, link in enumerate(parser.links):
        url = urljoin(page_url, link["href"])
        out.append({"url": url, "label": link["text"].strip(), "order": i,
                    "effectiveDate": effective_from_name(url), "airacInName": airac_from_name(url)})
    return out


def choose(candidates: list[dict], today: date) -> tuple[dict | None, dict | None]:
    dated = [c for c in candidates if c["effectiveDate"]]
    if not dated:  # fall back to page order (newest first), no next cycle known
        return (candidates[0] if candidates else None), None
    current = max((c for c in dated if c["effectiveDate"] <= today), key=lambda c: c["effectiveDate"], default=None)
    upcoming = min((c for c in dated if c["effectiveDate"] > today), key=lambda c: c["effectiveDate"], default=None)
    return current, upcoming


def workbook_layout(area: str, raw: bytes) -> dict:
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    try:
        ws = next((s for s in wb.worksheets if s.title.strip().lower() == "fra points"), None)
        if ws is None:
            raise RuntimeError(f"{area}: no 'FRA Points' sheet")
        sheet = ws.title
        header = [str(v).strip() if v is not None else "" for v in next(ws.iter_rows(min_row=1, max_row=1, values_only=True))]
        missing = [c for c in REQUIRED[area] if c not in header]
        if missing:
            raise RuntimeError(f"{area}: FRA Points sheet lacks {missing}")
        analysis = mon.analyze_ecac_workbook(wb) if area == "ECAC" else mon.analyze_muac_workbook(wb)
    finally:
        wb.close()
    if analysis["rowCount"] < (1000 if area == "ECAC" else 50):
        raise RuntimeError(f"{area}: only {analysis['rowCount']} FRA point rows; layout may have changed")
    return {"sheet": sheet, "headerRow": 1, "firstDataRow": 2,
            "columns": {name: idx for idx, name in enumerate(header) if name},
            "hasCoordinates": all(c in header for c in COORDINATE_COLUMNS),
            "rowCount": analysis["rowCount"], "uniquePoints": analysis["uniquePointIdentifiers"],
            "validCoordinatePairs": analysis.get("validCoordinatePairs")}


def describe(area: str, page: str, link: dict | None, fetch) -> dict | None:
    if not link:
        return None
    raw = fetch(link["url"])
    if len(raw) < 10_000:
        raise RuntimeError(f"{area}: suspiciously small workbook ({len(raw)} bytes)")
    eff = link["effectiveDate"]
    return {"url": link["url"], "label": link["label"],
            "airac": airac_of(eff) if eff else link["airacInName"], "airacInFileName": link["airacInName"],
            "effectiveDate": eff.isoformat() if eff else None,
            "expiryDate": (eff + timedelta(days=WINDOW_DAYS)).isoformat() if eff else None,
            "sha256": hashlib.sha256(raw).hexdigest(), "sizeBytes": len(raw), **workbook_layout(area, raw)}


def describe_next(area: str, page: str, link: dict | None, fetch) -> dict | None:
    """The next cycle's workbook is a convenience; a problem with it never blocks the current one."""
    try:
        return describe(area, page, link, fetch)
    except Exception as exc:  # noqa: BLE001
        print(f"{area}: next workbook skipped: {exc}", file=sys.stderr)
        return None


def unchanged(out: Path, descriptor: dict) -> bool:
    """True when the stored descriptor differs only by its timestamp (avoids a daily no-op commit)."""
    try:
        old = json.loads(out.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    strip = lambda d: {k: v for k, v in d.items() if k != "generatedAtUtc"}  # noqa: E731
    return strip(old) == json.loads(json.dumps(strip(descriptor), default=str))


def build(today: date | None = None, fetch=mon.fetch, out: Path = OUT) -> dict:
    today = today or datetime.now(timezone.utc).date()
    sources = []
    for area, page in mon.SOURCES.items():
        html = fetch(page).decode("utf-8", "replace")
        current, upcoming = choose(links(page, html), today)
        if current is None:
            raise RuntimeError(f"{area}: no current FRA points workbook on {page}")
        sources.append({"area": area, "publicationPage": page,
                        "current": describe(area, page, current, fetch),
                        "next": describe_next(area, page, upcoming, fetch)})
    ecac = next(s for s in sources if s["area"] == "ECAC")["current"]
    descriptor = {
        "id": "eurocontrol_fra_points",
        "label": "EUROCONTROL Free Route Airspace points (ECAC area and Maastricht UAC)",
        "generatedAtUtc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "accessMode": "app_downloads_workbook_from_source",
        "tier": "personal_use_only",
        "license": ("EUROCONTROL publication. eurocontrol.int publishes no reuse licence for it; FlightTempo does not "
                    "copy it. The app downloads the workbook from eurocontrol.int for the user's own personal use."),
        "attribution": "Source: EUROCONTROL, Free Route Airspace (FRA) points list.",
        "effectiveDate": ecac.get("effectiveDate"), "expiryDate": ecac.get("expiryDate"),
        "coordinateFormat": ("Hemisphere letter then DDMMSS (latitude) / DDDMMSS (longitude), e.g. N523000 E0041500; "
                             "decimal degrees are also accepted"),
        "rules": [
            "Personal-use tier only: hide the layer when the usage scope is not personal.",
            "Download current.url when online (or next.url once its effectiveDate is reached); keep the last good copy.",
            "Accept the file only if its SHA-256 equals the descriptor; otherwise keep the previous copy and retry later.",
            "Read the sheet named in 'sheet' from firstDataRow; columns are 0-based positions in 'columns'.",
            "Only sources with hasCoordinates place points on the map (ECAC); MUAC adds relevance for its own area.",
            "Column meanings are explained in the workbook's own 'Column Explanation' sheet.",
            "FRA points are planning references only; check the AIP/NOTAM for operational use.",
        ],
        "sources": sources,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    if unchanged(out, descriptor):
        print("FRA descriptor unchanged")
    else:
        out.write_text(json.dumps(descriptor, indent=1, default=str) + "\n", encoding="utf-8")
    print(json.dumps({s["area"]: {k: (s["current"] or {}).get(k) for k in ("airac", "effectiveDate", "rowCount", "sizeBytes")}
                      | {"next": (s["next"] or {}).get("effectiveDate")} for s in sources}, indent=1))
    return descriptor


if __name__ == "__main__":
    build()
