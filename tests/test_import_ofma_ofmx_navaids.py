import csv
import hashlib
import io
import json
import sys
import tempfile
import unittest
import zipfile
from datetime import date
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
sys.path.insert(0, str(ROOT / "scripts"))

import import_ofma_ofmx_navaids as nav  # noqa: E402
import register_ofma_navaids_manifest as reg  # noqa: E402
from commercial_rights import redistribution_block_reason  # noqa: E402
from validate_navigation_csvs import validate_manifest  # noqa: E402

LOVV = b"""<OFMX-Snapshot>
<Vor><VorUid region="LOVV"><codeId>KTI</codeId><geoLat>47.30000000N</geoLat><geoLong>015.20000000E</geoLong></VorUid>
  <txtName>KOTI</txtName><codeType>DVOR</codeType><valFreq>113.50</valFreq><uomFreq>MHZ</uomFreq>
  <valElev>350</valElev><uomDistVer>M</uomDistVer></Vor>
<Dme><DmeUid region="LOVV"><codeId>KTI</codeId><geoLat>47.30010000N</geoLat><geoLong>015.20010000E</geoLong></DmeUid>
  <VorUid region="LOVV"><codeId>KTI</codeId><geoLat>47.30000000N</geoLat><geoLong>015.20000000E</geoLong></VorUid>
  <txtName>KOTI</txtName><codeChannel>82X</codeChannel></Dme>
<Ndb><NdbUid region="LOVV"><codeId>WGM</codeId><geoLat>481600N</geoLat><geoLong>0163000E</geoLong></NdbUid>
  <txtName>WAGRAM</txtName><valFreq>342</valFreq><uomFreq>KHZ</uomFreq><valElev>560</valElev><uomDistVer>FT</uomDistVer></Ndb>
<Vor><VorUid region="LOVV"><codeId>TST</codeId><geoLat>48.0N</geoLat><geoLong>016.0E</geoLong></VorUid>
  <codeType>VOT</codeType><valFreq>108.00</valFreq><uomFreq>MHZ</uomFreq></Vor>
<Vor><VorUid region="LOVV"><codeId>ZRO</codeId><geoLat>00.00000000N</geoLat><geoLong>000.00000000E</geoLong></VorUid>
  <codeType>VOR</codeType></Vor>
</OFMX-Snapshot>"""
# The neighbouring package repeats KTI (it is published in both) and adds a VORTAC and a lone TACAN.
LSAS = b"""<OFMX-Snapshot>
<Vor><VorUid region="LOVV"><codeId>KTI</codeId><geoLat>47.30000000N</geoLat><geoLong>015.20000000E</geoLong></VorUid>
  <txtName>KOTI</txtName><codeType>DVOR</codeType><valFreq>113.50</valFreq><uomFreq>MHZ</uomFreq></Vor>
<Vor><VorUid region="LSAS"><codeId>ZUE</codeId><geoLat>473527N</geoLat><geoLong>0084900E</geoLong></VorUid>
  <txtName>ZURICH EAST</txtName><codeType>VOR</codeType><valFreq>110.05</valFreq><uomFreq>MHZ</uomFreq></Vor>
<Tcn><TcnUid region="LSAS"><codeId>ZUE</codeId><geoLat>473527N</geoLat><geoLong>0084901E</geoLong></TcnUid>
  <txtName>ZURICH EAST</txtName><codeChannel>37Y</codeChannel></Tcn>
<Tcn><TcnUid region="LSAS"><codeId>MIL</codeId><geoLat>46.5N</geoLat><geoLong>007.5E</geoLong></TcnUid>
  <codeChannel>100X</codeChannel></Tcn>
</OFMX-Snapshot>"""


def package(region_key: str, xml: bytes) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(f"{region_key}/isolated/ofmx_{region_key}", b"<ignored/>")
        z.writestr(f"{region_key}/embedded/ofmx_{region_key}", xml)
    return buf.getvalue()


def source(region, code, key):
    return {"region": region, "regionName": region, "regionCode": code, "regionKey": key, "archiveKey": key,
            "sourcePage": f"https://openflightmaps.org/downloads/{key}/", "license": "OFMA_GUL"}


