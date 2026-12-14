import gzip
import json
import sys
import unittest
from datetime import datetime
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
sys.path.insert(0, str(ROOT / "scripts"))
import build_cloud_cover as c  # noqa: E402
import build_winds_aloft as w  # noqa: E402


class EncodingTests(unittest.TestCase):
    def fields(self):
        return {p: np.full((181, 360), f, dtype=np.float32) for p, f in zip(c.CLOUD_PARAMS, [0.0, 0.25, 0.5, 1.0])}

    def test_round_trip(self):
        raw = c.encode_step(self.fields())
        self.assertEqual(len(raw), len(c.CLOUD_PARAMS) * 181 * 360)
        a = c.decode_step(gzip.decompress(gzip.compress(raw)))
        self.assertEqual(a[0, 5, 5], 0)        # total cover 0 %
        self.assertEqual(a[1, 5, 5], 25)       # low cover 25 %
        self.assertEqual(a[2, 5, 5], 50)       # medium cover 50 %
        self.assertEqual(a[3, 5, 5], 100)      # high cover 100 %

    def test_values_are_clipped_to_percent_range(self):
        f = self.fields()
        f["tcc"][0, 0] = 1.2                   # slightly above 1 from interpolation
        f["lcc"][0, 0] = -0.01                 # slightly below 0
        a = c.decode_step(c.encode_step(f))
        self.assertEqual(a[0, 0, 0], 100)
        self.assertEqual(a[1, 0, 0], 0)

    def test_wanted_picks_only_surface_cloud_fields(self):
        lines = [json.dumps({"levtype": "sfc", "param": p, "_offset": i * 10, "_length": 10})
                 for i, p in enumerate(["tcc", "2t", "lcc", "mcc", "hcc"])]
        lines.append(json.dumps({"levtype": "pl", "param": "t", "levelist": "500", "_offset": 900, "_length": 5}))
        self.assertEqual(c.wanted("\n".join(lines)), [(0, 10), (20, 10), (30, 10), (40, 10)])

    def test_same_run_and_grid_as_winds(self):
        self.assertEqual(c.STEPS, w.STEPS)
        self.assertEqual(w.step_url(w.BASES["ecmwf"], datetime(2026, 12, 13, 12), 6, "index"),
                         "https://data.ecmwf.int/forecasts/20261213/12z/ifs/0p25/oper/20261213120000-6h-oper-fc.index")


if __name__ == "__main__":
    unittest.main()
