#!/usr/bin/env python3
"""Pennsylvania bill fate, round 4: will a bill get out of its first committee, asked the day it is filed?
Results: docs/testing/pa_replication.md, "Bill fate, round 4". Internal research, nothing shown on the site.

Why a new round: the state's export carries each bill's LATEST title. A committee that reports a bill "as amended" usually lengthens the title, so anything
matched on the whole title can see the answer. Round 2 and 3's "tried before" matched whole titles. Here every use of a title keeps only its opening words (the
law and chapter it amends), which stay the same (`opening`), and the round 3 inputs are kept as a labelled contrast.

New inputs, all known on the filing day:
  same law before   what became of bills on the same law and chapter in earlier sessions: this sponsor's, this room's, this side's, this sponsor's in this room
  this session      share of earlier-filed bills already reported: this room, this side in this room, this sponsor, this side in this chamber
  last session      the same shares for last session alone; whether the chamber changed hands since
  alike bills       the 15 most alike earlier bills by opening words, by side, by room, and among this session's bills so far
Recent sessions weigh more (0.8 per session back).

  python3 tools/calibration/pa/pa_fate_v4.py             scores six sessions, 2015-16 to 2025-26, each learned from earlier ones only
  python3 tools/calibration/pa/pa_fate_v4.py freeze      lock it for the 2027-28 session (refuses to overwrite)
  python3 tools/calibration/pa/pa_fate_v4.py score2027   once pa_corpus.SESSIONS holds 2027_0
Needs scikit-learn and the Open States files named in tools/historical_cache/pa/openstates/sessions/MANIFEST.json (committee seats).
"""
from __future__ import annotations

import collections
import hashlib
import inspect
import json
import os
import re
import sys
import warnings

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import pa_fate_v3 as V3  # noqa: E402

FROZEN = os.path.join(HERE, "..", "frozen", "prereg_2027_pa_fate.json")
RESULTS = os.path.join(HERE, "results_fate_v4.json")
SCORED = ("2015_0", "2017_0", "2019_0", "2021_0", "2023_0", "2025_0")
USUAL = .27                 # share of all bills since 2009 that get out; only a starting point that real counts pull away from
DECAY = .8
CUT = re.compile(r",? (?:further |making |prohibiting|imposing|establishing|repealing|providing|requiring|authorizing|regulating)", re.I)
PLAIN = re.compile(r"an act amending|of the pennsylvania consolidated statutes|act of [a-z]+ \d+, \d{4} \(p\.l\.[^)]*\)|further providing for|known as", re.I)


def opening(title: str) -> str:
    """The law and chapter an amending bill names, or a new act's first words. Later amendments add to the end, not here."""
    t = title if isinstance(title, str) else ""
    if re.match(r"an act amending", t, re.I):
        return CUT.split(t, maxsplit=1)[0]
    return " ".join(re.split(r"[;,]", t)[0].split()[:14])


def reported_on(F) -> np.ndarray:
    """Day the first committee reported it. A reported bill whose date or room does not line up stays unknown, so it is never counted as reported early."""
    day = []
    for acts, room, body, out in zip(F.actions, F.cmte, F.body, F.out):
        d = [a[0] for a in acts if a[3] == "reported" and a[1] == body and a[4] == room and a[0]] if out else []
        day.append(min(d) if d else None)
    return days(pd.to_datetime(pd.Series(day, index=F.index)))


def days(s) -> np.ndarray:
    return (s - pd.Timestamp("2009-01-01")).dt.days.to_numpy(float)


def this_session(F, filed, reported, key, before, a, wait=60) -> np.ndarray:
    """Of bills with the same key filed at least `wait` days ago this session, the share already reported today."""
    groups = collections.defaultdict(list)
    for i, k in enumerate(zip(F.session, *[F[c] for c in key])):
        groups[k].append(i)
    out = np.zeros((len(F), 4))
    for g in groups.values():
        g = np.array(g)
        d, r = filed[g], np.nan_to_num(reported[g], nan=1e9)
        for i in g:
            if not np.isnan(filed[i]):
                old, got = d <= filed[i] - wait, r < filed[i]
                out[i] = (got & old).sum(), old.sum(), (got & (r >= filed[i] - 60)).sum(), 0
    return np.c_[(out[:, 0] + a * before) / (out[:, 1] + a), out[:, 0], np.log1p(out[:, 1]), np.log1p(out[:, 2])]


