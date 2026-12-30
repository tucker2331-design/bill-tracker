#!/usr/bin/env python3
"""The forecast's bill summaries: a session is used whole or not at all, because which bills lack one can give the result away (2026-12-29)."""
import collections
import contextlib
import io
import json
import os
import pickle
import random
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools", "calibration"))
import even_inputs as EI  # noqa: E402
import summary_memory as SM  # noqa: E402


class Summaries(unittest.TestCase):
    def test_a_session_held_in_part_is_left_out_and_counted(self):
        held = {**{("2024", f"HB {i}"): "x" for i in range(100)}, **{("2026", f"HB {i}"): "x" for i in range(45)}}
        kept, short = SM.whole(held, {"2024": 100, "2026": 100})
        self.assertEqual({k[0] for k in kept}, {"2024"})
        self.assertEqual(short, {"2026": (45, 100)})

    def test_the_states_file_has_every_2025_and_2026_bill_as_filed(self):
        n = collections.Counter()
        for session in ("2025", "2026"):
            for (s, bill), text in SM._filed(session).items():
                n[s] += 1
                self.assertRegex(bill, r"^(HB|SB) \d+$")
                self.assertNotIn("<", text[:1])
        self.assertGreaterEqual(n["2025"], 2364)        # bills Open States lists for the session
        self.assertGreaterEqual(n["2026"], 2366)

    @unittest.skipUnless(os.path.exists(os.path.join(SM.ZIPS, "VA_2026.zip")), "needs the Open States files (historical_cache/fetch.py)")
    def test_bills_that_passed_and_failed_are_equally_covered(self):
        with contextlib.redirect_stdout(io.StringIO()) as said:
            got = SM.summaries()
        n = collections.Counter(k[0] for k in got)
        self.assertGreaterEqual(n["2025"] + n["2026"], .98 * (2364 + 2366))
        self.assertFalse(any(SM.LATER.search(t) for t in got.values()))
        for s in ("2017", "2018", "2019"):
            self.assertIn(f"{s} has filed summaries for 0", said.getvalue())



def made_up(hint_in=None):
    """Four sessions of 400 bills, three members each. `label` is held for four bills in five, except in `hint_in`, where only bills that passed have it."""
    pick, rows = random.Random(3), []
    for yr in (2021, 2022, 2024, 2025):
        for b in range(400):
            passed = b % 2
            held = passed if yr == hint_in else int(pick.random() < .8)
            for who in range(3):
                rows.append({"yr": yr, "bill": (yr, b), "who": who, "y": passed, "label": held, "other": pick.random()})
    return rows


