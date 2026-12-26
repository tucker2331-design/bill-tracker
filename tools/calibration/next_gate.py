#!/usr/bin/env python3
"""The gates after the first committee: the other chamber's committee, that chamber's money committee, the governor, and the whole
way to law from the day a bill crosses over. Same method as money_committee.py. Plan and results: docs/testing/money_committee.md.

  python3 tools/calibration/next_gate.py        year-ahead scores, 2022 to 2026. Internal research, nothing here is shown on the site.
"""
from __future__ import annotations

import collections
import os
import re
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import money_committee as M  # noqa: E402
from corpus import CONTROL, load  # noqa: E402

PASSED = {"H": re.compile(r"passed house\b", re.I), "S": re.compile(r"passed senate\b", re.I)}
BADPASS = re.compile("reconsider|defeated|rejected|failed|bill text", re.I)
LAW = re.compile(r"approved by governor|^enacted|acts of assembly chapter|became law", re.I)
# "Rereferred to X" on its own, or inside a report: "Reported from Y with substitute and rereferred to X"
REFER = re.compile(r"^(?:Reported from .+? and )?(?:re)?referred to (?:Committee (?:on|for) )?(.+?)\s*(?:\(|$)", re.I)
ENDED = re.compile(r"^(Continued|Passed by indefinitely|Tabled|Left in|Failed to report|Stricken)", re.I)
BALLOT = re.compile(r"\((\d+)-Y (\d+)-N")


def rows() -> dict:
    """stage -> rows. Each row knows only the actions up to and including the one that opened the gate."""
    out = collections.defaultdict(list)
    lost: collections.Counter = collections.Counter()
    for b in load()["bills"]:
        s = b["session"]
        if s not in M.YEARS or b["bill"][:2] not in ("HB", "SB"):
            continue
        acts = b["actions"]
        if any(a[0][:4] != s for a in acts if not re.search("prefiled|referred|offered|assigned|fiscal", a[1], re.I)) or "Continued from last session" in " ".join(a[1] for a in acts[:3]):
            lost["carried over from the year before"] += 1
            continue
        home, away = b["bill"][0], "S" if b["bill"][0] == "H" else "H"
        law = any(LAW.search(a[1]) for a in acts)
        cross = next((i for i, a in enumerate(acts) if PASSED[home].search(a[1]) and not BADPASS.search(a[1])), None)
        own = sum(p == b["chief_party"] for p in b["cop_parties"])

        def row(i, ok, when, room, text=""):
            t = [BALLOT.search(a[1]) for a in acts[:i + 1]]
            t = [(int(x[1]), int(x[2])) for x in t if x]
            last = t[-1] if t else (0, 0)
            return {"session": s, "bill": b["bill"], "date": acts[i][0], "when": when, "ok": bool(ok), "room": room, "from": text, "title": b["title"], "standing": b["standing"],
                    "party": b["chief_party"], "chief": b["chief_key"], "yes": last[0], "no": last[1], "own": own, "other": len(b["cop_parties"]) - own, "twin": b["companion"],
                    "crossed": home == "H", "worst": min([y / max(1, y + n) for y, n in t] or [1.0]), "votes": len(t), "acts": acts[:i + 1]}
        if cross is None:
            continue
        out["from crossover to law"].append(row(cross, law, acts[-1][0], away))
        for i in range(cross + 1, len(acts)):
            m = REFER.match(acts[i][1])
            if not m:
                continue
            name = re.sub(r" with .*", "", m[1]).strip()
            stage = "other chamber's money committee" if re.search("Finance|Appropriations", name) else "other chamber's policy committee"
            for date, d, _ in acts[i + 1:]:
                if re.match(r"(?:Sub|House sub|Senate sub)", d, re.I) or M.PAUSE.search(d):
                    continue
                if re.match("Reported from", d, re.I) or re.match("Rereferred", d, re.I):
                    out[stage].append(row(i, True, date, f"{away} {name}"))
                    break
                if ENDED.match(d):
                    out[stage].append(row(i, False, date, f"{away} {name}"))
                    break
            else:
                lost["no committee outcome found in the other chamber"] += 1
        g = next((i for i, a in enumerate(acts) if re.search("communicated to governor", a[1], re.I)), None)
        if g is not None:
            veto = next((a[0] for a in acts if re.match("Vetoed by Governor", a[1], re.I)), None)
            rec = next((a[0] for a in acts if re.search("Governor's (?:recommendation|substitute)", a[1], re.I)), None)
            out["governor signs (not veto)"].append(row(g, veto is None, veto or acts[-1][0], "governor"))
            out["governor leaves it as passed (no veto, no change)"].append(row(g, veto is None and rec is None, veto or rec or acts[-1][0], "governor"))
    print("left out:", dict(lost))
    return out


