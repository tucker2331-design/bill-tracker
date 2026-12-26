#!/usr/bin/env python3
"""After a committee approves a bill, how will each party vote the NEXT time? Learned from every recorded committee approval since
2023, not only hearings with captions. Plan and results: docs/testing/next_party_vote.md. Internal research, nothing shown on the site.

  python3 tools/calibration/next_party_vote.py [rows.json]     builds (and saves) the rows, then scores 2024 to 2026 year-ahead
"""
from __future__ import annotations

import collections
import json
import os
import re
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import money_committee as M  # noqa: E402
import transcript_party as P  # noqa: E402
import transcript_predict as T  # noqa: E402

YEARS = ["2023", "2024", "2025", "2026"]
MOTION = re.compile(r"reconsider|waived|dispens|suspend|reject|amendments? agreed|block vote|constitutional", re.I)
D, R = "Democratic", "Republican"


def rows() -> list:
    import committee_votes as CV
    from corpus import CONTROL, _party_lookup, load
    party = _party_lookup()[0]
    corpus = {(b["session"], b["bill"]): b for b in load()["bills"]}
    d = CV.load()
    tally: dict = collections.defaultdict(lambda: {D: [0, 0], R: [0, 0]})
    cache: dict = {}
    for v in d["votes"]:
        p = cache.setdefault(v["name"], party(v["name"]))
        if p in (D, R) and v["opt"] in ("yes", "no"):
            t = tally[(v["session"], v["vote_id"])][p]
            t[0] += v["opt"] == "yes"
            t[1] += 1
    seq = collections.defaultdict(list)
    lost: collections.Counter = collections.Counter()
    for (ses, vid), e in d["events"].items():
        m = re.match(r"^([HS]B)\s*0*(\d+)$", e.get("bill") or "")
        if not m or not e.get("date") or e["n"] < 5 or MOTION.search(e["desc"]):
            continue
        day = T.iso(e["date"])
        if day[:4] != ses:
            lost["dated in another year (carried bill)"] += 1
            continue
        kills = bool(P.STOPS.search(e["desc"]))
        t = tally[(ses, vid)]
        share = {p: (1 - t[p][0] / t[p][1] if kills else t[p][0] / t[p][1]) if t[p][1] >= 2 else None for p in (D, R)}
        seq[(ses, f"{m[1]} {int(m[2])}")].append((day, vid, e["venue"], e["chamber"], kills, share, e["desc"], e["yes"], e["no"]))
    out = []
    for key, v in seq.items():
        b = corpus.get(key)
        if not b or b["chief_party"] not in (D, R):
            lost["bill or patron's party not known"] += len(v)
            continue
        v.sort(key=lambda x: (x[0], x[1]))
        own, opp = b["chief_party"], R if b["chief_party"] == D else D
        twin = sorted(seq.get((key[0], b["companion"]), []), key=lambda x: (x[0], x[1])) if b["companion"] else []
        for i, x in enumerate(v):
            if x[2] == "floor" or x[4] or None in x[5].values() or x[7] <= x[8]:
                continue
            nxt = next((y for y in v[i + 1:] if y[0] > x[0]), None)
            if nxt is None or None in nxt[5].values():
                lost["no later vote with both parties"] += 1
                continue
            before = [y for y in v[:i + 1] if None not in y[5].values()]
            tw = [y for y in twin if y[0] <= x[0] and None not in y[5].values()]
            c = CONTROL[int(key[0])]
            sent = re.search(r"refer\w* to (?:Committee on )?(.+?)(?: \(|$)", x[6], re.I)
            out.append({"session": key[0], "bill": key[1], "date": x[0], "title": b["title"], "chief": b["chief_key"], "standing": b["standing"], "party": own,
                        "own_yes": x[5][own], "opp_yes": x[5][opp], "sub": x[2] == "subcommittee", "house": x[3] == "H", "second": x[3] != key[1][0],
                        "n": x[7] + x[8], "no": x[8], "runs_ch": c["HS".index(x[3])] == own, "runs_other": c["SH".index(x[3])] == own, "changed": bool(re.search("substitute|amend", x[6], re.I)),
                        "to_money": bool(sent and re.search("Finance|Appropriations", sent[1])), "co_own": sum(p == own for p in b["cop_parties"]), "co_opp": sum(p == opp for p in b["cop_parties"]),
                        "low_opp": min(y[5][opp] for y in before), "low_own": min(y[5][own] for y in before), "votes": len(before),
                        "twin": bool(b["companion"]), "tw_n": len(tw), "tw_opp": tw[-1][5][opp] if tw else None, "tw_own": tw[-1][5][own] if tw else None, "tw_low": min((y[5][opp] for y in tw), default=None),
                        "day": (int(x[0][5:7]) - 1) * 31 + int(x[0][8:]), "room": x[6].split("(")[0][:60], "vid": x[1],
                        "next": {"date": nxt[0], "venue": nxt[2], "ch": nxt[3], "kills": nxt[4], "own": nxt[5][own], "opp": nxt[5][opp]}})
    print(f"{len(out)} approvals with a next vote; left out:", dict(lost))
    return out


