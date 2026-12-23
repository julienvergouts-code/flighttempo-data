import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "pipeline"), str(ROOT / "scripts")]
import import_dfs_germany as dfs  # noqa: E402
import register_dfs_germany_manifest as reg  # noqa: E402

NS = 'xmlns:a="http://www.aixm.aero/schema/5.1" xmlns:g="http://www.opengis.net/gml/3.2" xmlns:x="http://www.w3.org/1999/xlink"'


def feature(kind, uid, body):
    return (f'<m><a:{kind}><g:identifier>{uid}</g:identifier><a:timeSlice><a:{kind}TimeSlice>{body}</a:{kind}TimeSlice>'
            f'</a:timeSlice></a:{kind}></m>')


def doc(*items):
    return f"<root {NS}>{''.join(items)}</root>".encode()


def point(uid, ident, pos, kind="ICAO"):
    return feature("DesignatedPoint", uid, f"<a:designator>{ident}</a:designator><a:type>{kind}</a:type>"
                                           f"<a:location><a:Point><g:pos>{pos}</g:pos></a:Point></a:location>")


def segment(uid, route, a, b, curve, extra=""):
    def end(side, p):
        return f'<a:{side}><a:EnRouteSegmentPoint><a:pointChoice_{p[2]} x:href="urn:uuid:{p[0]}" x:title="{p[1]}"/></a:EnRouteSegmentPoint></a:{side}>'
    return feature("RouteSegment", uid, f'<a:upperLimit uom="FL">660</a:upperLimit><a:lowerLimit uom="FL">95</a:lowerLimit>{end("start", a)}'
                   f'<a:routeFormed x:href="urn:uuid:{route}"/><a:curveExtent><g:posList>{curve}</g:posList></a:curveExtent>{end("end", b)}{extra}')


def use(direction, status="OPEN"):
    return (f"<a:availability><a:RouteAvailability><a:note> H24 </a:note><a:direction>{direction}</a:direction><a:status>{status}</a:status>"
            f'<a:levels><a:AirspaceLayer><a:upperLimit uom="FL">245</a:upperLimit><a:lowerLimit uom="FT">5000</a:lowerLimit>'
            f"</a:AirspaceLayer></a:levels></a:RouteAvailability></a:availability>")


FIX = "fixDesignatedPoint"
WAYPOINTS = doc(point("p1", "GUDOP", "53.029649 13.170849"), point("p2", "BEKBA", "53.131878 13.675325"),
                point("ap", "EDDX", "52.0 10.0", "OTHER:ADHP"), point("no", "", "52.0 10.0"), point("ot", "HIDDN", "52.0 10.0", "OTHER"))
NAVAIDS = doc(
    feature("Navaid", "n1", '<a:type>VOR_DME</a:type><a:designator>SAS</a:designator><a:name>SARSTEDT</a:name><a:navaidEquipment>'
            '<a:NavaidComponent><a:theNavaidEquipment x:href="urn:uuid:v1"/></a:NavaidComponent></a:navaidEquipment>'
            '<a:location><a:ElevatedPoint><g:pos>52.2508 9.8842</g:pos></a:ElevatedPoint></a:location>'),
    feature("Navaid", "n2", '<a:type>VOR</a:type><a:designator>SAS</a:designator><a:location><a:P><g:pos>52.2508 9.8842</g:pos></a:P></a:location>'),
    feature("Navaid", "n3", '<a:type>ILS</a:type><a:designator>IHN</a:designator><a:location><a:P><g:pos>52.4 9.6</g:pos></a:P></a:location>'),
    feature("VOR", "v1", '<a:designator>SAS</a:designator><a:location><a:P><g:pos>52.2508 9.8842</g:pos><a:elevation uom="FT">312.6</a:elevation></a:P>'
            '</a:location><a:availability><a:N><a:operationalStatus>OPERATIONAL</a:operationalStatus></a:N></a:availability>'
            '<a:frequency uom="MHZ">114.2</a:frequency>'))
ROUTE = feature("Route", "r1", "<a:designatorPrefix/><a:designatorSecondLetter>Z</a:designatorSecondLetter>"
                               "<a:designatorNumber>717</a:designatorNumber><a:locationDesignator>ED-EP</a:locationDesignator>")
P1, P2 = ("p1", "GUDOP", FIX), ("p2", "BEKBA", FIX)
OUT = ("zz", "urn:aixm:DesignatedPoint(gml:timePosition=2026-11-26T00:00:00;aixm:type=ICAO;aixm:designator=OUTER;"
             "location=urn:aixm:ElevatedPoint(gml:srsName=urn:ogc:def:crs:EPSG::4326;gml:pos=53.2 14.2))", FIX)
