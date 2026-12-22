import gzip
import io
import json
import sys
import tarfile
import tempfile
import unittest
import unittest.mock
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
import adsb_archive as arch  # noqa: E402
import adsb_observed_routes as m  # noqa: E402

BRU, LHR = (50.9014, 4.4844), (51.4706, -0.4619)
AIRPORTS = [("EBBR", *BRU), ("EGLL", *LHR), ("LFPG", 49.0097, 2.5479)]


def trace(origin, dest, n=60, lateral=0.0, callsign="BAW123", cruise=35000):
    """Synthetic readsb trace: ground dwell at the origin, a straight flight, ground dwell at the destination."""
    rows, t = [], 0
    for _ in range(4):
        rows.append([t, origin[0], origin[1], "ground", 0, 0, 2, None, {"flight": callsign}])
        t += 10
    for k in range(n):
        f = (k + 1) / (n + 1)
        rows.append([t, origin[0] + (dest[0] - origin[0]) * f + lateral, origin[1] + (dest[1] - origin[1]) * f,
                     cruise, 450, 0, 0, None, {"flight": callsign}])
        t += 30
    for _ in range(4):
        rows.append([t, dest[0], dest[1], "ground", 0, 0, 2, None, {"flight": callsign}])
        t += 10
    return {"timestamp": 1_700_000_000, "icao": "abcdef", "trace": rows}


class RouteTests(unittest.TestCase):
    def setUp(self):
        self.index = m.AirportIndex(AIRPORTS)

    def test_flight_to_route(self):
        flights = m.complete_flights(m.read_points(trace(BRU, LHR)))
        self.assertEqual(len(flights), 1)
        route, reason = m.flight_to_route(flights[0], self.index)
        self.assertIsNone(reason)
        self.assertEqual(route[:2], ("EBBR", "EGLL"))
        self.assertTrue(8 <= len(route[2]) <= 14)  # about 190 NM at 20 NM spacing

    def test_rejections(self):
        low = m.complete_flights(m.read_points(trace(BRU, LHR, cruise=9000)))
        self.assertEqual(m.flight_to_route(low[0], self.index)[1], "no_cruise")
        short = m.complete_flights(m.read_points(trace(BRU, (50.7, 4.9))))
        self.assertIn(m.flight_to_route(short[0], self.index)[1], ("short_leg", "airports_unresolved"))
        lost = m.complete_flights(m.read_points(trace((10.0, 10.0), (11.0, 11.0))))
        self.assertEqual(m.flight_to_route(lost[0], self.index)[1], "airports_unresolved")

    def test_open_ended_trace_is_not_a_flight(self):
        doc = trace(BRU, LHR)
        doc["trace"] = doc["trace"][:-4]  # never lands in the data
        self.assertEqual(m.complete_flights(m.read_points(doc)), [])

    def test_grouping_and_confidence(self):
        pairs, rejected = {}, Counter()
        for lat in (0.0, 0.05, 0.02):          # three nearly identical flights
            self.assertEqual(m.process_document(trace(BRU, LHR, lateral=lat), self.index, pairs, "2026-11-20", rejected), 1)
        m.process_document(trace(BRU, LHR, lateral=1.5), self.index, pairs, "2026-11-21", rejected)  # about 90 NM off
        groups = pairs["EBBR-EGLL"]
        self.assertEqual(sorted(g["samples"] for g in groups), [1, 3])
        self.assertEqual(m.confidence(3), "MEDIUM")
        self.assertEqual(m.confidence(5), "HIGH")
        self.assertEqual(m.confidence(2), "LOW")
        self.assertEqual(max(g["lastObserved"] for g in groups), "2026-11-21")

    def test_cluster_cap(self):
        pairs = {}
        for i in range(10):
            m.add_route(pairs, "EBBR", "EGLL", [(50.0 + i, 4.0), (51.0 + i, 3.0), (52.0 + i, 2.0)], "2026-11-20")
        self.assertEqual(len(pairs["EBBR-EGLL"]), m.MAX_CLUSTERS_PER_PAIR)

    def test_antimeridian(self):
        a, b = (-17.5, -149.6), (35.7, 140.4)
        mid = m.lerp((10.0, 170.0), (10.0, -170.0), 0.5)
        self.assertAlmostEqual(abs(mid[1]), 180.0, 3)
        path = m.resample([a, (0.0, -170.0), (10.0, 179.0), b], 100.0)
        self.assertTrue(all(-180 <= p[1] <= 180 for p in path))

    def test_resample_spacing(self):
        path = m.resample([(0.0, 0.0), (0.0, 10.0)], 20.0)  # 600 NM
        self.assertEqual(len(path), 32)  # 30 steps of 20 NM, then the 0.4 NM remainder
        self.assertAlmostEqual(m.dist_nm(path[1], path[2]), 20.0, 0)