class ParseAndMergeTests(unittest.TestCase):
    def test_parse_skips_test_vor_and_null_island(self):
        found = nav.parse_navaids(LOVV, "LO")
        self.assertEqual(sorted((e["kind"], e["ident"]) for e in found), [("DME", "KTI"), ("NDB", "WGM"), ("VOR", "KTI")])
        vor = next(e for e in found if e["kind"] == "VOR")
        self.assertEqual((vor["frequency"], vor["elevation_ft"], vor["feature_region"]), ("113.50 MHz", "1148", "LOVV"))
        ndb = next(e for e in found if e["kind"] == "NDB")
        self.assertEqual((ndb["frequency"], ndb["elevation_ft"]), ("342 kHz", "560"))
        self.assertAlmostEqual(ndb["lat"], 48 + 16 / 60, places=5)

    def test_merge_colocated_and_dedupe_across_packages(self):
        rows = nav.merge(nav.parse_navaids(LOVV, "LO") + nav.parse_navaids(LSAS, "LS"), "2026-11-26", "2612")
        by = {(r["ident"], r["type"]): r for r in rows}
        self.assertEqual(set(by), {("KTI", "VOR-DME"), ("WGM", "NDB"), ("ZUE", "VORTAC"), ("MIL", "TACAN")})
        self.assertEqual(by[("KTI", "VOR-DME")]["frequency"], "113.50 MHz Ch 82X")
        self.assertEqual(by[("KTI", "VOR-DME")]["country_code"], "AT")
        self.assertEqual(by[("ZUE", "VORTAC")]["frequency"], "110.05 MHz Ch 37Y")
        self.assertEqual(by[("ZUE", "VORTAC")]["country_code"], "CH")
        self.assertEqual(by[("MIL", "TACAN")]["name"], "MIL")
        self.assertTrue(all(r["source"] == "OFMA_OFMX_2612" for r in rows))

    def test_same_ident_far_apart_stays_separate(self):
        a = {"kind": "VOR", "ident": "ABC", "name": "A", "lat": 47.0, "lon": 8.0, "frequency": "112.00 MHz",
             "elevation_ft": "", "feature_region": "LSAS", "package_region": "LS"}
        b = {**a, "kind": "DME", "lat": 48.0, "frequency": "Ch 57X"}
        self.assertEqual(sorted(r["type"] for r in nav.merge([a, b], "2026-11-26", "2612")), ["DME", "VOR"])

    def test_duplicates_across_a_rounding_boundary_and_runway_dmes(self):
        base = {"kind": "VOR", "ident": "BLM", "name": "BALE-MULHOUSE", "lat": 47.632806, "lon": 7.4995,
                "frequency": "117.45 MHz", "elevation_ft": "886", "feature_region": "LFEE", "package_region": "LS"}
        home_copy = {**base, "name": "BALE", "lat": 47.632792, "lon": 7.499492, "package_region": "LF"}
        dme = {**base, "kind": "DME", "lat": 47.6328, "lon": 7.4996, "frequency": "Ch 121Y", "package_region": "LF"}
        runway_dme = {**dme, "name": "BALE-MULHOUSE 33", "lat": 47.596389, "lon": 7.522222, "frequency": ""}
        far_dme = {**dme, "lat": 47.62, "lon": 7.49, "frequency": "Ch 99X"}  # 1.5 km away: a different station
        rows = nav.merge([base, home_copy, runway_dme, far_dme, dme], "2026-11-26", "2612")
        self.assertEqual(sorted((r["type"], r["name"], r["frequency"]) for r in rows),
                         [("DME", "BALE-MULHOUSE", "Ch 99X"), ("VOR-DME", "BALE", "117.45 MHz Ch 121Y")])

    def test_airac_window(self):
        self.assertEqual(nav.airac_window("2612"), ("2026-11-26", "2026-12-30"))
        self.assertEqual(nav.airac_window("2701"), ("2027-01-21", "2027-02-24"))