def last_session(F, key) -> np.ndarray:
    s = sorted(F.session.unique())
    before = dict(zip(s[1:], s))
    t = F.groupby(["session"] + key).out.agg(["sum", "size"]).reindex(pd.MultiIndex.from_arrays([F.session.map(before)] + [F[k] for k in key])).fillna(0)
    return np.c_[(t["sum"] + 4 * USUAL) / (t["size"] + 4), np.log1p(t["size"])]


def changed_hands(F) -> np.ndarray:
    s = sorted(F.session.unique())
    before, runs = dict(zip(s[1:], s)), F.groupby(["session", "body"]).majority.first()
    x = np.array([float(a in before and runs[(a, b)] != runs[(before[a], b)]) for a, b in zip(F.session, F.body)])
    return np.c_[x, x * F.in_maj]


def same_law(F, words) -> np.ndarray:
    key = [re.sub(r"\W+", " ", w.lower()).strip() for w in words]
    seen, out = collections.defaultdict(lambda: [0, 0]), np.zeros((len(F), 8))
    ks = [(("sponsor", p, k), ("room", b, c, m, k), ("side", m, k), ("sponsor in room", p, c, k)) for p, b, c, m, k in zip(F.p_key, F.body, F.cmte, F.in_maj, key)]
    y, ses = F.out.to_numpy(), F.session.to_numpy()
    for s in sorted(set(ses)):
        now = np.flatnonzero(ses == s)
        for i in now:
            for j, k in enumerate(ks[i]):
                got, n = seen[k]
                out[i, 2 * j:2 * j + 2] = (got + 2 * USUAL) / (n + 2), np.log1p(n)
        for i in now:                                     # a session teaches only once it is over
            for k in ks[i]:
                seen[k][0] += y[i]
                seen[k][1] += 1
    return out


def alike(F, words, filed, reported, k=15) -> np.ndarray:
    from sklearn.feature_extraction.text import TfidfVectorizer
    text = [PLAIN.sub(" ", w).lower() for w in words]
    s = sorted(F.session.unique())
    at, y, side, room, r = F.session.map(s.index).to_numpy(), F.out.to_numpy(), F.in_maj.to_numpy(), (F.body + F.cmte).to_numpy(), np.nan_to_num(reported, nan=1e9)
    out = np.zeros((len(F), 6))
    for t in range(1, len(s)):
        V = TfidfVectorizer(min_df=2, ngram_range=(1, 2), sublinear_tf=True, stop_words="english").fit([text[i] for i in np.flatnonzero(at < t)]).transform(text)
        pool = np.flatnonzero((at <= t) & (at >= t - 4))
        M, mine, past = V[pool].T.tocsr(), np.flatnonzero(at == t), at[pool] < t
        for c in range(0, len(mine), 400):
            b = mine[c:c + 400]
            near = (V[b] @ M).toarray()
            for w0, i in zip(near, b):
                for z, (q, v) in enumerate(((past & (side[pool] == side[i]), y[pool]), (past & (room[pool] == room[i]), y[pool]),
                                            (~past & (filed[pool] < filed[i] - 45), (r[pool] < filed[i]).astype(float)))):
                    w = w0 * q
                    top = np.argpartition(-w, k)[:k]
                    out[i, 2 * z:2 * z + 2] = ((w[top] ** 2) @ v[top] + .15 * USUAL) / ((w[top] ** 2).sum() + .15), w[top].max()
    return out


