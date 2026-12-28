import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import import_luxembourg_inspire as mod  # noqa: E402

GML = (b'<c xmlns="x:c" xmlns:a="x:a" xmlns:xlink="x:l"><m><a:Navaid><a:Point><a:pos>2954343.43 4050029.61</a:pos>'
       b'</a:Point><a:navaidType xlink:href="http://x/NavaidTypeValue/VOR-DME"/><a:designator>LUX</a:designator>'
       b'</a:Navaid></m></c>')


class LuxembourgTests(unittest.TestCase):
    def test_projection_origin(self):
        self.assertEqual(mod.laea_to_wgs84(3210000.0, 4321000.0), (52.0, 10.0))

    def test_reads_a_station_in_luxembourg(self):
        (name, (lat, lon), kind), = mod.features(GML, "Navaid")
        self.assertEqual((name, kind), ("LUX", "VOR-DME"))
        self.assertTrue(49.4 < lat < 50.2 and 5.7 < lon < 6.6, (lat, lon))


if __name__ == "__main__":
    unittest.main()
