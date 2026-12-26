#!/usr/bin/env python3
"""After a committee approves a bill, how will each party vote the NEXT time? Learned from every recorded committee approval since
2023, not only hearings with captions. Plan and results: docs/testing/next_party_vote.md. Internal research, nothing shown on the site.

  python3 tools/calibration/next_party_vote.py [rows.json]     builds (and saves) the rows, then scores 2024 to 2026 year-ahead
  python3 tools/calibration/next_party_vote.py freeze          lock it for the 2027 session (refuses to overwrite)
  python3 tools/calibration/next_party_vote.py score2027       after the session, once committee_votes.py and YEARS hold 2027
"""
from __future__ import annotations

import collections
import hashlib
import inspect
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
            tw = [y for y in twin if y[0] < x[0] and None not in y[5].values()]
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


def similar(rs, who, k=12):
    """How this party voted on the most alike earlier bills (title words), apart for bills by the same side and by the other side.
    Only votes already taken by the day of the hearing; never the bill itself."""
    from sklearn.feature_extraction.text import TfidfVectorizer
    titles, ses = [r["title"] for r in rs], np.array([r["session"] for r in rs])
    other = "own" if who == "opp" else "opp"
    a = {n: np.array([f(r) for r in rs]) for n, f in (("d", lambda r: r["date"]), ("nd", lambda r: r["next"]["date"]), ("p", lambda r: r["party"]), ("b", lambda r: r["session"] + r["bill"]),
                                                      (who, lambda r: r["next"][who]), (other, lambda r: r["next"][other]), ("t" + who, lambda r: r[who + "_yes"]), ("t" + other, lambda r: r[other + "_yes"]))}
    F = np.zeros((len(rs), 6))
    for yr in sorted(set(ses)):
        # word weights come from earlier sessions only, so a new session never changes an old forecast (gemini_review_patterns #88)
        old = [x for x, y in zip(titles, ses) if y < yr] or [x for x, y in zip(titles, ses) if y == yr]
        V = TfidfVectorizer(min_df=2, ngram_range=(1, 2), sublinear_tf=True, stop_words="english").fit(old).transform(titles)
        mine = np.flatnonzero(ses == yr)
        near = (V[mine] @ V.T).toarray()
        for j, i in enumerate(mine):
            w = near[j] * (a["nd"] < a["d"][i]) * (a["b"] != a["b"][i])
            for z, (same, side, lean) in enumerate(((a["p"] == a["p"][i], who, .75), (a["p"] != a["p"][i], other, .95))):
                q = w * same
                at = np.argpartition(-q, min(k, len(q) - 1))[:k]
                ww = q[at] ** 2
                F[i, z * 3:z * 3 + 3] = [(ww @ a[side][at] + .1 * lean) / (ww.sum() + .1), q[at].max(), (ww @ a["t" + side][at] + .1 * .8) / (ww.sum() + .1)]
    return F


