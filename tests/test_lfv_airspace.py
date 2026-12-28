import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import import_lfv_airspace as mod  # noqa: E402


class LfvAirspaceTests(unittest.TestCase):
    def test_limits(self):
        self.assertEqual(mod.limit("GND"), {"ft": 0, "ref": "GND"})
        self.assertEqual(mod.limit("FL 95"), {"ft": 9500, "ref": "FL"})
        self.assertEqual(mod.limit("1500"), {"ft": 1500, "ref": "MSL"})
        self.assertEqual(mod.limit(""), {"ft": None, "ref": "UNKNOWN"})


if __name__ == "__main__":
    unittest.main()
