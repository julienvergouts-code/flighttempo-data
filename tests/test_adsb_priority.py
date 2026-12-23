import gzip
import io
import json
import sys
import tarfile
import tempfile
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
sys.path.insert(0, str(ROOT / "tests"))
import adsb_observed_routes as m  # noqa: E402
import adsb_priority as pr  # noqa: E402
from test_adsb_observed_routes import AIRPORTS, BRU, LHR, trace  # noqa: E402

COORDS = {a[0]: (a[1], a[2]) for a in AIRPORTS}
T0 = 1_700_000_000


def heatmap(rows):
    """rows: (seconds after T0, hex, lat, lon, alt_ft or 'ground'), one time slice each."""
    import numpy as np
    out = [[0, 0, 0, 0]]                                      # file header before the first slice
    for sec, h, lat, lon, alt in rows:
        ms = (T0 + sec) * 1000
        out.append([pr.MARKER, ms >> 32, ms & 0xFFFFFFFF, 0])
        out.append([h, (1 << 30) + 7000, 0x41414141, 0x41414141])   # callsign row: must be ignored
        code = -123 if alt == "ground" else alt // 25
        out.append([h, round(lat * 1e6), round(lon * 1e6) & 0xFFFFFFFF, (400 << 16) | (code & 0xFFFF)])
    return gzip.compress(np.array(out, dtype=np.int64).astype(np.uint32).tobytes())


class Reader(io.BytesIO):
    CACHE_BLOCK_BYTES = 8192

    def __init__(self, data):
        super().__init__(data)
        self.cache, self.total_size, self.range_requests = {}, len(data), 0


def archive(docs, heat):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as t:
        for name, data in [(f"./traces/{h & 0xFF:02x}/trace_full_{h:06x}.json", gzip.compress(json.dumps(d).encode()))
                           for h, d in docs.items()] + [("./heatmap/00.bin.ttf", heat)]:
            info = tarfile.TarInfo(name)
            info.size = len(data)
            t.addfile(info, io.BytesIO(data))
    return Reader(buf.getvalue())


class PriorityTests(unittest.TestCase):
    def setUp(self):
        self.index = m.AirportIndex(AIRPORTS)
        self.pairs = {}

    def run_search(self, docs, heat, directed=(("EBBR", "EGLL"), ("EGLL", "EBBR")), target=5):
        return pr.search(archive(docs, heat), self.index, self.pairs, "2026-12-20", list(directed), target, COORDS, Counter())

    def test_finds_the_flight_and_reads_only_that_aircraft(self):
        heat = heatmap([(0, 0xABCDEF, *BRU, "ground"), (2000, 0xABCDEF, *LHR, 1500), (10, 0x111111, *BRU, 3000)])
        out = self.run_search({0xABCDEF: trace(BRU, LHR), 0x111111: trace(BRU, (45.0, 5.0))}, heat)
        self.assertEqual(out["results"]["EBBR-EGLL"]["status"], "found")
        self.assertEqual(out["results"]["EBBR-EGLL"]["aircraftSeenAtOrigin"], 2)
        self.assertEqual(out["results"]["EGLL-EBBR"]["status"], "not_flown_or_not_seen")
        self.assertEqual(out["read"], {0xABCDEF})
        self.assertEqual(pr.flights_known(self.pairs, "EBBR", "EGLL"), 1)

    def test_says_why_a_track_is_incomplete(self):
        heat = heatmap([(0, 0xABCDEF, *BRU, "ground"), (9000, 0xABCDEF, *LHR, 1500)])
        gap = trace(BRU, LHR)
        for row in gap["trace"][30:]:
            row[0] += 5000
        out = self.run_search({0xABCDEF: gap}, heat)["results"]["EBBR-EGLL"]
        self.assertEqual((out["status"], out["whyIncomplete"]), ("incomplete_track", {"gap_in_coverage": 1}))
        no_landing = trace(BRU, LHR)
        no_landing["trace"] = no_landing["trace"][:-4]
        no_landing["trace"][-1][3] = 2000
        out = self.run_search({0xABCDEF: no_landing}, heat)["results"]["EBBR-EGLL"]
        self.assertEqual(out["whyIncomplete"], {"no_ground_signal_at_destination": 1})

    def test_known_pairs_are_not_searched_again(self):
        self.pairs["EBBR-EGLL"] = [{"samples": 5}]
        out = self.run_search({}, b"", directed=[("EBBR", "EGLL")])
        self.assertEqual(out["results"]["EBBR-EGLL"], {"status": "already_known", "flightsKnown": 5})

    def test_short_pairs_pass_only_when_asked_for(self):
        near = (51.4, 1.95)                                    # about 100 NM from Brussels
        index = m.AirportIndex(AIRPORTS + [("ZZZZ", *near)])
        flight = m.complete_flights(m.read_points(trace(BRU, near)))[0]
        self.assertEqual(m.flight_to_route(flight, index)[1], "short_leg")
        self.assertIsNone(m.flight_to_route(flight, index, {("EBBR", "ZZZZ")})[1])

    def test_report_lists_searched_pairs_without_a_track_and_no_aircraft(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "r.json"
            miss = {"EBBR-EGLL": {"status": "not_flown_or_not_seen"}, "EGLL-EBBR": {"status": "search_failed"}}
            pr.update_report(path, "2026-12-20", miss, {}, 5)
            rep = pr.update_report(path, "2026-12-21", miss, {}, 5)
            self.assertEqual(rep["searchedWithoutCompleteTrack"], ["EBBR-EGLL"])
            self.assertEqual(rep["pairs"]["EBBR-EGLL"]["daysSearched"], 2)
            self.assertEqual(rep["pairs"]["EGLL-EBBR"]["daysSearched"], 0)
            self.assertNotIn("abcdef", path.read_text().lower())

    def test_config_is_searched_in_both_directions_and_airports_exist(self):
        directed, target = pr.load_config()
        self.assertIn(("VHHH", "RPLL"), directed)
        self.assertIn(("RPLL", "VHHH"), directed)
        known = {a[0] for a in m.load_airports()}
        self.assertFalse({x for d in directed for x in d} - known)
        self.assertGreater(target, 0)


class WorkflowGateTests(unittest.TestCase):
    def test_a_failed_import_commits_and_publishes_nothing(self):
        text = (Path(__file__).resolve().parents[1] / ".github/workflows/update-adsb-observed-routes.yml").read_text(encoding="utf-8")
        after = text.split("        id: learn\n", 1)[1].split("      - name: ")[1:]
        self.assertGreaterEqual(len(after), 7)
        for step in after:
            wanted = "failure" if step.startswith("Fail the run") else "success"
            self.assertIn(f"if: steps.learn.outcome == '{wanted}'", step, step.splitlines()[0])


if __name__ == "__main__":
    unittest.main()