def who_voted(rs):
    """The other party's voters today, each judged by how often they had backed this side's bills before today: was the yes surprising?"""
    import committee_votes as CV
    from corpus import _party_lookup, load
    party, person = _party_lookup()
    chief = {(b["session"], b["bill"]): b["chief_party"] for b in load()["bills"]}
    d = CV.load()
    name = {n: (person(n) or n, party(n)) for n in {v["name"] for v in d["votes"]}}
    ballots = collections.defaultdict(list)
    for v in d["votes"]:
        if v["opt"] in ("yes", "no"):
            ballots[(v["session"], v["vote_id"])].append((v["name"], v["opt"] == "yes"))
    events = []
    for (ses, vid), e in d["events"].items():
        m = re.match(r"^([HS]B)\s*0*(\d+)$", e.get("bill") or "")
        if m and e.get("date") and e["n"] >= 5 and not MOTION.search(e["desc"]) and T.iso(e["date"])[:4] == ses:
            c = chief.get((ses, f"{m[1]} {int(m[2])}"))
            if c in (D, R):
                events.append((T.iso(e["date"]), ses, vid, bool(P.STOPS.search(e["desc"])), c))
    at = {(r["session"], r["vid"]): i for i, r in enumerate(rs)}
    F, seen, today, day = np.full((len(rs), 9), np.nan), collections.defaultdict(lambda: [0, 0]), [], ""
    for date, ses, vid, kills, c in sorted(events):
        if date != day:                    # a day's votes teach only from the next day on
            for k, yes in today:
                seen[k][0] += yes
                seen[k][1] += 1
            today, day = [], date
        opp = R if c == D else D
        v = [(name[n][0], y != kills) for n, y in ballots[(ses, vid)] if name[n][1] == opp]
        i = at.get((ses, vid))
        if i is not None and v:
            r = np.array([(seen[(n, c)][0] + 4) / (seen[(n, c)][1] + 5) for n, _ in v])
            y = np.array([y for _, y in v], float)
            up, down = r[y > 0], r[y == 0]
            F[i] = [r.mean(), y.mean() - r.mean(), up.min() if len(up) else 1, up.mean() if len(up) else 1, down.max() if len(down) else 0, down.mean() if len(down) else 0,
                    len(y), (y * (1 - r)).sum(), ((1 - y) * r).sum()]
        today += [((n, c), y) for n, y in v]
    print("approvals with no voter record:", int(np.isnan(F[:, 0]).sum()))
    return np.nan_to_num(F, nan=.8)


def lately(rs, who):
    """The party's yes share on every other bill in the same kind of room in the last 10 days, today's hearings included."""
    s = np.array([r["session"] for r in rs])
    day = np.array([r["day"] for r in rs])
    room = np.array([f"{r['house']}{r['sub']}{r['party']}" + re.sub(r".*?(?:from|in|by)\s+", "", r["room"]).split(" and rerefer")[0].split(" with ")[0] for r in rs])
    b = np.array([r["bill"] for r in rs])
    y = np.array([r[who + "_yes"] for r in rs])
    out = []
    for i in range(len(rs)):
        q = (s == s[i]) & (room == room[i]) & (day <= day[i]) & (day >= day[i] - 10) & (b != b[i])
        out.append([(y[q].sum() + 5 * .85) / (q.sum() + 5), q.sum()])
    return np.array(out)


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


def ahead(rs, who, X, titles=True):
    """Each year forecast from the years before it."""
    s, y = np.array([r["session"] for r in rs]), np.array([r["next"][who] for r in rs])
    out = np.full(len(rs), np.nan)
    for yr in sorted(set(s))[1:]:
        a, b = np.flatnonzero(s < yr), np.flatnonzero(s == yr)
        A, B = X[a], X[b]
        if titles:
            tr, q = [rs[i] for i in a], np.zeros(len(a))
            g = np.array([T.hash_group(r) for r in tr]) % 5
            for f in range(5):
                q[g == f] = words([r for r, z in zip(tr, g) if z != f], [r for r, z in zip(tr, g) if z == f], y[a][g != f])
            A, B = np.c_[A, q], np.c_[B, words(tr, [rs[i] for i in b], y[a])]
        out[b] = fit(A, y[a], B)
    return out


