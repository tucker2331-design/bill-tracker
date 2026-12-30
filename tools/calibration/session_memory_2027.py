#!/usr/bin/env python3
"""Lock session_memory.py for the 2027 test, and score it once the session is over. Virginia only; internal research.

  python3 tools/calibration/session_memory_2027.py freeze HISTORY.json.gz [lock]    write the locked file under frozen/ (refuses to overwrite)
  python3 tools/calibration/session_memory_2027.py score VOTES.pkl [lock]             votes() of the 2027 rows with that forecast, and their bills

Four locks, scored side by side (docs/testing/first_vote.md, 2026-12-30): "boosted" on arm C and "weekly" on arm B, the same forecast without its booster
step; and both again with "_filed", whose history holds only what each bill said when filed. "weekly_filed" is the recommended one: score it on rows
and titles as filed (summary_memory.summaries(heading=True) gives the title line).
The history file holds every first vote of 2021 to 2026 by bill and party: what was forecast (that arm on full member records; a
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

LOCKS = {"boosted": ("arm C", "booster_2027.predict_boosted", ("blend_2027.py", "booster_2027.py"), ""),
         "weekly": ("arm B", "blend_2027.predict_online", ("blend_2027.py",), "_weekly"),
         "boosted_filed": ("arm C", "booster_2027.predict_boosted", ("blend_2027.py", "booster_2027.py"), "_boosted_filed"),
         "weekly_filed": ("arm B", "blend_2027.predict_online", ("blend_2027.py",), "_weekly_filed")}
FIELDS = ("session", "bill", "party", "date", "room", "p", "y", "title", "sponsor", "subcommittee")


def sha(path) -> str:
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def files(lock: str) -> tuple[str, str]:
    """(locked file, history file)"""
    end = LOCKS[lock][3]
    return os.path.join(HERE, "frozen", f"prereg_2027_session_memory{end}.json"), os.path.join(HERE, "frozen", f"session_memory_history{end}.json.gz")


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


def history(lock: str = "boosted") -> list:
    with gzip.open(files(lock)[1], "rt", encoding="utf-8") as f:
        return [dict(zip(FIELDS, r)) for r in json.load(f)]


def freeze(path, lock="boosted") -> None:
    arm, fn, code, _ = LOCKS[lock]
    locked, past = files(lock)
    if os.path.exists(locked):
        raise SystemExit(f"{locked} is already locked")
    with gzip.open(path, "rb") as f:
        raw = f.read()
    with open(past, "wb") as f, gzip.GzipFile(fileobj=f, mode="wb", mtime=0) as z:
        z.write(raw)
    spec = {"test_year": 2027, "frozen_on": datetime.datetime.now(datetime.timezone.utc).date().isoformat(),
            "against": f"{arm} ({fn}) on VENUE_FIX rows with full member records, same votes",
            "primary": f"log-loss z on hard votes ({arm} within .31 of a half), each bill counted once; pass = 2 or more",
            "also_report": "hard votes called right; calls at 81% sure and how many were wrong",
            "weights": {"keys": SM.KEYS, "title": SM.TITLE, "alike": SM.ALIKE, "lag_days": SM.LAG_DAYS},
            "forecast_code_sha256": {f: sha(os.path.join(HERE, f)) for f in code},
            "sha256": {"session_memory.py": sha(os.path.join(HERE, "session_memory.py")), "history": sha(past)}}
    with open(locked, "w", encoding="utf-8") as f:
        json.dump(spec, f, indent=1, sort_keys=True)
    print("locked", locked)


def score(path, lock="boosted") -> dict:
    locked, past = files(lock)
    with open(locked, encoding="utf-8") as f:
        spec = json.load(f)
    now = {"session_memory.py": sha(os.path.join(HERE, "session_memory.py")), "history": sha(past)}
    code = {f: sha(os.path.join(HERE, f)) for f in spec.get("forecast_code_sha256", {})}
    if now != spec["sha256"] or code != spec.get("forecast_code_sha256", {}):
        raise SystemExit("the locked code or history changed; score with the locked copy from git")
    with open(path, "rb") as f:
        v, bills = pickle.load(f)
    s = SM.Setup(history(lock) + SM.blocks(v, bills), str(spec["test_year"]))
    done = [x for x in v if x[7] is not None]
    r = SM.score(done, SM.adjust(done, s.now, s.shift()))
    print(json.dumps(r, indent=1))
    return r


if __name__ == "__main__":
    {"freeze": freeze, "score": score}[sys.argv[1]](*sys.argv[2:])