def inputs(F) -> dict:
    X, _ = V3.features(F)
    seats = V3.seats(F, V3.committee_ballots(F)[0])
    for k in ("seat_before", "seat_before_known", "seat_prior", "seat_prior_known"):
        X[k] = seats[k]
    whole = [c for c in X if c.startswith("tried_")] + ["twin_before", "locality"]        # these read the whole title, so they can see an amendment
    words, filed, reported = [opening(t) for t in F.title], days(F.intro), reported_on(F)
    print(f"reported bills {int(F.out.sum())}, of which with a usable date {int((~np.isnan(reported)).sum())}")
    room, own, flat = X.room_record.to_numpy(), X.carrier_record.to_numpy(), np.full(len(F), USUAL)
    return {"round 3": X.to_numpy(float), "start": X.drop(columns=whole).to_numpy(float), "same law before": same_law(F, words),
            "this session": np.hstack([this_session(F, filed, reported, *a) for a in ((["body", "cmte", "in_maj"], room, 8), (["body", "cmte"], room, 8), (["p_key"], own, 4), (["body", "in_maj"], flat, 8))]),
            "last session": np.hstack([last_session(F, ["body", "cmte", "in_maj"]), last_session(F, ["p_key"]), changed_hands(F)]), "alike bills": alike(F, words, filed, reported)}


NEW = ["same law before", "this session", "last session", "alike bills"]


def fit(Z, y, w, B) -> np.ndarray:
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler
    sc = StandardScaler().fit(Z)
    a = LogisticRegression(max_iter=4000).fit(sc.transform(Z), y, sample_weight=w).predict_proba(sc.transform(B))[:, 1]
    t = HistGradientBoostingClassifier(max_iter=200, learning_rate=.04, max_leaf_nodes=15, min_samples_leaf=40, l2_regularization=5., random_state=0)
    return (a + t.fit(Z, y, sample_weight=w).predict_proba(B)[:, 1]) / 2


def ahead(F, G, names, scored=SCORED) -> np.ndarray:
    s = sorted(F.session.unique())
    ses, y, Z, out = F.session.to_numpy(), F.out.to_numpy(), np.hstack([G[n] for n in names]), np.full(len(F), np.nan)
    for t in scored:
        a, b = ses < t, ses == t
        out[b] = fit(Z[a], y[a], np.array([DECAY ** (s.index(t) - s.index(x)) for x in ses[a]]), Z[b])
    return out


def round3(F, G, scored=SCORED) -> np.ndarray:
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.linear_model import LogisticRegression
    ses, y, X, out = F.session.to_numpy(), F.out.to_numpy(), G["round 3"], np.full(len(F), np.nan)
    for t in scored:
        a, b = ses < t, ses == t
        g = HistGradientBoostingClassifier(max_iter=400, learning_rate=0.05, max_leaf_nodes=31, l2_regularization=1.0, random_state=0).fit(X[a], y[a])
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            out[b] = (LogisticRegression(max_iter=4000).fit(X[a], y[a]).predict_proba(X[b])[:, 1] + g.predict_proba(X[b])[:, 1]) / 2
    return out


def loss(p, y):
    p = np.clip(p, 1e-4, 1 - 1e-4)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def gain(F, a, b, q) -> tuple:
    """Gain in log loss of b over a, one value per title and session (bills filed many times under one title are not separate guesses)."""
    y = F.out.to_numpy()
    u = np.unique((F.session + F.tkey)[q], return_inverse=True)[1]
    m = np.bincount(u, (loss(a, y) - loss(b, y))[q]) / np.bincount(u)
    return round(float(m.mean()), 4), round(float(m.mean() / (m.std(ddof=1) / len(m) ** .5)), 1)


def show(F, got, ref, q, scored=SCORED) -> dict:
    from sklearn.metrics import roc_auc_score
    y, ses, out = F.out.to_numpy(), F.session.to_numpy(), {}
    for k, p in got.items():
        by = {t[:4]: {"auc": round(roc_auc_score(y[c], p[c]), 3), "z": gain(F, got[ref], p, c)[1] if k != ref else 0} for t in scored for c in [q & (ses == t)]}
        out[k] = {"pooled_gain_z": gain(F, got[ref], p, q) if k != ref else (0, 0), "by_session": by}
        print(f"  {k:34s} pooled gain {out[k]['pooled_gain_z'][0]:+.4f} z {out[k]['pooled_gain_z'][1]:+5.1f}   " + "  ".join(f"{t} {v['auc']:.3f} (z {v['z']:+.1f})" for t, v in by.items()))
    return out


