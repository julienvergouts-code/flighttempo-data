#!/usr/bin/env python3
"""Developer probe (dry run): can the France ENR parser read the overseas eAIPs in the same free SIA product?

The free "ZIP eAIP complet" product (SIA Licence Ouverte) contains, besides metropolitan France:
CAR-SAM-NAM (Antilles, Guyane, Saint-Pierre-et-Miquelon), PAC-N (Nouvelle-Calédonie, Wallis-et-Futuna),
PAC-P (Polynésie française) and RUN (Réunion, Mayotte). Each region's current folder is announced in
``<issue>/<REGION>/home.html`` as ``init('<STATE>','YYYY','MM','DD','<amdt>')``.

Prints page titles, parsed counts and samples. Publishes nothing.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fetch_sia_eaip_procedure_data as sia  # noqa: E402
import import_sia_france_enr as enr  # noqa: E402
import sia_enr_parse as parse  # noqa: E402

REGIONS = ("RUN", "PAC-P", "PAC-N", "CAR-SAM-NAM")
INIT = re.compile(r"init\('([^']+)','(\d{4})','(\d{2})','(\d{2})','(\d+)'\)")
PAGES = ("FR-ENR-4.4-fr-FR.html", "FR-ENR-4.1-fr-FR.html", "FR-ENR-3.2-fr-FR.html",
         "FR-ENR-2.1-fr-FR.html", "FR-ENR-2.2-fr-FR.html", "FR-ENR-5.1-fr-FR.html")


def region_folder(issue_root: str, region: str) -> tuple[str, str, str] | None:
    home = enr.http_get(f"{issue_root}/{region}/home.html")
    m = INIT.search(home or "")
    if not m:
        return None
    state, y, mo, d, amdt = m.groups()
    return f"{issue_root}/{region}/AIRAC-{y}-{mo}-{d}", f"{y}-{mo}-{d}", f"{state} AMDT {amdt}"


def main() -> int:
    catalog = enr.http_get(sia.CATALOG_URL)
    if catalog is None:
        print("SIA catalogue not reachable")
        return 1
    ex = sia.TextExtractor()
    ex.feed(catalog)
    issue = sia.select_current_issue(sia.parse_catalog_issues(ex.text))
    issue_root = sia.issue_base_url(issue).rsplit("/FRANCE/", 1)[0]
    print("issue root:", issue_root)
    for region in REGIONS:
        found = region_folder(issue_root, region)
        print(f"\n===== {region}: {found}")
        if not found:
            continue
        base, effective, label = found
        pages = {}
        for page in PAGES:
            text = enr.http_get(f"{base}/html/eAIP/{page}")
            title = re.search(r"<title>([^<]*)", text or "")
            print(f"  {page}: {'missing' if text is None else str(len(text)) + ' bytes'}"
                  f"{' | ' + title.group(1).strip() if title else ''}")
            if text is not None:
                pages[page] = text
        try:
            tables = enr.build_tables(pages, effective)
            for kind, rows in tables.items():
                print(f"  {kind}: {len(rows)}")
                for r in rows[:3]:
                    print("     ", {k: r.get(k) for k in list(r)[:8]})
        except Exception as e:  # noqa: BLE001
            print("  tables FAILED:", repr(e))
        try:
            features, stats = enr.build_airspace(pages)
            types = {}
            for f in features:
                types[f.get("type")] = types.get(f.get("type"), 0) + 1
            print(f"  airspace: {len(features)} {types} {stats}")
        except Exception as e:  # noqa: BLE001
            print("  airspace FAILED:", repr(e))
    return 0


if __name__ == "__main__":
    sys.exit(main())
