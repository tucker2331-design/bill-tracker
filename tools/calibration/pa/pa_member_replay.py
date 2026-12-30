#!/usr/bin/env python3
"""The test of pa_member_model: each quarter's first committee votes, called from what was on record before the quarter
began (each member's record: up to the day before the vote). Writes results_member_calls.json.

  python3 tools/calibration/pa/pa_member_replay.py
"""
import json
import os

import numpy as np

import pa_corpus
import pa_member_model as MM
import pa_vote_pack


def load():
    D = pa_corpus.load()
    bills = MM.bill_table(D)
    A, unknown = MM.ballots(pa_vote_pack.load(), bills, {(s, c): m for s, d in D.items() for c, m in d["majority"].items()})
    return bills, A, unknown, MM.spending_bills(D)


def score(y, p, other, spending):
    c = (p >= MM.YES_AT) & ~(other & spending)
    low = p <= 1 - MM.YES_AT
    r = lambda k, n: {"right": int(k), "of": int(n)}   # noqa: E731
    return {"votes": int(len(y)), "members_voting": int(len(p)), "always_yes": r(y.sum(), len(y)), "called_yes": r(y[c].sum(), c.sum()),
            "called_yes_other_party": r(y[c & other].sum(), (c & other).sum()), "other_party": int(other.sum()),
            "no_votes": int((y == 0).sum()), "no_votes_among_cant_call": int((y[~c] == 0).sum()),
            "if_we_called_no": r((y[low] == 0).sum(), low.sum()),
            "means_what_it_says": [{"said": f"{a:.0%} to {b:.0%}", "yes": int(y[(p >= a) & (p < b)].sum()), "of": int(((p >= a) & (p < b)).sum())}
                                   for a, b in ((0, .25), (.25, .5), (.5, .7), (.7, .81), (.81, .9), (.9, .95), (.95, 1.001))]}


def main():
    bills, A, unknown, spending = load()
    T = MM.features(A, MM.first_votes(A), bills)
    out = {"roll_calls_on_unknown_bills": unknown, "yes_at": MM.YES_AT, "sessions": {}}
    for s in ("2021_0", "2023_0", "2025_0"):
        te = T[T.session == s]
        q = te.date.dt.to_period("Q")
        p = np.zeros(len(te))
        for k in sorted(q.unique()):
            m = (q == k).to_numpy()
            p[m] = MM.fit_predict(T[T.date < k.start_time], te[m])
        y, other = te.y.to_numpy(), (te.same_party == 0).to_numpy()
        pack = np.array([k in spending for k in zip(te.session, te.bill)])
        r = score(y, p, other, pack)
        r["votes"] = int(te.eid.nunique())
        w = te.assign(c=(p >= MM.YES_AT) & ~(other & pack), ok=y == 1)
        w = w[w.c].groupby("eid").ok.mean()
        r["votes_with_calls"], r["votes_where_most_calls_were_wrong"] = int(len(w)), int((w < 0.5).sum())
        out["sessions"][s] = r
        print(s, json.dumps(r))
    with open(os.path.join(MM.HERE, "results_member_calls.json"), "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=1)


if __name__ == "__main__":
    main()
