"""Virginia's locked after-a-committee forecasts, made while a session runs: will the money committee report the bill, how will each party vote next,
and how will each member vote on the floor.

The locked files are not edited and were written to be scored after a session. To ask them about something that hasn't happened, this gives each open question
a stand-in answer dated later than everything else: a money committee "decides" on NOT_YET, and every bill has a "next vote" on December 31 in which
every member takes part. The locked code only learns from what came before a question's own day, so a stand-in is never learned from (checked: docs/testing/forecast_log.md).

ASSUMED, how it breaks, what notices:
  * Virginia's action file reads like the source the forecasts learned from. Checked on 2026: all 610 money-committee bills found in both, one differs.
  * a vote's number joins it to its bill through the action's reference: `votes with no bill`.
  * the bill's next vote is in the chamber it is in now. The locked member test only covers bills sent to the floor.
"""
from __future__ import annotations

import collections
import contextlib
import csv
import io
import json
import os
import sys

import numpy as np

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
sys.path.insert(0, os.path.join(ROOT, "tools", "calibration"))
import committee_votes as CV  # noqa: E402
import corpus  # noqa: E402
import money_committee as M  # noqa: E402
import next_member_vote as NM  # noqa: E402
import next_party_vote as N  # noqa: E402
import next_party_vote_weekly as W  # noqa: E402

NOT_YET = "9999-12-31"
LOCKED = {"prereg_2027_money_committee.json": M, "prereg_2027_next_party_vote.json": N, "prereg_2027_next_party_vote_weekly.json": W, "prereg_2027_next_member_vote.json": NM}
MONEY, PARTY, WEEKLY, MEMBER = "VA · money committee", "VA · next party vote", "VA · next party vote, weekly", "VA · next floor vote, members"


def locked_ok() -> list:
    bad = []
    for f, m in LOCKED.items():
        with open(os.path.join(ROOT, "tools", "calibration", "frozen", f), encoding="utf-8") as fh:
            want = json.load(fh)["code_sha256"]
        bad += [f"{f}: {k}" for k, v in m.pinned().items() if want.get(k) != v]
    return bad


@contextlib.contextmanager
def with_session(year: str, records: list, votes: dict):
    """The locked code's own loaders, seeing `records` (corpus.py's shape) and `votes` (committee_votes.py's shape) as `year`, and no later session."""
    base = corpus.load()
    c = {**base, "bills": [b for b in base["bills"] if b["session"][:4] < year] + records}
    old = CV.load()
    v = {**old, "votes": [x for x in old["votes"] if x["session"] < year] + votes["votes"], "events": {k: e for k, e in old["events"].items() if k[0] < year} | votes["events"]}
    keep = corpus.load, M.load, CV.load, M.YEARS, N.YEARS, M.outcome
    try:
        corpus.load = M.load = lambda *_a, **_k: c
        CV.load = lambda: v
        M.YEARS = [y for y in keep[3] if y < year] + [year]
        N.YEARS = [y for y in keep[4] if y < year] + [year]
        yield
    finally:
        corpus.load, M.load, CV.load, M.YEARS, N.YEARS, M.outcome = keep


