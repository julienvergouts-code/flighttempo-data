import gzip
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
import build_cloud_layers_gfs as g  # noqa: E402

IDX = """1:0:d=2026121412:PRMSL:mean sea level:6 hour fcst:
2:100:d=2026121412:PRES:low cloud bottom level:0-6 hour ave fcst:
3:250:d=2026121412:PRES:low cloud top level:0-6 hour ave fcst:
4:400:d=2026121412:TCDC:500 mb:6 hour fcst:
5:480:d=2026121412:TCDC:500 mb:0-6 hour ave fcst:
6:600:d=2026121412:PRES:convective cloud bottom level:6 hour fcst:
7:700:d=2026121412:LCDC:low cloud layer:6 hour fcst:
8:760:d=2026121412:LCDC:low cloud layer:0-6 hour ave fcst:
"""


class IndexTests(unittest.TestCase):
    def test_parse_lengths(self):
        recs = g.parse_idx(IDX)
        self.assertEqual(len(recs), 8)
        self.assertEqual((recs[1]["offset"], recs[1]["length"]), (100, 150))
        self.assertIsNone(recs[-1]["length"])

    def test_select_picks_average_or_instant_as_defined(self):
        sel = g.select(g.parse_idx(IDX), 6)
        self.assertEqual(sel[("layer", "lowBase")]["offset"], 100)
        self.assertEqual(sel[("layer", "convBase")]["offset"], 600)     # instantaneous
        self.assertEqual(sel[("layer", "lowCover")]["offset"], 760)     # the 6-h average, not the instant value
        self.assertEqual(sel[("profile", 500)]["offset"], 400)          # profile uses instantaneous cover

    def test_step_zero_has_profile_only(self):
        sel = g.select(g.parse_idx(IDX.replace("6 hour fcst", "anl")), 0)
        self.assertTrue(all(k[0] == "profile" for k in sel))


class EncodingTests(unittest.TestCase):
    def test_pressure_altitude(self):
        hft = g.pressure_altitude_hft(np.array([101325.0, 50000.0, 25000.0, 15000.0, np.nan, 1e20]))
        self.assertAlmostEqual(hft[0], 0, delta=1)
        self.assertAlmostEqual(hft[1], 182.9, delta=0.5)    # FL183
        self.assertAlmostEqual(hft[2], 340, delta=1)        # FL340
        self.assertAlmostEqual(hft[3], 446.5, delta=1)      # FL446
        self.assertTrue(np.isnan(hft[4]) and np.isnan(hft[5]))

    def layer_fields(self):
        f = {}
        for name, var, _, _ in g.LAYER_FIELDS:
            f[name] = np.full((181, 360), {"PRES": 70000.0, "HGT": 1000.0}.get(var, 40.0))
        f["lowBase"][3, 3] = np.nan                       # no low cloud here
        f["ceiling"][4, 4] = 20000.0                      # GFS "no ceiling"
        return f

    def test_layers_round_trip(self):
        a = g.decode_layers(gzip.decompress(gzip.compress(g.encode_layers(self.layer_fields()))))
        names = [n for n, *_ in g.LAYER_FIELDS]
        self.assertEqual(a[names.index("lowBase"), 0, 0], 99)       # 700 hPa = FL099
        self.assertEqual(a[names.index("lowBase"), 3, 3], g.MISSING)
        self.assertEqual(a[names.index("ceiling"), 0, 0], 33)       # 1000 m = 3281 ft
        self.assertEqual(a[names.index("ceiling"), 4, 4], g.MISSING)
        self.assertEqual(a[names.index("highCover"), 0, 0], 40)

    def test_profile_round_trip(self):
        f = {lv: np.full((181, 360), i * 5.0) for i, lv in enumerate(g.PROFILE_LEVELS)}
        f[500][0, 0] = np.nan
        a = g.decode_profile(g.encode_profile(f))
        self.assertEqual(a.shape, (21, 181, 360))
        self.assertEqual(a[g.PROFILE_LEVELS.index(300), 1, 1], g.PROFILE_LEVELS.index(300) * 5)
        self.assertEqual(a[g.PROFILE_LEVELS.index(500), 0, 0], 0)

    def test_url(self):
        from datetime import datetime
        self.assertEqual(g.url(datetime(2026, 12, 14, 12), 6, ".idx"),
                         "https://noaa-gfs-bdp-pds.s3.amazonaws.com/gfs.20261214/12/atmos/gfs.t12z.pgrb2.0p25.f006.idx")


if __name__ == "__main__":
    unittest.main()
