import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import navdb_layers as mod  # noqa: E402


class LayerTests(unittest.TestCase):
    def test_altitude_constraints(self):
        self.assertEqual(mod._constraint("982", ""), ("+", "00982"))
        self.assertEqual(mod._constraint("-", "FL140"), ("-", "FL140"))
        self.assertEqual(mod._constraint("3000", "3000"), ("", "03000"))
        self.assertEqual(mod._constraint("3000", "FL100"), ("+", "03000"))

    def test_repeated_sheet_is_kept_once_and_variants_get_their_own_label(self):
        leg = ("AAAAA", "TF", "", "", None, "S")
        other = ("BBBBB", "TF", "", "", None, "S")
        key = ("LFXX", "SID", "P1", "5", "RW09")
        rows = mod._procedure_rows({key + ("a",): [leg], key + ("b",): [leg], key + ("c",): [other]})
        self.assertEqual([(r[4], r[6]) for r in rows], [("RW09", "AAAAA"), ("RW09-2", "BBBBB")])

    def test_only_commercially_reusable_airspace(self):
        self.assertNotIn("openaip", mod.AIRSPACE_LAYERS)


if __name__ == "__main__":
    unittest.main()