def read_votes(year: str, history: list, votes_text: str, members_text: str) -> dict:
    """committee_votes.load()'s shape for one running session. history: [{Bill_id, History_date, History_description, History_refid}]."""
    def text(rows, cols):
        s = io.StringIO()
        w = csv.DictWriter(s, cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
        return s.getvalue()
    import fetch
    files = {"HISTORY.CSV": text(history, ["Bill_id", "History_date", "History_description", "History_refid"]), "VOTE.CSV": votes_text, "Members.csv": members_text}
    keep = CV.SESSIONS, fetch.read_cached
    try:
        CV.SESSIONS = {"now": {**CV.SESSIONS["20261"], "year": year}}
        fetch.read_cached = lambda _code, name: files[name]
        return CV.load()
    finally:
        CV.SESSIONS, fetch.read_cached = keep


def as_history(hist: dict) -> list:
    """{bill: [{action, date ISO, refid}]} -> the file rows read_votes() takes."""
    day = lambda d: f"{int(d[5:7])}/{int(d[8:])}/{d[:4]}" if d else ""  # noqa: E731
    return [{"Bill_id": b, "History_date": day(r["date"]), "History_description": r["action"], "History_refid": r["refid"]} for b, rows in hist.items() for r in rows]


def as_files(votes: dict, people: dict) -> tuple:
    """({vote number: [member, answer, ...]}, {member: (name, party)}) -> the text of VOTE.CSV and Members.csv, for read_votes()."""
    v, m = io.StringIO(), io.StringIO()
    csv.writer(v, quoting=csv.QUOTE_ALL).writerows([k, *row] for k, row in votes.items())
    csv.writer(m, quoting=csv.QUOTE_ALL).writerows([["MBR_HOU", "MBR_MBRNO", "MBR_NAME"]] + [[n[:1], n, who] for n, (who, _party) in people.items()])
    return v.getvalue(), m.getvalue()


def with_next(year: str, votes: dict) -> dict:
    """`votes` plus the stand-in next vote of every bill that has one already, on December 31, by every member of the chamber it was last in."""
    names = {c: sorted({m["name"] for (y, _), m in votes["members"].items() if y == year and m["chamber"] == c}) for c in "HS"}
    last = {}
    for (_, vid), e in votes["events"].items():
        m, d, y = e["date"].split("/")
        last[e["bill"]] = max(last.get(e["bill"], ("",)), (f"{y}-{int(m):02}-{int(d):02}", vid, e["chamber"]))
    out = {"votes": list(votes["votes"]), "events": dict(votes["events"])}
    for bill, (_day, _vid, ch) in last.items():
        if ch in names and len(names[ch]) >= 5:
            vid = f"~{bill}"
            out["events"][(year, vid)] = {"session": year, "bill": bill, "date": f"12/31/{year}", "desc": "stand-in", "venue": "floor", "chamber": ch, "yes": len(names[ch]), "no": 0, "n": len(names[ch])}
            out["votes"] += [{"session": year, "vote_id": vid, "name": n, "opt": "yes", "venue": "floor", "bill": bill, "n": len(names[ch])} for n in names[ch]]
    return out


def money(year: str) -> list:
    real = M.outcome

    def outcome(acts, name):
        ok, when, what = real(acts, name)
        return (False, NOT_YET, "pending") if ok is None else (ok, when, what)
    M.outcome = outcome
    try:
        rs = [r for r in M.rows() if r["session"] == year or r["when"] != NOT_YET]      # an old bill with no known outcome is left out, as when it was locked
    finally:
        M.outcome = real
    te = [r for r in rs if r["session"] == year]
    if not te:
        return []
    M.build(rs)
    E, yr = M.progress(rs), np.array([r["session"] for r in rs])
    tr = [r for r in rs if r["session"] < year]
    p, b = M.fit(tr, te, title=True, extra=(E[yr < year], E[yr == year])), M.baseline(tr, te)
    return [{"bill": r["bill"], "from": r["date"], "room": r["room"], "p": round(float(x), 4), "plain": round(float(q), 4)} for r, x, q in zip(te, p, b) if r["when"] == NOT_YET]


def parties(year: str) -> tuple:
    """(locked version, weekly version, members) for every approval still waiting for its next vote."""
    end = f"{year}-12-31"
    rs = N.rows()
    out = [], [], []
    if not any(r["session"] == year for r in rs):
        return out
    plain, p = N.ahead(rs, "opp", N.base(rs), False), N.ahead(rs, "opp", N.adopted(rs, "opp"))
    wait = [i for i, r in enumerate(rs) if r["session"] == year and r["next"]["date"] == end]
    row = lambda r, x: {"bill": r["bill"], "from": r["date"], "vote": r["vid"], "party": N.R if r["party"] == N.D else N.D, "p": round(float(x), 4)}  # noqa: E731
    for i in wait:
        out[0].append(row(rs[i], p[i]) | {"plain": round(float(plain[i]), 4)})
    import va_rolls
    with va_rolls.in_place(()):
        new = N.rows()
        w = W.weekly(new, "opp", N.adopted(new, "opp"), (year,))
    out[1].extend(row(r, x) for r, x in zip(new, w) if r["session"] == year and r["next"]["date"] == end)
    # members: only the approvals whose own report sends the bill to the floor, as in the locked test
    sent, s = NM.gate(rs, CV.load()), np.array([r["session"] for r in rs])
    names = []
    X, y, at = members_table(rs, names)
    t = np.array([s[i] == year and sent[i] == "floor" and rs[i]["next"]["date"] == end for i in at])
    a = s[at] < year
    if t.any() and a.any():
        q = NM.forecast(X[a], y[a], X[t])
        by = collections.defaultdict(dict)
        for i, n, v in zip(at[t], np.array(names, object)[t], q):
            by[i][n] = round(float(v), 3)
        out[2].extend({"bill": rs[i]["bill"], "from": rs[i]["date"], "vote": rs[i]["vid"], "members": v} for i, v in by.items())
    return out


def members_table(rs, names: list) -> tuple:
    """NM.table() and, in `names`, whose row each one is. The locked table doesn't say, so its own walk over the ballots is repeated."""
    X, y, at = NM.table(rs)
    from corpus import _party_lookup
    party, person = _party_lookup()
    d = CV.load()
    who = {n: (person(n) or n, party(n)) for n in {v["name"] for v in d["votes"]}}
    ballots = collections.defaultdict(list)
    for v in d["votes"]:
        if v["opt"] in ("yes", "no") and who[v["name"]][1] in (N.D, N.R):
            ballots[(v["session"], v["vote_id"])].append(who[v["name"]][0])
    ids = collections.defaultdict(list)
    for (ses, vid), e in d["events"].items():
        ids[(ses, e["bill"], N.T.iso(e["date"]))].append(vid)
    seen = None
    for i in at:
        if i != seen:
            r, seen = rs[i], i
            key = (r["session"], r["bill"].replace(" ", ""), r["next"]["date"])
            usable = sorted(v for v in ids[key] if d["events"][(key[0], v)]["n"] >= 5 and not N.MOTION.search(d["events"][(key[0], v)]["desc"]))
            names += ballots[(r["session"], usable[0])]
    if len(names) != len(at):
        raise RuntimeError(f"DATA_ANOMALY: {len(names)} names for {len(at)} member rows")
    return X, y, at


def forecast(year: str, records: list, votes: dict) -> tuple:
    """({stream: rows}, counts)."""
    with with_session(year, records, with_next(year, votes)):
        m = money(year)
        a, w, who = parties(year)
    got = {MONEY: m, PARTY: a, WEEKLY: w, MEMBER: who}
    return got, {"votes": len(votes["events"]), "votes with no bill": votes["counters"]["vote_without_history_row"], **{k: len(v) for k, v in got.items()}}


def answers(year: str, records: list, votes: dict) -> dict:
    """{stream: {(bill, approval's vote or arrival day, member): (1 or 0, day)}}: what has happened to every question so far, by the locked code's own rules."""
    out: dict = {MONEY: {}, PARTY: {}, WEEKLY: {}, MEMBER: {}}
    with with_session(year, records, votes):
        for r in M.rows():
            if r["session"] == year:
                out[MONEY][(r["bill"], r["date"], "")] = (int(r["ok"]), r["when"])
        rs = N.rows()
        for r in rs:
            if r["session"] == year:
                out[PARTY][(r["bill"], r["vid"], "")] = (int(r["next"]["opp"] > .5), r["next"]["date"])
        sent, names = NM.gate(rs, CV.load()), []
        _X, y, at = members_table(rs, names)
        for i, n, v in zip(at, names, y):
            if rs[i]["session"] == year and sent[i] == "floor":
                out[MEMBER][(rs[i]["bill"], rs[i]["vid"], n)] = (int(v), rs[i]["next"]["date"])
        import va_rolls
        with va_rolls.in_place(()):
            out[WEEKLY] = {(r["bill"], r["vid"], ""): (int(r["next"]["opp"] > .5), r["next"]["date"]) for r in N.rows() if r["session"] == year}
    return out
