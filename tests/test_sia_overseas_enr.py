import gzip
import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "pipeline"))
sys.path.insert(0, str(ROOT / "tests"))

import import_sia_overseas_enr as ovs  # noqa: E402
import register_sia_overseas_manifest as reg  # noqa: E402
from commercial_rights import redistribution_block_reason  # noqa: E402
from test_sia_enr_parse import AIRSPACE, FIXES, NAVAIDS, ROUTES, table  # noqa: E402

CATALOG = ("ZIP eAIP complet AIRAC 12/26 0,00 € en vigueur du 26/11/2026 au 23/12/2026 "
           "ZIP eAIP complet AIRAC 11/26 0,00 € en vigueur du 29/10/2026 au 25/11/2026")
LICENCE = ("tous les produits des sous rubriques Licence Ouverte commerciales ou non redistribuer "
           "produit ou application date de derniere mise a jour zones geographiques UAS")
HOMES = {
    "CAR-SAM-NAM": "init('CAR-SAM-NAM','2026','10','29','5')",
    "PAC-N": "init('PAC-N','2026','11','26','2')",
    "PAC-P": "<script>init('PAC-P', '2026', '09', '03', '7');</script>",
    "RUN": "init('RUN','2026','11','26','4')",
}
# A Polynesian route with a point published as a symbol only (no name): it gets its ICAO coordinate name.
PACIFIC_ROUTES = table(
    ["Désignation de la Route {RNP}", "Notes"],
    ["", "A2", ""],
    ["▲", "ABC (ABC)", "17°00'00\"S 149°00'00\"W"],
    ["", "RNAV 5", "090"],
    ["", ""],
    ["", "FL 195"],
    ["FL 95"],
    ["▲", "", "15°00'00\"S 148°31'00\"W"],
    ["RNAV 5", "090"],
    ["FL 195"],
    ["FL 95"],
    ["▲", "GHI (GHI)", "14°00'00\"S 148°00'00\"W"],
)


def getter_for(pages_by_region, requested=None):
    def getter(url):
        if requested is not None:
            requested.append(url)
        if url.endswith("eaip.html"):
            return CATALOG
        if "produits-numeriques-en-libre-disposition.html" in url:
            return LICENCE
        for region, home in HOMES.items():
            if url.endswith(f"/{region}/home.html"):
                return home
        for region, pages in pages_by_region.items():
            if f"/{region}/AIRAC-" in url:
                return pages.get(url.rsplit("/", 1)[-1])
        return None
    return getter


class HelperTests(unittest.TestCase):
    def test_coordinate_name(self):
        self.assertEqual(ovs.coordinate_name(-15.0, -148.516667), "1500S14831W")
        self.assertEqual(ovs.coordinate_name(16.25, -61.5), "1615N06130W")
        self.assertEqual(ovs.coordinate_name(-20.999, 55.999), "2100S05600E")  # rounds to whole minutes

    def test_named(self):
        self.assertTrue(ovs.named("TBO"))
        self.assertTrue(ovs.named("ABENO"))
        self.assertFalse(ovs.named(""))
        self.assertFalse(ovs.named("▲"))
        self.assertFalse(ovs.named("TOO LONG NAME"))

    def test_territory(self):
        self.assertEqual(ovs.territory("PAC-P", -17.55, -149.6), ("PF", "NT"))
        self.assertEqual(ovs.territory("PAC-N", -22.0, 166.2), ("NC", "NW"))
        self.assertEqual(ovs.territory("PAC-N", -13.24, -176.2), ("WF", "NL"))
        self.assertEqual(ovs.territory("RUN", -20.9, 55.5), ("RE", "FM"))
        self.assertEqual(ovs.territory("RUN", -12.8, 45.28), ("YT", "FM"))
        self.assertEqual(ovs.territory("CAR-SAM-NAM", 4.82, -52.36), ("GF", "SO"))
        self.assertEqual(ovs.territory("CAR-SAM-NAM", 46.76, -56.17), ("PM", "LF"))
        self.assertEqual(ovs.territory("CAR-SAM-NAM", 14.59, -61.0), ("MQ", "TF"))
        self.assertEqual(ovs.territory("CAR-SAM-NAM", 16.27, -61.53), ("GP", "TF"))
        self.assertEqual(ovs.territory("CAR-SAM-NAM", 17.9, -62.85), ("BL", "TF"))
        self.assertEqual(ovs.territory("CAR-SAM-NAM", 18.1, -63.05), ("MF", "TF"))

    def test_region_folder(self):
        root = "https://example.test/eAIP_26_NOV_2026"
        folder = ovs.region_folder(root, "PAC-P", getter_for({}))
        self.assertEqual(folder["folderDate"], "2026-09-03")
        self.assertEqual(folder["amendment"], 7)
        self.assertEqual(folder["base"], f"{root}/PAC-P/AIRAC-2026-09-03")
        self.assertIsNone(ovs.region_folder(root, "NOWHERE", getter_for({})))

    def test_localise_renames_unnamed_route_points_and_sets_territory(self):
        tables = {
            "fixes": [{"ident": "ABC", "latitude": "-17.0", "longitude": "-149.0", "state_code": "FR",
                       "icao_region_code": "LF"},
                      {"ident": "", "latitude": "-15.0", "longitude": "-148.5", "state_code": "FR",
                       "icao_region_code": "LF"}],
            "navaids": [{"ident": "TBO", "latitude": "-17.55", "longitude": "-149.6", "state_code": "FR",
                         "country_code": "FR"}],
            "airway_segments": [{"from_ident": "ABC", "from_latitude": "-17.0", "from_longitude": "-149.0",
                                 "to_ident": "▲", "to_latitude": "-15.0", "to_longitude": "-148.516667",
                                 "from_kind": "", "to_kind": ""}],
        }
        out = ovs.localise("PAC-P", "2026-09-03", tables)
        self.assertEqual([f["ident"] for f in out["fixes"]], ["ABC"])
        self.assertEqual((out["fixes"][0]["state_code"], out["fixes"][0]["icao_region_code"]), ("PF", "NT"))
        self.assertEqual((out["navaids"][0]["state_code"], out["navaids"][0]["country_code"]), ("PF", "PF"))
        seg = out["airway_segments"][0]
        self.assertEqual((seg["to_ident"], seg["to_kind"], seg["from_kind"]), ("1500S14831W", "coordinate", ""))
        self.assertEqual(seg["source"], "SIA_eAIP_PAC-P_2026-09-03")
        self.assertEqual(seg["airway_location"], "PAC-P")

    def test_drop_guard(self):
        ovs.check("RUN", "fixes", 40, {"RUN": {"fixes": 50}})
        with self.assertRaises(ovs.OverseasError):
            ovs.check("RUN", "fixes", 30, {"RUN": {"fixes": 50}})
        with self.assertRaises(ovs.OverseasError):
            ovs.check("RUN", "navaids", 2, {})


