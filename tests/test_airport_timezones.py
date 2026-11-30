import csv
import json
import tempfile
import unittest
from pathlib import Path
from zoneinfo import ZoneInfo

from scripts import enrich_airport_reference as ref
from scripts import import_airport_timezones as tzimp

ROOT = Path(__file__).resolve().parents[1]
TZ_SOURCES = {"airportsdata", "airportsdata_iata", "nearest_airport_same_region",
              "nearest_airport_same_country", "country_single_zone"}


def tz_row(icao, iata, country, lat, lon, tz):
    return {"icao": icao, "iata": iata, "country": country, "latitude": str(lat), "longitude": str(lon),
            "timeZone": tz}


def oa_row(ident, kind, country, region, lat, lon, icao="", gps="", iata="", name="X"):
    return {"ident": ident, "type": kind, "iso_country": country, "iso_region": region, "latitude_deg": str(lat),
            "longitude_deg": str(lon), "icao_code": icao, "gps_code": gps, "iata_code": iata, "name": name,
            "elevation_ft": "100"}


class ConvertTests(unittest.TestCase):
    def test_drops_rows_without_a_valid_zone(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "airports.csv"
            src.write_text('"icao","iata","name","city","subd","country","elevation","lat","lon","tz","lid"\n'
                           '"EBBR","BRU","Brussels","Brussels","Flanders","BE",184,50.9,4.48,"Europe/Brussels",""\n'
                           '"XXXX","","Bad","","","ZZ",0,0,0,"Mars/Olympus",""\n')
            rows, dropped = tzimp.convert(src)
        self.assertEqual(dropped, 1)
        self.assertEqual(rows[0]["timeZone"], "Europe/Brussels")
        self.assertEqual(list(rows[0]), [o for o, _ in tzimp.COLUMNS])


class ZoneFinderTests(unittest.TestCase):
    def setUp(self):
        self.finder = ref.ZoneFinder([
            tz_row("UIAA", "HTA", "RU", 52.03, 113.31, "Asia/Chita"),
            tz_row("UIUU", "UUD", "RU", 51.81, 107.44, "Asia/Irkutsk"),
            tz_row("NTAA", "PPT", "PF", -17.55, -149.61, "Pacific/Tahiti"),
            tz_row("EBBR", "BRU", "BE", 50.90, 4.48, "Europe/Brussels"),
        ])

    def test_icao_match_needs_matching_position(self):
        self.assertEqual(self.finder.exact(["EBBR"], "", 50.9, 4.5), ("Europe/Brussels", "airportsdata"))
        self.assertEqual(self.finder.exact(["EBBR"], "", 10.0, 10.0), (None, None))

    def test_iata_match_only_within_25_km(self):
        self.assertEqual(self.finder.exact(["ZZZZ"], "BRU", 50.95, 4.5)[1], "airportsdata_iata")
        self.assertEqual(self.finder.exact(["ZZZZ"], "BRU", 59.4, 24.8), (None, None))

    def test_region_anchor_beats_closer_airport_in_another_zone(self):
        # a strip in Zabaykalsky (Chita time) that is closer to Ulan-Ude (Irkutsk time)
        self.finder.add_region_anchor("RU-ZAB", 52.03, 113.31, "Asia/Chita")
        self.assertEqual(self.finder.fallback("RU-ZAB", "RU", 51.0, 109.0), ("Asia/Chita", "nearest_airport_same_region"))
        self.assertEqual(self.finder.fallback("", "RU", 51.0, 109.0), ("Asia/Irkutsk", "nearest_airport_same_country"))

    def test_country_single_zone_and_unknown(self):
        self.assertEqual(self.finder.fallback("", "PF", -9.0, -140.0), ("Pacific/Tahiti", "country_single_zone"))
        self.assertEqual(self.finder.fallback("", "AQ", -70.0, 40.0), (None, None))


class SelectionRuleTests(unittest.TestCase):
    def test_rule(self):
        finder = ref.ZoneFinder([tz_row("EBBR", "BRU", "BE", 50.90, 4.48, "Europe/Brussels")])
        rows = [
            oa_row("EBBR", "large_airport", "BE", "BE-BRU", 50.90, 4.48, icao="EBBR", iata="BRU"),
            oa_row("BE-0001", "medium_airport", "BE", "BE-BRU", 50.8, 4.4),            # no codes, medium: kept
            oa_row("BE-0002", "small_airport", "BE", "BE-BRU", 50.7, 4.3),             # no codes, small: dropped
            oa_row("EBXX", "small_airport", "BE", "BE-BRU", 50.6, 4.2, gps="EBXX"),    # small with code: kept
            oa_row("EB99", "heliport", "BE", "BE-BRU", 50.5, 4.1, gps="EB99"),         # heliport: dropped
            oa_row("EB98", "seaplane_base", "BE", "BE-BRU", 50.4, 4.0, iata="ZZS"),    # seaplane with IATA: kept
        ]
        records, idents, sources, counts, dropped = ref.clean_base_rows(rows, finder)
        self.assertEqual(sorted(r[1] for r in records), ["BE-0001", "EB98", "EBBR", "EBXX"])
        self.assertTrue(all(r[2] == "Europe/Brussels" for r in records))
        self.assertEqual(counts["airportsdata"], 1)


class RepositoryDataTests(unittest.TestCase):
    """The committed airport reference must only carry verified-source values."""

    def test_reference_rows_have_valid_zones_and_known_sources(self):
        path = ROOT / "airports/airports.csv"
        rows = [r for r in csv.reader(path.open(encoding="utf-8-sig")) if r and not r[0].startswith("#")]
        header = [r for r in csv.reader(path.open(encoding="utf-8-sig"))][1][1:]
        self.assertEqual(header[:9], ["iata", "icao", "timeZone", "name", "latitude", "longitude", "elevationFt",
                                      "runwayPair", "runwayHeadingDeg"])
        self.assertEqual(header[-1], "timeZoneSource")
        self.assertGreater(len(rows), 30000)
        zones = {r[2] for r in rows}
        for z in zones:
            ZoneInfo(z)
        self.assertTrue({r[-1] for r in rows} <= TZ_SOURCES)

    def test_manifest_marks_reference_and_timezones_commercial(self):
        m = json.loads((ROOT / "navigation_manifest.json").read_text(encoding="utf-8"))
        by = {d["id"]: d for d in m["datasets"]}
        for dataset_id in ("airport_reference", "airport_timezones"):
            self.assertEqual(by[dataset_id]["licenseStatus"], "verified_open_license_commercial_reuse")
            self.assertTrue(by[dataset_id]["commercialUseAllowed"])
            self.assertIn("MIT", by[dataset_id]["attribution"])
        self.assertTrue((ROOT / "LICENSES/airportsdata-MIT.txt").is_file())


if __name__ == "__main__":
    unittest.main()