def main(path: str = "") -> None:
    if path and os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            rs = json.load(fh)
    else:
        rs = rows()
        if path:
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(rs, fh)
    from concurrent.futures import ProcessPoolExecutor
    s = np.array([r["session"] for r in rs])
    t = s > "2023"
    print({y: int((s == y).sum()) for y in YEARS})
    V = who_voted(rs)
    for who, name in (("opp", "other party"), ("own", "patron's party")):
        y = np.array([r["next"][who] for r in rs])
        G = {"today's vote only": base(rs), "earlier votes and the twin's": twin_votes(rs), "track record": history(rs, who), "similar bills": similar(rs, who), "who voted": V, "that room lately": lately(rs, who)}
        full = list(G)[:5]
        plan = {"start": (full[:1], False), "adopted": (full, True), "adopted + that room lately": (list(G), True)}
        plan |= {f"adopted without {k}": ([g for g in full if g != k], True) for k in full[1:]} | {"adopted without title words": (full, False)}
        with ProcessPoolExecutor(4) as pool:
            got = {k: f.result() for k, f in {k: pool.submit(ahead, rs, who, np.hstack([G[g] for g in v]), w) for k, (v, w) in plan.items()}.items()}
        hard = t & (got["start"] > .2) & (got["start"] < .8)
        pick = lambda q: [r for r, z in zip(rs, q) if z]  # noqa: E731
        print(f"\n{name}: {t.sum()} approvals, {hard.sum()} hard; same side as today {np.mean((np.array([r[who + '_yes'] for r in rs])[t] > .5) == (y[t] > .5)):.1%}")
        for lab, q in [("all", t), ("hard", hard)] + [(f"hard {yr}", hard & (s == yr)) for yr in YEARS[1:]]:
            P.report(pick(q), got["start"][q], got["adopted"][q], who, f"adopted over start, {lab}")
        for k in list(plan)[2:]:
            P.report(pick(hard), got["adopted"][hard], got[k][hard], who, f"{k}, hard")
        for lo in (.1, .2, .3, .4):
            for lab, q in (("hard", hard), ("all", t)):
                c = q & (np.abs(got["adopted"] - .5) >= lo)
                print(f"      {lab}: at least {.5 + lo:.0%} sure of a side: {c.sum()} of {q.sum()}, right {np.mean((got['adopted'][c] > .5) == (y[c] > .5)):.1%}")


FROZEN = os.path.join(HERE, "frozen", "prereg_2027_next_party_vote.json")


def adopted(rs, who):
    return np.hstack([base(rs), twin_votes(rs), history(rs, who), similar(rs, who), who_voted(rs)])


def pinned() -> dict:
    parts = (rows, base, history, twin_votes, similar, who_voted, words, fit, ahead, adopted, P._two, P._words, T.hash_group, T.losses)
    return {f.__name__: hashlib.sha256(inspect.getsource(f).encode()).hexdigest() for f in parts} | {
        "PATTERNS": hashlib.sha256("|".join((MOTION.pattern, P.STOPS.pattern, *BASE)).encode()).hexdigest()}


def freeze() -> None:
    if os.path.exists(FROZEN):
        raise SystemExit("stopped: already frozen, and a frozen forecast is never rewritten")
    with open(FROZEN, "w", encoding="utf-8") as fh:
        json.dump({"frozen_on": "2026-12-26", "rule": "learn 2023 to 2026, score every 2027 committee approval that has a later vote with two or more of each party",
                   "hard": "base() alone puts the other party's yes share between 0.2 and 0.8", "pass": "other party, hard bills: z of 3 or more over base(), one value per bill",
                   "second": "on hard bills where it is at least 70% sure of a side, right 80% of the time or more",
                   "expected_from_2024_2026": {"hard_gain": 0.0267, "hard_z": 5.7, "right_when_70_sure": 0.858}, "code_sha256": pinned()}, fh, indent=1)
        fh.write("\n")


def score2027() -> None:
    with open(FROZEN, encoding="utf-8") as fh:
        want = json.load(fh)["code_sha256"]
    moved = [k for k, v in pinned().items() if want.get(k) != v]
    if moved or "2027" not in YEARS:
        raise SystemExit(f"stopped: changed since the freeze: {moved}; 2027 in YEARS: {'2027' in YEARS}")
    rs = rows()
    q = np.array([r["session"] == "2027" for r in rs])
    y = np.array([r["next"]["opp"] for r in rs])
    a, b = ahead(rs, "opp", base(rs), False), ahead(rs, "opp", adopted(rs, "opp"))
    q &= (a > .2) & (a < .8)
    P.report([r for r, z in zip(rs, q) if z], a[q], b[q], "opp", "2027, hard")
    c = q & (np.abs(b - .5) >= .2)
    print(f"at least 70% sure: {c.sum()} of {q.sum()}, right {np.mean((b[c] > .5) == (y[c] > .5)):.1%}")


if __name__ == "__main__":
    {"freeze": freeze, "score2027": score2027}[sys.argv[1]]() if sys.argv[1:] in (["freeze"], ["score2027"]) else main(*sys.argv[1:])
