"""A seat first seen after a bill was filed must not count for it, and round 6 is locked as written. Needs scikit-learn."""
import json
import os
import sys

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pa_fate_v6 as A  # noqa: E402

day = pd.Timestamp
F = pd.DataFrame({"session": ["2023_0", "2025_0", "2025_0", "2025_0"], "body": ["H"] * 4, "cmte": ["LAW & ORDER"] * 4, "majority": ["D"] * 4,
                  "intro": [day("2023-01-01"), day("2025-01-10"), day("2025-03-01"), pd.NaT]})
seats = {("2023_0", "H", "LAWANDORDER"): {"H|A": (day("2023-02-01"), "D"), "H|B": (day("2023-02-01"), "R")},
         ("2025_0", "H", "LAWANDORDER"): {"H|C": (day("2025-02-01"), "D"), "H|B": (day("2025-02-01"), "R")}}
got = A.signers_in_room(F, seats, [["H|A"], ["H|A", "H|C"], ["H|A", "H|C"], ["H|B"]]).tolist()
assert got[0] == [0, 0, 0, 0, 0, 0, 0], "nothing is known before the first session's first vote"
assert got[1] == [0, 1, 1, 1, 0, 0, 2], "before this session's first vote: last session's seats, never this one's"
assert got[2] == [1, 0, 1, 1, 0, 0, 2], "after it: this session's seats only"
assert got[3] == [0, 1, 0, 0, 1, 1, 2], "no filing date: last session's seats"
with open(A.FROZEN, encoding="utf-8") as fh:
    assert json.load(fh)["code_sha256"] == A.pinned(), "round 6 changed since it was locked"
print("ok")
