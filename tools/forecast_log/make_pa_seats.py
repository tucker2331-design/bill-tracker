#!/usr/bin/env python3
"""Makes pa_seats.json.gz: the first day each member voted in each Pennsylvania committee, per session. The locked forecasts read seats from 400 MB of Open States
session files; this is all they take from them, so the daily run needs no such download. Run it again only when a session's files are added.

  python3 tools/forecast_log/make_pa_seats.py       writes the file, then checks that the locked code reads the same seats from it as from the full files
"""
from __future__ import annotations

import gzip
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "calibration", "pa"))


def main() -> int:
    import pandas as pd
    import pa_batch3 as B3
    import pa_fate_v3 as V3
    import pa_fate_v6 as V6
    F = V3.frame().reset_index(drop=True)
    E, B, more = B3.load(F)
    c = E[E.committee & E.chamber.notna()][["eid", "session", "chamber", "org", "date"]]
    j = B.dropna(subset=["who"]).merge(c, on="eid")
    j = j[j.date.astype(str).str.len() == 10]
    rows = j.groupby(["session", "chamber", "org", "who", "party"]).date.min().reset_index().values.tolist()
    raw = json.dumps({"source": "Open States session files (CC0), tools/historical_cache/pa/openstates/sessions/MANIFEST.json",
                      "columns": ["session", "chamber", "committee", "member", "party", "first roll call there"], "rows": rows}, separators=(",", ":"), ensure_ascii=False).encode()
    with open(os.path.join(HERE, "pa_seats.json.gz"), "wb") as fh:
        fh.write(gzip.compress(raw, 9, mtime=0))
    small = (pd.DataFrame([{"eid": i, "session": r[0], "chamber": r[1], "org": r[2], "date": r[5], "committee": True} for i, r in enumerate(rows)]),
             pd.DataFrame([(i, r[3], r[4], "yes") for i, r in enumerate(rows)], columns=["eid", "who", "party", "opt"]), {})

    def seen(got):
        B3.load = lambda _F: got
        return V3.seats(F, V3.committee_ballots(F)[0]), {k: dict(v) for k, v in V6.room_seats(F).items()}
    (a, ra), (b, rb) = seen((E, B, more)), seen(small)
    same = ra == rb and all((a[k] == b[k]).all() for k in a)
    print(f"{len(rows)} seats; the locked code reads the same from them: {same}")
    return 0 if same else 1


if __name__ == "__main__":
    sys.exit(main())
