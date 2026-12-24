import gzip
import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "pipeline"), str(ROOT / "scripts"), str(ROOT / "tests")]
import import_dfs_airspace as air  # noqa: E402
import import_dfs_germany as dfs  # noqa: E402
import import_dfs_procedures as proc  # noqa: E402
import register_dfs_germany_manifest as reg  # noqa: E402
from test_dfs_germany import NAVAIDS, doc, feature, point  # noqa: E402

DAY = date(2026, 12, 24)
FILES = {"procedures": ("u/p.xml", "a")}


def leg(uid, kind, fix=None, extra="", term="TF"):
    start = (f'<a:startPoint><a:TerminalSegmentPoint><a:pointChoice_fixDesignatedPoint x:href="urn:uuid:{fix}"/>'
             f'</a:TerminalSegmentPoint></a:startPoint>') if fix else ""
    return feature(kind, uid, f"<a:legTypeARINC>{term}</a:legTypeARINC>{start}{extra}")


def sid(uid, name, legs):
    items = "".join(f'<a:transitionLeg><a:ProcedureTransitionLeg><a:seqNumberARINC>{n}</a:seqNumberARINC>'
                    f'<a:theSegmentLeg x:href="urn:uuid:{u}"/></a:ProcedureTransitionLeg></a:transitionLeg>' for n, u in legs)
    body = (f'<a:designator>{name}</a:designator><a:airportHeliport x:title="EDDX"/><a:flightTransition><a:ProcedureTransition>'
            f"<a:type>RWY</a:type>{items}</a:ProcedureTransition></a:flightTransition>") if legs else \
        f'<a:designator>{name}</a:designator><a:airportHeliport x:title="EDDX"/>'
    return feature("StandardInstrumentDeparture", uid, body)


def volume(shape, extra=""):
    return ('<a:geometryComponent><a:AirspaceGeometryComponent>' + extra + '<a:theAirspaceVolume><a:AirspaceVolume>'
            '<a:upperLimit uom="FL">100</a:upperLimit><a:upperLimitReference>STD</a:upperLimitReference>'
            '<a:lowerLimit uom="FT">0</a:lowerLimit><a:lowerLimitReference>SFC</a:lowerLimitReference>'
            f'<a:horizontalProjection><a:Surface><g:exterior><g:segments>{shape}</g:segments></g:exterior></a:Surface>'
            '</a:horizontalProjection></a:AirspaceVolume></a:theAirspaceVolume></a:AirspaceGeometryComponent></a:geometryComponent>')


CIRCLE = ('<g:CircleByCenterPoint><g:pos>50.0 8.0</g:pos><g:radius uom="[nmi_i]">5</g:radius></g:CircleByCenterPoint>')


class Procedures(unittest.TestCase):
    def build(self, *items):
        xml = {"procedures": doc(*items), "navaids": NAVAIDS,
               "waypoints": doc(point("p1", "AAAAA", "50.0 8.0"), point("p2", "BBBBB", "50.1 8.0"))}
        return proc.build(DAY, xml)

    def test_legs_in_order_with_positions(self):
        rows, facts, missing = self.build(sid("s", "TEST1A", [(20, "l2"), (10, "l1")]), leg("l1", "DepartureLeg", "p1"),
                                          leg("l2", "DepartureLeg", "p2", '<a:length uom="NM">6.0</a:length>'))
        self.assertEqual([r["fix_ident"] for r in rows], ["AAAAA", "BBBBB"])
        self.assertEqual((facts["SID_stored"], facts["tf_legs_checked"], facts["tf_length_mismatch"], missing), (1, 1, 0, []))

    def test_procedure_without_any_fix_is_listed_not_stored(self):
        rows, facts, missing = self.build(sid("s", "EMPTY1A", []), sid("t", "STUB1A", [(10, "l1")]), leg("l1", "DepartureLeg"))
        self.assertEqual(rows, [])
        self.assertEqual(missing, ["EDDX SID EMPTY1A", "EDDX SID STUB1A"])

    def test_unknown_fix_rejects_the_whole_procedure(self):
        rows, facts, _ = self.build(sid("s", "TEST1A", [(10, "l1"), (20, "l2")]), leg("l1", "DepartureLeg", "p1"),
                                    leg("l2", "DepartureLeg", "nope"))
        self.assertEqual((rows, facts["rejected_fix_unresolved"]), ([], 1))


class Airspace(unittest.TestCase):
    def build(self, *bodies):
        return air.build(doc(*(feature("Airspace", uid, body) for uid, body in bodies)))

    def test_circle_control_zone(self):
        features, _ = self.build(("z", "<a:type>CTR</a:type><a:name>TEST</a:name>" + volume(CIRCLE)))
        ring = features[0]["rings"][0]
        self.assertEqual((features[0]["type"], ring[0], features[0]["upper"]), ("CTR", ring[-1], {"ft": 10000, "ref": "FL"}))
        self.assertTrue(all(abs(dfs.nm((50.0, 8.0), tuple(p)) - 5) < 0.02 for p in ring))

    def test_arc_that_does_not_join_is_rejected(self):
        broken = ('<g:GeodesicString><g:pos>52.0 9.0</g:pos><g:pos>52.1 9.0</g:pos></g:GeodesicString>' + CIRCLE)
        features, facts = self.build(("z", "<a:type>CTR</a:type>" + volume(broken)))
        self.assertEqual((features, facts["rejected_gap"]), ([], 1))

    def test_missing_part_across_the_border_is_labelled(self):
        ref = ('<a:geometryComponent><a:AirspaceGeometryComponent><a:operation>UNION</a:operation><a:theAirspaceVolume>'
               '<a:AirspaceVolume><a:contributorAirspace><a:theAirspace x:href="urn:uuid:gone"/></a:contributorAirspace>'
               "</a:AirspaceVolume></a:theAirspaceVolume></a:AirspaceGeometryComponent></a:geometryComponent>")
        features, _ = self.build(("z", "<a:type>CTR</a:type><a:name>X</a:name>" + volume(CIRCLE, "<a:operation>BASE</a:operation>") + ref))
        self.assertEqual([f["name"] for f in features], ["X (German part only)"])

    def test_class_e_is_left_out(self):
        features, facts = self.build(("z", "<a:type>CLASS</a:type><a:classification>E</a:classification>" + volume(CIRCLE)))
        self.assertEqual((features, facts["left_out_type"]), ([], 1))


class Register(unittest.TestCase):
    def test_registered_inside_the_cycle_only(self):
        features, facts = air.build(doc(feature("Airspace", "z", "<a:type>CTR</a:type>" + volume(CIRCLE))))
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            air.write(tmp / "air", features, facts, DAY, FILES)
            pack = json.loads(gzip.decompress((tmp / "air" / "DE.json.gz").read_bytes()))
            self.assertEqual(len(pack["features"]), 1)
            for day, live in ((DAY, True), (date(2027, 3, 1), False)):
                manifest = {"datasets": [], "capabilities": {}}
                entry = reg.register_airspace(manifest, day, tmp / "air" / "index.json")[0]
                self.assertEqual((entry["available"], "downloadUrl" in entry), (live, live))
                self.assertEqual(manifest["capabilities"]["dfsGermanyAirspace"], live)


if __name__ == "__main__":
    unittest.main()
