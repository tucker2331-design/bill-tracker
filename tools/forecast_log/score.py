"""Hold the sealed forecasts against what happened, and say early if one does worse than it did in testing.

Only a forecast whose seal was public BEFORE the day of the vote counts. Each is compared with expected.json: of past forecasts that sure, how many came true.
`worse` is how far the season's misses run beyond what testing gave and a normal session's drift, in standard errors, one value per bill (votes on one bill
stand or fall together). Without the drift, five of fifteen ordinary Virginia sessions would have rung.

ASSUMED, how it breaks, what notices: a season is judged on the questions answered so far. Where answers come early only for one side (a bill can come out of
committee any day, but only dies at the end), the question is asked at a fixed age instead: Pennsylvania's "out within 90 days". Virginia's money committee
is judged only once nearly all its bills are settled (SETTLED).
"""
from __future__ import annotations

import collections
import datetime
import json
import math
import os
from zoneinfo import ZoneInfo

import numpy as np

TABLE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "expected.json")       # made by expected.py
EDGES = [0, .1, .19, .3, .4, .5, .6, .7, .81, .9, 1.0001]
DAYS = 90

DRIFT = {"PA": .025, "VA": .05}      # how far an ordinary past session strayed from the others in this measure, by state (docs/testing/forecast_log.md)
WARN, FEWEST = 3.0, 60               # standard errors worse, and the fewest bills that can raise it (docs/testing/forecast_log.md has the false-alarm test)
SETTLED = .9
VAGUE = .5                           # a forecast that is sure less than half as often as in its worst tested session has lost something it reads
WHEN_SETTLED = {"VA · money committee"}


def local_day(at: str) -> str:
    """The day it was in both capitals when a seal became public. A forecast sealed late in the evening counts for a vote the next morning."""
    return datetime.datetime.fromisoformat(at.replace("Z", "+00:00")).astimezone(ZoneInfo("America/New_York")).date().isoformat()


def share(table: list, p) -> np.ndarray:
    return np.clip(np.array(table)[np.digitize(np.asarray(p, float), EDGES) - 1], .01, .99)


def worse(p, y, group, table: list, drift: float) -> tuple:
    """(standard errors worse than testing, beyond `drift`; bills)."""
    e, y = share(table, p), np.asarray(y, float)
    cost = -(y * np.log(e) + (1 - y) * np.log(1 - e)) + (e * np.log(e) + (1 - e) * np.log(1 - e))
    u = np.unique(np.asarray(group), return_inverse=True)[1]
    d = np.bincount(u, cost) / np.bincount(u)
    if len(d) < 2:
        return 0.0, len(d)
    spread = max(float(d.std(ddof=1)), .05)         # bills all wrong by the same amount have no spread, and must ring the loudest
    return float((d.mean() - drift) / (spread / math.sqrt(len(d)))), len(d)


def questions(entries: list, latest=()) -> dict:
    """{stream: {(bill, vote, member): (time, chance)}} from ledger.read(). The first forecast of a question counts; for streams in `latest`, all are kept, in order."""
    out: dict = collections.defaultdict(lambda: collections.defaultdict(list))
    for at, stream, rows in entries:
        for r in rows:
            if "p" not in r and "members" not in r:
                continue
            if isinstance(r.get("p"), dict):
                for k, v in r["p"].items():
                    out[f"{stream} · {k}"][(r["bill"], r.get("filed", ""), "")].append((at, v))
            elif "members" in r:
                for who, v in r["members"].items():
                    out[stream][(r["bill"], r.get("vote", ""), who)].append((at, v))
            else:
                out[stream][(r["bill"], r.get("vote") or r["from"], "")].append((at, r["p"]))
    return {s: {k: v if s in latest else v[:1] for k, v in q.items()} for s, q in out.items()}


def judge(asked: dict, answers: dict, table: list, settled: float = 0, sure_before: float = 0, drift: float = 0) -> dict:
    """asked: {key: [(time, chance)]}; answers: {key: (1 or 0, day it was answered, ISO)}. The last forecast made before the answer's day is scored.
    With `settled`, nothing is scored until that share of the questions asked is answered."""
    p, y, g, late = [], [], [], 0
    for k, (v, day) in answers.items():
        if k not in asked:
            continue
        before = [c for at, c in asked[k] if local_day(at) < day]
        if not before:
            late += 1
            continue
        p.append(before[-1])
        y.append(v)
        g.append(k[0])
    n = len(p)
    out = {"asked": len(asked), "answered": n, "answered before a forecast was public": late, "answered but never asked": sum(k not in asked for k in answers)}
    if asked:
        # needs no answers, so it can ring in the first week. `worse` can't see this: a forecast that says "maybe" about everything is honest and useless.
        said = [c >= .81 or c <= .19 for v in asked.values() for _at, c in v[-1:]]
        out |= {"sure of": round(sum(said) / len(said), 3), "sure of in testing, lowest": sure_before, "vague": bool(len({k[0] for k in asked}) >= FEWEST and sum(said) / len(said) < VAGUE * sure_before)}
    if n and n + late >= settled * len(asked):
        a, b = np.array(p), np.array(y)
        sure = (a >= .81) | (a <= .19)
        z, bills = worse(a, b, g, table, drift)
        e = share(table, a)
        out |= {"bills": bills, "right": round(float(((a >= .5) == (b == 1)).mean()), 4), "right in testing, equally sure": round(float(np.where(a >= .5, e, 1 - e).mean()), 4),
                "sure": int(sure.sum()), "right when sure": round(float(((a >= .5) == (b == 1))[sure].mean()), 4) if sure.any() else None,
                "worse": round(z, 1), "warn": bool(z >= WARN and bills >= FEWEST)}
    return out


def pa_answers(filed: dict, out_on: dict, today: str) -> dict:
    """{(bill, filed, ""): (out within DAYS, the day that was settled)} for bills old enough. A reported bill with no readable day is left out."""
    got = {}
    for b, f in filed.items():
        end = (datetime.date.fromisoformat(f) + datetime.timedelta(days=DAYS)).isoformat()
        d = out_on.get(b)
        if d is None or d == "unknown" or end >= today:
            continue
        got[(b, f, "")] = (1, d) if d and d <= end else (0, end)
    return got


def tables() -> dict:
    """{stream: (share that came true by band, lowest share it was sure of)}"""
    with open(TABLE, encoding="utf-8") as fh:
        return {k: (v["came true, by band"], v["sure"]["lowest"]) for k, v in json.load(fh)["streams"].items()}
