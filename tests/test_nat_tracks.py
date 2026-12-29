import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
import import_nat_tracks as mod  # noqa: E402

PART1 = ("NAT-1/2 TRACKS FLS 340/400 INCLUSIVE\r\nDEC 28/1130Z TO DEC 28/1900Z\r\nPART ONE OF TWO PARTS-\r\n"
         "A ERAKA 60/20 62/30 6230/40 61/50 SAVRY\r\nEAST LVLS NIL\r\nWEST LVLS 350 360\r\nEUR RTS WEST NIL\r\n"
         "NAR N918B N920A-\r\nEND OF PART ONE OF TWO PARTS")
PART2 = "NAT-2/2\r\nPART TWO OF TWO PARTS-\r\nREMARKS.\r\n1. TMI IS 362.\r\nEND OF PART TWO"


def message(part, text, end="2026-12-28T19:00:00Z"):
    return {"transaction_type": "NAT_TRACK", "notam_number_formatted": "EGGX1228/26", "part_no": part,
            "icao_id": "EGGX", "start_datetime": "2026-12-28T11:30:00Z", "end_datetime": end,
            "condition_message": text}


class NatTrackTests(unittest.TestCase):
    now = datetime(2026, 12, 28, 12, tzinfo=timezone.utc)

    def test_reads_a_two_part_message(self):
        current = {"ERAKA": [(20.0, 100.0), (60.0, -15.0)]}  # the first is a namesake far away
        document = mod.build([message(2, PART2), message(1, PART1)], current, {}, self.now)
        track, = document["tracks"]
        self.assertEqual((track["track"], track["tmi"], track["westLevels"]), ("A", "362", [350, 360]))
        points = track["points"]
        self.assertEqual((points[0]["latitude"], points[0]["positionSource"]), (60.0, "current_official_fix"))
        self.assertEqual((points[3]["latitude"], points[3]["longitude"]), (62.5, -40.0))
        self.assertEqual(points[5]["positionSource"], "unresolved")
        self.assertFalse(document["commercialUseAllowed"])

    def test_2012_positions_are_labelled_or_withheld(self):
        old = {"RESNO": [(55.0, -15.0)], "TAMEL": [(52.0, -15.0)], "ABCDE": [(54.0, -15.0)]}
        tokens = ["55/20", "RESNO", "ABCDE", "TAMEL"]
        sources = [p["positionSource"] for p in mod.place(tokens, {}, old)]
        self.assertEqual(sources[1:], ["2012_fix_checked_irish_aip_2026", "unverified_2012_fix", "unresolved"])

    def test_expired_messages_are_dropped(self):
        document = mod.build([message(1, PART1, end="2026-12-28T10:00:00Z")], {}, {}, self.now)
        self.assertEqual(document["tracks"], [])


if __name__ == "__main__":
    unittest.main()
