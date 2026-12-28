#!/usr/bin/env python3
"""Fetch and build the current French SIA SID/STAR reference dataset.

The source is the official eAIP package listed in the SIA free-disposition
catalogue. Only DATA SID and DATA STAR sheets listed by the current GEN 0.4
index are fetched. Existing FAA and legacy procedure files are never replaced.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import date, datetime
from html.parser import HTMLParser
import unicodedata
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sia_fix_sheets  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
CATALOG_URL = "https://www.sia.aviation-civile.gouv.fr/produits-numeriques-en-libre-disposition/eaip.html"
PROCEDURE_CSV = ROOT / "procedures/europe/france/sid_star_legs.csv"
PROCEDURE_META = ROOT / "procedures/europe/france/meta.json"
NAV_MANIFEST = ROOT / "navigation_manifest.json"
DATASET_ID = "france_sia_sid_star_legs"
DOWNLOAD_URL = "https://raw.githubusercontent.com/julienvergouts-code/flighttempo-data/main/procedures/europe/france/sid_star_legs.csv"
OPEN_LICENSE_URL = "https://www.sia.aviation-civile.gouv.fr/produits-numeriques-en-libre-disposition.html"
MAX_INDEX_BYTES = 20 * 1024 * 1024
MAX_PDF_BYTES = 20 * 1024 * 1024
USER_AGENT = "FlightTempo-Commercial-Navdata/1.0 (+https://github.com/julienvergouts-code/flighttempo-data)"


class TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        self.parts.append(data)

    @property
    def text(self) -> str:
        return re.sub(r"\s+", " ", " ".join(self.parts)).strip()


def parse_catalog_issues(catalog_text: str) -> list[dict]:
    text = re.sub(r"\s+", " ", catalog_text)
    pattern = re.compile(
        r"ZIP\s+eAIP\s+complet\s+AIRAC\s+(\d{1,2}/\d{2}).{0,250}?"
        r"en\s+vigueur\s+du\s+(\d{2}/\d{2}/\d{4})\s+au\s+(\d{2}/\d{2}/\d{4})",
        re.IGNORECASE,
    )
    issues = []
    for cycle, effective_raw, expiry_raw in pattern.findall(text):
        effective = datetime.strptime(effective_raw, "%d/%m/%Y").date()
        expiry = datetime.strptime(expiry_raw, "%d/%m/%Y").date()
        issues.append({
            "cycle": cycle,
            "effectiveDate": effective.isoformat(),
            "expiryDate": expiry.isoformat(),
        })
    return issues


def _normalise_legal_text(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    text = "".join(character for character in text if not unicodedata.combining(character))
    return re.sub(r"\s+", " ", text).casefold()


def verify_sia_commercial_reuse(catalog_text: str, license_text: str, issue: dict) -> dict:
    """Re-check the exact free eAIP product and its current SIA Open Licence terms."""
    catalog = _normalise_legal_text(catalog_text)
    terms = _normalise_legal_text(license_text)
    cycle = str(issue["cycle"]).casefold()
    product_marker = f"zip eaip complet airac {cycle}"
    product_at = catalog.find(product_marker)
    if product_at < 0:
        raise ValueError(f"Current eAIP AIRAC {cycle} product is not listed in the SIA catalogue")
    product_text = catalog[product_at:product_at + 800]
    if not re.search(r"(?<![0-9])0[,\.]00\s*€", product_text):
        raise ValueError(f"SIA eAIP AIRAC {cycle} product is not listed as free")

    required_terms = {
        "open-licence scope": "tous les produits des sous rubriques",
        "commercial reuse": "commerciales ou non",
        "redistribution": "redistribuer",
        "commercial product inclusion": "produit ou application",
        "source and update-date attribution": "date de derniere mise a jour",
    }
    missing = [label for label, phrase in required_terms.items() if phrase not in terms]
    if "licence ouverte" not in terms:
        missing.append("Licence Ouverte")
    if "zones geographiques uas" not in terms:
        missing.append("UAS exception scope")
    if missing:
        raise ValueError(
            "SIA licence page no longer proves commercial eAIP reuse; missing: "
            + ", ".join(missing)
        )
    return {
        "product": f"eAIP AIRAC {cycle}",
        "productPrice": "EUR 0",
        "license": "SIA Licence Ouverte",
        "commercialUseAllowed": True,
        "verification": "live_SIA_catalogue_and_licence_terms",
    }


def select_current_issue(issues: list[dict], today: date | None = None) -> dict:
    today = today or date.today()
    current = [
        issue for issue in issues
        if date.fromisoformat(issue["effectiveDate"]) <= today <= date.fromisoformat(issue["expiryDate"])
    ]
    if not current:
        raise ValueError("SIA catalogue has no eAIP package effective today")
    return max(current, key=lambda issue: issue["effectiveDate"])


def issue_base_url(issue: dict) -> str:
    effective = date.fromisoformat(issue["effectiveDate"])
    month = effective.strftime("%b").upper()
    folder = f"eAIP_{effective.day:02d}_{month}_{effective.year}"
    return (
        "https://www.sia.aviation-civile.gouv.fr/media/dvd/"
        f"{folder}/FRANCE/AIRAC-{effective.isoformat()}"
    )


def discover_documents(index_text: str) -> list[dict]:
    """Read SID/STAR PDF names from the current official GEN 0.4 index."""
    normalized = re.sub(r"\s+", " ", index_text.upper())
    pattern = re.compile(
        r"\bAD\s+2\s+([A-Z0-9]{4})\s+DATA\s+(SID|STAR)\s+(.+?)"
        r"\s+\d{1,2}\s+[A-Z]{3}\s+20\d{2}\b"
    )
    found = {}
    for match in pattern.finditer(normalized):
        airport, kind, description = match.groups()
        description = re.sub(r"\s+", " ", description).strip(" -")
        if not description or len(description) > 100:
            continue
        suffix = re.sub(r"[^A-Z0-9-]+", "_", description).strip("_")
        filename = f"AD_2_{airport}_DATA_{kind}_{suffix}.pdf"
        found[(airport, filename)] = {
            "airport": airport,
            "kind": kind,
            "filename": filename,
        }
    return sorted(found.values(), key=lambda item: (item["airport"], item["kind"], item["filename"]))


def discover_fix_sheets(index_text: str) -> list[dict]:
    """The numbered "AD 2 XXXX DATA nn" sheets (waypoint coordinates) in the GEN 0.4 index."""
    normalized = re.sub(r"\s+", " ", index_text.upper())
    found = {}
    for airport, number in re.findall(r"\bAD 2 ([A-Z0-9]{4}) DATA (\d{2}) \d{1,2} [A-Z]{3} 20\d{2}\b", normalized):
        filename = f"AD_2_{airport}_DATA_{number}.pdf"
        found[filename] = {"airport": airport, "kind": "FIXES", "filename": filename}
    return [found[name] for name in sorted(found)]


# Overseas eAIPs of the same free SIA product. Each has its own folder date; their GEN 0.4 is not used:
# the DATA sheets are read from the links on each aerodrome page.
OVERSEAS_REGIONS = ("CAR-SAM-NAM", "PAC-N", "PAC-P", "RUN")
_OVERSEAS_INIT = re.compile(r"init\(\s*'[^']*'\s*,\s*'(\d{4})'\s*,\s*'(\d{2})'\s*,\s*'(\d{2})'")


def discover_overseas_documents(issue_root: str, getter) -> list[dict]:
    """SID/STAR DATA sheets linked from the overseas aerodrome pages."""
    found = {}
    for region in OVERSEAS_REGIONS:
        home = getter(f"{issue_root}/{region}/home.html")
        init = _OVERSEAS_INIT.search(home)
        if not init:
            raise ValueError(f"{region}: current folder not announced in home.html")
        base = f"{issue_root}/{region}/AIRAC-{'-'.join(init.groups())}/html/eAIP"
        menu = getter(f"{base}/FR-menu-fr-FR.html")
        airports = sorted(set(re.findall(r"FR-AD-2\.([A-Z]{4})", menu)))
        if not airports:
            raise ValueError(f"{region}: no aerodrome pages in the menu")
        for airport in airports:
            page = getter(f"{base}/FR-AD-2.{airport}-fr-FR.html")
            pattern = rf"AD_2_{airport}_DATA_(?:(SID|STAR)_[A-Za-z0-9_-]+|\d\d)\.pdf"
            for match in re.finditer(pattern, page):
                found[match.group(0)] = {
                    "airport": airport, "kind": match.group(1) or "FIXES", "filename": match.group(0),
                    "chartsBaseUrl": f"{base}/Cartes",
                }
    return sorted(found.values(), key=lambda item: (item["airport"], item["kind"], item["filename"]))


def validate_parse_coverage(documents: list[dict], parser_sources: list[dict]) -> dict:
    """Require each indexed sheet to be accounted for and both procedures parsed."""
    expected = {item["filename"]: item["kind"] for item in documents}
    actual = {item.get("source_file"): item for item in parser_sources}
    if len(actual) != len(parser_sources) or set(actual) != set(expected):
        raise ValueError(
            f"parser source accounting mismatch: indexed={len(expected)}, "
            f"reported={len(parser_sources)}"
        )

    parsed_by_kind = {"SID": 0, "STAR": 0}
    parsed_documents = 0
    record_count = 0
    for filename, source in actual.items():
        count = int(source.get("record_count", 0))
        record_count += count
        if count > 0:
            parsed_documents += 1
            kind = expected[filename]
            parsed_by_kind[kind] = parsed_by_kind.get(kind, 0) + 1
    if not all(parsed_by_kind.get(kind, 0) > 0 for kind in ("SID", "STAR")):
        raise ValueError(
            "refusing publish: parser must extract at least one indexed SID and STAR sheet; "
            f"parsed documents={parsed_by_kind}"
        )
    if record_count <= 0:
        raise ValueError("refusing empty French procedure dataset")

    skipped = len(expected) - parsed_documents
    return {
        "indexedDocumentCount": len(expected),
        "parsedDocumentCount": parsed_documents,
        "skippedDocumentCount": skipped,
        "documentCoverageRatio": round(parsed_documents / len(expected), 4) if expected else 0.0,
        "parsedDocumentCountsByType": parsed_by_kind,
        "partialExtraction": skipped > 0,
    }


def fetch(url: str, limit: int) -> bytes:
    request = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(request, timeout=60) as response:
        raw = response.read(limit + 1)
    if len(raw) > limit:
        raise ValueError(f"download exceeds {limit} byte safety limit: {url}")
    return raw


def extract_index_text(raw_pdf: bytes) -> str:
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise RuntimeError("Install pypdf>=5,<7 to read the SIA index PDF") from exc
    reader = PdfReader(io.BytesIO(raw_pdf), strict=True)
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def download_documents(documents: list[dict], charts_base_url: str, directory: Path) -> list[dict]:
    def one(document: dict) -> dict:
        url = f"{document.get('chartsBaseUrl', charts_base_url)}/{document['airport']}/{document['filename']}"
        try:
            raw = fetch(url, MAX_PDF_BYTES)
        except HTTPError as exc:
            # Some overseas aerodrome pages link sheets SIA never published.
            if exc.code == 404 and "chartsBaseUrl" in document:
                print(f"Overseas sheet linked but not published, skipped: {url}", file=sys.stderr)
                return None
            raise
        if not raw.startswith(b"%PDF-"):
            raise ValueError(f"official SIA link did not return a PDF: {url}")
        path = directory / document["filename"]
        path.write_bytes(raw)
        return {**document, "url": url, "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}

    downloaded = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        futures = [pool.submit(one, document) for document in documents]
        for future in concurrent.futures.as_completed(futures):
            if (result := future.result()) is not None:
                downloaded.append(result)
    return sorted(downloaded, key=lambda item: (item["airport"], item["kind"], item["filename"]))


def atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_suffix(path.suffix + ".tmp")
    temp_path.write_bytes(data)
    temp_path.replace(path)


def register_manifest(csv_path: Path, meta: dict) -> dict:
    raw = csv_path.read_bytes()
    with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
        import csv
        rows = list(csv.DictReader(handle))
    if not rows:
        raise ValueError("SIA output CSV is empty")
    if len(rows) != meta.get("recordCount"):
        raise ValueError("SIA output record count does not match parser report")
    counts = {
        kind: sum(row["procedure_type"] == kind for row in rows)
        for kind in ("SID", "STAR")
    }
    if not all(counts.values()):
        raise ValueError(f"SIA import must contain both SIDs and STARs: {counts}")

    dataset = {
        "id": DATASET_ID,
        "path": "procedures/europe/france/sid_star_legs.csv",
        "downloadUrl": DOWNLOAD_URL,
        "available": True,
        "recordCount": len(rows),
        "sizeBytes": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "sourceProvider": "Service de l'Information Aeronautique (SIA France)",
        "sourceUrl": meta["indexUrl"],
        "coverage": (
            f"France (metropolitan and overseas) reference coverage: parser extracted "
            f"{meta.get('parsedDocumentCount', 0)} of {meta.get('indexedDocumentCount', 0)} "
            "indexed current-cycle DATA SID/STAR sheets."
        ),
        "license": "SIA Licence Ouverte / Open Licence",
        "licenseUrl": OPEN_LICENSE_URL,
        "licenseStatus": "verified_exact_eAIP_product_linked_to_open_license",
        "commercialUseAllowed": True,
        "attribution": meta["attribution"],
        "dataCycle": meta["airacEffectiveDate"],
        "effectiveDate": meta["airacEffectiveDate"],
        "expiryDate": meta["expiryDate"],
        "provenanceVerification": "official_SIA_eAIP_GEN_0_4_index",
        "downloadPurpose": "regional_reference_only",
        "operationallyAvailable": False,
        "status": (
            "partial_current_cycle_regional_reference_dataset"
            if meta.get("partialExtraction") else "current_cycle_regional_reference_dataset"
        ),
    }
    manifest = json.loads(NAV_MANIFEST.read_text(encoding="utf-8"))
    datasets = [item for item in manifest.get("datasets", []) if item.get("id") != DATASET_ID]
    datasets.append(dataset)
    manifest["datasets"] = datasets
    manifest.setdefault("statistics", {})["franceSiaSidStarLegs"] = len(rows)
    manifest.setdefault("capabilities", {})["franceSids"] = counts["SID"] > 0
    manifest["capabilities"]["franceStars"] = counts["STAR"] > 0
    coverage = manifest.setdefault("regionalProcedureCoverage", {}).setdefault("europe", {})
    coverage["status"] = (
        "partial_current_france_sia_ingested"
        if meta.get("partialExtraction") else "current_france_sia_ingested"
    )
    coverage["operationallyAvailable"] = False
    coverage["confirmedProcedureCountries"] = ["FR"]
    coverage["candidateProcedureCountries"] = []
    coverage["summary"] = (
        f"France SID/STAR reference legs were extracted from "
        f"{meta.get('parsedDocumentCount', 0)} of {meta.get('indexedDocumentCount', 0)} "
        "current SIA eAIP DATA sheets under its commercial-use Open Licence. "
        "Unsupported sheets are listed in source metadata and excluded; no complete "
        "Europe-wide IFR database is available."
    )
    coverage["vfrOnlyProviders"] = ["OpenFlightMaps"]
    coverage["sources"] = [
        item for item in coverage.get("sources", [])
        if item.get("id") != "FR_SIA_EAIP_DATA_PDFS"
    ]
    coverage["sources"].append({
        "id": "FR_SIA_EAIP_DATA_PDFS",
        "jurisdiction": "FR",
        "provider": "Service de l'Information Aeronautique (SIA France)",
        "sourceUrl": meta["indexUrl"],
        "format": ["official eAIP GEN 0.4 index", "PDF DATA SID/STAR tables"],
        "procedureScope": ["SIDs", "STARs"],
        "license": "SIA Licence Ouverte / Open Licence",
        "licenseUrl": OPEN_LICENSE_URL,
        "redistribution": "commercial_public_redistribution",
        "licenseStatus": "verified_exact_eAIP_product_linked_to_open_license",
        "attribution": meta["attribution"],
        "cycle": meta["airacEffectiveDate"],
        "effectiveDate": meta["airacEffectiveDate"],
        "expiryDate": meta["expiryDate"],
        "sourceStatus": "official_eAIP_DATA_procedure_source_commercial_reuse_confirmed",
        "dataStatus": (
            "partial_current_cycle_imported"
            if meta.get("partialExtraction") else "current_cycle_imported"
        ),
        "recordCount": len(rows),
        "procedureTypeCounts": counts,
        "sourceDocumentCount": len(meta["sourceDocuments"]),
        "parsedDocumentCount": meta.get("parsedDocumentCount", 0),
        "skippedDocumentCount": meta.get("skippedDocumentCount", 0),
        "documentCoverageRatio": meta.get("documentCoverageRatio", 0),
        "operationallyAvailable": False,
        "notes": "Do not treat regional reference procedure legs as an approved operational navigation database."
    })
    manifest["procedureCoverageStatus"] = (
        "FAA_US_NAS_CYCLE_PINNED; FRANCE_SIA_PARTIAL_CURRENT_SIDS_STARS; "
        "NO_COMPLETE_WORLDWIDE_IFR_PROCEDURES"
    )
    manifest["generatedAtUtc"] = datetime.utcnow().replace(microsecond=0).isoformat() + "Z"
    NAV_MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    registry_path = ROOT / "procedures/source-registry.json"
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    source = next(
        item for item in registry["regions"]["europe"]["sources"]
        if item.get("id") == "FR_SIA_EAIP_DATA_PDFS"
    )
    source.update({
        "license": dataset["license"],
        "licenseUrl": dataset["licenseUrl"],
        "redistribution": "commercial_public_redistribution",
        "licenseStatus": dataset["licenseStatus"],
        "commercialUseAllowed": True,
        "attribution": dataset["attribution"],
        "cycle": meta["airacCycle"],
        "effectiveDate": meta["airacEffectiveDate"],
        "expiryDate": meta["expiryDate"],
        "sourceStatus": "official_eAIP_DATA_procedure_source_commercial_reuse_confirmed",
        "dataStatus": (
            "partial_current_cycle_imported"
            if meta.get("partialExtraction") else "current_cycle_imported"
        ),
        "recordCount": len(rows),
        "procedureTypeCounts": counts,
        "sourceDocumentCount": len(meta["sourceDocuments"]),
        "parsedDocumentCount": meta.get("parsedDocumentCount", 0),
        "skippedDocumentCount": meta.get("skippedDocumentCount", 0),
        "documentCoverageRatio": meta.get("documentCoverageRatio", 0),
    })
    registry_path.write_text(
        json.dumps(registry, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    regional_meta = {
        "source": "Service de l'Information Aeronautique (SIA France) current eAIP DATA SID/STAR",
        "sourceUrl": meta["indexUrl"],
        "license": dataset["license"],
        "licenseUrl": dataset["licenseUrl"],
        "commercialUseAllowed": True,
        "licenseStatus": dataset["licenseStatus"],
        "attribution": dataset["attribution"],
        "airacCycle": meta["airacCycle"],
        "effectiveDate": meta["airacEffectiveDate"],
        "expiryDate": meta["expiryDate"],
        "sha256": dataset["sha256"],
        "sizeBytes": dataset["sizeBytes"],
        "recordCount": len(rows),
        "procedureTypeCounts": counts,
        "sourceDocumentCount": len(meta["sourceDocuments"]),
        "parsedDocumentCount": meta.get("parsedDocumentCount", 0),
        "skippedDocumentCount": meta.get("skippedDocumentCount", 0),
        "documentCoverageRatio": meta.get("documentCoverageRatio", 0),
        "coverage": dataset["coverage"],
        "operationallyAvailable": False,
        "notes": "Current regional reference data. Do not use as approved operational navigation data.",
    }
    (ROOT / "procedures/europe").mkdir(parents=True, exist_ok=True)
    (ROOT / "procedures/europe/meta.json").write_text(
        json.dumps(regional_meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return dataset


def run(dry_run: bool = False) -> dict:
    catalog = fetch(CATALOG_URL, MAX_INDEX_BYTES).decode("utf-8", errors="replace")
    parser = TextExtractor()
    parser.feed(catalog)
    issue = select_current_issue(parse_catalog_issues(parser.text))
    license_parser = TextExtractor()
    license_parser.feed(fetch(OPEN_LICENSE_URL, MAX_INDEX_BYTES).decode("utf-8", errors="replace"))
    license_check = verify_sia_commercial_reuse(parser.text, license_parser.text, issue)
    base = issue_base_url(issue)
    index_url = f"{base}/pdf/FR-GEN-0.4-fr-FR.pdf"
    charts_base_url = f"{base}/html/eAIP/Cartes"
    index_text = extract_index_text(fetch(index_url, MAX_INDEX_BYTES))
    documents = discover_documents(index_text)
    if not documents:
        raise ValueError("Current SIA GEN 0.4 index contained no DATA SID/STAR PDFs; refusing empty replacement")
    counts_by_kind = {kind: sum(doc["kind"] == kind for doc in documents) for kind in ("SID", "STAR")}
    if not all(counts_by_kind.values()):
        raise ValueError(f"Current SIA index must contain both SIDs and STARs: {counts_by_kind}")

    # An overseas failure must not hold back metropolitan France; it is recorded in the metadata.
    overseas, overseas_error = [], None
    try:
        overseas = discover_overseas_documents(
            base.rsplit("/FRANCE/", 1)[0],
            lambda url: fetch(url, MAX_INDEX_BYTES).decode("utf-8", errors="replace"),
        )
    except (OSError, ValueError, URLError) as exc:
        overseas_error = str(exc)
        print(f"Overseas SID/STAR discovery failed: {exc}", file=sys.stderr)
    fix_sheets = discover_fix_sheets(index_text) + [d for d in overseas if d["kind"] == "FIXES"]
    overseas = [d for d in overseas if d["kind"] != "FIXES"]
    documents = documents + overseas
    counts_by_kind = {kind: sum(doc["kind"] == kind for doc in documents) for kind in ("SID", "STAR")}

    with tempfile.TemporaryDirectory(prefix="flighttempo-sia-") as temp:
        temp_dir = Path(temp)
        sources = download_documents(documents, charts_base_url, temp_dir)
        have = {item["filename"] for item in sources}
        missing_documents = sorted(d["filename"] for d in documents if d["filename"] not in have)
        documents = [d for d in documents if d["filename"] in have]
        counts_by_kind = {kind: sum(doc["kind"] == kind for doc in documents) for kind in ("SID", "STAR")}
        output_csv = temp_dir / "sid_star_legs.csv"
        output_meta = temp_dir / "meta.json"
        url_map = temp_dir / "source_urls.json"
        url_map.write_text(json.dumps({item["filename"]: item["url"] for item in sources}), encoding="utf-8")
        command = [
            sys.executable, str(ROOT / "scripts/import_sia_eaip_procedures.py"),
            "--pdf-dir", str(temp_dir),
            "--airac-effective-date", issue["effectiveDate"],
            "--source-base-url", charts_base_url,
            "--source-url-map", str(url_map),
            "--output", str(output_csv),
            "--manifest", str(output_meta),
        ]
        subprocess.run(command, check=True, cwd=ROOT, capture_output=not dry_run, text=True)
        meta = json.loads(output_meta.read_text(encoding="utf-8"))
        # a separate folder: the leg parser reads every PDF in temp_dir
        sheet_dir = temp_dir / "fix_sheets"
        sheet_dir.mkdir()
        airports = {item["airport"] for item in documents}
        sheet_sources = download_documents(
            [d for d in fix_sheets if d["airport"] in airports], charts_base_url, sheet_dir)
        sheets: dict[str, list] = {}
        for item in sheet_sources:
            sheets.setdefault(item["airport"], []).append(sia_fix_sheets.read_sheet(sheet_dir / item["filename"]))
        linking = sia_fix_sheets.link(output_csv, sheets, sia_fix_sheets.enr_points(ROOT))
        if not linking["legCounts"].get("linked_sia_aerodrome_data_sheet"):
            raise ValueError("refusing publish: no waypoint position was read from any DATA sheet")
        print(f"Waypoint linking: {linking['legCounts']}", file=sys.stderr)
        meta["waypointLinking"] = {**linking, "sheets": [
            {k: item[k] for k in ("filename", "url", "sha256")} for item in sheet_sources]}
        parser_sources = meta.get("sourceDocuments", [])
        coverage = validate_parse_coverage(documents, parser_sources)
        meta.update(coverage)
        if coverage["partialExtraction"]:
            skipped_names = [
                item["source_file"] for item in parser_sources
                if int(item.get("record_count", 0)) <= 0
            ]
            print(
                f"Partial SIA extraction: parsed {coverage['parsedDocumentCount']} of "
                f"{coverage['indexedDocumentCount']} indexed documents; skipped "
                f"{coverage['skippedDocumentCount']}: {', '.join(skipped_names[:20])}",
                file=sys.stderr,
            )
        meta.update({
            "license": "SIA Licence Ouverte / Open Licence",
            "licenseUrl": OPEN_LICENSE_URL,
            "licenseStatus": "verified_exact_eAIP_product_linked_to_open_license",
            "commercialUseAllowed": True,
            "licenseVerification": license_check,
            "attribution": "Service de l'Information Aeronautique (SIA France); include source and last update date; do not imply SIA endorsement.",
            "catalogUrl": CATALOG_URL,
            "indexUrl": index_url,
            "airacCycle": issue["cycle"],
            "airacEffectiveDate": issue["effectiveDate"],
            "expiryDate": issue["expiryDate"],
            "sourceDocumentCount": len(sources),
            "indexedDocumentCount": len(documents),
            "procedureTypeDocumentCounts": counts_by_kind,
            "operationallyAvailable": False,
            "overseasDocumentCount": len(overseas),
            "overseasAirports": sorted({item["airport"] for item in overseas}),
            "overseasError": overseas_error,
            "linkedButUnpublishedDocuments": missing_documents,
        })
        if dry_run:
            raw = output_csv.read_bytes()
            with output_csv.open("r", encoding="utf-8-sig", newline="") as handle:
                import csv
                rows = list(csv.DictReader(handle))
            counts = {kind: sum(row["procedure_type"] == kind for row in rows) for kind in ("SID", "STAR")}
            return {
                "airacCycle": issue["cycle"],
                "effectiveDate": issue["effectiveDate"],
                "expiryDate": issue["expiryDate"],
                "sourceDocumentCount": len(sources),
                "recordCount": len(rows),
                "procedureTypeCounts": counts,
                "sizeBytes": len(raw),
                "sha256": hashlib.sha256(raw).hexdigest(),
            }

        meta["recordCount"] = meta.get("recordCount", 0)
        atomic_write(PROCEDURE_CSV, output_csv.read_bytes())
        atomic_write(PROCEDURE_META, (json.dumps(meta, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
        dataset = register_manifest(PROCEDURE_CSV, meta)
        return {
            "airacCycle": issue["cycle"],
            "effectiveDate": issue["effectiveDate"],
            "sourceDocumentCount": len(sources),
            "recordCount": dataset["recordCount"],
            "procedureTypeCounts": meta.get("procedureTypeCounts", {}),
            "sha256": dataset["sha256"],
            "path": dataset["path"],
        }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="Fetch and validate without changing repository files")
    args = parser.parse_args()
    try:
        result = run(args.dry_run)
    except (OSError, ValueError, URLError, subprocess.CalledProcessError, json.JSONDecodeError) as exc:
        print(f"SIA import failed closed: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
