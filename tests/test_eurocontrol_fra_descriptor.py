import io
import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

try:
    import openpyxl  # noqa: F401
except ImportError:  # pragma: no cover
    openpyxl = None

import build_eurocontrol_fra_descriptor as fra  # noqa: E402
import enforce_app_manifest_rights as gate  # noqa: E402
import register_eurocontrol_fra_manifest as reg  # noqa: E402
from commercial_rights import redistribution_block_reason  # noqa: E402

ECAC_PAGE = fra.mon.SOURCES["ECAC"]
MUAC_PAGE = fra.mon.SOURCES["MUAC"]
FILES = "https://www.eurocontrol.int/sites/default/files"
ECAC_HTML = f"""<html><body>
<a href="/sites/default/files/2026-10/eurocontrol-airac-2611-fra-points-29-oct-2026.xlsx">Download</a>
<a href="/sites/default/files/2026-10/eurocontrol-airac-2612-fra-points-26-nov-2026.xlsx">Download</a>
<a href="/sites/default/files/2026-11/eurocontrol-airac-2613-fra-points-24-dec-2026.xlsx">Download</a>
<a href="/sites/default/files/2025-11/eurocontrol-airac-2512-fra-points-25-december2025.xlsx">Download</a>
<a href="/about.pdf">not a workbook</a>
</body></html>"""
MUAC_HTML = """<a href="/sites/default/files/2026-11/eurocontrol-muac-fra-points-airac-2612-effective-26-nov-2026.xlsx">
Download</a>"""
ECAC_HEADER = ["FRA Point", "FRA Point Latitude", "FRA Point Longitude", "Point Type", "FRA Relevance En-Route",
               "FRA Relevance ARR/DEP", "Arrival Airport", "Departure Airport", "Level Availability", "Remarks"]


def workbook(header, rows, extra_sheet=None) -> bytes:
    from openpyxl import Workbook
    wb = Workbook()
    wb.active.title = extra_sheet or "COVER"
    ws = wb.create_sheet("FRA Points")
    ws.append(header)
    for row in rows:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def ecac(n=1200):
    return workbook(ECAC_HEADER, [[f"P{i:04d}", f"N{45 + i % 10:02d}3000", f"E{5 + i % 10:03d}1500", "I", "EX",
                                   "", "", "", "FL245-FL660", f"remark {i}"] for i in range(n)])


def muac(n=300):
    return workbook(["FRA Point", "FRA Relevance", "Source AIP", "Remarks"],
                    [[f"P{i:04d}", "E" if i % 2 else "X", "EBBU", f"note {i}"] for i in range(n)], "Introduction")


