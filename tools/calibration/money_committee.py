#!/usr/bin/env python3
"""After a policy committee approves a bill, does the money committee report it or shelve it?
Plan and results: docs/testing/money_committee.md. Internal research: it reads action wording, so nothing here is shown on the site.

  python3 tools/calibration/money_committee.py            year-ahead scores, 2022 to 2026
  python3 tools/calibration/money_committee.py freeze     lock the forecast for the 2027 session (refuses to overwrite)
  python3 tools/calibration/money_committee.py score2027  after the session, once corpus.py holds 2027 (add it to YEARS, a change
                                                          the freeze allows for: it pins the parts in pinned(), not the whole file)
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
from corpus import load  # noqa: E402

MONEY = {"Finance and Appropriations": "Senate Finance", "Appropriations": "House Appropriations", "Finance": "House Finance"}
SENT = re.compile(r"referred to (?:Committee on )?(Finance and Appropriations|Appropriations|Finance)\b", re.I)
TALLY = re.compile(r"\((\d+)-Y (\d+)-N")
# not an ending: in 2021 bills were "Continued to 2021 Sp. Sess. 1" and went on a week later
PAUSE = re.compile(r"reconsider|assigned|agenda|continued to .{0,5}sp\w*\.? sess", re.I)
YEARS = ["2020", "2021", "2022", "2023", "2024", "2025", "2026"]


def outcome(acts: list, name: str) -> tuple:
    """(True reported / False shelved / None still unknown, date, what) from the actions after the bill was sent there."""
    here = re.compile(rf"\b(?:in|from)(?: Committee)?(?: on)? {name}(?! and Appropriations)\b", re.I)
    for date, desc, _ in acts:
        if not here.search(desc) or re.match(r"(?:Sub|House sub|Senate sub)", desc, re.I) or PAUSE.search(desc):
            continue
        if re.match("Reported", desc, re.I):
            return True, date, "reported"
        if re.match("Failed to report", desc, re.I):
            return False, date, "failed to report"
        for w in ("Continued", "Passed by indefinitely", "Tabled", "Left in", "Stricken", "Incorporated"):
            if re.match(w, desc, re.I):
                return False, date, w.lower()
    return None, None, ""


def rows() -> list:
    out, lost = [], collections.Counter()
    for b in load()["bills"]:
        if b["session"] not in YEARS or b["bill"][:2] not in ("HB", "SB"):
            continue
        acts, approved = b["actions"], None
        for i, (date, desc, _) in enumerate(acts):
            if re.match("Continued from last session", desc, re.I):
                approved = None
                break
            if re.match("Reported from", desc, re.I) and not re.match(r"Reported from (?:Finance|Appropriations)", desc, re.I):
                t = TALLY.search(desc)
                approved = (date, desc, t and (int(t[1]), int(t[2])))
            m = SENT.search(desc)
            if m and approved and date[:4] != b["session"]:
                lost[(b["session"], "last year's actions on a carried bill")] += 1     # Open States repeats them in the next session's file
                break
            if m and approved:
                name = {k.lower(): k for k in MONEY}[m[1].lower()]
                ok, when, what = outcome(acts[i + 1:], name)
                if ok is None:
                    lost[(b["session"], "no outcome found")] += 1
                elif what in ("stricken", "incorporated"):
                    lost[(b["session"], what)] += 1
                else:
                    y, n = approved[2] or (0, 0)
                    own = [p for p in b["cop_parties"] if p == b["chief_party"]]
                    out.append({"session": b["session"], "bill": b["bill"], "date": date, "room": MONEY[name], "ok": ok, "when": when, "what": what,
                                "title": b["title"], "standing": b["standing"], "chief": b["chief_key"], "party": b["chief_party"], "yes": y, "no": n,
                                "own": len(own), "other": len(b["cop_parties"]) - len(own), "twin": b["companion"], "acts": acts[:i + 1],
                                "crossed": (b["bill"][0] == "H") == (MONEY[name] == "Senate Finance"), "from": approved[1].split("(")[0]})
                break
    print("left out:", dict(lost))
    return out


def build(rs: list) -> None:
    by = {(r["session"], r["bill"]): r for r in rs}
    with_cost = {}
    import fiscal_effect as FE
    for y in ("2025", "2026"):
        with open(os.path.join(FE.FIS, f"{y}.json"), encoding="utf-8") as fh:
            f = json.load(fh)
        dates = FE.statement_dates(y)
        for r in rs:
            if r["session"] == y:
                d = dates.get(r["bill"])
                with_cost[(y, r["bill"])] = f.get(r["bill"].replace(" ", "")) or f.get(r["bill"]) if d and d <= r["date"] else None
    past = collections.defaultdict(lambda: [0, 0])
    for y in YEARS:
        now = [r for r in rs if r["session"] == y]
        first = min(r["date"] for r in now)
        for r in now:
            c, p = past[("chief", r["chief"])], past[("room", r["room"], r["from"].replace(" with substitute", "").replace(" with amendments", "").strip())]
            r["chief_rate"], r["from_rate"] = (c[0] + 3 * .7) / (c[1] + 3), (p[0] + 5 * .7) / (p[1] + 5)
            t = by.get((y, r["twin"])) if r["twin"] else None
            known = t and t["when"] and t["when"] < r["date"]      # a same-day action may have come after (gemini_review_patterns #88)
            r["twin_ok"], r["twin_shelved"] = float(bool(known and t["ok"])), float(bool(known and not t["ok"]))
            r["has_twin"] = float(bool(r["twin"]))
            import datetime as dt
            r["day"] = (dt.date.fromisoformat(r["date"]) - dt.date.fromisoformat(first)).days
            s = with_cost.get((y, r["bill"]))
            r["cost"] = None if not s or "parse_error" in s else max(s.get("gf_cost_max", 0), s.get("ngf_cost_max", 0), s.get("summary_amount_max", 0))
            r["cost_known"] = float(r["cost"] is not None)
            r["amend"] = float(bool(s and s.get("budget_amendment")))
            r["free"] = float(bool(s and s.get("no_impact") and not r["cost"]))
        for r in now:
            for k in (("chief", r["chief"]), ("room", r["room"], r["from"].replace(" with substitute", "").replace(" with amendments", "").strip())):
                past[k][0] += r["ok"]
                past[k][1] += 1


def progress(rs: list) -> np.ndarray:
    """What had already happened by the day the bill was sent on: this committee's record so far this session, and the twin bill's."""
    acts = {(b["session"], b["bill"]): b["actions"] for b in load()["bills"]}
    a = {k: np.array([r[k] for r in rs]) for k in ("when", "session", "room", "date")}
    ok = np.array([r["ok"] for r in rs], float)
    out = []
    for r in rs:
        same = (a["session"] == r["session"]) & (a["room"] == r["room"])
        seen = same & (a["when"] < r["date"])
        past = [d for t, d, _ in acts.get((r["session"], r["twin"]), []) if t < r["date"]] if r["twin"] else []
        out.append([(ok[seen].sum() + 20 * .75) / (seen.sum() + 20), (same & (a["date"] <= r["date"]) & (a["when"] >= r["date"])).sum(), seen.sum()]
                   + [any(re.search(w, p, re.I) for p in past) for w in
                      ("reported from", "passed (?:house|senate)|third time and passed", "indefinitely|tabl|continued to|left in", "finance|appropriations")])
    return np.array(out, float)


def X(rs: list, cost: bool) -> np.ndarray:
    v = []
    for r in rs:
        n = max(1, r["yes"] + r["no"])
        row = [r["room"] == "Senate Finance", r["room"] == "House Appropriations", int(r["session"]) % 2 == 0, r["standing"] == "majority", r["crossed"],
               r["yes"] / n, r["no"] == 0, min(r["own"], 10), min(r["other"], 10), r["has_twin"], r["twin_ok"], r["twin_shelved"], r["day"],
               r["chief_rate"], r["from_rate"], "substitute" in r["from"], "amend" in r["from"]]
        if cost:
            row += [r["cost_known"], np.log10(1 + (r["cost"] or 0)), r["amend"], r["free"]]
        v.append([float(x) for x in row])
    return np.array(v)


def cell(r):
    """The toughest plain rate of five tried. Grouping by session length as well made it worse year-ahead (gemini_review_patterns #87)."""
    return (r["room"], r["standing"], r["has_twin"])


def baseline(tr, te):
    all_ok = np.mean([r["ok"] for r in tr])
    c = collections.defaultdict(list)
    for r in tr:
        c[cell(r)].append(r["ok"])
    return np.array([(sum(c[cell(r)]) + 10 * all_ok) / (len(c[cell(r)]) + 10) for r in te])


def words(tr, te):
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    v = TfidfVectorizer(min_df=4, ngram_range=(1, 2), sublinear_tf=True)
    A = v.fit_transform([r["title"] for r in tr])
    return LogisticRegression(alpha=1.0, max_iter=2000).fit(A, [r["ok"] for r in tr]).decision_function(v.transform([r["title"] for r in te]))


def fit(tr, te, cost=False, title=False, extra=None):
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler
    A, B = X(tr, cost), X(te, cost)
    y = np.array([r["ok"] for r in tr])
    if title:
        g = np.arange(len(tr)) % 5
        o = np.zeros(len(tr))
        for k in range(5):
            o[g == k] = words([r for r, q in zip(tr, g) if q != k], [r for r, q in zip(tr, g) if q == k])
        A, B = np.c_[A, o], np.c_[B, words(tr, te)]
    if extra:
        A, B = np.c_[A, extra[0]], np.c_[B, extra[1]]
    sc = StandardScaler().fit(A)
    lin = LogisticRegression(alpha=10.0, max_iter=3000).fit(sc.transform(A), y)
    tree = HistGradientBoostingClassifier(max_depth=3, max_iter=120, learning_rate=.05, min_samples_leaf=20, l2_regularization=5., random_state=0).fit(A, y)
    return (lin.predict_proba(sc.transform(B))[:, 1] + tree.predict_proba(B)[:, 1]) / 2


def loss(p, y):
    p = np.clip(p, .01, .99)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def show(name, pb, pt, y):
    from sklearn.metrics import roc_auc_score
    d = loss(pb, y) - loss(pt, y)
    print(f"   {name:26s} gain {d.mean():+.4f} z {d.mean() / (d.std(ddof=1) / len(d) ** .5):+5.1f}  ranks right {roc_auc_score(y, pb):.3f} -> {roc_auc_score(y, pt):.3f}")


def main() -> None:
    rs = rows()
    build(rs)
    for room in sorted(set(MONEY.values())):
        print(room, {y: f"{np.mean([not r['ok'] for r in rs if r['session'] == y and r['room'] == room] or [0]):.0%} of {sum(r['session'] == y and r['room'] == room for r in rs)} shelved" for y in YEARS})
    print("how:", collections.Counter(r["what"] for r in rs).most_common())
    pool = collections.defaultdict(list)
    E, yr = progress(rs), np.array([r["session"] for r in rs])
    for y in YEARS[2:]:
        tr, te = [r for r in rs if r["session"] < y], [r for r in rs if r["session"] == y]
        o, b = np.array([r["ok"] for r in te], float), baseline(tr, te)
        print(f"{y}: learned from {len(tr)}, scored on {len(te)}")
        for name, kw in (("record only", {}), ("record + title words", {"title": True}), ("those + progress so far", {"title": True, "extra": (E[yr < y], E[yr == y])})):
            p = fit(tr, te, **kw)
            show(name, b, p, o)
            pool[name].append((b, p, o))
        for room in ("Senate Finance", "House Appropriations"):
            q = np.array([r["room"] == room for r in te])
            pool["   " + room].append((b[q], p[q], o[q]))
    print("all five years together")
    for name, v in pool.items():
        b, p, o = (np.concatenate([q[i] for q in v]) for i in range(3))
        show(name, b, p, o)
        for lo, hi in ((0, .3), (.3, .5), (.5, .7), (.7, .85), (.85, 1.01)):
            s = (p >= lo) & (p < hi)
            if s.sum():
                print(f"      said {lo:.0%} to {min(hi, 1):.0%} reported: {s.sum()} bills, {o[s].mean():.0%} were")
    tr, te = [r for r in rs if r["session"] == "2025"], [r for r in rs if r["session"] == "2026"]
    for a, c in ((tr, te), (te, tr)):
        o = np.array([r["ok"] for r in c], float)
        print(f"cost estimate, learned {a[0]['session']} scored {c[0]['session']} ({np.mean([r['cost_known'] for r in c]):.0%} had one)")
        show("adding cost", fit(a, c), fit(a, c, cost=True), o)


FROZEN = os.path.join(HERE, "frozen", "prereg_2027_money_committee.json")


def pinned() -> dict:
    """sha256 of everything that decides a forecast or an outcome."""
    parts = (outcome, rows, build, progress, X, words, fit, baseline, cell, loss)
    return {f.__name__: hashlib.sha256(inspect.getsource(f).encode()).hexdigest() for f in parts} | {
        "PATTERNS": hashlib.sha256("|".join((SENT.pattern, TALLY.pattern, PAUSE.pattern, str(MONEY))).encode()).hexdigest()}


def freeze() -> None:
    if os.path.exists(FROZEN):
        raise SystemExit("stopped: already frozen, and a frozen forecast is never rewritten")
    with open(FROZEN, "w", encoding="utf-8") as fh:
        json.dump({"frozen_on": "2026-12-26", "rule": "learn 2020 to 2026, score every 2027 bill a policy committee sends to a money committee",
                   "arm": "those + progress so far", "against": "baseline()", "pass": "z of 3 or more over all such bills, House and Senate together",
                   "expected_from_2022_2026": {"gain": 0.053, "z": 8.1, "ranks_right": 0.745}, "code_sha256": pinned()}, fh, indent=1)
        fh.write("\n")


def score2027() -> None:
    with open(FROZEN, encoding="utf-8") as fh:
        want = json.load(fh)["code_sha256"]
    moved = [k for k, v in pinned().items() if want.get(k) != v]
    if moved or "2027" not in YEARS:
        raise SystemExit(f"stopped: changed since the freeze: {moved}; 2027 in YEARS: {'2027' in YEARS}")
    rs = rows()
    build(rs)
    E, yr = progress(rs), np.array([r["session"] for r in rs])
    tr, te = [r for r in rs if r["session"] < "2027"], [r for r in rs if r["session"] == "2027"]
    show("2027", baseline(tr, te), fit(tr, te, title=True, extra=(E[yr < "2027"], E[yr == "2027"])), np.array([r["ok"] for r in te], float))


if __name__ == "__main__":
    {"": main, "freeze": freeze, "score2027": score2027}[sys.argv[1] if len(sys.argv) > 1 else ""]()
