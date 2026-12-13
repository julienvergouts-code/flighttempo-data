import gzip
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
sys.path.insert(0, str(ROOT / "scripts"))
import build_winds_aloft as w  # noqa: E402


class EncodingTests(unittest.TestCase):
    def fields(self):
        out = {}
        for i, lv in enumerate(w.LEVELS_HPA):
            u = np.full((181, 360), 50.0, dtype=np.float32)   # 50 m/s = 97.2 kt
            v = np.full((181, 360), -10.0, dtype=np.float32)
            t = np.full((181, 360), 273.15 - 10 * i, dtype=np.float32)
            u[0, 0] = 300.0                                    # clipped, never wraps
            out.update({("u", lv): u, ("v", lv): v, ("t", lv): t})
        return out

    def test_round_trip(self):
        raw = w.encode_step(self.fields())
        self.assertEqual(len(raw), len(w.LEVELS_HPA) * 3 * 181 * 360)
        a = w.decode_step(gzip.decompress(gzip.compress(raw)))
        self.assertEqual(a[0, 0, 5, 5], 98.0)        # 97.2 kt, stored in 2-kt units
        self.assertEqual(a[0, 1, 5, 5], -20.0)       # -19.4 kt
        self.assertEqual(a[3, 2, 9, 9], -30.0)       # level index 3: -30 degC
        self.assertEqual(a[0, 0, 0, 0], 254.0)       # clipped at +127 units

    def test_isa_levels(self):
        self.assertAlmostEqual(w.isa_pressure_altitude_ft(250), 34000, delta=60)
        self.assertAlmostEqual(w.isa_pressure_altitude_ft(500), 18289, delta=30)
        self.assertAlmostEqual(w.isa_pressure_altitude_ft(150), 44647, delta=60)

    def test_thin_quarter_degree_grid(self):
        lats = np.repeat(np.linspace(90, -90, 721)[:, None], 1440, axis=1)
        lons = np.repeat(np.arange(-180, 180, 0.25)[None, :], 721, axis=0)
        grid, lon0 = w.thin(lats * 1.0, lats, lons)
        self.assertEqual(grid.shape, (181, 360))
        self.assertEqual((grid[0, 0], grid[-1, 0], lon0), (90.0, -90.0, -180.0))
        grid, _ = w.thin(lats[::-1], lats[::-1], lons)  # south-to-north input is flipped
        self.assertEqual(grid[0, 0], 90.0)


class RegisterTests(unittest.TestCase):
    def test_commercial_tier(self):
        import json
        import tempfile
        import register_winds_aloft_manifest as reg
        from commercial_rights import redistribution_block_reason
        with tempfile.TemporaryDirectory() as d:
            m = Path(d) / "m.json"
            m.write_text(json.dumps({"datasets": []}))
            entry = reg.register(m, Path(d))
            self.assertIsNone(redistribution_block_reason(entry, personal_scope=False))
            self.assertTrue((Path(d) / reg.REL).is_file())


if __name__ == "__main__":
    unittest.main()
