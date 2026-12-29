#!/usr/bin/env python3
"""Lock session_memory.py for the 2027 test, and score it once the session is over. Virginia only; internal research.

  python3 tools/calibration/session_memory_2027.py freeze HISTORY.json.gz    write frozen/prereg_2027_session_memory.json (refuses to overwrite)
  python3 tools/calibration/session_memory_2027.py score VOTES.pkl           votes() of the 2027 rows with arm C's forecasts, and their bills

The history file holds every first vote of 2021 to 2026 by bill and party: what was forecast (arm C on full member records; a
simpler stand-in for 2021) and what happened. 2027 needs nothing else from the past.
"""
from __future__ import annotations

import datetime
import gzip
import hashlib
import json
import os
import pickle
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import session_memory as SM  # noqa: E402

SPEC = os.path.join(HERE, "frozen", "prereg_2027_session_memory.json")
HISTORY = os.path.join(HERE, "frozen", "session_memory_history.json.gz")
FIELDS = ("session", "bill", "party", "date", "room", "p", "y", "title", "sponsor", "subcommittee")


def sha(path) -> str:
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def votes(rows, chances, rc, corpus_bills):
    """first_vote rows + their forecasts -> (votes, bills) as session_memory reads them. rc: first_vote.assemble()["rc"]."""
    out, bills = [], {}
    for r, p in zip(rows, chances):
        b = tuple(r["bill"])
        day = rc[b][0][0]
        out.append((b[0], b[1], r["who"], r["party"], day, r["room"], float(p), None if r["y"] < 0 else int(r["y"])))
        x = corpus_bills.get(b)
        if x and b not in bills:
            sent = [a[1] for a in x["actions"] if a[0] <= day and a[1].startswith("Assigned ")]
            name = sent[-1].removeprefix("Assigned ").strip() if sent else ""     # "HCL sub: Subcommittee #1"; only ever compared with itself
            bills[b] = {"title": x["title"], "sponsor": x["chief_key"], "subcommittee": name}
    return out, bills


def history() -> list:
    with gzip.open(HISTORY, "rt", encoding="utf-8") as f:
        return [dict(zip(FIELDS, r)) for r in json.load(f)]


def freeze(path) -> None:
    if os.path.exists(SPEC):
        raise SystemExit(f"{SPEC} is already locked")
    with gzip.open(path, "rb") as f:
        raw = f.read()
    with open(HISTORY, "wb") as f, gzip.GzipFile(fileobj=f, mode="wb", mtime=0) as z:
        z.write(raw)
    spec = {"test_year": 2027, "frozen_on": datetime.datetime.now(datetime.timezone.utc).date().isoformat(),
            "against": "arm C (booster_2027.predict_boosted) on VENUE_FIX rows with full member records, same votes",
            "primary": "log-loss z on hard votes (arm C within .31 of a half), each bill counted once; pass = 2 or more",
            "also_report": "hard votes called right; calls at 81% sure and how many were wrong",
            "weights": {"keys": SM.KEYS, "title": SM.TITLE, "alike": SM.ALIKE, "lag_days": SM.LAG_DAYS},
            "sha256": {"session_memory.py": sha(os.path.join(HERE, "session_memory.py")), "history": sha(HISTORY)}}
    with open(SPEC, "w", encoding="utf-8") as f:
        json.dump(spec, f, indent=1, sort_keys=True)
    print("locked", SPEC)


def score(path) -> dict:
    with open(SPEC, encoding="utf-8") as f:
        spec = json.load(f)
    now = {"session_memory.py": sha(os.path.join(HERE, "session_memory.py")), "history": sha(HISTORY)}
    if now != spec["sha256"]:
        raise SystemExit("the locked code or history changed; score with the locked copy from git")
    with open(path, "rb") as f:
        v, bills = pickle.load(f)
    s = SM.Setup(history() + SM.blocks(v, bills), str(spec["test_year"]))
    done = [x for x in v if x[7] is not None]
    r = SM.score(done, SM.adjust(done, s.now, s.shift()))
    print(json.dumps(r, indent=1))
    return r


if __name__ == "__main__":
    {"freeze": freeze, "score": score}[sys.argv[1]](sys.argv[2])
