#!/usr/bin/env python3
"""Bills a state commission, council or other official body recommended: a small nudge to yes on top of the locked forecast. Virginia only; internal research.

The filed summary says so ("This bill is a recommendation of the Virginia Housing Commission"). It is there at filing: 19 of the 348 filed summaries held for 2027
before any vote (5%), as in 2025 and 2026 (5% to 6% of bills voted on). One nudge for the sponsor's party and one for the other, each learned from finished sessions only.
Limit: read from wording, so it stays off the sites (standard 3). A body named in a new way is missed, never guessed; score() counts the bills found, and none is an error.

  python3 tools/calibration/recommended.py freeze VOTES.pkl     lock the 2027 nudges, from {session: votes} (refuses to overwrite)
  python3 tools/calibration/recommended.py score VOTES.pkl      after the 2027 session: the same shape, holding "2027"
votes: {"p": forecast, "y": 1 yes 0 no, "bill": [...], "recommended": [...], "sponsors_party": [...]}, one entry a member's vote.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import pickle
import re
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
LOCK = os.path.join(HERE, "frozen", "prereg_2027_recommended.json")
BODY = re.compile(r"\brecommend(?:ation|ed)\s*(?:of|by)\s*(?:the)?[^.]*(?:Commission|Council|Conference|Committee|Subcommittee|Board|Work Group|Task Force|Department|Office|Governor)", re.I)
STEPS = np.arange(-1, 2.51, .05)
CALL = .31


def is_recommended(summary: str) -> bool:
    return bool(BODY.search(summary or ""))


def _odds(p):
    p = np.clip(p, 1e-4, 1 - 1e-4)
    return np.log(p / (1 - p))


def _chance(x):
    return 1 / (1 + np.exp(-x))


def _miss(p, y):
    return -np.log(np.clip(np.where(np.asarray(y) == 1, p, 1 - p), 1e-6, None))


def _who(d):
    r, s = np.asarray(d["recommended"], bool), np.asarray(d["sponsors_party"], bool)
    return r & s, r & ~s


def learn(sessions: list) -> tuple[float, float]:
    """(nudge for the sponsor's party, for the other), in log-odds. Each bill counts once; pulled towards none."""
    out = []
    for side in (0, 1):
        cost = STEPS ** 2 / 2
        for d in sessions:
            k = _who(d)[side]
            if k.any():
                g = np.unique(np.asarray(d["bill"])[k], return_inverse=True)[1]
                p, y = _odds(np.asarray(d["p"], float)[k]), np.asarray(d["y"])[k]
                cost = cost + [(np.bincount(g, _miss(_chance(p + s), y)) / np.bincount(g)).sum() for s in STEPS]
        out.append(round(float(STEPS[int(np.argmin(cost))]), 2))
    return out[0], out[1]


def nudge(d, by) -> np.ndarray:
    own, other = _who(d)
    p = np.asarray(d["p"], float)
    return np.where(own | other, _chance(_odds(p) + by[0] * own + by[1] * other), p)


def score(d, by) -> dict:
    p, y = np.asarray(d["p"], float), np.asarray(d["y"])
    q, g = nudge(d, by), np.unique(np.asarray(d["bill"]), return_inverse=True)[1]
    found = len(set(np.asarray(d["bill"])[np.asarray(d["recommended"], bool)]))
    if not found:
        raise ValueError("no recommended bill found: the wording has changed, or the summaries are missing")
    hard, gain = abs(p - .5) < CALL, _miss(p, y) - _miss(q, y)

    def z(x):
        t = np.bincount(g, x)
        return round(float(t.sum() / max(np.sqrt((t ** 2).sum()), 1e-9)), 1)

    def right(x):
        return round(float((((x >= .5) == (y == 1))[hard]).mean()), 4)

    def calls(x):
        c = abs(x - .5) >= CALL
        return [int(c.sum()), int((c & ((x >= .5) != (y == 1))).sum())]
    return {"bills": found, "z": z(gain), "z hard": z(gain * hard), "hard right": [right(p), right(q)], "calls, wrong": [calls(p), calls(q)]}


def _sha() -> str:
    with open(os.path.abspath(__file__), "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def main(argv) -> None:
    if len(argv) != 2 or argv[0] not in ("freeze", "score"):
        raise SystemExit(__doc__)
    with open(argv[1], "rb") as f:
        votes = pickle.load(f)
    if argv[0] == "freeze":
        if os.path.exists(LOCK):
            raise SystemExit(f"{LOCK} is already locked")
        years = sorted(votes)
        spec = {"test_year": 2027, "frozen_on": datetime.datetime.now(datetime.timezone.utc).date().isoformat(), "learned_from": years,
                "against": "blend_2027.predict_online on prereg_2027_filed_only.json rows, same votes", "primary": "z over all votes, each bill counted once; pass = 2 or more",
                "nudge": {"sponsor's party": learn([votes[k] for k in years])[0], "other party": learn([votes[k] for k in years])[1]}, "code_sha256": _sha(),
                "earlier sessions, each learned from those before it": {k: score(votes[k], learn([votes[j] for j in years if j < k])) for k in years[1:]}}
        with open(LOCK, "w", encoding="utf-8") as f:
            json.dump(spec, f, indent=1, sort_keys=True)
        print(json.dumps(spec, indent=1))
        return
    with open(LOCK, encoding="utf-8") as f:
        spec = json.load(f)
    if spec["code_sha256"] != _sha():
        raise SystemExit("the locked code changed; score with the locked copy from git")
    print(json.dumps(score(votes["2027"], (spec["nudge"]["sponsor's party"], spec["nudge"]["other party"])), indent=1))


if __name__ == "__main__":
    main(sys.argv[1:])