def features(rs: list) -> np.ndarray:
    by = {(r["session"], r["bill"]): r for r in rs}
    past = collections.defaultdict(lambda: [0, 0])
    X = [None] * len(rs)
    base = np.mean([r["ok"] for r in rs if r["session"] < "2022"])
    for y in M.YEARS:
        now = [i for i, r in enumerate(rs) if r["session"] == y]
        c = dict(zip("HS", CONTROL[int(y)]), G="Republican" if "2022" <= y <= "2025" else "Democratic")   # governors Northam, Youngkin, Spanberger
        for i in now:
            r = rs[i]
            t = by.get((y, r["twin"])) if r["twin"] else None
            known = t and t["when"] <= r["date"]
            seen = [rs[j]["ok"] for j in now if rs[j]["when"] < r["date"] and rs[j]["room"] == r["room"]]
            P, Q = past[("chief", r["chief"])], past[("room", r["room"], r["standing"])]
            n = max(1, r["yes"] + r["no"])
            X[i] = [int(y) % 2 == 0, r["standing"] == "majority", c["S" if r["bill"][0] == "H" else "H"] == r["party"], c["G"] == r["party"], r["party"] == "Democratic", r["crossed"], r["yes"] / n,
                    r["no"] == 0, r["worst"], r["votes"], min(r["own"], 10), min(r["other"], 10), bool(r["twin"]), bool(known and t["ok"]), bool(known and not t["ok"]),
                    int(r["date"][5:7]) * 31 + int(r["date"][8:]), (P[0] + 3 * base) / (P[1] + 3), (Q[0] + 8 * base) / (Q[1] + 8), (sum(seen) + 10 * base) / (len(seen) + 10)]
        for i in now:
            r = rs[i]
            for k in (("chief", r["chief"]), ("room", r["room"], r["standing"])):
                past[k][0] += r["ok"]
                past[k][1] += 1
    return np.array(X, float)


def fit(A, y, B):
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler
    sc = StandardScaler().fit(A)
    lin = LogisticRegression(alpha=10.0, max_iter=3000).fit(sc.transform(A), y).predict_proba(sc.transform(B))[:, 1]
    tree = HistGradientBoostingClassifier(max_depth=3, max_iter=120, learning_rate=.05, min_samples_leaf=20, l2_regularization=5., random_state=0).fit(A, y).predict_proba(B)[:, 1]
    return (lin + tree) / 2


def main() -> None:
    for stage, rs in rows().items():
        X, o, yr = features(rs), np.array([r["ok"] for r in rs], float), np.array([r["session"] for r in rs])
        print(f"\n{stage}:", {y: f"{o[yr == y].mean():.0%} of {(yr == y).sum()}" for y in M.YEARS})
        B, P, W = (np.full(len(rs), np.nan) for _ in range(3))
        for y in M.YEARS[2:]:
            a, b = np.flatnonzero(yr < y), np.flatnonzero(yr == y)
            if o[a].min() == o[a].max():
                continue
            # session length is left out on purpose: grouping by it makes the plain rate worse year-ahead, and an easy baseline flatters
            cell = lambda i: (rs[i]["standing"], rs[i]["party"], rs[i]["crossed"])  # noqa: E731
            c = collections.defaultdict(list)
            for i in a:
                c[cell(i)].append(o[i])
            B[b] = [(sum(c[cell(i)]) + 10 * o[a].mean()) / (len(c[cell(i)]) + 10) for i in b]
            P[b] = fit(X[a], o[a], X[b])
            tr = [rs[i] for i in a]
            q = np.zeros(len(a))
            for k in range(5):
                h = np.arange(len(a)) % 5 == k
                if o[a][~h].min() == o[a][~h].max():
                    continue
                q[h] = M.words([tr[i] for i in np.flatnonzero(~h)], [tr[i] for i in np.flatnonzero(h)])
            W[b] = fit(np.c_[X[a], q], o[a], np.c_[X[b], M.words(tr, [rs[i] for i in b])])
        t = ~np.isnan(P)
        M.show("record only", B[t], P[t], o[t])
        M.show("record + title words", B[t], W[t], o[t])
        for y in M.YEARS[2:]:
            q = t & (yr == y)
            if q.any() and 0 < o[q].mean() < 1:
                M.show("   " + y, B[q], W[q], o[q])
        for lo, hi in ((0, .3), (.3, .5), (.5, .7), (.7, .85), (.85, .95), (.95, 1.01)):
            s = t & (W >= lo) & (W < hi)
            if s.sum() > 9:
                print(f"      said {lo:.0%} to {min(hi, 1):.0%}: {s.sum()} bills, {o[s].mean():.0%} did")


if __name__ == "__main__":
    main()
