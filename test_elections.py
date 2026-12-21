"""Election results readers (elections/openelections.py, elections/pa.py). Small fixtures built from the shapes
measured in OpenElections' PA files on 2026-12-20 (docs/knowledge/election_results_sources.md)."""
import collections
import unittest

from elections import openelections as OE
from elections import pa as EP

HEAD = "county,precinct,office,district,candidate,party,votes\n"


def races(text, seen=None):
    st = collections.Counter()
    return OE.read(HEAD + text, st, seen), st


class FileNames(unittest.TestCase):
    def test_regular_special_and_county_names(self):
        self.assertEqual(OE.file_info("20241105__pa__general__precinct.csv")["stage"], "general")
        sp = OE.file_info("20240213__pa__special__general__state_house__140.csv")
        self.assertTrue(sp["special"])
        self.assertEqual(sp["special_seat"], ("House", "140"))
        self.assertEqual(OE.file_info("20260519__pa__primary__county.csv")["level"], "county")
        self.assertIsNone(OE.file_info("README.md"))


class Read(unittest.TestCase):
    def test_unlabelled_district_is_counted_not_dropped_silently(self):
        r, st = races("Philadelphia,01-01,State House,NA,A,DEM,10\nBucks,1,State House,140,B,DEM,5\n")
        self.assertEqual(list(r), [("House", "140")])
        self.assertEqual(OE.summarize(st)["district_unlabelled"], {"Philadelphia": 1})

    def test_slid_columns_are_an_anomaly(self):
        r, st = races("Philadelphia,01-01,State Senate,1,DEM,NIKIL SAVAL DEM,321\n")
        self.assertEqual(r, {})
        self.assertEqual(st["party_anomalies"], 1)

    def test_missing_column_raises(self):
        with self.assertRaises(ValueError):
            OE.read("county,office,district,votes\nX,State House,1,3\n", collections.Counter())

    def test_counties_seen_only_with_votes(self):
        seen = {}
        races("A,1,State House,5,X,DEM,0\nB,1,State House,5,X,DEM,7\n", seen)
        self.assertEqual(seen[("House", "5")], {"B"})


class Races(unittest.TestCase):
    INFO = {"date": "2024-11-05", "stage": "general", "special": False}

    def rows(self, text, rule=True):
        r, st = races(text)
        return OE.race_rows(r, self.INFO, "f", one_nominee_per_party=rule, counts=st), st

    def test_case_spellings_fold_and_share_includes_write_ins(self):
        rows, _ = self.rows("A,1,State House,50,Bud Cook,REP,60\nB,1,State House,50,BUD COOK,REP,30\n"
                            "A,1,State House,50,Drew Manko,DEM,8\nA,1,State House,50,Write-ins,,2\n")
        top = rows[0]
        self.assertEqual((top["candidate"], top["votes"], top["share"]), ("Bud Cook", 90, 0.9))
        self.assertEqual(top["margin"], 0.82)

    def test_one_nominee_rule_merges_a_party_line(self):
        rows, _ = self.rows("A,1,State House,160,Catherine E. Spahr,DEM,10\nB,1,State House,160,Cathy Spahr,DEM,6\n"
                            "A,1,State House,160,Craig Williams,REP,12\n")
        self.assertEqual(sorted((r["candidate"], r["votes"]) for r in rows),
                         [("Catherine E. Spahr", 16), ("Craig Williams", 12)])
        self.assertEqual(OE.same_party_twice(rows), [])

    def test_without_the_rule_the_check_flags_it(self):
        rows, _ = self.rows("A,1,State House,160,Catherine E. Spahr,DEM,10\nB,1,State House,160,Cathy Spahr,DEM,6\n",
                            rule=False)
        self.assertEqual(OE.same_party_twice(rows), ["2024-11-05 House 160 DEM"])

    def test_big_no_party_line_marks_the_race_not_reconciled(self):
        rows, st = self.rows("A,1,State Senate,22,Tom Bassett,REP,226\nB,1,State Senate,22,Thomas Bassett,,128\n"
                             "A,1,State Senate,22,Marty Flynn,DEM,541\n")
        self.assertTrue(all(not r["reconciled"] for r in rows))
        self.assertIn("2024-11-05 Senate 22 (a no-party line beside the nominees)", OE.summarize(st)["races_not_reconciled"])

    def test_small_no_party_line_is_a_write_in(self):
        rows, st = self.rows("A,1,State House,110,Tina Pickett,REP,970\nA,1,State House,110,SCATTER,,1\n"
                             "B,1,State House,110,Jill Stein,,3\n")
        self.assertEqual([(r["candidate"], r["share"]) for r in rows], [("Tina Pickett", 0.9959)])
        self.assertTrue(rows[0]["reconciled"])
        self.assertEqual(st["minor_no_party_lines"], 1)

    def test_a_person_split_across_county_spellings_is_not_reconciled(self):
        text = ("A,1,State House,65,Kathy L Rapp,REP,70\nA,1,State House,65,Destiny Howard,DEM,9\n"
                "B,1,State House,65,Kathy Rapp,REP,29\nB,1,State House,65,Destiny Howard,DEM,4\n"
                "B,1,State House,65,Total Votes Cast,REP,33\n")
        seen, present, st = {}, {}, collections.Counter()
        r = OE.read(HEAD + text, st, seen, present)
        rows = OE.race_rows(r, {"date": "2026-05-19", "stage": "primary", "special": False}, "f", True, st,
                            seen, present)
        self.assertEqual({x["reconciled"] for x in rows if x["contest_party"] == "REP"}, {False})
        self.assertEqual({x["reconciled"] for x in rows if x["contest_party"] == "DEM"}, {True})
        self.assertNotIn("Total Votes Cast", {x["candidate"] for x in rows})

    def test_primary_is_one_contest_per_party(self):
        r, st = races("A,1,State House,7,X,DEM,5\nA,1,State House,7,Y,DEM,3\nA,1,State House,7,Z,REP,4\n")
        rows = OE.race_rows(r, {"date": "2024-04-23", "stage": "primary", "special": False}, "f", True, st)
        self.assertEqual({(x["contest_party"], x["candidate"], x["rank"]) for x in rows},
                         {("DEM", "X", 1), ("DEM", "Y", 2), ("REP", "Z", 1)})


