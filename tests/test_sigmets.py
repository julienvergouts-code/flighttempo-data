import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pipeline import import_sigmets as sig
from scripts import register_sigmets_manifest as reg
import scripts.enforce_app_manifest_rights as enforce_module

US = [{
    "icaoId": "KKCI", "alphaChar": "E", "seriesId": "54E", "validTimeFrom": 1796075700, "validTimeTo": 1796082900,
    "airSigmetType": "SIGMET", "hazard": "CONVECTIVE", "altitudeHi1": 35000, "altitudeHi2": 35000,
    "altitudeLow1": None, "altitudeLow2": None, "movementDir": 220, "movementSpd": 30, "severity": 5,
    "rawAirSigmet": "CONVECTIVE SIGMET 54E ... TOPS TO FL350.",
    "coords": [{"lon": -82.55, "lat": 27.566}, {"lon": -81.707, "lat": 26.377}, {"lon": -83.081, "lat": 24.585},
               {"lon": -83.601, "lat": 26.455}, {"lon": -82.55, "lat": 27.566}]},
    {"icaoId": "KKCI", "airSigmetType": "OUTLOOK", "hazard": "CONVECTIVE", "validTimeFrom": 1, "validTimeTo": 2,
     "rawAirSigmet": "OUTLOOK", "coords": []}]
INTL = [
    {"icaoId": "PHFO", "firId": "KZAK", "firName": "OAKLAND OCEANIC", "validTimeFrom": 1796063400,
     "validTimeTo": 1796077800, "seriesId": "QUEBEC 1", "hazard": "TURB", "qualifier": "SEV", "base": 24000,
     "top": 36000, "geom": "AREAS", "dir": "-", "spd": "0", "chng": "NC", "rawSigmet": "KZAK SIGMET QUEBEC 1 ...",
     "coords": [[{"lon": 180, "lat": 12.391}, {"lon": 180, "lat": 19.691}, {"lon": 174.75, "lat": 16.5},
                 {"lon": 180, "lat": 12.391}],
                [{"lon": 180, "lat": 12.391}, {"lon": 180, "lat": 19.691}, {"lon": 187.5, "lat": 24.25},
                 {"lon": 193.5, "lat": 22.25}, {"lon": 180.5, "lat": 12}, {"lon": 180, "lat": 12.391}]]},
    {"icaoId": "WAAA", "firId": "WAAF", "firName": "UJUNG PANDANG", "validTimeFrom": 1796055600,
     "validTimeTo": 1796077200, "seriesId": "21", "hazard": "VA", "qualifier": "ERUPTION MT SEMERU", "base": 0,
     "top": 15000, "geom": "AREA", "dir": "W", "spd": "15", "chng": "NC", "rawSigmet": "WAAF SIGMET 21 VA ...",
     "coords": [{"lon": 112.967, "lat": -8.117}, {"lon": 112.533, "lat": -8.3}, {"lon": 112.417, "lat": -8.2},
                {"lon": 112.967, "lat": -8.117}]},
    {"icaoId": "LFPW", "firId": "LFFF", "firName": "PARIS", "validTimeFrom": 1, "validTimeTo": 2,
     "seriesId": "3", "hazard": "TS", "qualifier": "EMBD", "base": None, "top": 38000, "geom": "AREA",
     "rawSigmet": "LFFF SIGMET 3 EMBD TS ... ENTIRE FIR", "coords": []},
    {"icaoId": "EGRR", "firId": "EGTT", "firName": "LONDON", "validTimeFrom": 1, "validTimeTo": 2,
     "seriesId": "1", "hazard": "TURB", "qualifier": "SEV", "geom": "LINE", "rawSigmet": "EGTT SIGMET 1 LINE",
     "coords": [{"lon": -1.0, "lat": 51.0}, {"lon": 1.0, "lat": 52.0}]},
    # same text as the first international item: must be de-duplicated
    {"icaoId": "PHFO", "firId": "KZAK", "seriesId": "QUEBEC 1", "hazard": "TURB", "validTimeFrom": 1796063400,
     "validTimeTo": 1796077800, "rawSigmet": "KZAK  SIGMET QUEBEC 1 ...", "coords": []},
]


