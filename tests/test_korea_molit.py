import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import import_korea_molit as mod  # noqa: E402


class KoreaTests(unittest.TestCase):
    def test_coordinates(self):
        self.assertEqual(mod.position("332815N 1271953E"), (33.470833, 127.331389))
        with self.assertRaises(ValueError):
            mod.position("33.4 127.3")

    def test_unordered_segments_are_chained_from_a_free_end(self):
        ordered = mod.chain([("B", "C", 1), ("B", "A", 2), ("D", "C", 3)])
        self.assertEqual([p[:2] for p in ordered], [("A", "B"), ("B", "C"), ("C", "D")])


if __name__ == "__main__":
    unittest.main()