class CorridorTests(unittest.TestCase):
    def setUp(self):
        self.index = m.AirportIndex(AIRPORTS)

    def fly(self, pairs, lateral, callsign="BAW123", cruise=35000):
        return m.process_document(trace(BRU, LHR, lateral=lateral, callsign=callsign, cruise=cruise),
                                  self.index, pairs, "2026-12-04", Counter())

    def test_corridor_width_centre_profile_and_operators(self):
        pairs = {}
        for lat, cs in ((0.0, "BAW1"), (0.05, "BAW2"), (-0.05, "BEL3"), (0.1, "BAW4"), (-0.02, "BEL5")):
            self.fly(pairs, lat, cs)
        [route] = pairs["EBBR-EGLL"]
        self.assertEqual(route["samples"], 5)
        self.assertEqual(route["operators"], {"BAW": 3, "BEL": 2})
        self.assertEqual(route["centreN"], 5)
        self.assertTrue(2.0 <= route["halfWidthNm"] <= 8.0, route["halfWidthNm"])   # 0.1 deg is 6 NM
        mid = route["centreline"][16]
        self.assertAlmostEqual(mid[0], (BRU[0] + LHR[0]) / 2 + 0.016, delta=0.03)   # mean of the laterals
        self.assertEqual(route["profile"]["cruiseFt"], 35000)
        self.assertEqual((route["profile"]["tocNm"], route["profile"]["todNm"]), (0, 0))  # synthetic: level at once

    def test_one_flight_has_no_width_yet(self):
        pairs = {}
        self.fly(pairs, 0.0)
        self.assertIsNone(pairs["EBBR-EGLL"][0]["halfWidthNm"])
        self.assertEqual(len(pairs["EBBR-EGLL"][0]["centreline"]), m.SIGNATURE_POINTS)

    def test_route_learnt_before_corridors_is_upgraded(self):
        pairs = {"EBBR-EGLL": [{"samples": 4, "polyline": [list(p) for p in m.resample([BRU, LHR], 20)],
                                "lengthNm": 190, "lastObserved": "2026-11-20"}]}
        self.fly(pairs, 0.01)
        route = pairs["EBBR-EGLL"][0]
        self.assertEqual((route["samples"], route["centreN"]), (5, 2))
        self.assertIn("centreline", route)

    def test_vertical_profile(self):
        air = [{"lat": 50.0, "lon": 4.0 + i * 0.1, "alt": a, "ground": False}
               for i, a in enumerate([2000, 10000, 20000, 34000, 35000, 35000, 35000, 30000, 12000, 3000])]
        prof = m.vertical_profile(air)
        self.assertEqual(prof["cruiseFt"], 35000)
        self.assertEqual(prof["tocNm"], round(3 * m.dist_nm((50, 4.0), (50, 4.1))))
        self.assertEqual(prof["todNm"], round(3 * m.dist_nm((50, 4.0), (50, 4.1))))

    def stepped(self, plan, dest_lon=40.0):
        """plan: (minutes, altitude) legs flown eastwards at a point a minute."""
        alts = [a for minutes, a in plan for _ in range(minutes)]
        return [{"lat": 50.0, "lon": i * dest_lon / len(alts), "t": i * 60, "alt": a, "ground": False}
                for i, a in enumerate(alts)]

    def test_step_climbs_ignore_level_offs_and_short_holds(self):
        air = self.stepped([(3, 12000), (8, 24000), (100, 33000), (3, 34000), (100, 35000), (30, 33000), (60, 35000),
                            (90, 37000), (8, 20000), (2, 9000)])
        steps = m.step_climbs(air)
        self.assertEqual([fl for _, fl in steps], [350, 370])       # not FL240, not the 3 min at FL340, not FL350 twice
        self.assertAlmostEqual(steps[0][0], 114 / 404, delta=0.02)
        self.assertEqual(m.step_climbs(self.stepped([(5, 10000), (120, 36000), (5, 9000)])), [])
        noisy = self.stepped([(60, 35075), (60, 37050)])
        self.assertEqual([fl for _, fl in m.step_climbs(noisy)], [370])

    def test_steps_are_published_only_when_three_flights_agree(self):
        two = [[[0.30, 370]], [[0.34, 370]], [[0.70, 370]], []]
        self.assertEqual(m.common_steps(two), [])
        self.assertEqual(m.common_steps(two + [[[0.38, 370]], [[0.33, 390]]]),
                         [{"fraction": 0.34, "flightLevel": 370, "flights": 3}])

    def test_step_climbs_reach_the_route_and_leave_the_profile_alone(self):
        c = {}
        sig = [BRU] * 3
        for f in (0.3, 0.32, 0.35):
            m.update_corridor(c, sig, {"cruiseFt": 35000, "tocNm": 90, "todNm": 100, "steps": [[f, 370]]}, "BAW")
            self.assertEqual(c["profile"], {"cruiseFt": 35000, "tocNm": 90, "todNm": 100})
        self.assertEqual(c["stepClimbs"], [{"fraction": 0.32, "flightLevel": 370, "flights": 3}])
        self.assertEqual(c["stepClimbsFrom"], 3)

    def test_airline_airport_wins_and_single_ground_vote(self):
        idx = m.AirportIndex([("EBBR", *BRU, True), ("EBZZ", BRU[0] + 0.02, BRU[1], False)])
        self.assertEqual(idx.nearest(BRU[0] + 0.02, BRU[1]), "EBBR")
        one = [{"lat": BRU[0], "lon": BRU[1], "ground": True, "alt": None}]
        self.assertEqual(m.anchor(one, idx), "EBBR")
        lonely = m.AirportIndex([("EBZZ", *BRU, False)])
        self.assertIsNone(m.anchor(one, lonely))

    def test_edge_anchor_from_low_airborne_sample(self):
        flight = {"before": [{"lat": 10.0, "lon": 10.0, "ground": True, "alt": None}],
                  "air": [{"lat": BRU[0], "lon": BRU[1], "ground": False, "alt": 1200, "op": None}]}
        self.assertEqual(m.edge_anchor(flight["air"], self.index), "EBBR")
        self.assertIsNone(m.edge_anchor([{**flight["air"][0], "alt": 9000}], self.index))


