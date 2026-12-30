#!/usr/bin/env python3
"""tools/calibration/session_memory.py: only earlier days count, and the fast arithmetic equals the plain one."""
import datetime
import json
import os
import random
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools", "calibration"))
import session_memory as SM  # noqa: E402
import session_memory_2027 as S27  # noqa: E402


def made_up(n=60, seed=1):
    """Simulated votes: n bills over two sessions, alike titles, three rooms, five sponsors."""
    r = random.Random(seed)
    votes, bills = [], {}
    for i in range(n):
        s = "2025" if i < n // 3 else "2026"
        d = (datetime.date(int(s), 1, 15) + datetime.timedelta(days=i // 4)).isoformat()
        bills[s, f"HB {i}"] = {"title": f"{r.choice(['Income tax', 'Firearm sales', 'School buses'])}; {r.choice(['credit', 'penalty', 'report'])}.",
                               "sponsor": f"M{i % 5}", "subcommittee": f"S{i % 2}"}
        for party in ("Democratic", "Republican"):
            for w in range(4):
                votes.append((s, f"HB {i}", f"{party}{w}", party, d, f"H:room{i % 3}", r.uniform(.2, .8), r.randint(0, 1)))
    return votes, bills


class Memory(unittest.TestCase):
    def shift(self, votes, bills, **k):
        s = SM.Setup(SM.blocks(votes, bills), "2026", **k)
        return {(r["bill"], r["party"]): x for r, x in zip(s.now, s.shift())}

    def test_a_vote_never_moves_its_own_day_or_an_earlier_one(self):
        votes, bills = made_up()
        day = sorted({v[4] for v in votes if v[0] == "2026"})[5]
        flipped = [v[:7] + (1 - v[7],) if v[4] >= day else v for v in votes]
        a, b = self.shift(votes, bills), self.shift(flipped, bills)
        when = {v[1]: v[4] for v in votes}
        self.assertTrue(all(abs(a[k] - b[k]) < 1e-9 for k in a if when[k[0]] <= day))
        self.assertTrue(any(abs(a[k] - b[k]) > 1e-3 for k in a if when[k[0]] > day))

    def test_both_2027_locks_still_match_their_code_and_history(self):
        seen = set()
        for lock in S27.LOCKS:
            locked, past = S27.files(lock)
            with open(locked, encoding="utf-8") as f:
                spec = json.load(f)
            self.assertEqual(spec["sha256"]["history"], S27.sha(past))
            seen.add(spec["sha256"]["history"])
            for name, was in {**spec.get("forecast_code_sha256", {}), "session_memory.py": spec["sha256"]["session_memory.py"]}.items():
                self.assertEqual(was, S27.sha(os.path.join(os.path.dirname(S27.__file__), name)), name)
            self.assertEqual({r["session"] for r in S27.history(lock)}, {"2021", "2022", "2023", "2024", "2025", "2026"})
        self.assertEqual(len(seen), 2)

    def test_a_vote_not_yet_taken_can_be_forecast_and_teaches_nothing(self):
        votes, bills = made_up()
        day = sorted({v[4] for v in votes if v[0] == "2026"})[5]
        waiting = [v[:7] + (None,) if v[4] >= day else v for v in votes]
        a, b = self.shift(votes, bills), self.shift(waiting, bills)
        when = {v[1]: v[4] for v in votes}
        self.assertTrue(all(abs(a[k] - b[k]) < 1e-9 for k in a if when[k[0]] <= day))

    def test_the_fast_way_equals_solving_each_day_from_scratch(self):
        votes, bills = made_up()
        s = SM.Setup(SM.blocks(votes, bills), "2026")
        fast, G = s.shift(), SM.TITLE[0] * s.title * np.where(s.side, 1, SM.TITLE[1])
        for k, (w, share) in SM.KEYS.items():
            G[s.n0:, s.n0:] += w * s.keys[k] * np.where(s.side[s.n0:, s.n0:], 1, share)
        for i, r in enumerate(s.now):
            j = [q for q, x in enumerate(s.rows) if q < s.n0 or x["date"] < r["date"]]
            slow = G[s.n0 + i, j] @ np.linalg.solve(G[np.ix_(j, j)] + np.diag(s.v[j] ** -1), s.z[j]) if j else 0.
            self.assertAlmostEqual(fast[i], slow, places=6)

    def test_a_session_with_no_votes_says_so(self):
        votes, bills = made_up()
        with self.assertRaisesRegex(ValueError, "2031"):
            SM.Setup(SM.blocks(votes, bills), "2031")

    def test_nothing_seen_moves_nothing(self):
        votes, bills = made_up()
        one = [v for v in votes if v[4] == min(x[4] for x in votes if x[0] == "2026")]
        self.assertTrue(all(x == 0 for x in self.shift(one, bills).values()))


if __name__ == "__main__":
    unittest.main()