class SigmetNormalisationTests(unittest.TestCase):
    def setUp(self):
        self.us, self.intl = sig.split(US, INTL)

    def test_split_by_issuer_and_skip_outlooks(self):
        self.assertEqual([f["properties"]["issuer"] for f in self.us], ["KKCI", "PHFO"])
        self.assertEqual(sorted(f["properties"]["issuer"] for f in self.intl), ["EGRR", "LFPW", "WAAA"])

    def test_us_convective_sigmet(self):
        p = next(f for f in self.us if f["properties"]["issuer"] == "KKCI")
        self.assertEqual(p["properties"]["kind"], "CONVECTIVE_SIGMET")
        self.assertEqual(p["properties"]["hazard"], "TS")
        self.assertIsNone(p["properties"]["baseFt"])
        self.assertEqual(p["properties"]["topFt"], 35000)
        self.assertEqual(p["properties"]["validFrom"], "2026-11-30T21:55:00Z")
        self.assertEqual(p["geometry"]["type"], "Polygon")

    def test_areas_crossing_dateline_become_multipolygon(self):
        p = next(f for f in self.us if f["properties"]["issuer"] == "PHFO")
        self.assertEqual(p["geometry"]["type"], "MultiPolygon")
        self.assertTrue(p["properties"]["lonUnwrapped"])
        self.assertEqual((p["properties"]["baseFt"], p["properties"]["topFt"]), (24000, 36000))

    def test_line_point_and_whole_fir(self):
        by = {f["properties"]["issuer"]: f for f in self.intl}
        self.assertEqual(by["EGRR"]["geometry"]["type"], "LineString")
        self.assertIsNone(by["LFPW"]["geometry"])
        self.assertEqual(by["LFPW"]["properties"]["firId"], "LFFF")
        self.assertEqual(by["WAAA"]["properties"]["hazard"], "VA")
        self.assertFalse(by["WAAA"]["properties"]["lonUnwrapped"])
        ring = by["WAAA"]["geometry"]["coordinates"][0]
        self.assertEqual(ring[0], ring[-1])

    def test_failed_feed_keeps_previous_file(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            (out / "sigmets_international.geojson").write_text('{"previous": true}')
            us_file = out / "us.json"
            us_file.write_text(json.dumps(US))
            rc = sig.main(["--out", d, "--us-json", str(us_file), "--intl-json", str(out / "missing.json")])
            self.assertEqual(rc, 0)
            self.assertEqual(json.loads((out / "sigmets_international.geojson").read_text()), {"previous": True})
            us = json.loads((out / "sigmets_us.geojson").read_text())
            self.assertEqual(us["tier"], "public_domain")
            meta = json.loads((out / "sigmets_meta.json").read_text())
            self.assertTrue(meta["errors"])


class SigmetManifestTests(unittest.TestCase):
    def _manifest(self, d):
        path = Path(d) / "navigation_manifest.json"
        path.write_text(json.dumps({"datasets": [], "capabilities": {}}))
        reg.register(path, Path(d))
        return path

    def test_descriptors_and_entries(self):
        with tempfile.TemporaryDirectory() as d:
            path = self._manifest(d)
            m = json.loads(path.read_text())
            by = {x["id"]: x for x in m["datasets"]}
            self.assertTrue(by["sigmets_us"]["commercialUseAllowed"])
            self.assertTrue(by["sigmets_international"]["personalUseOnly"])
            desc = json.loads((Path(d) / by["sigmets_us"]["path"]).read_text())
            self.assertTrue(desc["liveUrl"].endswith("/weather-hazards-latest/sigmets_us.geojson"))
            self.assertEqual(desc["maxAgeMinutes"], 90)

    def test_gate_keeps_us_and_drops_international_outside_personal_scope(self):
        for personal, intl_expected in ((True, True), (False, False)):
            with tempfile.TemporaryDirectory() as d:
                path = self._manifest(d)
                with mock.patch.object(enforce_module, "personal_scope_active", return_value=personal), \
                        mock.patch.object(enforce_module, "legacy_fallback_config", return_value={}):
                    enforce_module.enforce(path)
                by = {x["id"]: x for x in json.loads(path.read_text())["datasets"]}
                self.assertTrue(by["sigmets_us"]["available"])
                self.assertEqual(by["sigmets_international"]["available"], intl_expected)


if __name__ == "__main__":
    unittest.main()
