#!/usr/bin/env python3
"""Do committee transcripts tell us how each PARTY votes next? Plan (written before any result) and results:
docs/testing/transcript_prediction.md, "Second study".

  python3 tools/calibration/transcript_party.py rows <rows.json of transcript_predict.py> <party_rows.json>
        add the word twin at the end to score the twin bill in the other chamber instead of the same bill
  python3 tools/calibration/transcript_party.py room <party_rows.json>      how often a party turns: the most any method could win
  python3 tools/calibration/transcript_party.py test <party_rows.json>      unlocked two thirds only

Needs scikit-learn 1.10 or newer. Research only: caption text is measured here, never shown and never saved in the repo.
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
import transcript_predict as T  # noqa: E402
from content_votes import ANTI  # noqa: E402

# Only motions whose YES stops the bill. "Failed to report" and "defeated" say how a vote came out: a yes there is FOR the
# bill, so T.STOPPED (outcomes) must never be used here (gemini_review_patterns #84).
STOPS = re.compile(ANTI.pattern + r"|incorporat", re.I)
CUT = "2026-02-10"   # the second check learns before this day and scores from it on: about half the 2026 session


def rows(src: str, out: str, twin: str = "") -> None:
    """twin="twin": the next vote is the first one, after this hearing, on the twin bill in the other chamber."""
    import committee_votes as CV
    from corpus import _party_lookup, load
    party, _ = _party_lookup()
    corpus = {(b["session"], b["bill"]): b for b in load()["bills"]}
    d = CV.load()
    tally: dict = collections.defaultdict(lambda: {"Democratic": [0, 0], "Republican": [0, 0]})
    for v in d["votes"]:
        p = party(v["name"])
        if p in ("Democratic", "Republican") and v["opt"] in ("yes", "no"):
            t = tally[(v["session"], v["vote_id"])][p]
            t[0] += v["opt"] == "yes"
            t[1] += 1
    later = collections.defaultdict(list)
    for (ses, vid), e in d["events"].items():
        m = re.match(r"^([HS]B)\s*0*(\d+)$", e.get("bill") or "")
        # a vote on a motion (waive the reading, reconsider, reject) says nothing about the side a party takes on the bill
        if not m or not e.get("date") or re.search(r"reconsider|waived|dispens|suspend|reject|amendments? agreed|block vote|constitutional", e["desc"], re.I):
            continue
        if e["n"] < 5:
            continue
        kills = bool(STOPS.search(e["desc"]))     # a yes on a motion that stops the bill is a no on the bill
        later[(ses, f"{m[1]} {int(m[2])}")].append((T.iso(e["date"]), vid, kills, e["venue"], e["chamber"], e["desc"]))
    with open(src, encoding="utf-8") as fh:
        hear = json.load(fh)
    lost: collections.Counter = collections.Counter()
    keep = []
    for r in hear:
        b = corpus[(r["session"], r["bill"])]
        own = b["chief_party"]
        opp = "Republican" if own == "Democratic" else "Democratic"
        at = (r["session"], r["bill"])
        if twin:
            r["twin"] = corpus[at].get("companion")      # corpus.py: the same title in the other chamber
            at = (r["session"], r["twin"])
        nxt = sorted(x for x in later.get(at, []) if x[0] > r["date"])
        r["next"] = None
        if not nxt:
            lost["no later recorded vote"] += 1
        else:
            date, vid, kills, venue, ch, desc = nxt[0]
            t = tally[(r["session"], vid)]
            if min(t[own][1], t[opp][1]) < 2:
                lost["under two members of a party voted next"] += 1
            else:
                sh = lambda p: t[p][0] / t[p][1]  # noqa: E731
                r["next"] = {"date": date, "venue": venue, "ch": ch, "desc": desc, "kills": kills,
                             "own": 1 - sh(own) if kills else sh(own), "opp": 1 - sh(opp) if kills else sh(opp)}
        r["own_party"] = own
        keep.append(r)
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(keep, fh)
    print(f"{len(keep)} hearings, {sum(r['next'] is not None for r in keep)} with a next vote; left out:", dict(lost))


def turned(r: dict, who: str) -> bool:
    return (r[f"{who}_yes"] > 0.5) != (r["next"][who] > 0.5)


def room(path: str) -> None:
    with open(path, encoding="utf-8") as fh:
        rs = [r for r in json.load(fh) if not r["locked"] and r["next"]]
    print(f"{len(rs)} hearings with a next vote, {len({(r['session'], r['bill']) for r in rs})} bills (unlocked)")
    for who, name in (("own", "patron's party"), ("opp", "other party")):
        t = [r for r in rs if turned(r, who)]
        print(f"  {name}: majority on the same side {1 - len(t) / len(rs):.1%}; turned {len(t)} "
              f"(yes to no {sum(r[who + '_yes'] > .5 for r in t)}, no to yes {sum(r[who + '_yes'] <= .5 for r in t)})")
        gap = np.array([abs(r[f"{who}_yes"] - r["next"][who]) for r in rs])
        print(f"      moved by a quarter of the party or more: {np.mean(gap >= .25):.1%}")
    c = collections.Counter((r["next"]["venue"], r["next"]["ch"] == r["ch"]) for r in rs)
    print("  next vote is:", {f"{v}, {'same' if s else 'other'} chamber": n for (v, s), n in c.most_common()})


# ── models: a share between 0 and 1 is learned as two weighted rows (yes with weight s, no with weight 1 - s) ──────
def _two(X, s):
    return np.vstack([X, X]), np.r_[np.ones(len(s)), np.zeros(len(s))], np.r_[s, 1 - s]


def _oof(fit, n, groups):
    out = np.zeros(n)
    for k in range(5):
        a, b = np.where(groups != k)[0], np.where(groups == k)[0]
        if len(b):
            out[b] = fit(a, b)
    return out


def _words(docs, tr, te, s):
    from scipy.sparse import vstack
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    v = TfidfVectorizer(min_df=8, max_df=0.6, ngram_range=(1, 2), sublinear_tf=True, max_features=20000)
    A = v.fit_transform([docs[i] for i in tr])
    m = LogisticRegression(alpha=1.0, max_iter=2000).fit(vstack([A, A]), np.r_[np.ones(len(tr)), np.zeros(len(tr))],
                                                         sample_weight=np.r_[s[tr], 1 - s[tr]] + 1e-6)
    return m.decision_function(v.transform([docs[i] for i in te]))


def job(a: tuple) -> np.ndarray:
    """Predicted share of `who` voting yes next, for `te`. `aside`: hearings used only to learn what partisan talk sounds like
    (no next vote needed); any on a bill in `te` are left out, so a bill never teaches about itself."""
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler
    kind, who, tr, te, aside = a
    both, n = tr + te, len(tr)
    B, _, _ = T._xy(both, "yes")
    y = np.array([r["next"][who] for r in both])
    g = np.array([T.hash_group(r) for r in tr]) % 5
    clean = lambda r: re.sub(r"\d+", " ", r["text"])  # noqa: E731
    cols = [B]
    if kind in ("sounds", "sounds+sides"):
        test_bills = {(r["session"], r["bill"]) for r in te}
        pool = tr + [r for r in aside if (r["session"], r["bill"]) not in test_bills]
        P, s = [clean(r) for r in pool + te], np.array([r["opp_yes"] for r in pool + te])
        m, pg = len(pool), np.array([T.hash_group(r) for r in pool]) % 5
        inner = _oof(lambda i, j: _words(P, i, j, s), m, pg)[:n]
        cols.append(np.r_[inner, _words(P, np.arange(m), np.arange(m, m + len(te)), s)][:, None])
    if kind in ("sides", "sounds+sides"):
        cols.append(np.array([T.sides(r) for r in both]))
    if kind == "words":
        D = [clean(r) for r in both]
        cols.append(np.r_[_oof(lambda i, j: _words(D, i, j, y), n, g), _words(D, np.arange(n), np.arange(n, len(both)), y)][:, None])
    X = np.hstack(cols)
    A, t, w = _two(X[:n], y[:n])
    sc = StandardScaler().fit(X[:n])
    lin = LogisticRegression(alpha=10.0, max_iter=3000).fit(sc.transform(A), t, sample_weight=w)
    tree = HistGradientBoostingClassifier(max_depth=3, max_iter=120, learning_rate=0.05, min_samples_leaf=25,
                                          l2_regularization=5.0, random_state=0).fit(A, t, sample_weight=w)
    return (lin.predict_proba(sc.transform(X[n:]))[:, 1] + tree.predict_proba(X[n:])[:, 1]) / 2


def report(rs, pb, pt, who, label):
    y = np.array([r["next"][who] for r in rs])
    d = T.losses(pb, y) - T.losses(pt, y)
    g = collections.defaultdict(list)
    for r, x in zip(rs, d):
        g[(r["session"], r["bill"])].append(x)
    m = np.array([np.mean(v) for v in g.values()])
    se = m.std(ddof=1) / np.sqrt(len(m))
    ok = lambda p: np.mean((p > .5) == (y > .5))  # noqa: E731
    print(f"    {label:13s} gain per bill {m.mean():+.4f}  z {m.mean() / se:+.1f}   right side {ok(pb):.1%} -> {ok(pt):.1%}   "
          f"(smallest gain that would count: {3 * se:.4f}; base loss {T.losses(pb, y).mean():.4f}; {len(m)} bills)", flush=True)


KINDS = ["sounds", "sides", "words", "sounds+sides"]


def test(path: str, which: str = "all", kinds: str = "") -> None:
    """which: all = every next vote; advance = only next votes to move the bill on (a unanimous "continued to next session" is
    a money or timing decision, not a party taking a side)."""
    from concurrent.futures import ProcessPoolExecutor
    with open(path, encoding="utf-8") as fh:
        everything = [r for r in json.load(fh) if not r["locked"]]
    rs = [r for r in everything if r["next"] and not (which == "advance" and r["next"]["kills"])]
    aside = [r for r in everything if not r["next"]]
    ks = ["base"] + (kinds.split(",") if kinds else KINDS)
    fold = np.array([T.hash_group(r) for r in rs]) // 7 % 5
    early = [r for r in rs if r["next"]["date"] < CUT]
    late = [r for r in rs if r["date"] >= CUT]
    jobs, back = [], []
    for who in ("opp", "own"):
        for k in ks:
            for f in range(5):
                jobs.append((k, who, [r for r, q in zip(rs, fold) if q != f], [r for r, q in zip(rs, fold) if q == f], aside))
                back.append((who, k, f))
            jobs.append((k, who, early, late, [r for r in aside if r["date"] < CUT]))
            back.append((who, k, "ahead"))
    got = {}
    with ProcessPoolExecutor(4) as pool:
        for key, p in zip(back, pool.map(job, jobs)):
            got[key] = p
    for who, name in (("opp", "OTHER PARTY"), ("own", "PATRON'S PARTY")):
        y = np.array([r["next"][who] for r in rs])
        print(f"\n{name}: {len(rs)} hearings; same side as this vote {np.mean([not turned(r, who) for r in rs]):.1%}; majority yes next {np.mean(y > .5):.1%}")
        pred = {}
        for k in ks:
            pred[k] = np.zeros(len(rs))
            for f in range(5):
                pred[k][fold == f] = got[(who, k, f)]
        for k in ks[1:]:
            report(rs, pred["base"], pred[k], who, k)
        print(f"   learned before {CUT} ({len(early)} hearings), scored after ({len(late)}):")
        for k in ks[1:]:
            report(late, got[(who, "base", "ahead")], got[(who, k, "ahead")], who, k)


if __name__ == "__main__":
    if len(sys.argv) < 3:
        raise SystemExit(__doc__)
    {"rows": rows, "room": room, "test": test}[sys.argv[1]](*sys.argv[2:])
