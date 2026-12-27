import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import import_lfv_sweden as mod  # noqa: E402
import register_lfv_sweden_manifest as reg  # noqa: E402

POINTS = {"AAAAA": (15.0, 60.0), "BBBBB": (16.0, 60.0), "CCCCC": (17.0, 60.0)}


def fake(url):
    if url.endswith("GetCapabilities"):
        return b"licensed CC https://creativecommons.org/licenses/by/4.0/"
    name = url.split("typeNames=mais:")[1].split("&")[0]
    if name == "REG":
        features = [{"properties": {"NAMEOFLINE": "T1", "FROMPNT": a, "TOPNT": b, "LOWER": "FL 95"},
                     "geometry": {"coordinates": [list(POINTS[a]), list(POINTS[b])]}}
                    for a, b in (("BBBBB", "CCCCC"), ("AAAAA", "BBBBB"))]
    else:
        features = [{"properties": {"NAMEOFPOINT": ident}, "geometry": {"coordinates": list(at)}}
                    for ident, at in POINTS.items()]
    return json.dumps({"features": features}).encode()


class SwedenTests(unittest.TestCase):
    def test_routes_are_chained_and_heights_converted(self):
        segments = mod.build(fake, "2026-12-24")["airway_segments.csv"]
        self.assertEqual([(s["from_ident"], s["segment_seq"]) for s in segments], [("AAAAA", 1), ("BBBBB", 2)])
        self.assertEqual(segments[0]["min_enroute_alt_ft"], "9500")

    def test_missing_licence_or_short_layer_writes_nothing(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "out"
            with self.assertRaisesRegex(ValueError, "CC BY"):
                mod.run(out, lambda url: b"all rights reserved", date(2026, 12, 27))
            with self.assertRaisesRegex(ValueError, "minimum"):
                mod.run(out, fake, date(2026, 12, 27))
            self.assertFalse(out.exists())

    def test_register_closes_outside_the_cycle(self):
        old = dict(mod.MINIMUM)
        mod.MINIMUM.update({k: 1 for k in mod.MINIMUM})
        try:
            with tempfile.TemporaryDirectory() as td:
                out, manifest = Path(td) / "out", Path(td) / "m.json"
                mod.run(out, fake, date(2026, 12, 27))
                for today, available in ((date(2026, 12, 27), True), (date(2027, 1, 30), False)):
                    manifest.write_text('{"datasets": []}', encoding="utf-8")
                    reg.register(today, out, manifest)
                    entries = json.loads(manifest.read_text())["datasets"]
                    self.assertEqual([e["available"] for e in entries], [available] * 3)
        finally:
            mod.MINIMUM.update(old)


if __name__ == "__main__":
    unittest.main()