class SliceTests(unittest.TestCase):
    class Reader:
        def __init__(self, data):
            self.buf, self.total_size = io.BytesIO(data), len(data)

        def seek(self, pos):
            self.buf.seek(pos)

        def read(self, n):
            return self.buf.read(n)

    def test_finds_the_next_member_header_mid_archive(self):
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w") as t:
            for i in range(6):
                body = (b"ustar" * 300) + bytes([i])  # payload that contains the magic but no valid header
                info = tarfile.TarInfo(f"traces/{i:02x}/trace_full_{i:06x}.json")
                info.size = len(body)
                t.addfile(info, io.BytesIO(body))
        data = buf.getvalue()
        reader = self.Reader(data)
        pos = m.find_tar_header(reader, len(data) // 2)
        self.assertIsNotNone(pos)
        reader.seek(pos)
        member = tarfile.TarInfo.frombuf(reader.read(512), "utf-8", "surrogateescape")
        self.assertTrue(member.name.startswith("traces/"))
        self.assertEqual(m.find_tar_header(reader, 0), 0)


class OutputTests(unittest.TestCase):
    def setUp(self):
        self.state = {"processedDates": ["2026-11-20"], "pairs": {}}
        m.add_route(self.state["pairs"], "EBBR", "EGLL", [(50.9, 4.5), (51.2, 2.0), (51.47, -0.46)], "2026-11-20")

    def test_pack_is_deterministic_and_private(self):
        a, b = m.pack_bytes(self.state), m.pack_bytes(self.state)
        self.assertEqual(a, b)
        body = json.loads(gzip.decompress(a))
        def keys(v):
            if isinstance(v, dict):
                for k, c in v.items():
                    yield str(k).lower()
                    yield from keys(c)
            elif isinstance(v, list):
                for c in v:
                    yield from keys(c)
        found = set(keys({k: v for k, v in body.items() if k != "pairs"})) | set(keys(list(body["pairs"].values())))
        for banned in ("icao24", "hex", "callsign", "flight", "registration", "timestamp", "t"):
            self.assertNotIn(banned, found)
        self.assertEqual(set(body["pairs"]["EBBR-EGLL"][0]),
                         {"samples", "polyline", "lengthNm", "lastObserved", "centreline", "centreN", "halfWidthNm", "stats"})

    def test_regional_packs(self):
        m.add_route(self.state["pairs"], "KJFK", "EGLL", [(40.6, -73.8), (51.47, -0.46)], "2026-11-20")
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "regions").mkdir()
            (Path(d) / "regions" / "OLD.json.gz").write_bytes(b"x")
            idx = m.write_outputs(self.state, Path(d))
            self.assertEqual([(r["region"], r["routeCount"]) for r in idx["regions"]], [("EUR", 1), ("NAM", 1)])
            self.assertFalse((Path(d) / "regions" / "OLD.json.gz").exists())
            body = json.loads(gzip.decompress((Path(d) / "regions" / "NAM.json.gz").read_bytes()))
            self.assertEqual(list(body["pairs"]), ["KJFK-EGLL"])
            self.assertNotIn("stats", body["pairs"]["KJFK-EGLL"][0])
        self.assertEqual(m.region_of("LFPG"), "EUR")
        self.assertEqual(m.region_of("RJTT"), "EAS")
        self.assertEqual(m.region_of("YSSY"), "SEA_OC")

    def test_index_and_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            idx = m.write_outputs(self.state, Path(d))
            self.assertFalse(idx["legacyGraphUsed"])
            self.assertEqual(idx["routeCount"], 1)
            self.assertEqual(m.load_existing(Path(d))["pairs"].keys(), self.state["pairs"].keys())
            self.assertEqual(json.loads((Path(d) / "index.json").read_text())["sha256"], idx["sha256"])


