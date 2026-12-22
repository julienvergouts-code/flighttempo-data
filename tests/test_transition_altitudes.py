import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import build_transition_altitudes as bta  # noqa: E402
import register_transition_altitudes_manifest as reg  # noqa: E402
import commercial_rights as cr  # noqa: E402

STATUSES = {"confirmed_aip", "listed_aip", "reference", "see_chart"}
KINDS = {"fixed", "default", "typical", "none"}
SCOPES = {"uniform_fir", "default_with_exceptions", "per_tma_or_ad", "elevation_formula", "pending"}


class TransitionAltitudeTests(unittest.TestCase):
    data = json.loads((ROOT / "data" / "transition_altitudes.json").read_text(encoding="utf-8"))

    def test_committed_file_matches_the_generator(self):
        self.assertEqual(self.data, json.loads(json.dumps(bta.build())))

    def test_every_row_has_a_known_status_kind_and_scope(self):
        for r in self.data["records"]:
            self.assertIn(r["status"], STATUSES, r["id"])
            self.assertIn(r["taKind"], KINDS, r["id"])
            self.assertIn(r["scope"], SCOPES, r["id"])
            self.assertTrue(r["icaoPrefixes"], r["id"])

    def test_a_value_is_present_exactly_when_the_kind_says_so(self):
        for r in self.data["records"]:
            if r["taKind"] == "none":
                self.assertIsNone(r["taFt"], r["id"])
            else:
                self.assertIsInstance(r["taFt"], int, r["id"])
                self.assertTrue(1000 <= r["taFt"] <= 25000, r["id"])

    def test_see_chart_rows_carry_no_value_or_exceptions(self):
        for r in self.data["records"]:
            if r["status"] == "see_chart":
                self.assertIsNone(r["taFt"], r["id"])
                self.assertNotIn("exceptions", r, r["id"])

    def test_confirmed_rows_name_their_source(self):
        for r in self.data["records"]:
            if r["status"] == "confirmed_aip":
                self.assertTrue(r.get("sourceUrl") or r.get("edition") or r.get("notes"), r["id"])

    def test_formula_rows_describe_what_they_apply_to(self):
        rows = [r for r in self.data["records"] if r["scope"] == "elevation_formula"]
        self.assertTrue(rows)
        for r in rows:
            self.assertEqual(r["formula"]["type"], "elevation_formula")
            self.assertEqual(r["formula"]["offsetFt"], 3000)
            self.assertTrue(r["formula"]["appliesTo"])

    def test_exception_icao_codes_are_unique_and_valid(self):
        seen = {}
        for r in self.data["records"]:
            for e in r.get("exceptions", []):
                self.assertIn(e["status"], STATUSES)
                if "icao" in e:
                    self.assertRegex(e["icao"], r"^[A-Z]{4}$")
                    self.assertNotIn(e["icao"], seen, e["icao"])
                    seen[e["icao"]] = r["id"]

    def lookup(self, icao):
        """The lookup documented in the file: exception by code, then longest prefix."""
        for r in self.data["records"]:
            for e in r.get("exceptions", []):
                if e.get("icao") == icao:
                    return e["taFt"]
        hits = [(len(p), r["taFt"]) for r in self.data["records"] for p in r["icaoPrefixes"] if icao.startswith(p)]
        return max(hits, key=lambda h: h[0])[1]

    def test_copenhagen_airports_do_not_fall_back_to_the_danish_default(self):
        self.assertEqual([self.lookup(i) for i in ("EKCH", "EKRK", "EKBI")], [5000, 5000, 3000])

    def test_area_exceptions_without_a_code_explain_themselves(self):
        # An area has no code to match, so the lookup skips it: say so, and list its airports by code.
        for r in self.data["records"]:
            for e in r.get("exceptions", []):
                if "icao" not in e:
                    self.assertTrue(e.get("notes"), (r["id"], e["where"]))

    def test_proprietary_chart_values_are_not_ingested(self):
        by_id = {r["id"]: r for r in self.data["records"]}
        for rid in ("XK", "UA"):
            self.assertEqual(by_id[rid]["status"], "see_chart")
            self.assertIsNone(by_id[rid]["taFt"])

    def test_disputed_rows_are_flagged_not_hidden(self):
        by_id = {r["id"]: r for r in self.data["records"]}
        self.assertEqual(by_id["NP"]["status"], "see_chart")   # 13,500 ft looked like a TMA ceiling
        self.assertEqual(by_id["IL"]["status"], "reference")   # no official page was read
        spain = {e["icao"]: e for e in by_id["ES"]["exceptions"]}
        self.assertEqual(spain["LEGR"]["status"], "listed_aip")
        self.assertIn("7,000", spain["LEGR"]["notes"])

    def test_manifest_entry_is_personal_use_only_and_matches_the_file(self):
        entry = reg.entry(ROOT / "data" / "transition_altitudes.json")
        self.assertTrue(entry["personalUseOnly"])
        self.assertFalse(entry["commercialUseAllowed"])
        self.assertEqual(entry["recordCount"], len(self.data["records"]))
        self.assertIsNone(cr.redistribution_block_reason(entry, personal_scope=True))
        self.assertEqual(cr.redistribution_block_reason(entry, personal_scope=False), "commercial_reuse_not_confirmed")
        manifest = json.loads((ROOT / "navigation_manifest.json").read_text(encoding="utf-8"))
        listed = [d for d in manifest["datasets"] if d["id"] == "transition_altitudes"]
        self.assertEqual(len(listed), 1)
        self.assertEqual(listed[0]["sha256"], entry["sha256"])


if __name__ == "__main__":
    unittest.main()