class RunAndRegisterTests(unittest.TestCase):
    def test_run_reuses_recorded_packages_then_register_and_gate(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            archives = d / "archives"
            archives.mkdir()
            packages = {"LO": package("lovv", LOVV), "LS": package("lsas", LSAS)}
            recorded = []
            for region, raw in packages.items():
                (archives / f"{region.lower()}.zip").write_bytes(raw)
                recorded.append({"region": region, "cycle": "2612", "sha256": hashlib.sha256(raw).hexdigest(),
                                 "downloadUrl": f"https://snapshots.openflightmaps.org/live/2612/ofmx/{region}.zip"})
            (d / "vfr_meta.json").write_text(json.dumps({"sources": recorded}))
            (d / "config.json").write_text(json.dumps({"airac": "2612", "regions": [source("LO", "LOVV", "lovv"),
                                                                                      source("LS", "LSAS", "lsas")]}))
            out = d / "navigation" / "ofma"
            with mock.patch.object(nav.ofmx, "ARCHIVES", archives), mock.patch.object(nav, "MIN_NAVAIDS", 1), \
                    mock.patch.object(nav.ofmx, "resolve_ofmx_source", side_effect=AssertionError("no download")):
                self.assertEqual(nav.run(out, d / "config.json", d / "vfr_meta.json"), 0)
            meta = json.loads((out / "meta.json").read_text())
            self.assertEqual(meta["files"]["navaids.csv"]["recordCount"], 4)
            self.assertEqual((meta["effectiveDate"], meta["expiryDate"]), ("2026-11-26", "2026-12-30"))
            self.assertEqual(meta["errors"], [])
            with (out / "navaids.csv").open(newline="", encoding="utf-8") as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual(list(rows[0].keys()), nav.nasr.NAVAID_COLUMNS)

            manifest = d / "navigation_manifest.json"
            manifest.write_text(json.dumps({"datasets": [], "capabilities": {}}))
            entry = reg.register(date(2026, 12, 1), out, manifest)
            self.assertTrue(entry["available"])
            self.assertEqual(entry["licenseStatus"], "commercial_use_permitted_subject_to_OFMA_GUL")
            self.assertIsNone(redistribution_block_reason(entry, personal_scope=False))  # commercial tier
            validated = validate_manifest(d, manifest)
            self.assertEqual([v["id"] for v in validated], ["ofma_navaids"])
            expired = reg.register(date(2026, 12, 31), out, manifest)
            self.assertFalse(expired["available"])
            self.assertNotIn("downloadUrl", expired)

    def test_run_refuses_a_sudden_drop(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            archives = d / "archives"
            archives.mkdir()
            raw = package("lsas", LSAS)
            (archives / "ls.zip").write_bytes(raw)
            (d / "vfr_meta.json").write_text(json.dumps({"sources": [
                {"region": "LS", "cycle": "2612", "sha256": hashlib.sha256(raw).hexdigest(), "downloadUrl": "x"}]}))
            (d / "config.json").write_text(json.dumps({"airac": "2612", "regions": [source("LS", "LSAS", "lsas")]}))
            out = d / "ofma"
            out.mkdir()
            (out / "meta.json").write_text(json.dumps({"files": {"navaids.csv": {"recordCount": 100}}}))
            with mock.patch.object(nav.ofmx, "ARCHIVES", archives), mock.patch.object(nav, "MIN_NAVAIDS", 1):
                with self.assertRaises(SystemExit):
                    nav.run(out, d / "config.json", d / "vfr_meta.json")
            self.assertFalse((out / "navaids.csv").exists())

    def test_register_rejects_tampered_file_and_unregisters_missing(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            out = d / "ofma"
            out.mkdir()
            (out / "navaids.csv").write_text(",".join(nav.nasr.NAVAID_COLUMNS) + "\n")
            (out / "meta.json").write_text(json.dumps({"files": {"navaids.csv": {"recordCount": 5, "sha256": "0"}},
                                                       "effectiveDate": "2026-11-26", "expiryDate": "2026-12-30"}))
            manifest = d / "m.json"
            manifest.write_text(json.dumps({"datasets": [{"id": "ofma_navaids"}], "capabilities": {}}))
            with self.assertRaises(ValueError):
                reg.register(date(2026, 12, 1), out, manifest)
            self.assertIsNone(reg.register(date(2026, 12, 1), d / "missing", manifest))
            data = json.loads(manifest.read_text())
            self.assertEqual(data["datasets"], [])
            self.assertFalse(data["capabilities"]["ofmaNavaids"])


if __name__ == "__main__":
    unittest.main()
