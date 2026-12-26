#!/usr/bin/env python3
"""Extra information tried on top of money_committee.py, one group at a time. Every group is printed, kept or not.

  python3 tools/calibration/money_committee_tries.py
"""
from __future__ import annotations

import collections
import glob
import gzip
import json
import os
import re
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "historical_cache")]
import money_committee as M  # noqa: E402

CACHE = os.path.join(HERE, "..", "historical_cache")


def rosters() -> dict:
    """(session, room) -> {"chair": ids, "members": ids}, each as published for that session."""
    out = {}
    for f in glob.glob(os.path.join(CACHE, "va_chairs", "*.json")):
        with open(f, encoding="utf-8") as fh:
            d = json.load(fh)
        for no, room in (("H02", "House Appropriations"), ("H10", "House Finance"), ("S05", "Senate Finance")):
            out[("20" + os.path.basename(f)[:2], room)] = {"chair": {c[1] for c in d[no]["chairs"]}, "members": {m[1] for m in d[no]["members"]}}
    with gzip.open(os.path.join(CACHE, "va_rosters", "20261.json.gz"), "rt", encoding="utf-8") as fh:
        for r in json.load(fh)["rows"]:
            room = {"H02": "House Appropriations", "H10": "House Finance", "S05": "Senate Finance", "S5": "Senate Finance"}.get(r["committee_no"])
            if room:
                e = out.setdefault(("2026", room), {"chair": set(), "members": set()})
                mid = r["member_no"][0] + str(int(r["member_no"][1:]))
                e["members"].add(mid)
                if r["role"] == "Chair":
                    e["chair"].add(mid)
    return out


def member_votes() -> tuple:
    """(session, bill) -> [(iso date, member id, voted yes on moving it)], and person -> member id."""
    import committee_votes as CV
    from corpus import _party_lookup
    person = _party_lookup()[1]
    d = CV.load()
    out, ids = collections.defaultdict(list), {}
    for v in d["votes"]:
        e = d["events"].get((v["session"], v["vote_id"]))
        ids[(person(v["name"]) or v["name"], v["chamber"])] = v["member"]
        if not e or v["opt"] not in ("yes", "no"):
            continue
        m, dd, y = e["date"].split("/")
        y = y if len(y) == 4 else "20" + y
        kill = bool(re.search("indefinitely|tabl|continu|strik|laying|incorporat|fail", e["desc"], re.I)) and not re.search("fail(?:ed)? to", e["desc"], re.I)
        b = re.match(r"([HS]B)0*(\d+)", v["bill"].replace(" ", ""))
        if b:
            out[(y, f"{b[1]} {b[2]}")].append((f"{y}-{int(m):02d}-{int(dd):02d}", v["member"], (v["opt"] == "yes") != kill))
    return out, ids