class Repeats(unittest.TestCase):
    def test_exact_repeat_across_elections_flags_both(self):
        base = {"chamber": "House", "district": "168", "stage": "primary", "candidate": "Lisa A. Borowski"}
        rows = [dict(base, date="2024-04-23", votes=6090), dict(base, date="2026-05-19", votes=6090),
                dict(base, date="2022-05-17", votes=7169), dict(base, date="2026-05-19", votes=6090, district="9")]
        self.assertEqual(OE.repeated_totals(rows), [("2024-04-23", "House", "168", "primary"),
                                                    ("2026-05-19", "House", "168", "primary")])


class DistrictFill(unittest.TestCase):
    # Shapes of PA 2024 Philadelphia (no district) and the 2026 file (every district listed per precinct at 0 votes).
    TARGET = HEAD + ("Philadelphia,01-01,State House,NA,AMEN BROWN DEM,DEM,40\n"
                     "Philadelphia,01-02,State House,NA,AMEN BROWN DEM,DEM,30\n"
                     "Philadelphia,02-01,State House,NA,JOE ROE DEM,DEM,25\n"
                     "Philadelphia,01-01,President,,H,DEM,50\n")
    DONOR = HEAD + ("Philadelphia,01-01,State House,10,X,DEM,9\nPhiladelphia,01-01,State House,11,Y,DEM,0\n"
                    "Philadelphia,01-02,State House,10,X,DEM,4\nPhiladelphia,02-01,State House,11,Y,DEM,8\n")

    def test_donor_map_reads_votes_not_zero_rows(self):
        m = OE.precinct_districts(self.DONOR)
        self.assertEqual(m[("PHILADELPHIA", "01-01", "House")], "10")
        self.assertEqual(len(m), 3)

    def test_fill_maps_every_precinct_and_strips_party_suffix(self):
        st = collections.Counter()
        fill = OE.fill_districts(self.TARGET, [("2026-11-03", OE.precinct_districts(self.DONOR))], st, "2024-11-05")
        r = OE.read(self.TARGET, st, fill=fill)
        self.assertEqual(r[("House", "10")], {("AMEN BROWN", "DEM"): 70})
        self.assertEqual(r[("House", "11")], {("JOE ROE", "DEM"): 25})
        s = OE.summarize(st)
        self.assertEqual(s["district_filled"], {"2024-11-05 PHILADELPHIA House from 2026-11-03": 3})
        self.assertEqual(s["district_unlabelled"], {})
        self.assertEqual(st["candidate_party_suffix"], 3)
        self.assertEqual(OE.district_president(self.TARGET, "State House", st, fill), {"10": {"D": 50}})

    def test_donor_missing_a_precinct_is_not_used(self):
        donor = OE.precinct_districts(self.DONOR)
        donor.pop(("PHILADELPHIA", "02-01", "House"))
        st = collections.Counter()
        self.assertEqual(OE.fill_districts(self.TARGET, [("d", donor)], st), {})
        self.assertEqual(OE.read(self.TARGET, st), {})
        self.assertEqual(OE.summarize(st)["district_unlabelled"], {"Philadelphia": 3})

    def test_candidate_in_two_districts_refuses_the_donor(self):
        donor = OE.precinct_districts(self.DONOR)
        donor[("PHILADELPHIA", "01-02", "House")] = "11"      # puts AMEN BROWN in 10 and 11: a wrong map
        st = collections.Counter()
        self.assertEqual(OE.fill_districts(self.TARGET, [("d", donor)], st, "t"), {})
        self.assertEqual(OE.summarize(st)["district_fill_refused"], {"t PHILADELPHIA House from d": 1})


