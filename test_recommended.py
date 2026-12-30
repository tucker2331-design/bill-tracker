#!/usr/bin/env python3
"""tools/calibration/recommended.py: the nudge is learned from other sessions, touches only recommended bills, and is locked for 2027."""
import json
import os
import random
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools", "calibration"))
import recommended as R  # noqa: E402


def made_up(yes_for_recommended, seed=1, bills=200):
    """Simulated votes: every bill forecast at .6; recommended ones really pass at another rate."""
    r, d = random.Random(seed), {k: [] for k in ("p", "y", "bill", "recommended", "sponsors_party")}
    for i in range(bills):
        rec = i % 4 == 0
        for m in range(6):
            for k, v in (("p", .6), ("y", int(r.random() < (yes_for_recommended if rec else .6))), ("bill", f"HB {i}"), ("recommended", rec), ("sponsors_party", m < 3)):
                d[k].append(v)
    return d


class Recommended(unittest.TestCase):
    def test_the_wording(self):
        for text, want in (("Creates a fund. This bill is a recommendation of the Virginia Housing Commission.", True), ("The bill is recommended by the Boyd-Graves Conference.", True),
                           ("Directs the Commission to make a recommendation. The Board shall meet.", False), ("", False), (None, False)):
            self.assertEqual(R.is_recommended(text), want, text)

    def test_learns_the_right_way_and_leaves_other_bills_alone(self):
        up, down = R.learn([made_up(.9)]), R.learn([made_up(.3)])
        self.assertTrue(min(up) > .5 and max(down) < -.5, (up, down))
        d = made_up(.9, seed=2)
        q, rec = R.nudge(d, up), np.array(d["recommended"])
        self.assertTrue((q[~rec] == .6).all() and (q[rec] > .6).all())
        self.assertGreater(R.score(d, up)["z"], 2)

    def test_no_such_bill_is_an_error_not_a_quiet_zero(self):
        d = made_up(.9)
        d["recommended"] = [False] * len(d["p"])
        self.assertEqual(R.learn([d]), (0, 0))
        with self.assertRaisesRegex(ValueError, "no recommended bill"):
            R.score(d, (1, 1))

    def test_the_2027_lock_still_matches_its_code(self):
        with open(R.LOCK, encoding="utf-8") as f:
            spec = json.load(f)
        self.assertEqual(spec["code_sha256"], R._sha())
        self.assertEqual(spec["learned_from"], ["2022", "2024", "2025", "2026"])


if __name__ == "__main__":
    unittest.main()
