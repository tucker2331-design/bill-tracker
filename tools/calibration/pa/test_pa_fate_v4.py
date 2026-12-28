"""An amended title must not change what the forecast reads, and a bill reported later must not be seen today (pa_fate_v4.py). Needs scikit-learn."""
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pa_fate_v4 as A  # noqa: E402

filed = "An Act amending the act of April 12, 1951 (P.L.90, No.21), known as the Liquor Code, further providing for sales."
amended = "An Act amending the act of April 12, 1951 (P.L.90, No.21), known as the Liquor Code, further providing for definitions, for sales and for penalties; and making an editorial change."
assert A.opening(filed) == A.opening(amended) and "Liquor Code" in A.opening(filed)
assert A.opening(float("nan")) == A.opening(None) == ""

F = pd.DataFrame({"session": ["2025_0"] * 4, "cmte": ["LAW"] * 4})
day, reported = np.array([0., 10., 100., 100.]), np.array([20., 150., np.nan, np.nan])      # bill 2 is reported only on day 150
got = A.this_session(F, day, reported, ["cmte"], np.zeros(4), 0.001)
assert abs(got[2, 0] - .5) < .01 and got[2, 1] == 1, got[2]                                    # on day 100: one of two

G = pd.DataFrame({"session": ["2023_0", "2023_0", "2025_0"], "p_key": ["H|A"] * 3, "body": ["H"] * 3, "cmte": ["LAW"] * 3, "in_maj": [1] * 3, "out": [1, 1, 0]})
same = A.same_law(G, ["Liquor Code"] * 3)
assert same[1, 1] == 0 and np.isclose(same[2, 1], np.log1p(2)), same                           # a session teaches only the next one
print("ok")