SEGMENTS = (segment("s2", "r1", P2, OUT, "53.131878 13.675325 53.2 14.2", use("FORWARD", "OTHER:CDR1")),
            segment("s1", "r1", P1, P2, "53.029649 13.170849 53.131878 13.675325", use("FORWARD") + use("BACKWARD")))


def built(*segments):
    return dfs.build(date(2026, 11, 26), {"waypoints": WAYPOINTS, "navaids": NAVAIDS, "routes": doc(ROUTE, *segments)})


class DfsTests(unittest.TestCase):
    def test_tables(self):
        tables, facts = built(*SEGMENTS)
        self.assertEqual([r["ident"] for r in tables["fixes.csv"][1]], ["BEKBA", "GUDOP", "OUTER"])  # no aerodrome (CC BY-NC) or unnamed point
        nav = tables["navaids.csv"][1]
        self.assertEqual([(r["ident"], r["type"], r["frequency"], r["elevation_ft"], r["status"]) for r in nav],
                         [("SAS", "VOR/DME", "114.2 MHz", "313", "OPERATIONAL")])
        self.assertEqual([(r["airway_id"], r["segment_seq"], r["from_ident"], r["to_ident"], r["min_enroute_alt_ft"])
                          for r in tables["airway_segments.csv"][1]], [("Z717", 1, "GUDOP", "BEKBA", 9500), ("Z717", 2, "BEKBA", "OUTER", 9500)])
        self.assertEqual([(r["from_ident"], r["to_ident"], r["status"], r["lower_limit"], r["upper_limit"], r["times"])
                          for r in tables["airway_usage.csv"][1]],
                         [("GUDOP", "BEKBA", "OPEN", "5000 ft", "FL245", "H24"), ("BEKBA", "GUDOP", "OPEN", "5000 ft", "FL245", "H24"),
                          ("BEKBA", "OUTER", "CDR1", "5000 ft", "FL245", "H24")])
        self.assertEqual((facts["border_points"], facts["rejected"]), (1, 0))

    def test_doubtful_segments_are_rejected(self):
        _, facts = built(segment("s", "r1", P1, P2, "50.0 13.170849 53.131878 13.675325"), segment("t", "r1", P1, ("q", "", FIX), "53.029649 13.170849 53.2 14.2"))
        self.assertEqual(facts["rejected"], 2)
        with self.assertRaises(dfs.DfsError):
            dfs.check(built(*SEGMENTS)[0], facts, dict.fromkeys(dfs.MINIMUM, 1))

    def test_only_the_cycle_in_force_is_selected(self):
        def amdt(n, day):
            iso = f"{day[:4]}-{day[4:6]}-{day[6:]}"
            items = [{"name": x, "releases": [{"type": "AIXM 5.1", "effectiveDate": iso, "filename": f"{n}.xml", "checksum": {"type": "sha512", "value": day}}]}
                     for x in dfs.DATASETS.values()]
            return {"Amdt": n, "AmdtNumeric": day, "Metadata": {"datasets": [{"items": items}]}}
        meta = {"Amdts": [amdt(0, "20261126"), amdt(1, "20261224"), {"Amdt": 9999, "AmdtNumeric": "99999999"}]}
        self.assertEqual(dfs.select(meta, date(2026, 12, 23))[0], date(2026, 11, 26))
        effective, files = dfs.select(meta, date(2026, 12, 24))
        self.assertEqual((effective, files["routes"]), (date(2026, 12, 24), (dfs.API + "1/1.xml", "20261224")))
        with self.assertRaises(dfs.DfsError):
            dfs.select(meta, date(2027, 1, 21))

    def test_committed_data_is_credited_and_expires(self):
        with tempfile.TemporaryDirectory() as tmp:
            m = Path(tmp) / "m.json"
            m.write_text("{}")
            meta = json.loads((reg.NAV_DIR / "meta.json").read_text(encoding="utf-8"))
            for day, live in ((meta["effectiveDate"], True), (meta["expiryDate"], True), ("2099-01-01", False)):
                entries = reg.register(date.fromisoformat(day), manifest_path=m)
                self.assertEqual([e["available"] for e in entries], [live] * 4)
            self.assertTrue(all("DFS Deutsche Flugsicherung" in e["attribution"] and e["licenseUrl"] and e["commercialUseAllowed"] for e in entries))
            self.assertFalse(any("ADHP" in p.name for p in reg.NAV_DIR.iterdir()))


if __name__ == "__main__":
    unittest.main()
