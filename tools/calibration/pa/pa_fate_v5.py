#!/usr/bin/env python3
"""Pennsylvania bill fate, round 5: round 4 plus how many bills the sponsor filed that day, and a second kind of tree model.
Results: docs/testing/pa_replication.md, "Bill fate, round 5". Internal research, nothing shown on the site. Round 4 stays locked and unchanged.

A bill filed alone gets out more often than one of a stack filed the same day. The count is known when the filing day ends. A bill with no filing date counts
as filed alone (what would show it is wrong: the count of undated bills printed below; without them the gain is the same).

  python3 tools/calibration/pa/pa_fate_v5.py [freeze | score2027]        the same three uses as pa_fate_v4.py
"""
from __future__ import annotations

import hashlib
import inspect
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pa_fate_v4 as V  # noqa: E402

FROZEN = os.path.join(V.HERE, "..", "frozen", "prereg_2027_pa_fate_v5.json")
RESULTS = os.path.join(V.HERE, "results_fate_v5.json")
NAMES = ["start"] + V.NEW + ["filed together"]
TREES = {"n_estimators": 400, "min_samples_leaf": 8, "max_features": .4, "random_state": 0}
SHARE = 1 / 3               # weight of the second tree model


def filed_together(F) -> np.ndarray:
    """log(1 + bills this sponsor filed on this bill's filing day, itself included)."""
    n = F.groupby(["session", "p_key", F.intro.rename("day")]).number.transform("size")
    return np.log1p(n.fillna(1).to_numpy(float))[:, None]


def ahead(F, G, scored=V.SCORED) -> tuple:
    """(round 4, round 5), each session learned from earlier ones only."""
    from sklearn.ensemble import ExtraTreesClassifier
    s, ses, y = sorted(F.session.unique()), F.session.to_numpy(), F.out.to_numpy()
    G = G | {"filed together": filed_together(F)}
    Z, more = np.hstack([G[n] for n in NAMES]), np.full(len(F), np.nan)
    for t in scored:
        a, b = ses < t, ses == t
        w = np.array([V.DECAY ** (s.index(t) - s.index(x)) for x in ses[a]])
        more[b] = ExtraTreesClassifier(**TREES).fit(Z[a], y[a], sample_weight=w).predict_proba(Z[b])[:, 1]
    return V.ahead(F, G, NAMES[:-1], scored), (1 - SHARE) * V.ahead(F, G, NAMES, scored) + SHARE * more


def report(F, scored=V.SCORED) -> dict:
    old, new = ahead(F, V.inputs(F), scored)
    y, ses, q = F.out.to_numpy(), F.session.to_numpy(), ~np.isnan(old)
    hard = q & (old >= .2) & (old < .8)
    alone, undated = np.rint(np.expm1(filed_together(F)[:, 0])), F.intro.isna().to_numpy()
    print(f"bills with no filing date, counted as filed alone: {int(undated.sum())} of {len(F)}")
    res = {lab: V.show(F, {"round 4": old, "round 5": new}, "round 4", m, scored) for lab, m in (("every bill", q), ("hard bills", hard))}
    res["hard bills called right"] = {k: round(float(((p[hard] >= .5) == (y[hard] == 1)).mean()), 4) for k, p in (("round 4", old), ("round 5", new))}
    res["got out, by bills the sponsor filed that day"] = {lab: [int(m.sum()), round(float(y[m].mean()), 3)] for lab, lo, hi in (("1", 1, 1), ("2 to 4", 2, 4), ("5 to 9", 5, 9), ("10 or more", 10, 1e9))
                                                          for m in [q & ~undated & (alone >= lo) & (alone <= hi)] if m.any()}
    for t in scored:
        c = q & (ses == t)
        sure = {k: c & ((p >= .8) | (p < .2)) for k, p in (("round 4", old), ("round 5", new))}
        res[f"{t} at least 80% sure: bills, right"] = {k: [int(m.sum()), round(float(((p[m] >= .5) == (y[m] == 1)).mean()), 3)] for (k, m), p in zip(sure.items(), (old, new))}
    print(json.dumps({k: v for k, v in res.items() if "bills" in k and "pooled" not in str(v)}, indent=1))
    return res


def pinned() -> dict:
    return V.pinned() | {f"v5 {f.__name__}": hashlib.sha256(inspect.getsource(f).encode()).hexdigest() for f in (filed_together, ahead)} | {
        "v5 SETTINGS": hashlib.sha256(repr((NAMES, sorted(TREES.items()), SHARE)).encode()).hexdigest()}


def main() -> None:
    with open(RESULTS, "w", encoding="utf-8") as fh:
        json.dump(report(V.V3.frame().reset_index(drop=True)), fh, indent=1)
        fh.write("\n")


def freeze() -> None:
    if os.path.exists(FROZEN):
        raise SystemExit("stopped: already frozen, and a frozen forecast is never rewritten")
    with open(FROZEN, "w", encoding="utf-8") as fh:
        json.dump({"frozen_on": "2026-12-28", "rule": "learn every session to 2025-26, score every 2027-28 House and Senate bill on what was known the day it was filed, once the session is over",
                   "pass": "z of 3 or more over round 4, one value per title", "code_sha256": pinned()}, fh, indent=1)
        fh.write("\n")


def score2027() -> None:
    with open(FROZEN, encoding="utf-8") as fh:
        want = json.load(fh)["code_sha256"]
    moved = [k for k, v in pinned().items() if want.get(k) != v]
    if moved:
        raise SystemExit(f"stopped: changed since the freeze: {moved}")
    if "2027_0" not in V.V3.pa_batch3.frame.__globals__["SESSIONS"]:
        raise SystemExit("stopped: no 2027-28 bills to score yet")
    report(V.V3.frame().reset_index(drop=True), ("2027_0",))


if __name__ == "__main__":
    {"freeze": freeze, "score2027": score2027}[sys.argv[1]]() if sys.argv[1:] in (["freeze"], ["score2027"]) else main()
