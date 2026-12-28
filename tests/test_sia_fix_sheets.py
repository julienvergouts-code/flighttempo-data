import csv
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import sia_fix_sheets as mod  # noqa: E402

SHEET = """PG081 49°00'13.0'' N 002°42'07.3'' E X X
MAPT LOC RWY 26R 48°59'57.9"N 002°37'22.2"E X X
INKUD REF ENR 4.4 X
BTA IAF REF Enr 4.1 X X
PB 253 48°55'04.2'' N 002°15'43.4'' E X X
PABRU X X
→ PM506 48°27'29.7"N 002°58'27.5"E X X
(cid:314) VANAD REF ENR 4.4 X X
FG09L 49°00'32.9'' N 002°14'31.9'' E X X"""


class FixSheetTests(unittest.TestCase):
    def test_reads_coordinates_and_enroute_references(self):
        positions, references = mod.parse_sheet_text(SHEET)
        self.assertEqual(positions["PG081"], {(49.003611, 2.702028)})
        self.assertIn("FG09L", positions)
        self.assertEqual(references, {"INKUD", "BTA", "PABRU", "VANAD"}
        )
        self.assertIn("PB253", positions)
        self.assertIn("PM506", positions)
        self.assertEqual(mod.aerodrome_references("BOV REF AD2 LFOB.19 X X"), {"BOV": "LFOB"})

    def test_links_only_through_the_own_aerodrome(self):
        fields = ["airport_icao", "waypoint_ident", "fix_latitude", "fix_longitude", "fix_resolution"]
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "legs.csv"
            with path.open("w", newline="") as handle:
                writer = csv.writer(handle)
                writer.writerow(fields)
                for airport, ident in (("LFPG", "PG081"), ("LFPG", "INKUD"), ("LFPO", "PG081"), ("LFPG", "NONE1")):
                    writer.writerow([airport, ident, "", "", ""])
            report = mod.link(path, {"LFPG": [mod.parse_sheet_text(SHEET)]}, {"INKUD": {(48.0, 3.0)}})
            rows = list(csv.DictReader(path.open()))
        self.assertEqual([r["fix_latitude"] for r in rows], ["49.003611", "48.0", "", ""])
        self.assertEqual(report["unresolvedWaypoints"], {"LFPG": ["NONE1"], "LFPO": ["PG081"]})


if __name__ == "__main__":
    unittest.main()
