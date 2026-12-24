import json
import struct
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "pipeline"), str(ROOT / "scripts")]
import import_faa_airspace as air  # noqa: E402
import register_faa_airspace_manifest as reg  # noqa: E402

NS = 'xmlns:a="http://www.aixm.aero/schema/5.0" xmlns:g="http://www.opengis.net/gml/3.2"'
SQUARE = [(40.0, -100.0), (40.1, -100.0), (40.1, -99.9), (40.0, -99.9), (40.0, -100.0)]  # clockwise


def circle(radius="5", uom="NM"):
    return (f'<g:CircleByCenterPoint><g:pointProperty><g:Point><g:pos>-100.0 40.0</g:pos></g:Point></g:pointProperty>'
            f'<g:radius uom="{uom}">{radius}</g:radius></g:CircleByCenterPoint>')


def component(shape, operation="BASE"):
    return (f'<a:geometryComponent><a:AirspaceGeometryComponent><a:operation>{operation}</a:operation><a:theAirspaceVolume>'
            '<a:AirspaceVolume><a:upperLimit uom="FL">180</a:upperLimit><a:upperLimitReference>STD</a:upperLimitReference>'
            '<a:lowerLimit uom="FT">GND</a:lowerLimit><a:lowerLimitReference>SFC</a:lowerLimitReference>'
            f'<a:horizontalProjection><g:exterior><g:segments>{shape}</g:segments></g:exterior></a:horizontalProjection>'
            '</a:AirspaceVolume></a:theAirspaceVolume></a:AirspaceGeometryComponent></a:geometryComponent>')


def document(name, *components):
    return f'<r {NS}><a:AirspaceTimeSlice><a:name>{name}</a:name>{"".join(components)}</a:AirspaceTimeSlice></r>'.encode()


class Special(unittest.TestCase):
    def test_circle_radius_and_limits(self):
        for radius, uom in (("5", "NM"), ("5.7539", "MI"), ("30380.6", "FT")):
            features, _ = air.special_airspace([document("R-1 X", component(circle(radius, uom)))])
            f = features[0]
            self.assertEqual((f["type"], f["lower"], f["upper"]), ("R", {"ft": 0, "ref": "GND"}, {"ft": 18000, "ref": "FL"}))
            self.assertTrue(all(abs(air.nm((40.0, -100.0), p) - 5) < 0.05 for p in f["rings"][0]))

    def test_arc_angles_run_counterclockwise_from_east(self):
        arc = ('<g:ArcByCenterPoint><g:pointProperty><g:pos>-100.0 40.0</g:pos></g:pointProperty><g:radius uom="NM">6</g:radius>'
               '<g:startAngle>0</g:startAngle><g:endAngle>90</g:endAngle></g:ArcByCenterPoint>')
        points = air.arc(air.find(air.ET.fromstring(f"<r {NS}>{arc}</r>"), "ArcByCenterPoint"))
        self.assertAlmostEqual(points[0][0], 40.0, places=2)
        self.assertGreater(points[0][1], -100.0)   # starts east
        self.assertGreater(points[-1][0], 40.09)   # ends north

    def test_subtraction_is_labelled_and_alert_areas_left_out(self):
        features, facts = air.special_airspace([document("X MOA, TX", component(circle()), component(circle("1"), "SUBTR")),
                                                document("A-211 Y", component(circle()))])
        self.assertEqual([(f["type"], f["name"]) for f in features], [("OTHER", "X MOA, TX (exclusions not shown)")])
        self.assertEqual(facts["left_out_special"], 1)

    def test_broken_boundary_is_rejected(self):
        line = '<g:LineStringSegment><g:pos>-90 30</g:pos><g:pos>-90 31</g:pos></g:LineStringSegment>'
        features, facts = air.special_airspace([document("R-1 X", component(line + circle()))])
        self.assertEqual((features, facts["special_rejected_gap"]), ([], 1))

    def test_repeated_source_airspace_is_published_once_under_unique_ids(self):
        two = document("R-2 X", component(circle()), component(circle("3")))
        swapped = document("R-2 X", component(circle("3")), component(circle()))
        features, facts = air.special_airspace([two, swapped, document("R-2 X", component(circle("7")))])
        self.assertEqual(len({f["id"] for f in features}), 3)
        self.assertEqual((len(features), facts["special_repeats_dropped"]), (3, 2))

    def test_height_above_ground_is_agl(self):
        raised = component(circle()).replace('uom="FT">GND', 'uom="FT">500')
        features, _ = air.special_airspace([document("R-3 X", raised)])
        self.assertEqual(features[0]["lower"], {"ft": 500, "ref": "AGL"})


class Classes(unittest.TestCase):
    def test_class_d_with_hole(self):
        row = {"CLASS": "D", "NAME": "X CLASS D", "LOWER_VAL": "0", "LOWER_UOM": "FT", "LOWER_CODE": "SFC",
               "UPPER_VAL": "2800", "UPPER_UOM": "FT", "UPPER_CODE": "MSL"}
        features, facts = air.class_airspace([row, {"CLASS": "E"}], [[SQUARE, SQUARE[::-1]], []])
        self.assertEqual((features[0]["type"], features[0]["name"]), ("CTR", "X CLASS D (exclusions not shown)"))
        self.assertEqual((len(features), facts["left_out_class"]), (1, 1))

    def test_shapefile_reader_gives_lat_lon(self):
        xy = [v for lat, lon in SQUARE for v in (lon, lat)]
        body = struct.pack("<i4dii", 5, 0, 0, 0, 0, 1, len(SQUARE)) + struct.pack("<i", 0) + struct.pack(f"<{len(xy)}d", *xy)
        import io
        stream = io.BytesIO(b"\0" * 100 + struct.pack(">II", 1, len(body) // 2) + body)
        self.assertEqual(list(air.read_shp(stream)), [[SQUARE]])


class Publish(unittest.TestCase):
    def test_register_inside_the_cycle_only(self):
        features, facts = air.special_airspace([document("R-1 X", component(circle()))])
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            air.write(tmp, features, facts, date(2026, 12, 24), "x")
            for day, live in ((date(2026, 12, 24), True), (date(2027, 3, 1), False)):
                manifest = tmp / "m.json"
                manifest.write_text("{}")
                entry = reg.register(day, tmp / "index.json", manifest)[0]
                self.assertEqual((entry["available"], "downloadUrl" in entry), (live, live))
                self.assertEqual(json.loads(manifest.read_text())["capabilities"]["faaAirspace"], live)


if __name__ == "__main__":
    unittest.main()
