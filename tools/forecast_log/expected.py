"""How each locked forecast did in testing, by how sure it was: the yardstick score.py holds the live season against. Writes expected.json.

Every number is year-ahead: each past session forecast from the ones before it. Pennsylvania's bills take months to come out, so for those the table says
how many were out within DAYS of filing; a live bill is judged once it is that old, whatever happened to it.

  python3 tools/forecast_log/expected.py pa|va FILE      one state's past forecasts, saved to FILE (minutes)
  python3 tools/forecast_log/expected.py table FILE...   the table, from those files; a stream none of them holds stays as it was, and is named

Virginia's first votes come from the locked model's own replay of 2025 and 2026 (docs/testing/first_vote.md, "Do Virginia's stated chances mean what they say?"), given to `table`
as {"VA · first vote, members": [{session, bill, group, p, y}]}.
"""
from __future__ import annotations

import collections
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
TABLE = os.path.join(HERE, "expected.json")
EDGES = [0, .1, .19, .3, .4, .5, .6, .7, .81, .9, 1.0001]
DAYS = 90


def sure(rows: list) -> dict:
    """The lowest and highest share of one session's forecasts that were sure (81% or more, either way)."""
    by = collections.defaultdict(list)
    for r in rows:
        by[r["session"]].append(r["p"] >= .81 or r["p"] <= .19)
    got = [round(float(np.mean(v)), 3) for v in by.values()]
    return {"lowest": min(got), "highest": max(got)}


def table(rows: list) -> list:
    """[share that came true] per band of EDGES, leaning on the band's own middle when it holds few cases."""
    p, y = np.array([r["p"] for r in rows], float), np.array([r["y"] for r in rows], float)
    at = np.digitize(p, EDGES) - 1
    out = []
    for k in range(len(EDGES) - 1):
        q = at == k
        mid = p[q].mean() if q.any() else (EDGES[k] + min(EDGES[k + 1], 1)) / 2
        out.append(round(float((y[q].sum() + 5 * mid) / (q.sum() + 5)), 4))
    return out


def pa() -> dict:
    import pa_live as L
    V4, V5, V6 = L.V4, L.V5, L.V6
    F = V4.V3.frame().reset_index(drop=True)
    G, scored = V4.inputs(F), V6.SCORED
    p4, p5 = V5.ahead(F, G, scored)
    p = {"round 4": p4, "round 5": p5, "round 6": V6.ahead(F, G, [V6.signers_in_room(F, V6.room_seats(F), V6.signers(F))], scored)}
    took = V4.reported_on(F) - V4.days(F.intro)
    return {f"{L.STREAM} · {k}": [{"session": F.session[i], "bill": F.sid[i], "group": F.tkey[i], "p": round(float(v[i]), 4), "y": int(took[i] <= DAYS), "ever": int(F.out[i])}
                                  for i in np.flatnonzero(~np.isnan(v))] for k, v in p.items()}


def va() -> dict:
    import va_live as L
    M, N, W = L.M, L.N, L.W
    out = collections.defaultdict(list)
    rs = M.rows()
    M.build(rs)
    E, yr = M.progress(rs), np.array([r["session"] for r in rs])
    for t in M.YEARS[2:]:
        tr, te = [r for r in rs if r["session"] < t], [r for r in rs if r["session"] == t]
        p = M.fit(tr, te, title=True, extra=(E[yr < t], E[yr == t]))
        out[L.MONEY] += [{"session": t, "bill": r["bill"], "group": r["bill"], "vote": r["date"], "p": round(float(x), 4), "y": int(r["ok"])} for r, x in zip(te, p)]
    rs = N.rows()
    p = N.ahead(rs, "opp", N.adopted(rs, "opp"))
    line = lambda r, x: {"session": r["session"], "bill": r["bill"], "group": r["bill"], "vote": r["vid"], "p": round(float(x), 4), "y": int(r["next"]["opp"] > .5)}  # noqa: E731
    out[L.PARTY] = [line(r, x) for r, x in zip(rs, p) if not np.isnan(x)]
    import va_rolls
    with va_rolls.in_place(()):
        new = N.rows()
        w = W.weekly(new, "opp", N.adopted(new, "opp"), ("2024", "2025", "2026"))
    out[L.WEEKLY] = [line(r, x) for r, x in zip(new, w) if not np.isnan(x)]
    X, y, at = L.NM.table(rs)
    sent, s = L.NM.gate(rs, L.CV.load())[at] == "floor", np.array([r["session"] for r in rs])[at]
    for t in ("2025", "2026"):
        a, b = s < t, (s == t) & sent
        q = L.NM.forecast(X[a], y[a], X[b])
        out[L.MEMBER] += [{"session": t, "bill": rs[i]["bill"], "group": rs[i]["bill"], "vote": rs[i]["vid"], "p": round(float(x), 4), "y": int(v)} for x, v, i in zip(q, y[b], at[b])]
    return out


def main(argv: list) -> None:
    if argv[:1] != ["table"]:
        with open(argv[1], "w", encoding="utf-8") as fh:
            json.dump({"pa": pa, "va": va}[argv[0]](), fh)
        return
    out = {}
    if os.path.exists(TABLE):
        with open(TABLE, encoding="utf-8") as fh:
            out = json.load(fh)["streams"]
    kept = set(out)
    for path in argv[1:]:
        with open(path, encoding="utf-8") as fh:
            for stream, rows in json.load(fh).items():
                kept.discard(stream)
                out[stream] = {"sessions": sorted({r["session"] for r in rows}), "questions": len(rows), "sure": sure(rows), "came true, by band": table(rows)}
    with open(TABLE, "w", encoding="utf-8") as fh:
        json.dump({"bands": EDGES[:-1], "pennsylvania_days": DAYS, "streams": out}, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    print("kept as they were:", sorted(kept) or "none")


if __name__ == "__main__":
    main(sys.argv[1:])
