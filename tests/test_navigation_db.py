import json
import sqlite3
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import build_navigation_db as nd  # noqa: E402
import publish_navigation_db as pub  # noqa: E402
import register_navigation_db_manifest as reg  # noqa: E402


class HelperTests(unittest.TestCase):
    def test_spatial_cell_matches_the_app(self):
        self.assertEqual(nd.spatial_cell(42.120189, -71.141761), 264217)  # example from the app's own database
        self.assertEqual(nd.spatial_cell(-33.9, 151.2), 112662)

    def test_frequency_khz(self):
        self.assertEqual(nd.frequency_khz("117.05", "VOR-DME"), 117050)
        self.assertEqual(nd.frequency_khz("373", "NDB"), 373)
        self.assertEqual(nd.frequency_khz("113.50 MHz Ch 82X", "VOR-DME"), 113500)
        self.assertEqual(nd.frequency_khz("342 kHz", "NDB"), 342)
        self.assertIsNone(nd.frequency_khz("", "DME"))

    def test_airway_limits_never_null(self):
        self.assertEqual(nd.airway_limits({"airway_id": "Q230", "airway_family": "Q", "airway_location": "ED-ED", "min_enroute_alt_ft": "5000"}),
                         (5000, 60000))
        self.assertEqual(nd.airway_limits({"airway_family": "J", "airway_location": "C", "min_enroute_alt_ft": ""}),
                         (18000, 60000))
        self.assertEqual(nd.airway_limits({"airway_family": "V", "airway_location": "C", "min_enroute_alt_ft": "5000"}),
                         (5000, 17999))
        self.assertEqual(nd.airway_limits({"airway_id": "UN859", "airway_family": "UN", "airway_location": "FR",
                                           "min_enroute_alt_ft": "19500"}), (19500, 60000))


class BuildTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = Path(cls.tmp.name)
        cls.report = nd.build(ROOT, cls.out, "personal", version=20261212, built_at="2026-12-12T06:00:00Z")
        cls.con = sqlite3.connect(cls.out / "navigation.db")

    @classmethod
    def tearDownClass(cls):
        cls.con.close()
        cls.tmp.cleanup()

    def test_passes_the_app_checks_and_keeps_coverage(self):
        meta = dict(self.con.execute("SELECT key, value FROM metadata"))
        self.assertEqual((meta["schema_version"], meta["db_version"]), ("1", "20261212"))
        self.assertRegex(meta["airac_cycle"], r"^\d{4}$")
        for table, minimum in nd.BUILT_IN_ROWS.items():
            self.assertGreaterEqual(self.report["rows"][table], minimum, table)
        self.assertEqual(self.con.execute("PRAGMA page_size").fetchone()[0], 4096)
        self.assertEqual(self.con.execute("PRAGMA user_version").fetchone()[0], 0)
        self.assertTrue(self.con.execute("SELECT COUNT(*) FROM sqlite_stat1").fetchone()[0] > 0)

    def test_no_nulls_in_text_columns_and_known_values(self):
        for table, cols in (("airports", "iata,icao,time_zone,name,runway_pair,airport_type,iso_country"),
                            ("navaids", "ident,name,type,iso_country,usage_type,associated_airport"),
                            ("waypoints", "fix_id,name,region,source"), ("airways", "airway_id,from_fix,to_fix,source")):
            for col in cols.split(","):
                n = self.con.execute(f"SELECT COUNT(*) FROM {table} WHERE {col} IS NULL").fetchone()[0]
                self.assertEqual(n, 0, f"{table}.{col}")
        types = {t for (t,) in self.con.execute("SELECT DISTINCT type FROM navaids")}
        self.assertLessEqual(types, nd.NAVAID_TYPES)
        kinds = {t for (t,) in self.con.execute("SELECT DISTINCT proc_type FROM procedures")}
        self.assertEqual(kinds, {"SID", "STAR", "APPROACH"})
        self.assertGreater(self.con.execute("SELECT COUNT(*) FROM procedures WHERE source LIKE 'SIA_FRANCE_%'").fetchone()[0], 0)
        self.assertGreater(self.con.execute("SELECT COUNT(*) FROM procedures WHERE source LIKE 'DFS_AIXM_%'").fetchone()[0], 0)

    def test_airac_navaid_replaces_the_ourairports_station(self):
        rows = self.con.execute("SELECT name, frequency_khz, associated_airport FROM navaids "
                                "WHERE ident = 'PGS' AND iso_country = 'FR'").fetchall()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][1], 117050)

    def test_verified_fixes_first_class(self):
        n = self.con.execute("SELECT COUNT(*) FROM waypoints WHERE is_verified_airac = 1").fetchone()[0]
        self.assertGreater(n, 63875)
        dup = self.con.execute("SELECT COUNT(*) FROM waypoints w JOIN waypoints v ON v.fix_id = w.fix_id "
                               "AND v.is_verified_airac = 1 AND w.is_verified_airac = 0 "
                               "AND abs(v.latitude - w.latitude) < 0.05 AND abs(v.longitude - w.longitude) < 0.05"
                               ).fetchone()[0]
        self.assertEqual(dup, 0)

    def test_commercial_mode_leaves_out_personal_sources(self):
        rows, counts = nd.waypoints(ROOT, "commercial")
        self.assertNotIn("FLIGHTGEAR_2012", counts)


    def test_boston_robuc3_arrival_connects_to_ils_04r_final_and_runway(self):
        def legs(airport, kind, procedure, route_type, transition):
            return self.con.execute(
                "SELECT seq, fix_id, path_terminator FROM procedures "
                "WHERE airport_icao=? AND proc_type=? AND procedure_id=? "
                "AND route_type=? AND transition_id=? ORDER BY seq",
                (airport, kind, procedure, route_type, transition)
            ).fetchall()

        star_runway = legs("KBOS", "STAR", "ROBUC3", "6", "RW04R")
        star_common = legs("KBOS", "STAR", "ROBUC3", "5", "")
        self.assertTrue(star_common, "ROBUC3 common STAR segment missing")
        self.assertEqual(star_common[0][1], "ROBUC")
        self.assertEqual(star_common[-1][1], "JOODY")
        self.assertTrue(star_runway, "ROBUC3 RW04R STAR runway transition missing")
        self.assertEqual(star_runway[0][1], "JOODY")
        self.assertEqual(star_runway[-1][1], "GOSHI")
        self.assertEqual(star_runway[-1][2], "FM")

        approach_transition = legs("KBOS", "APPROACH", "I04R", "A", "GOSHI")
        self.assertTrue(approach_transition, "I04R GOSHI approach transition missing")
        self.assertEqual(approach_transition[0][1], "GOSHI")
        self.assertEqual(approach_transition[-1][1], "WINNI")

        final_segment = legs("KBOS", "APPROACH", "I04R", "I", "")
        self.assertTrue(final_segment, "I04R final approach segment missing")
        self.assertEqual(final_segment[0][1], "WINNI")
        runway = [row for row in final_segment if row[1] == "RW04R"]
        self.assertTrue(runway, "ILS 04R runway threshold leg missing")
        self.assertEqual(runway[0][2], "CF")
        self.assertTrue(any(row[1] == "WAXEN" for row in final_segment),
                        "missed-approach continuation after runway not retained")

    def test_jfk_skorr6_sid_transition_connects_at_skorr(self):
        def legs(transition):
            return self.con.execute(
                "SELECT seq, fix_id, path_terminator FROM procedures "
                "WHERE airport_icao='KJFK' AND proc_type='SID' "
                "AND procedure_id='SKORR6' "
                "AND transition_id=? ORDER BY seq", (transition,)
            ).fetchall()

        runway = [row for row in legs("RW31B") if row[0] == 10 or row[1] == "SKORR"]
        enroute = legs("YNKEE")
        self.assertTrue(runway, "SKORR6 RW31B runway transition missing")
        self.assertTrue(enroute, "SKORR6 YNKEE transition missing")
        self.assertEqual(runway[-1][1], "SKORR")
        self.assertEqual(enroute[0][1], "SKORR")
        self.assertEqual(enroute[-1][1], "YNKEE")


class PublishTests(unittest.TestCase):
    report = {"airacCycle": "2612", "mode": "personal", "inputsSha256": "a", "version": 20261212}

    def test_decide(self):
        self.assertTrue(pub.decide(self.report, None, date(2026, 12, 12))[0])
        same = {"airacCycle": "2612", "licenseMode": "personal", "inputsSha256": "a", "version": 20261210}
        self.assertFalse(pub.decide(self.report, same, date(2026, 12, 12))[0])
        self.assertFalse(pub.decide(self.report, {**same, "inputsSha256": "b"}, date(2026, 12, 12))[0])
        self.assertTrue(pub.decide(self.report, {**same, "inputsSha256": "b"}, date(2026, 12, 17))[0])
        self.assertTrue(pub.decide(self.report, {**same, "airacCycle": "2611"}, date(2026, 12, 12))[0])
        self.assertTrue(pub.decide(self.report, same, date(2026, 12, 12), force=True)[0])

    def test_personal_build_is_not_offered_outside_personal_scope(self):
        with tempfile.TemporaryDirectory() as d:
            desc, man = Path(d) / "db.json", Path(d) / "m.json"
            desc.write_text(json.dumps({"file": "navigation/navigation.db", "sha256": "x", "version": 1,
                                        "airacCycle": "2612", "licenseMode": "personal"}))
            man.write_text(json.dumps({"datasets": []}))
            self.assertIsNotNone(reg.register(desc, man, personal=True))
            self.assertIn("sqliteDatabase", json.loads(man.read_text()))
            self.assertIsNone(reg.register(desc, man, personal=False))
            self.assertNotIn("sqliteDatabase", json.loads(man.read_text()))


if __name__ == "__main__":
    unittest.main()
