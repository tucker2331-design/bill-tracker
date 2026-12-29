#!/usr/bin/env python3
"""The forecast's bill summaries: a session is used whole or not at all, because which bills lack one can give the result away (2026-12-29)."""
import collections
import contextlib
import io
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools", "calibration"))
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


if __name__ == "__main__":
    unittest.main()