class DayCoverageTests(unittest.TestCase):
    """scan_archive on a small in-memory archive: a day cut short by time must say so."""

    def scan(self, max_flights=100, budget_s=60.0):
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w") as t:
            for k in range(6):
                raw = gzip.compress(json.dumps({"icao": f"abc{k}", "timestamp": 0, "trace": []}).encode())
                info = tarfile.TarInfo(f"traces/ef/trace_full_abc{k}.json.gz")
                info.size = len(raw)
                t.addfile(info, io.BytesIO(raw))

        class Reader(io.BytesIO):
            total_size, range_requests = len(buf.getvalue()), 0

        state = {"processedDates": [], "pairs": {}}
        # no network here, and the regression job does not install requests
        with unittest.mock.patch.dict(sys.modules, {"requests": unittest.mock.MagicMock()}), \
                unittest.mock.patch.object(arch, "release_asset_specs", return_value=({"tag_name": "t"}, [])), \
                unittest.mock.patch.object(arch, "HTTPRangeConcatReader", lambda *a: Reader(buf.getvalue())), \
                unittest.mock.patch.object(arch, "load_trace_member", return_value=({}, None)), \
                unittest.mock.patch.object(m, "process_document", return_value=1):
            result = m.scan_archive("2026-12-19", None, state, max_flights, 100, budget_s, slices=1)
        return result, state

    def test_time_limit_is_recorded_as_partial_and_day_is_not_reread(self):
        result, state = self.scan(budget_s=0.0)
        self.assertEqual(result["coverage"]["status"], "partial")
        self.assertEqual(result["coverage"]["sliceStops"], {"time_limit": 1})
        self.assertEqual(state["processedDates"], ["2026-12-19"])

    def test_reaching_the_flight_target_or_the_end_is_complete(self):
        self.assertEqual(self.scan(max_flights=2)[0]["coverage"],
                         {"status": "sample_complete", "sliceStops": {"flight_target": 1}, "members": 2, "flights": 2})
        self.assertEqual(self.scan()[0]["coverage"]["sliceStops"], {"archive_end": 1})

    def test_coverage_survives_a_save_and_is_listed_in_the_index(self):
        _, state = self.scan(budget_s=0.0)
        with tempfile.TemporaryDirectory() as d:
            idx = m.write_outputs(state, Path(d))
            self.assertEqual(idx["dayCoverage"], state["dayCoverage"])
            self.assertEqual(m.load_existing(Path(d))["dayCoverage"], state["dayCoverage"])