@unittest.skipIf(openpyxl is None, "openpyxl not installed")
class BuildTests(unittest.TestCase):
    def fetcher(self, files, log=None):
        def fetch(url, *args, **kwargs):
            if log is not None:
                log.append(url)
            if url == ECAC_PAGE:
                return ECAC_HTML.encode()
            if url == MUAC_PAGE:
                return MUAC_HTML.encode()
            name = url.rsplit("/", 1)[-1]
            if name in files:
                value = files[name]
                if isinstance(value, Exception):
                    raise value
                return value
            raise AssertionError(f"unexpected download {url}")
        return fetch

    def files(self):
        return {"eurocontrol-airac-2612-fra-points-26-nov-2026.xlsx": ecac(),
                "eurocontrol-airac-2613-fra-points-24-dec-2026.xlsx": ecac(1300),
                "eurocontrol-muac-fra-points-airac-2612-effective-26-nov-2026.xlsx": muac()}

    def test_descriptor_points_to_source_and_never_copies_points(self):
        log = []
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "fra_points_source.json"
            desc = fra.build(date(2026, 12, 1), self.fetcher(self.files(), log), out)
            self.assertNotIn(f"{FILES}/2026-10/eurocontrol-airac-2611-fra-points-29-oct-2026.xlsx", log)
            stored = json.loads(out.read_text())
            self.assertEqual(stored["accessMode"], "app_downloads_workbook_from_source")
            self.assertEqual(stored["tier"], "personal_use_only")
            self.assertEqual((stored["effectiveDate"], stored["expiryDate"]), ("2026-11-26", "2026-12-23"))
            ecac_src, muac_src = stored["sources"]
            self.assertEqual(ecac_src["current"]["url"],
                             f"{FILES}/2026-10/eurocontrol-airac-2612-fra-points-26-nov-2026.xlsx")
            self.assertEqual(ecac_src["current"]["airac"], "2612")
            self.assertEqual(ecac_src["next"]["effectiveDate"], "2026-12-24")
            self.assertEqual(ecac_src["next"]["airac"], "2613")
            self.assertEqual(ecac_src["current"]["rowCount"], 1200)
            self.assertEqual(ecac_src["current"]["columns"]["FRA Point Longitude"], 2)
            self.assertTrue(ecac_src["current"]["hasCoordinates"])
            self.assertEqual(muac_src["current"]["airac"], "2612")
            self.assertFalse(muac_src["current"]["hasCoordinates"])
            self.assertIsNone(muac_src["next"])
            self.assertEqual(len(ecac_src["current"]["sha256"]), 64)
            # Only metadata is stored: no point identifier from the workbook appears in the descriptor.
            self.assertNotIn("P0001", out.read_text())
            self.assertEqual(desc["id"], "eurocontrol_fra_points")

    def test_unchanged_descriptor_is_not_rewritten(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "fra.json"
            files = self.files()
            fra.build(date(2026, 12, 1), self.fetcher(files), out)
            first = out.read_text()
            with mock.patch.object(fra, "datetime") as clock:
                clock.now.return_value.isoformat.return_value = "2099-01-01T00:00:00+00:00"
                fra.build(date(2026, 12, 1), self.fetcher(files), out)
            self.assertEqual(out.read_text(), first)

    def test_broken_next_workbook_does_not_block_current(self):
        files = self.files()
        files["eurocontrol-airac-2613-fra-points-24-dec-2026.xlsx"] = b"not a workbook" * 1000
        with tempfile.TemporaryDirectory() as d:
            desc = fra.build(date(2026, 12, 1), self.fetcher(files), Path(d) / "fra.json")
        self.assertIsNone(desc["sources"][0]["next"])
        self.assertIsNotNone(desc["sources"][0]["current"])

    def test_layout_change_fails_closed(self):
        files = self.files()
        files["eurocontrol-airac-2612-fra-points-26-nov-2026.xlsx"] = workbook(
            ["Point", "Lat", "Lon"], [["P1", "N450000", "E0050000"]] * 1500)
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(RuntimeError):
                fra.build(date(2026, 12, 1), self.fetcher(files), Path(d) / "fra.json")
            self.assertFalse((Path(d) / "fra.json").exists())


class NameAndCycleTests(unittest.TestCase):
    def test_effective_dates_from_every_name_style(self):
        cases = {
            "eurocontrol-airac-2612-fra-points-26-nov-2026.xlsx": date(2026, 11, 26),
            "eurocontrol-airac-2610-fra-points-01oct2026.xlsx": date(2026, 10, 1),
            "eurocontrol-airac-2609-fra-points-03-sept-2026.xlsx": date(2026, 9, 3),
            "eurocontrol-airac-2601-fra-points-22-january-2026.xlsx": date(2026, 1, 22),
            "eurocontrol-2412-fra-points-28nov2024_0.xlsx": date(2024, 11, 28),
            "eurocontrol-muac-fra-points-airac-2612-effective-26-nov-2026.xlsx": date(2026, 11, 26),
        }
        for name, expected in cases.items():
            self.assertEqual(fra.effective_from_name(name), expected, name)

    def test_airac_comes_from_the_date_not_the_file_name(self):
        name = "eurocontrol-airac-2512-fra-points-25-december2025.xlsx"
        self.assertEqual(fra.airac_from_name(name), "2512")
        self.assertEqual(fra.airac_of(fra.effective_from_name(name)), "2513")
        self.assertEqual(fra.airac_of(date(2020, 12, 31)), "2014")  # a 14-cycle year
        self.assertEqual(fra.airac_of(date(2027, 1, 21)), "2701")

    def test_choose_current_and_next(self):
        links = fra.links(ECAC_PAGE, ECAC_HTML)
        self.assertEqual(len(links), 4)
        current, upcoming = fra.choose(links, date(2026, 12, 1))
        self.assertEqual((current["effectiveDate"], upcoming["effectiveDate"]), (date(2026, 11, 26), date(2026, 12, 24)))
        current, upcoming = fra.choose(links, date(2026, 12, 24))
        self.assertEqual((current["effectiveDate"], upcoming), (date(2026, 12, 24), None))


class RegisterAndGateTests(unittest.TestCase):
    def descriptor(self, effective="2026-11-26", expiry="2026-12-23"):
        src = {"current": {"url": "https://www.eurocontrol.int/x.xlsx", "airac": "2612", "effectiveDate": effective,
                           "expiryDate": expiry, "sha256": "a" * 64, "rowCount": 27843}}
        return {"accessMode": "app_downloads_workbook_from_source", "license": "EUROCONTROL publication.",
                "attribution": "Source: EUROCONTROL", "effectiveDate": effective, "expiryDate": expiry,
                "sources": [{"area": "ECAC", "publicationPage": ECAC_PAGE, **src},
                            {"area": "MUAC", "publicationPage": MUAC_PAGE,
                             "current": {**src["current"], "rowCount": 260}}]}

    def setup_repo(self, d, descriptor):
        path = Path(d) / reg.REL
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps(descriptor))
        manifest = Path(d) / "navigation_manifest.json"
        manifest.write_text(json.dumps({"datasets": [], "capabilities": {}}))
        return manifest

    def test_personal_tier_only(self):
        with tempfile.TemporaryDirectory() as d:
            manifest = self.setup_repo(d, self.descriptor())
            entry = reg.register(date(2026, 12, 1), Path(d), manifest)
            self.assertTrue(entry["available"])
            self.assertTrue(entry["descriptorOnly"])
            self.assertEqual(entry["sourceRowCount"], 27843)
            self.assertEqual(entry["sourceRowCountsByArea"], {"ECAC": 27843, "MUAC": 260})
            self.assertTrue(entry["downloadUrl"].endswith(reg.REL))
            self.assertIsNone(redistribution_block_reason(entry, personal_scope=True))
            self.assertIsNotNone(redistribution_block_reason(entry, personal_scope=False))

            with mock.patch.object(gate, "personal_scope_active", return_value=True):
                gate.enforce(manifest, date(2026, 12, 1))
            data = json.loads(manifest.read_text())
            layer = next(l for l in data["layers"] if l["id"] == "fra_points_eurocontrol")
            self.assertTrue(layer["userToggle"])
            self.assertEqual(layer["tier"], "personal_use_only")
            self.assertEqual(layer["recordCount"], 27843)
            self.assertIn("fra_points_eurocontrol", data["masterSwitches"]["personalUseData"]["layers"])
            self.assertTrue(data["capabilities"]["eurocontrolFraPoints"])

            with mock.patch.object(gate, "personal_scope_active", return_value=False):
                gate.enforce(manifest, date(2026, 12, 1))
            data = json.loads(manifest.read_text())
            fra_entry = next(x for x in data["datasets"] if x["id"] == "eurocontrol_fra_points")
            self.assertFalse(fra_entry["available"])
            self.assertNotIn("downloadUrl", fra_entry)
            self.assertFalse(data["capabilities"]["eurocontrolFraPoints"])
            layer = next(l for l in data["layers"] if l["id"] == "fra_points_eurocontrol")
            self.assertFalse(layer["userToggle"])

    def test_expired_descriptor_is_not_downloadable(self):
        with tempfile.TemporaryDirectory() as d:
            manifest = self.setup_repo(d, self.descriptor("2026-10-29", "2026-11-25"))
            entry = reg.register(date(2026, 12, 1), Path(d), manifest)
            self.assertFalse(entry["available"])
            self.assertNotIn("downloadUrl", entry)

    def test_missing_descriptor_unregisters(self):
        with tempfile.TemporaryDirectory() as d:
            manifest = Path(d) / "m.json"
            manifest.write_text(json.dumps({"datasets": [{"id": "eurocontrol_fra_points"}], "capabilities": {}}))
            self.assertIsNone(reg.register(date(2026, 12, 1), Path(d), manifest))
            data = json.loads(manifest.read_text())
            self.assertEqual(data["datasets"], [])
            self.assertFalse(data["capabilities"]["eurocontrolFraPoints"])


if __name__ == "__main__":
    unittest.main()
