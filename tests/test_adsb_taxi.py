import gzip
import json
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
import adsb_observed_routes as m  # noqa: E402
import adsb_taxi as taxi  # noqa: E402

BRU = (50.9014, 4.4844)
INDEX = m.AirportIndex([("EBBR", *BRU)])
T0 = 1_700_000_000  # 22:13 UTC, 23:13 in Brussels


def pt(t, ground=True, gs=0.0):
    return {"t": T0 + t, "lat": BRU[0], "lon": BRU[1], "ground": ground, "alt": None if ground else 1000, "gs": gs, "op": None}


def ground(start, seconds, gs):
    return [pt(t, gs=gs) for t in range(start, start + seconds, 30)]


def air(start):
    return [pt(start, ground=False, gs=160)]


def departure(start):
    """Parked 2 min, taxi from start+120, lift-off 12 minutes later."""
    return ground(start, 120, 0) + ground(start + 120, 720, 15) + air(start + 840)


class Events(unittest.TestCase):
    def run_events(self, points):
        return taxi.events(points, INDEX, {"EBBR": "Europe/Brussels"})

    def test_taxi_out_in_local_time(self):
        self.assertEqual(self.run_events(departure(0)), [("EBBR", "out", "23", 12)])

    def test_taxi_in(self):
        points = air(0) + ground(30, 300, 15) + ground(330, 60, 0)
        self.assertEqual(self.run_events(points), [("EBBR", "in", "23", 5)])

    def test_unseen_gate_end_is_not_counted(self):
        self.assertEqual(self.run_events(ground(0, 600, 15) + air(600)), [])        # already moving when first heard
        self.assertEqual(self.run_events(air(0) + ground(30, 300, 15)), [])          # lost while still rolling

    def test_silence_inside_the_taxi_is_not_counted(self):
        points = ground(0, 120, 0) + ground(120, 120, 15) + ground(600, 240, 15) + air(840)
        self.assertEqual(self.run_events(points), [])

    def test_turnaround_is_split_by_the_long_stop_only(self):
        parked = air(0) + ground(30, 300, 15) + ground(330, 1200, 0) + ground(1530, 600, 15) + air(2130)
        self.assertEqual([(k, n) for _, k, _, n in self.run_events(parked)], [("out", 10), ("in", 5)])
        quick = air(0) + ground(30, 300, 15) + ground(330, 300, 0) + ground(630, 600, 15) + air(1230)
        self.assertEqual(self.run_events(quick), [])


class Storage(unittest.TestCase):
    def test_statistics_need_five_events(self):
        self.assertIsNone(taxi.stats({"10": 4}))
        self.assertEqual(taxi.stats({"10": 3, "20": 1, "30": 1}), {"n": 5, "median": 10, "p75": 20})

    def test_state_keeps_taxi_but_app_packs_do_not(self):
        store = {}
        taxi.add(store, [("EBBR", "out", "23", 12)] * 5)
        state = {"processedDates": ["2026-12-21"], "pairs": {}, "dayCoverage": {}, "taxi": store, "taxiDays": ["2026-12-21"]}
        full = json.loads(gzip.decompress(m.pack_bytes(state)))
        public = json.loads(gzip.decompress(m.pack_bytes(state, {}, internal=False)))
        self.assertEqual((full["taxi"], "taxi" in public), (store, False))
        with tempfile.TemporaryDirectory() as tmp:
            index = m.write_outputs(state, Path(tmp))
            table = json.loads((Path(tmp) / "taxi_times.json").read_text())
            self.assertEqual(table["airports"]["EBBR"]["out"]["byLocalHour"]["23"]["median"], 12)
            self.assertEqual(index["taxi"]["eventsCounted"], 5)
            self.assertEqual(m.load_existing(Path(tmp))["taxi"], store)

    def test_process_document_collects_without_identity(self):
        rows = [[p["t"] - T0, p["lat"], p["lon"], "ground" if p["ground"] else 1000, p["gs"], 0, 0, None,
                 {"flight": "BEL123"}] for p in departure(0)]
        store = {}
        m.process_document({"timestamp": T0, "icao": "abcdef", "trace": rows}, INDEX, {}, "2026-12-21", Counter(),
                           taxi=store, zones={"EBBR": "Europe/Brussels"})
        self.assertEqual(store, {"EBBR": {"out": {"23": {"12": 1}}}})


if __name__ == "__main__":
    unittest.main()