class ArchiveTests(unittest.TestCase):
    def tar_with(self, doc, name="trace_full_abcdef.json.gz"):
        raw = gzip.compress(json.dumps(doc).encode())
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w") as t:
            info = tarfile.TarInfo("traces/ef/" + name)
            info.size = len(raw)
            t.addfile(info, io.BytesIO(raw))
        buf.seek(0)
        return tarfile.open(fileobj=buf, mode="r:")

    def test_airline_trace_loads(self):
        tar = self.tar_with(trace(BRU, LHR, callsign="BAW123"))
        doc, reason = arch.load_trace_member(tar, tar.next())
        self.assertIsNone(reason)
        self.assertIn("trace", doc)

    def test_non_airline_callsign_is_skipped(self):
        tar = self.tar_with(trace(BRU, LHR, callsign="OOABC"))
        doc, reason = arch.load_trace_member(tar, tar.next())
        self.assertEqual(reason, "not_airline_callsign")
        self.assertIsNone(doc)

    def test_callsign_pattern(self):
        self.assertTrue(arch.looks_like_airline_flight('"flight":"RYR4TN  "'))
        self.assertFalse(arch.looks_like_airline_flight('"flight":"N123AB"'))
        self.assertIsNone(arch.looks_like_airline_flight("{}"))


class IndependenceTests(unittest.TestCase):
    def test_no_legacy_graph_in_learning_code(self):
        for name in ("pipeline/adsb_observed_routes.py", "pipeline/adsb_archive.py"):
            text = (ROOT / name).read_text(encoding="utf-8").lower()
            for banned in ("flightgear", "ftwg", "world_corridor_graph", "x-plane", "awy640", "navigation/graph",
                           "navigation/airways", "navigation/waypoints", "flightgear_"):
                self.assertNotIn(banned, text, f"{name} mentions {banned}")


if __name__ == "__main__":
    unittest.main()


class RateLimitTests(unittest.TestCase):
    class Resp:
        def __init__(self, status, headers=None, text=""):
            self.status_code, self.headers, self.text = status, headers or {}, text

    class Session:
        def __init__(self, responses):
            self.responses, self.calls = list(responses), []

        def get(self, url, headers=None, timeout=None):
            self.calls.append(headers)
            return self.responses.pop(0)

    def test_waits_for_reset_then_succeeds_and_sends_token(self):
        import adsb_archive as arch
        session = self.Session([self.Resp(403, {"X-RateLimit-Remaining": "0", "Retry-After": "30"}, "rate limit exceeded"),
                                self.Resp(200)])
        waits = []
        with unittest.mock.patch.dict("os.environ", {"GITHUB_TOKEN": "t"}):
            r = arch.api_get(session, "https://api.github.com/x", sleep=waits.append)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(waits, [35])
        self.assertEqual(session.calls[0]["Authorization"], "Bearer t")

    def test_other_errors_return_at_once(self):
        import adsb_archive as arch
        session = self.Session([self.Resp(404)])
        self.assertEqual(arch.api_get(session, "u", sleep=lambda s: None).status_code, 404)