class EndToEndTests(unittest.TestCase):
    PAGES = {"FR-ENR-4.4-fr-FR.html": FIXES, "FR-ENR-4.1-fr-FR.html": NAVAIDS,
             "FR-ENR-3.2-fr-FR.html": ROUTES, "FR-ENR-2.1-fr-FR.html": AIRSPACE}

    def setUp(self):
        self.saved = dict(ovs.MIN_COUNTS)
        ovs.MIN_COUNTS.update({k: 1 for k in self.saved})

    def tearDown(self):
        ovs.MIN_COUNTS.update(self.saved)

    def pages(self):
        regions = {r: dict(self.PAGES) for r in ovs.REGIONS}
        regions["PAC-P"]["FR-ENR-3.2-fr-FR.html"] = PACIFIC_ROUTES
        return regions

    def test_import_register_and_gate(self):
        requested = []
        with tempfile.TemporaryDirectory() as d:
            nav, air = Path(d) / "n", Path(d) / "a"
            code = ovs.run(nav, air, getter=getter_for(self.pages(), requested), today=date(2026, 12, 1))
            self.assertEqual(code, 0)
            # The current issue root is used for every region, through the folder each home.html announces.
            self.assertIn("https://www.sia.aviation-civile.gouv.fr/media/dvd/eAIP_26_NOV_2026/PAC-P/home.html", requested)
            self.assertTrue(any("/PAC-P/AIRAC-2026-09-03/html/eAIP/FR-ENR-3.2-fr-FR.html" in u for u in requested))
            meta = json.loads((nav / "meta.json").read_text())
            self.assertEqual((meta["effectiveDate"], meta["expiryDate"]), ("2026-11-26", "2026-12-23"))
            self.assertEqual(meta["licenseStatus"], "verified_commercial_open_licence")
            self.assertEqual([r["region"] for r in meta["regions"]], list(ovs.REGIONS))
            segments = (nav / "airway_segments.csv").read_text()
            self.assertIn("1500S14831W,coordinate", segments)
            fixes = (nav / "fixes.csv").read_text()
            self.assertIn(",PF,NT,", fixes)
            index = json.loads((air / "index.json").read_text())
            self.assertEqual([r["region"] for r in index["regions"]], list(ovs.REGIONS))
            pack = json.loads(gzip.decompress((air / "RUN.json.gz").read_bytes()))
            self.assertTrue(all(f["id"].startswith("RUN:") for f in pack["features"]))

            manifest = Path(d) / "manifest.json"
            manifest.write_text(json.dumps({"datasets": [], "capabilities": {}}))
            inside = reg.register(date(2026, 12, 1), nav, air / "index.json", manifest)
            self.assertEqual({e["id"] for e in inside}, {"sia_overseas_fixes", "sia_overseas_navaids",
                                                          "sia_overseas_airway_segments", "sia_overseas_airspace"})
            for entry in inside:
                self.assertTrue(entry["available"])
                self.assertIsNone(redistribution_block_reason(entry, personal_scope=False))  # commercial tier
            caps = json.loads(manifest.read_text())["capabilities"]
            self.assertTrue(all(caps[k] for k in ("siaOverseasFixes", "siaOverseasNavaids",
                                                  "siaOverseasAirwaySegments", "siaOverseasAirspace")))
            after = reg.register(date(2026, 12, 24), nav, air / "index.json", manifest)
            self.assertFalse(any(e["available"] or "downloadUrl" in e for e in after))

    def test_missing_region_folder_publishes_nothing(self):
        def getter(url):
            return None if url.endswith("/RUN/home.html") else base(url)
        base = getter_for(self.pages())
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ovs.OverseasError):
                ovs.run(Path(d) / "n", Path(d) / "a", getter=getter, today=date(2026, 12, 1))
            self.assertFalse((Path(d) / "n").exists())
            self.assertFalse((Path(d) / "a").exists())

    def test_unreachable_skips_cleanly(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(ovs.run(Path(d) / "n", Path(d) / "a", getter=lambda url: None), 0)
            self.assertFalse((Path(d) / "n").exists())

    def test_register_without_files_unregisters(self):
        with tempfile.TemporaryDirectory() as d:
            manifest = Path(d) / "manifest.json"
            manifest.write_text(json.dumps({"datasets": [{"id": "sia_overseas_fixes"}, {"id": "sia_overseas_airspace"}],
                                            "capabilities": {}}))
            reg.register(date(2026, 12, 1), Path(d) / "none", Path(d) / "none.json", manifest)
            self.assertEqual(json.loads(manifest.read_text())["datasets"], [])


if __name__ == "__main__":
    unittest.main()
