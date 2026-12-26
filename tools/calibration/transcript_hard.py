#!/usr/bin/env python3
"""Do transcripts help on the hearings our model finds hard? Plan and results: docs/testing/transcript_prediction.md, "Third study".

  python3 tools/calibration/transcript_hard.py score <party_rows.json> <cache.pkl>    the four tries, hard hearings only
  python3 tools/calibration/transcript_hard.py reading <cache.pkl>                    the 36 hearings read with the outcome hidden

Hard = the no-transcript model puts the other party's share of yes between 0.2 and 0.8. Unlocked two thirds only. Research only."""
from __future__ import annotations

import json
import os
import pickle
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import transcript_party as P  # noqa: E402
import transcript_predict as T  # noqa: E402

# Share of the other party voting yes next, written down on 2026-12-26 before any outcome was opened (sha256 57dd860f...).
# Each call names its hearing (gemini_review_patterns #85).
CALLS = {
    "2026-02-27 HB 1508": 0.97, "2026-02-06 HB 833": 0.15, "2026-02-02 SB 99": 0.6, "2025-02-06 HB 2138": 0.45,
    "2026-01-29 SB 17": 0.4, "2026-02-03 SB 768": 0.8, "2026-01-29 SB 427": 0.55, "2026-02-23 SB 489": 0.75,
    "2026-02-13 HB 1414": 0.6, "2026-02-18 SB 18": 0.25, "2026-02-11 SB 198": 0.5, "2026-02-05 HB 652": 0.6,
    "2026-01-21 SB 481": 0.95, "2026-01-30 SB 196": 0.85, "2026-01-29 HB 88": 0.9, "2026-02-04 SB 34": 0.75,
    "2026-03-02 HB 395": 0.35, "2026-02-19 HB 943": 0.97, "2026-02-06 HB 1212": 0.25, "2026-03-06 HB 283": 0.5,
    "2026-02-05 HB 1418": 0.65, "2026-03-02 SB 230": 0.65, "2026-01-22 SB 174": 0.8, "2026-02-03 SB 632": 0.75,
    "2026-02-19 HB 94": 0.98, "2026-02-04 SB 228": 0.15, "2026-01-19 SB 103": 0.85, "2026-01-26 SB 443": 0.35,
    "2026-02-06 HB 1464": 0.8, "2026-01-28 SB 182": 0.8, "2026-02-03 HB 1347": 0.75, "2026-03-03 HB 1443": 0.95,
    "2026-02-25 SB 645": 0.6, "2026-02-02 HB 798": 0.85, "2026-02-06 HB 637": 0.1, "2026-03-02 HB 594": 0.45,
}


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
    at = {f"{r['date']} {r['bill']}": i for i, r in enumerate(rs)}
    lost = [k for k in CALLS if k not in at]
    if lost:
        raise SystemExit(f"stopped: {len(lost)} of the {len(CALLS)} hearings read are not in this data: {lost}")
    pick = [at[k] for k in CALLS]
    y, c = np.array([rs[i]["next"]["opp"] for i in pick]), np.array(list(CALLS.values()))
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