def add_groups(rs: list) -> dict:
    ros, (votes, ids) = rosters(), member_votes()
    from corpus import load
    bills = {(b["session"], b["bill"]): b for b in load()["bills"]}
    chair_c = collections.defaultdict(lambda: [0, 0])
    G = collections.defaultdict(list)
    named = collections.defaultdict(list)
    import budget_amendments as BA
    for a in BA.parse():
        for ref in a["refs"]:
            named[(a["session"], ref)].append((a["public"], a["dollars"]))
    from sklearn.feature_extraction.text import TfidfVectorizer
    V = TfidfVectorizer(min_df=2, ngram_range=(1, 2), sublinear_tf=True).fit([r["title"] for r in rs])   # word list only; no outcome in it
    T = V.transform([r["title"] for r in rs])
    sim = (T @ T.T).toarray()
    dates = np.array([r["date"] for r in rs])
    when = np.array([r["when"] for r in rs])
    yr = np.array([r["session"] for r in rs])
    ok = np.array([r["ok"] for r in rs], float)
    room = np.array([r["room"] for r in rs])
    for i, r in enumerate(rs):
        b = bills[(r["session"], r["bill"])]
        R = ros[(r["session"], r["room"])]
        ch = r["bill"][0]
        pid = ids.get((r["chief"], ch))
        cops = {ids.get((c[0] if isinstance(c, (list, tuple)) else c, k)) for c in b["cops"] for k in "HS"} - {None}
        G["who sits there"].append([float(pid in R["members"]), float(pid in R["chair"]), min(3, len(cops & R["members"])), float(bool(cops & R["chair"])), float(pid is not None)])
        early = [(m, y) for d, m, y in votes.get((r["session"], r["bill"]), []) if d <= r["date"] and m in R["members"]]
        n = len(early)
        G["how its members already voted"].append([n, sum(not y for _, y in early), (sum(y for _, y in early) + 1.8) / (n + 2), float(any(m in R["chair"] and not y for m, y in early))])
        t = bills.get((r["session"], r["twin"])) if r["twin"] else None
        past = [a[1] for a in t["actions"] if a[0] <= r["date"]] if t else []
        G["twin's progress"].append([float(any(re.search(w, p, re.I) for p in past)) for w in ("reported from", "passed (house|senate)|third time and passed", "indefinitely|tabl|continued to|left in", "finance|appropriations")])
        cost = named.get((r["session"], r["bill"]), []) + named.get((r["session"], r["twin"]), []) if r["session"] >= "2025" else []
        G["budget request names it"].append([float(any(d <= r["date"] for d, _ in cost))])
        seen = (when < r["date"]) & (yr == r["session"]) & (room == r["room"])
        old = (yr < r["session"]) & (room == r["room"])
        k = np.argsort(-sim[i] * (old | seen))[:8]
        w = sim[i][k] * (old | seen)[k]
        G["similar earlier bills' fate"].append([(w @ ok[k] + .3 * .75) / (w.sum() + .3), w.max() if len(w) else 0])
        G["this session so far"].append([(ok[seen].sum() + 20 * .75) / (seen.sum() + 20), float(((dates <= r["date"]) & (when >= r["date"]) & (yr == r["session"]) & (room == r["room"])).sum()), float(seen.sum())])
        acts = [a[1] for a in r["acts"]]
        G["its own path"].append([float(sum("ubcommittee" in a for a in acts)), float(any("recommends" in a and "refer" in a.lower() for a in acts)), float(any(re.search("substitute", a, re.I) for a in acts)), float(any("assed by for the day" in a or "efer" in a and "assed" in a for a in acts)), float(len(acts))])
        G["bill's title shape"].append([len(r["title"]), float("work group" in r["title"].lower() or "study" in r["title"].lower() or "report" in r["title"].lower()), float(bool(re.search("fund|grant|program", r["title"], re.I))), float(bool(re.search("tax|credit|exemption", r["title"], re.I))), float(bool(re.search("penalt|crime|sentenc|parole|probation", r["title"], re.I)))])
    return {k: np.array(v, float) for k, v in G.items()}


def main() -> None:
    rs = M.rows()
    M.build(rs)
    G = add_groups(rs)
    yr = np.array([r["session"] for r in rs])
    ok = np.array([r["ok"] for r in rs], float)
    names = list(G)
    sets = {"base": [], **{k: [k] for k in names}, "all of them": names}

    def run(cols):
        p = np.full(len(rs), np.nan)
        for y in M.YEARS[2:]:
            a, b = np.flatnonzero(yr < y), np.flatnonzero(yr == y)
            E = np.hstack([G[c] for c in cols]) if cols else np.zeros((len(rs), 0))
            p[b] = M.fit([rs[i] for i in a], [rs[i] for i in b], title=True, extra=(E[a], E[b]))
        return p
    from joblib import Parallel, delayed
    P = dict(zip(sets, Parallel(n_jobs=4)(delayed(run)(c) for c in sets.values())))
    te = yr >= "2022"
    for k in list(sets)[1:]:
        M.show(k, P["base"][te], P[k][te], ok[te])
        d = M.loss(P["base"], ok) - M.loss(P[k], ok)
        print("        by year", {y: f"{d[yr == y].mean():+.3f}" for y in M.YEARS[2:]}, "Senate Finance only", f"{d[te & (np.array([r['room'] for r in rs]) == 'Senate Finance')].mean():+.4f}")
    for k in names:
        for j in range(G[k].shape[1]):
            v = G[k][te, j]
            if len(set(v)) == 2:
                print(f"   {k}, item {j + 1}: reported {ok[te][v > 0].mean():.0%} of {int((v > 0).sum())} with it, {ok[te][v == 0].mean():.0%} without")


if __name__ == "__main__":
    main()
