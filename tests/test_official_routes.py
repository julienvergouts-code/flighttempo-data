import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
sys.path.insert(0, str(ROOT / "scripts"))
import commercial_rights as cr  # noqa: E402
import fetch_official_routes as f  # noqa: E402
import register_official_routes_manifest as reg  # noqa: E402


class FakeRef(f.Reference):
    def __init__(self):
        self.points, self.airways, self.procedures = {"SSOXS", "BUZRD", "SEY", "LRP"}, {"J64"}, {"PARCH4"}
        self.legacy_points, self.legacy_airways = {"ENVAR"}, {"M750"}


PFR = {"EFF_DATE": "2026/10/29", "ORIGIN_ID": "BOS", "ORIGIN_COUNTRY_CODE": "US", "DSTN_ID": "JFK", "DSTN_COUNTRY_CODE": "US",
       "PFR_TYPE_CODE": "L", "ROUTE_NO": "1", "SPECIAL_AREA_DESCRIP": "", "ALT_DESCRIP": "110-170", "AIRCRAFT": "TURBOJETS ONLY",
       "HOURS": "1100-0300", "ROUTE_DIR_DESCRIP": "", "ROUTE_STRING": "SSOXS BUZRD SEY PARCH4"}


class OfficialRouteTests(unittest.TestCase):
    ref = FakeRef()

    def test_altitudes_are_read_only_when_unambiguous(self):
        self.assertEqual(f.altitude_limits("110-170"), ("110", "170"))
        self.assertEqual(f.altitude_limits("AOB 100"), ("", "100"))
        self.assertEqual(f.altitude_limits("5000"), ("", ""))

    def test_preferred_route(self):
        [r] = f.parse_pfr([PFR], {("US", "BOS"): "KBOS", ("US", "JFK"): "KJFK"}, self.ref, "link", "2026-11-26")
        self.assertEqual((r["from"], r["to"], r["min_fl"], r["max_fl"], r["route_type"]), ("KBOS", "KJFK", "110", "170", "LOW"))
        self.assertEqual(r["conditions"], "TURBOJETS ONLY; hours 1100-0300 UTC")
        self.assertEqual((r["unknown_elements"], r["effective_date"], r["coverage"]), ("", "2026-10-29", "full"))
        tec = {**PFR, "PFR_TYPE_CODE": "NAR", "ALT_DESCRIP": "5000", "ORIGIN_ID": "ZZZ"}
        [r] = f.parse_pfr([tec], {}, self.ref, "link", "2026-11-26")
        self.assertEqual((r["from"], r["from_id"], r["coverage"]), ("", "ZZZ", "partial"))     # never guessed
        self.assertIn("altitude 5000", r["conditions"])

    def test_ids_are_matched_only_to_one_real_airport(self):
        codes = f.airport_codes()
        self.assertEqual([f.to_icao(codes, c, i) for c, i in (("US", "JFK"), ("CA", "CYYZ"), ("PR", "TJSJ"), ("US", "ZNY"), ("US", "WHALE"))],
                         ["KJFK", "CYYZ", "TJSJ", "", ""])

    def test_coded_departure_route_is_marked_as_an_alternative(self):
        row = {"RCode": "ABECLTHV", "Orig": "KABE", "Dest": "KCLT", "Route String": "KABE LRP J64 NOWHR KCLT", "CoordReq": "Y",
               "Play": "", "NavEqp": "1"}
        [r] = f.parse_cdr([row], self.ref, "link", "2026-11-26")
        self.assertEqual((r["route"], r["unknown_elements"]), ("LRP J64 NOWHR", "NOWHR"))
        self.assertIn("not a default route", r["conditions"])
        self.assertIn("coordination required", r["conditions"])

    def test_reference_check_separates_unknown_from_2012_only(self):
        self.assertEqual(self.ref.check("SSOXS DCT SEY090045 4530N07000W ENVAR M750 XXXXX"), (["XXXXX"], ["ENVAR", "M750"]))

    def test_aip_routes_name_their_pages_and_match_the_committed_file(self):
        rows = f.parse_aip(json.loads(f.AIP_JSON.read_text(encoding="utf-8")), f.Reference())
        hk = next(r for r in rows if (r["from"], r["to"]) == ("VHHH", "RCTP"))
        self.assertEqual((hk["route"], hk["min_fl"]), ("DALOL V631 ENVAR M750 TONGA", "270"))
        for r in rows:
            self.assertTrue(r["source_link"].startswith("https://"))
        committed = f.rows_of(f.OUT_DIR / f.AIP_FILE)
        self.assertEqual([r["route"] for r in committed], [r["route"] for r in rows])
        with self.assertRaises(ValueError):
            f.parse_aip({"routes": [{"from": "A", "to": "B", "coverage": "full", "sources": [], "checked": "x"}]}, self.ref)

    def aip(self):
        return tuple(json.loads(p.read_text(encoding="utf-8")) for p in (f.AIP_JSON, f.POINTS_JSON))

    def test_every_aip_route_can_be_drawn_from_official_points(self):
        routes, points = self.aip()
        rows = f.route_points(routes, points)
        hk = [r for r in rows if r["to"] == "RCTP"]
        self.assertEqual([r["ident"] for r in hk], "DALOL DUMEP MEBKI CONGA ENVAR DADON EXTRA RENOT TONGA".split())
        self.assertEqual([r["airway_from_previous"] for r in hk], [""] + ["V631"] * 4 + ["M750"] * 4)
        committed = f.rows_of(f.OUT_DIR / f.ROUTE_POINTS_FILE)
        self.assertEqual([[str(r[c]) for c in f.ROUTE_POINT_COLUMNS] for r in rows], [[r[c] for c in f.ROUTE_POINT_COLUMNS] for r in committed])
        lines = f.rows_of(f.OUT_DIR / f.AIP_FILE)
        self.assertEqual({(r["from"], r["to"], r["route_no"]) for r in rows}, {(r["from"], r["to"], r["route_no"]) for r in lines})
        for r in lines:     # official coordinates: neither unknown nor 2012-only
            self.assertEqual((r["unknown_elements"], r["legacy_only_elements"]), ("", ""))
            self.assertEqual(r["coverage"], "partial" if r["to"] == "RPLL" else "full")

    def test_misread_points_are_refused(self):
        for change in (lambda r, p: next(x for x in p["points"] if x["ident"] == "EXTRA").update(coordinates="222501N 1181255E"),
                       lambda r, p: p["points"].remove(next(x for x in p["points"] if x["ident"] == "RENOT")),
                       lambda r, p: r["routes"][0]["legs"][1]["points"].pop(),
                       lambda r, p: r["routes"][0]["legs"][1]["points"].pop(1)):
            routes, points = self.aip()
            change(routes, points)
            with self.assertRaises(ValueError):
                f.route_points(routes, points)

    def test_waypoints_are_converted_from_the_printed_coordinates(self):
        self.assertEqual(f.decimal("214436.90N 1145045.34E"), (21.743583, 114.845928))
        self.assertEqual(f.decimal("013000S 0453000W"), (-1.5, -45.5))
        for bad in ("21.7436 114.8459", "216036.90N 1145045.34E", "", "214436.90N"):
            with self.assertRaises(ValueError):
                f.decimal(bad)

    def test_committed_waypoints_match_the_source_file_and_agree_with_older_positions(self):
        rows = f.parse_points(json.loads(f.POINTS_JSON.read_text(encoding="utf-8")))
        committed = f.rows_of(f.OUT_DIR / f.POINTS_FILE)
        self.assertEqual([(r["ident"], float(r["latitude"])) for r in committed], [(r["ident"], r["latitude"]) for r in rows])
        old = {}
        for r in f.rows_of(ROOT / "navigation" / "waypoints" / "flightgear_fixes.csv"):
            old.setdefault(r["ident"], []).append((float(r["latitude"]), float(r["longitude"])))
        by = {r["ident"]: r for r in rows}
        for ident in ("CONGA", "ENVAR", "DADON", "EXTRA", "RENOT", "TONGA", "NOMAN", "SABNO"):
            self.assertTrue(any(abs(a - by[ident]["latitude"]) < 0.01 and abs(b - by[ident]["longitude"]) < 0.01 for a, b in old[ident]))

    def test_aip_entry_is_personal_use_only(self):
        with tempfile.TemporaryDirectory() as d:
            m = Path(d) / "m.json"
            m.write_text("{}")
            self.assertIn("official_routes_aip", reg.register(m))
            optional = {x["id"]: x.get("optionalDownload") for x in json.loads(m.read_text())["datasets"]}
            self.assertEqual((optional["official_routes_faa_cdr"], optional["official_routes_faa_preferred"]), (True, False))
            e = next(x for x in json.loads(m.read_text())["datasets"] if x["id"] == "official_routes_aip")
            self.assertIsNone(cr.redistribution_block_reason(e, personal_scope=True))
            self.assertEqual(cr.redistribution_block_reason(e, personal_scope=False), "commercial_reuse_not_confirmed")

    def test_the_daily_manifest_rebuild_registers_every_dataset(self):
        """update-navigation-data rebuilds the manifest; a dataset it does not register again disappears from the app."""
        workflow = (ROOT / ".github" / "workflows" / "update-navigation-data.yml").read_text(encoding="utf-8")
        missing = [p.name for p in (ROOT / "scripts").glob("register_*_manifest.py") if p.name not in workflow]
        # The older OFMA VFR importer; its dataset is replaced by the OFMX one, which is registered.
        self.assertEqual([m for m in missing if m != "register_ofma_vfr_points_manifest.py"], [])


if __name__ == "__main__":
    unittest.main()