BASE = ["own_yes", "opp_yes", "sub", "house", "second", "n", "no", "runs_ch", "runs_other", "changed", "to_money", "co_own", "co_opp", "twin", "day"]


def base(rs):
    return np.array([[float(r[k]) for k in BASE] + [r["runs_ch"] * r["opp_yes"], r["runs_other"] * r["opp_yes"], r["party"] == D] for r in rs], float)


def history(rs, who):
    """Shares seen in earlier sessions, and earlier this session once the next vote had happened: patron's, room's."""
    out = np.zeros((len(rs), 3))
    y = np.array([r["next"][who] for r in rs])
    s, dt, nd = (np.array(v) for v in ([r["session"] for r in rs], [r["date"] for r in rs], [r["next"]["date"] for r in rs]))
    chief, fam = np.array([r["chief"] for r in rs]), np.array([f"{r['house']}{r['sub']}{r['second']}{r['to_money']}{r['standing']}" for r in rs])
    for i in range(len(rs)):
        known = nd < dt[i]
        for j, q in enumerate((known & (chief == chief[i]), known & (fam == fam[i]) & (s == s[i]), known & (fam == fam[i]))):
            out[i, j] = (y[q].sum() + 8 * .75) / (q.sum() + 8)
    return out


def twin_votes(rs):
    f = lambda v, z: z if v is None else v  # noqa: E731
    return np.array([[r["tw_n"] > 0, f(r["tw_opp"], r["opp_yes"]), f(r["tw_own"], r["own_yes"]), f(r["tw_low"], r["opp_yes"]), r["low_opp"], r["low_own"], r["votes"]] for r in rs], float)


def words(tr, te, y):
    return P._words([r["title"] for r in tr + te], np.arange(len(tr)), np.arange(len(tr), len(tr) + len(te)), np.r_[y, np.zeros(len(te))])


def fit(A, y, B):
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler
    X, t, w = P._two(A, y)
    sc = StandardScaler().fit(A)
    lin = LogisticRegression(alpha=10.0, max_iter=3000).fit(sc.transform(X), t, sample_weight=w)
    tree = HistGradientBoostingClassifier(max_depth=4, max_iter=200, learning_rate=.05, min_samples_leaf=40, l2_regularization=5., random_state=0).fit(X, t, sample_weight=w)
    return (lin.predict_proba(sc.transform(B))[:, 1] + tree.predict_proba(B)[:, 1]) / 2


def main(path: str = "") -> None:
    if path and os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            rs = json.load(fh)
    else:
        rs = rows()
        if path:
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(rs, fh)
    s = np.array([r["session"] for r in rs])
    print({y: int((s == y).sum()) for y in YEARS})
    for who, name in (("opp", "other party"), ("own", "patron's party")):
        y = np.array([r["next"][who] for r in rs])
        B, H, W = base(rs), history(rs, who), twin_votes(rs)
        arms = {"base": B, "+ earlier votes and twin's": np.hstack([B, W]), "+ track record": np.hstack([B, H]), "+ both": np.hstack([B, W, H])}
        got = {k: np.full(len(rs), np.nan) for k in list(arms) + ["+ both + title words"]}
        for yr in YEARS[1:]:
            a, b = np.flatnonzero(s < yr), np.flatnonzero(s == yr)
            for k, X in arms.items():
                got[k][b] = fit(X[a], y[a], X[b])
            tr = [rs[i] for i in a]
            g = np.array([T.hash_group(r) for r in tr]) % 5
            q = np.zeros(len(a))
            for f in range(5):
                q[g == f] = words([r for r, z in zip(tr, g) if z != f], [r for r, z in zip(tr, g) if z == f], y[a][g != f])
            X = arms["+ both"]
            got["+ both + title words"][b] = fit(np.c_[X[a], q], y[a], np.c_[X[b], words(tr, [rs[i] for i in b], y[a])])
        t = s > "2023"
        hard = t & (got["base"] > .2) & (got["base"] < .8)
        print(f"\n{name}: same side as today {np.mean((np.array([r[who + '_yes'] for r in rs])[t] > .5) == (y[t] > .5)):.1%}")
        for k in list(got)[1:]:
            for lab, q in (("all", t), ("hard", hard)):
                P.report([r for r, z in zip(rs, q) if z], got["base"][q], got[k][q], who, f"{k}, {lab}")
        k = "+ both + title words"
        for yr in YEARS[1:]:
            q = hard & (s == yr)
            P.report([r for r, z in zip(rs, q) if z], got["base"][q], got[k][q], who, f"   {yr} hard")


if __name__ == "__main__":
    main(*sys.argv[1:])