class President(unittest.TestCase):
    def test_precinct_join_and_split_precinct_left_out(self):
        text = HEAD + ("A,P1,State House,5,X,DEM,9\nA,P1,President,,H,DEM,6\nA,P1,President,,T,REP,4\n"
                       "A,P2,State House,5,X,DEM,3\nA,P2,State House,6,Y,REP,3\nA,P2,President,,H,DEM,9\n"
                       "B,P9,President,,T,REP,7\nA,P1,President,,Write-ins,,2\n")
        st = collections.Counter()
        out = OE.district_president(text, "State House", st)
        self.assertEqual(out, {"5": {"D": 6, "R": 4}})
        self.assertEqual((st["president_precinct_two_districts"], st["president_precincts_unmapped"]), (1, 1))


class Pennsylvania(unittest.TestCase):
    def test_county_names(self):
        self.assertEqual(EP.county_names("Crawford County (Part), Forest County and Warren County"),
                         ["CRAWFORD", "FOREST", "WARREN"])
        self.assertEqual(EP.county_names("Butler and Lawrence Counties (Part)"), ["BUTLER", "LAWRENCE"])

    def test_senate_parity(self):
        self.assertEqual(EP.seats_up(2024)["Senate"][:3], [1, 3, 5])
        self.assertEqual(EP.seats_up(2026)["Senate"][:3], [2, 4, 6])
        self.assertFalse(EP.legislative_general(2025))

    def test_complete_needs_every_county(self):
        rows = [{"chamber": "House", "district": "65", "date": "2024-11-05"}]
        st = collections.Counter()
        EP.mark_complete(rows, {("2024-11-05", "House", "65"): {"CRAWFORD", "FOREST"}},
                         {("House", "65"): {"CRAWFORD", "FOREST", "WARREN"}}, st)
        self.assertEqual((rows[0]["complete"], rows[0]["missing_counties"]), (False, "WARREN"))

    def test_pick_prefers_statewide_then_county_files(self):
        tree = [{"type": "blob", "path": "2024/20241105__pa__general__precinct.csv", "sha": "a"},
                {"type": "blob", "path": "2024/counties/20241105__pa__general__adams__precinct.csv", "sha": "b"},
                {"type": "blob", "path": "2026/counties/20261103__pa__general__adams__precinct.csv", "sha": "c"},
                {"type": "blob", "path": "2026/counties/20261103__pa__general__bucks__precinct.csv", "sha": "d"},
                {"type": "blob", "path": "2020/20201103__pa__general__precinct.csv", "sha": "e"},
                {"type": "blob", "path": "2026/odd_name.csv", "sha": "f"}]
        p = EP.pick_files(tree)
        self.assertEqual([f["sha"] for f in p["2024-11-05|general|regular"]], ["a"])
        self.assertEqual([f["sha"] for f in p["2026-11-03|general|regular"]], ["c", "d"])
        self.assertEqual(p["unrecognised"], ["2026/odd_name.csv"])
        self.assertNotIn("2020-11-03|general|regular", p)


if __name__ == "__main__":
    unittest.main()
