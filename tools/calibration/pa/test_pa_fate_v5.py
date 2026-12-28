"""The count of bills filed together stays within one sponsor, session and day, and round 5 is locked as written. Needs scikit-learn."""
import json
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pa_fate_v5 as A  # noqa: E402

F = pd.DataFrame({"session": ["2025_0"] * 5 + ["2023_0"], "p_key": ["H|A", "H|A", "H|A", "H|B", "H|A", "H|A"], "number": range(6),
                  "intro": pd.to_datetime(["2025-01-10", "2025-01-10", "2025-02-01", "2025-01-10", None, "2025-01-10"])})
assert np.rint(np.expm1(A.filed_together(F)[:, 0])).tolist() == [2, 2, 1, 1, 1, 1]
with open(A.FROZEN, encoding="utf-8") as fh:
    assert json.load(fh)["code_sha256"] == A.pinned(), "round 5 changed since it was locked"
print("ok")
