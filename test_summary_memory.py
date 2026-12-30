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
        self.assertFalse(any(SM.ABSORBED.search(t) for t in got.values()))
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

    def test_2025_and_2026_subjects_are_the_labellers_own(self):
        with open(os.path.join(os.path.dirname(EI.__file__), "subject_labels.json"), encoding="utf-8") as f:
            labels = json.load(f)["labels_coarse"]
        for s in EI.UNEVEN:         # the state gives most bills several subjects, the labeller one
            mine = [v for k, v in labels.items() if k.startswith(s)]
            self.assertGreater(len(mine), 1500)
            self.assertEqual({len(v) for v in mine}, {1})


if __name__ == "__main__":
    unittest.main()