def main() -> None:
    F = V3.frame().reset_index(drop=True)
    G, ses, y = inputs(F), F.session.to_numpy(), F.out.to_numpy()
    amended = np.array([any("amend" in str(a[2]).lower() for a in acts) for acts in F.actions])
    size, short = F.title.fillna("").str.len(), np.array([len(opening(t)) for t in F.title])
    groups = {"not reported": y == 0, "reported, never amended": (y == 1) & ~amended, "reported, amended": (y == 1) & amended}
    trap = {k: {"bills": int(q.sum()), "whole title": round(float(size[q].mean())), "opening words": round(float(short[q].mean()))} for k, q in groups.items()}
    print("average title length:", trap)
    got = {"start": ahead(F, G, ["start"])} | {f"+ {n}": ahead(F, G, ["start", n]) for n in NEW} | {"all": ahead(F, G, ["start"] + NEW)}
    got |= {f"all but {n}": ahead(F, G, ["start"] + [m for m in NEW if m != n]) for n in NEW} | {"round 3 (sees changed titles)": round3(F, G)}
    q = np.isin(ses, SCORED)
    res = {"title_length": trap}
    for lab, keep, ref in (("every bill, against the start", q, "start"), ("every bill, against all", q, "all"), ("never-amended bills only, against the start", q & ~amended, "start"),
                           ("every bill, against round 3", q, "round 3 (sees changed titles)")):
        print(lab)
        res[lab] = show(F, got, ref, keep)
    for t in SCORED[-2:]:
        c, p = ses == t, got["all"]
        rank = np.argsort(-p[c])
        bins = [(round(float(p[z].mean()), 2), round(float(y[z].mean()), 2), int(z.sum())) for lo, hi in ((0, .1), (.1, .2), (.2, .35), (.35, .5), (.5, .7), (.7, 1.01)) for z in [c & (p >= lo) & (p < hi)] if z.any()]
        res[f"{t} said, happened, bills"] = bins
        res[f"{t} got out: likeliest tenth, unlikeliest half"] = [round(float(y[c][rank[:c.sum() // 10]].mean()), 3), round(float(y[c][rank[c.sum() // 2:]].mean()), 3)]
        print(t, bins, res[f"{t} got out: likeliest tenth, unlikeliest half"])
    with open(RESULTS, "w", encoding="utf-8") as fh:
        json.dump(res, fh, indent=1)
        fh.write("\n")


def pinned() -> dict:
    mine = (opening, reported_on, days, this_session, last_session, changed_hands, same_law, alike, inputs, fit, ahead, loss, gain)
    return {f.__name__: hashlib.sha256(inspect.getsource(f).encode()).hexdigest() for f in mine + (V3.features, V3.seats, V3.committee_ballots, V3.frame)} | {
        "SETTINGS": hashlib.sha256(repr((USUAL, DECAY, NEW, CUT.pattern, PLAIN.pattern)).encode()).hexdigest()}


def freeze() -> None:
    if os.path.exists(FROZEN):
        raise SystemExit("stopped: already frozen, and a frozen forecast is never rewritten")
    with open(FROZEN, "w", encoding="utf-8") as fh:
        json.dump({"frozen_on": "2026-12-28", "rule": "learn every session to 2025-26, score every 2027-28 House and Senate bill on what was known the day it was filed, once the session is over",
                   "pass": "z of 3 or more over 'start' (the same model without the four new inputs), one value per title", "code_sha256": pinned()}, fh, indent=1)
        fh.write("\n")


def score2027() -> None:
    with open(FROZEN, encoding="utf-8") as fh:
        want = json.load(fh)["code_sha256"]
    moved = [k for k, v in pinned().items() if want.get(k) != v]
    if moved:
        raise SystemExit(f"stopped: changed since the freeze: {moved}")
    if "2027_0" not in V3.pa_batch3.frame.__globals__["SESSIONS"]:
        raise SystemExit("stopped: no 2027-28 bills to score yet")
    F = V3.frame().reset_index(drop=True)
    G = inputs(F)
    t = ("2027_0",)
    show(F, {"start": ahead(F, G, ["start"], t), "all": ahead(F, G, ["start"] + NEW, t)}, "start", (F.session == t[0]).to_numpy(), t)


if __name__ == "__main__":
    {"freeze": freeze, "score2027": score2027}[sys.argv[1]]() if sys.argv[1:] in (["freeze"], ["score2027"]) else main()