class Hints(unittest.TestCase):
    YEARS = (2021, 2022, 2024, 2025)

    def test_an_input_held_only_for_bills_that_passed_is_named(self):
        far, name, session = EI.hints(made_up(hint_in=2025), self.YEARS)[0][0]
        self.assertEqual((name, session), ("label", 2025))
        self.assertGreater(far, EI.LIMIT)

    def test_an_even_input_is_not(self):
        self.assertLess(EI.hints(made_up(), self.YEARS)[0][0][0], EI.LIMIT)

    def test_a_session_with_a_hint_does_not_hide_the_next_one(self):
        rows = made_up(hint_in=2024) + [{**r, "yr": 2026, "bill": (2026, r["bill"][1])} for r in made_up(hint_in=2025) if r["yr"] == 2025]
        self.assertIn(("label", 2026), [(n, s) for far, n, s in EI.hints(rows, self.YEARS + (2026,))[0] if far > EI.LIMIT])

    def test_a_running_session_is_held_against_the_same_weeks_of_earlier_ones(self):
        def rows(last_hint):
            """Simulated: in every session's first half `label` is common in bills that passed, in its second half in those that failed. The last one is half done."""
            pick, out = random.Random(5), []
            for r in made_up():
                early, passed = r["bill"][1] < 200, r["y"] == 1
                if r["yr"] == 2025 and not early:
                    continue
                if r["who"] == 0:
                    held = passed if last_hint and r["yr"] == 2025 else int(pick.random() < (.8 if early == passed else .4))
                out.append({**r, "label": held, "day": .2 if early else .6})
            return out
        self.assertLess(EI.hints(rows(False), self.YEARS)[0][0][0], EI.LIMIT)
        self.assertGreater(EI.hints([{k: v for k, v in r.items() if k != "day"} for r in rows(False)], self.YEARS)[0][0][0], EI.LIMIT)      # what rang before
        self.assertEqual(EI.hints(rows(True), self.YEARS)[0][0][1:], ("label", 2025))                                                       # a real hint still rings

    def test_too_few_bills_is_said_and_not_passed(self):
        with contextlib.redirect_stdout(io.StringIO()) as said:
            self.assertEqual(EI.hints([r for r in made_up() if r["bill"][1] < 50], self.YEARS), ([], list(self.YEARS)))
        self.assertIn("too few decided bills to judge 2025", said.getvalue())

    def test_a_session_it_could_not_judge_fails_the_check(self):
        rows = [r for r in made_up() if r["yr"] != 2025 or r["bill"][1] < 50]
        for given, code in ((made_up(), 0), (rows, 1)):
            with tempfile.NamedTemporaryFile(suffix=".pkl") as f, contextlib.redirect_stdout(io.StringIO()):
                pickle.dump(given, f)
                f.flush()
                self.assertEqual(EI.main(["check", f.name]), code)

    def test_counts_of_earlier_votes_are_shown_and_do_not_stop_the_run(self):
        for name, code in (("n_mroom", 0), ("ra_own_defect", 0), ("n_cops", 1), ("ra_own_msubj", 1), ("a_new_input", 1)):
            rows = [{("label_" if k == "x" else name if k == "label" else k): v for k, v in r.items()} for r in made_up(hint_in=2025)]
            with tempfile.NamedTemporaryFile(suffix=".pkl") as f, contextlib.redirect_stdout(io.StringIO()) as said:
                pickle.dump(rows, f)
                f.flush()
                self.assertEqual(EI.main(["check", f.name]), code, name)
            self.assertIn(("shown " if code == 0 else "HINT  "), said.getvalue())

    def test_last_digit_differences_between_computers_do_not_reach_the_forecast(self):
        import first_vote as FV
        def rows(noise):
            return [{"bill": "HB 1", "same": i % 2, "senior": 1 / 3 + noise * (i + 1), "n": i, **{c: 2 / 7 - noise * i for c in FV.ROOM_AGG}} for i in range(6)]
        self.assertNotEqual(rows(0), rows(1e-13))
        self.assertEqual(FV.add_room_aggregates(rows(0)), FV.add_room_aggregates(rows(1e-13)))
        with open(os.path.join(os.path.dirname(EI.__file__), "text_party.py"), encoding="utf-8") as f:
            self.assertNotIn("float32", f.read())

    def test_a_sponsor_who_joined_by_a_merger_after_the_vote_is_not_a_cosponsor(self):
        import first_vote as FV
        merged = {"chief": "Late", "actions": [("2025-02-03", "Incorporated by Courts of Justice (HB12-Early) (15-Y 0-N)", "")]}
        bills = {("2025", "HB 9"): merged, ("2025", "HB 12"): {"chief": "Early", "actions": []}}
        votes = lambda day: {("2025", "HB 12"): [(day, 0, 1, "com", [])]}
        self.assertEqual(dict(FV.merged_later(bills, votes("2025-02-03"))), {("2025", "HB 12"): {"Late"}})
        self.assertEqual(dict(FV.merged_later(bills, votes("2025-02-04"))), {})

    def test_bills_as_filed_lose_late_titles_twins_and_sponsors(self):
        import filed_only
        bill = lambda b, **k: {"session": "2025", "bill": b, "chamber": b[0], "chief": b, "title": "Late title", "companion": None, "cops": [], "cop_parties": [], "actions": [], **k}  # noqa: E731
        bills = [bill("HB 1", companion="SB 9", cops=["Early", "HB 2"], cop_parties=["D", "R"]), bill("HB 2", actions=[("2025-02-03", "Incorporated by Rules (HB1-Early)", "")]), bill("SB 1"), bill("SB 9")]
        votes = {("2025", "HB 1"): [("2025-02-03", 0, 1, "com", [])]}
        alike = {("2025", "HB 1"): [(("2025", "HB 2"), .9), (("2025", "SB 1"), .8), (("2025", "SB 9"), .2)]}
        got, n = filed_only.as_filed(bills, votes, alike, {("2025", "HB 1"): "Filed title. Creates a fund."})
        self.assertEqual({k: got[0][k] for k in ("title", "companion", "cops", "cop_parties")}, {"title": "Filed title.", "companion": "SB 1", "cops": ["Early"], "cop_parties": ["D"]})
        self.assertEqual((got[2]["title"], n["sponsors dropped"], n["with filed text"]), ("Late title", 1, 1))      # no filed text held: left as it is
        self.assertEqual(bills[0]["companion"], "SB 9")                                                             # the copy itself is not changed

    def test_sentences_added_after_the_result_are_dropped(self):
        text = ("Creates a fund.&nbsp;This bill is a recommendation of the Boyd-Graves Conference.This bill is identical to SB 12. Repeals \u00a7 2.2-34 of the Code. "
                "This bill was incorporated into HB 3. This bill incorporates House Bill 5.")
        self.assertEqual(SM.as_filed(text), "Creates a fund. This bill is a recommendation of the Boyd-Graves Conference. Repeals \u00a7 2.2-34 of the Code.")

    def test_a_full_stop_inside_a_name_does_not_end_the_title(self):
        for heading in ("Issuance of bonds for the U.S. Route 58 Corridor Development Program.", "National Statuary Hall; removal of Robert E. Lee statue.", "Bridges; Arland D. Williams, Jr. Memorial Bridge.",
                        "Agreements; approval of theU.S. Secretary of Health.", "Voting; decision in Fishback v. Commonwealth.", "Drug Control Act; Schedule I.", "Trade with the U.S."):
            for gap in (" ", "") if not heading.endswith("U.S.") else (" ",):
                self.assertEqual(SM.as_filed(f"{heading}{gap}The bill creates a fund.", heading=False), "The bill creates a fund.", heading)

    def test_wording_only_one_result_carries_is_named_even_when_it_is_there_every_year(self):
        texts, passed = {}, {}
        for s in ("2024", "2025"):
            for i in range(400):
                passed[s, i] = i % 2 == 0
                texts[s, i] = "Creates a fund." + (" This bill is identical to another." if passed[s, i] and i < 100 else "")
        found = EI.wording(texts, passed)
        self.assertEqual({(s, yes, no) for s, phrase, yes, no in found if phrase == "identical"}, {("2024", 50, 0), ("2025", 50, 0)})
        self.assertFalse([p for _, p, _, _ in found if p == "fund"])

    def test_no_filed_summary_we_read_has_such_wording(self):
        import corpus
        with contextlib.redirect_stdout(io.StringIO()):
            texts = SM.summaries()
        if not texts:
            self.skipTest("the bill archives are not on this machine")
        self.assertEqual(EI.wording(texts, {(b["session"], b["bill"]): b["passed"] for b in corpus.load()["bills"]}), [])

    def test_2025_and_2026_subjects_are_the_labellers_own(self):
        with open(os.path.join(os.path.dirname(EI.__file__), "subject_labels.json"), encoding="utf-8") as f:
            labels = json.load(f)["labels_coarse"]
        for s in EI.UNEVEN:         # the state gives most bills several subjects, the labeller one
            mine = [v for k, v in labels.items() if k.startswith(s)]
            self.assertGreater(len(mine), 1500)
            self.assertEqual({len(v) for v in mine}, {1})


if __name__ == "__main__":
    unittest.main()
