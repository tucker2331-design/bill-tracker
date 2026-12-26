#!/usr/bin/env python3
"""Do transcripts help on the hearings our model finds hard? Plan and results: docs/testing/transcript_prediction.md, "Third study".

  python3 tools/calibration/transcript_hard.py score <party_rows.json> <cache.pkl>    the four tries, hard hearings only
  python3 tools/calibration/transcript_hard.py reading <cache.pkl>                    the 36 hearings read with the outcome hidden

Hard = the no-transcript model puts the other party's share of yes between 0.2 and 0.8. Unlocked two thirds only. Research only."""
from __future__ import annotations

import json
import os
import pickle
import random
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import transcript_party as P  # noqa: E402
import transcript_predict as T  # noqa: E402

# Share of the other party voting yes next, written down on 2026-12-26 before any outcome was opened (sha256 57dd860f...).
CALLS = [.97, .15, .6, .45, .4, .8, .55, .75, .6, .25, .5, .6, .95, .85, .9, .75, .35, .97, .25, .5, .65, .65, .8, .75, .98, .15,
         .85, .35, .8, .8, .75, .95, .6, .85, .1, .45]


def score(src: str, cache: str) -> None:
    with open(src, encoding="utf-8") as fh:
        ev = [r for r in json.load(fh) if not r["locked"]]
    rs, aside = [r for r in ev if r["next"]], [r for r in ev if not r["next"]]
    fold = np.array([T.hash_group(r) for r in rs]) // 7 % 5
    early, late = [r for r in rs if r["next"]["date"] < P.CUT], [r for r in rs if r["date"] >= P.CUT]
    ks, jobs, back = ["base"] + P.KINDS, [], []
    for k in ks:
        for f in range(5):
            jobs.append((k, "opp", [r for r, q in zip(rs, fold) if q != f], [r for r, q in zip(rs, fold) if q == f], aside))
            back.append((k, f))
        jobs.append((k, "opp", early, late, [r for r in aside if r["date"] < P.CUT]))
        back.append((k, "ahead"))
    with ProcessPoolExecutor(4) as pool:
        got = dict(zip(back, pool.map(P.job, jobs)))
    mixed = {k: np.zeros(len(rs)) for k in ks}
    for k in ks:
        for f in range(5):
            mixed[k][fold == f] = got[(k, f)]
    with open(cache, "wb") as fh:
        pickle.dump((rs, mixed), fh)
    for name, rr, p in (("whole session mixed", rs, mixed), ("learned early, scored later", late, {k: got[(k, "ahead")] for k in ks})):
        hard = (p["base"] > .2) & (p["base"] < .8)
        kills = np.array([r["next"]["kills"] for r in rr])
        for what, s in (("hard", hard), ("hard, next vote not to shelve", hard & ~kills)):
            sub = [r for r, x in zip(rr, s) if x]
            print(f"\n{name}: {what}: {len(sub)} of {len(rr)}; turned {np.mean([P.turned(r, 'opp') for r in sub]):.1%}")
            for k in ks[1:]:
                P.report(sub, p["base"][s], p[k][s], "opp", k)


def reading(cache: str) -> None:
    with open(cache, "rb") as fh:
        rs, p = pickle.load(fh)
    b = p["base"]
    ix = [i for i, r in enumerate(rs) if .2 < b[i] < .8 and r["seconds"] >= 120 and len(r["text"]) > 1200]
    random.Random(20261226).shuffle(ix)
    seen, pick = set(), []
    for i in ix:
        key = (rs[i]["session"], rs[i]["bill"])
        if key not in seen and len(pick) < len(CALLS):
            seen.add(key)
            pick.append(i)
    y, c = np.array([rs[i]["next"]["opp"] for i in pick]), np.array(CALLS)
    kills = np.array([rs[i]["next"]["kills"] for i in pick])
    for name, s in (("all", kills | True), ("next vote not to shelve", ~kills)):
        d = (T.losses(b[pick], y) - T.losses(c, y))[s]
        print(f"{name}: {s.sum()}; reading against the model z {d.mean() / (d.std(ddof=1) / len(d) ** .5):+.1f}")
        for who, q in (("model", b[pick]), ("reading", c)):
            print(f"   {who:8s} right side {np.sum(((q > .5) == (y > .5))[s])}, mean miss {np.abs(q - y)[s].mean():.3f}, loss {T.losses(q, y)[s].mean():.3f}")


if __name__ == "__main__":
    if len(sys.argv) < 3 or sys.argv[1] not in ("score", "reading"):
        raise SystemExit(__doc__)
    {"score": score, "reading": reading}[sys.argv[1]](*sys.argv[2:])
