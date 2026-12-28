#!/usr/bin/env python3
"""A Pennsylvania bill has waited 30, 90, 180 or 365 days in its first committee. What is its chance now, and does anything that happened since filing help?
Results: docs/testing/pa_replication.md, "After filing". Internal research, nothing shown on the site.   python3 tools/calibration/pa/pa_fate_waiting.py
"""
from __future__ import annotations

import collections
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pa_fate_v4 as A  # noqa: E402

AGES, SPAN = (30, 90, 180, 365), 700           # days waited; a two-year session is about 700 days long


def rows(F, base) -> tuple:
    y, ses = F.out.to_numpy(), F.session.to_numpy()
    filed, day = A.days(F.intro), A.reported_on(F)
    into = filed - A.days(F.groupby("session").intro.transform("min"))
    reported = np.nan_to_num(day, nan=1e9)
    dated = ~((y == 1) & np.isnan(day))          # reported on an unknown day: cannot be placed in time
    print("left out, reported on an unknown day:", int((~dated).sum()))
    chance = np.log(np.clip(base, .005, .995) / (1 - np.clip(base, .005, .995)))
    keys = [list(zip(ses, F.body, F.cmte)), list(zip(ses, F.body, F.cmte, F.in_maj)), list(zip(ses, F.p_key)), list(zip(ses, [A.opening(t) for t in F.title]))]
    groups = []
    for k in keys:
        g = collections.defaultdict(list)
        for i, x in enumerate(k):
            g[x].append(i)
        groups.append({x: np.array(v) for x, v in g.items()})
    X, who, age = [], [], []
    for a in AGES:
        for i in np.flatnonzero(~np.isnan(base) & dated & ~np.isnan(filed)):
            now = filed[i] + a
            if reported[i] < now or into[i] + a > SPAN:
                continue
            f = [chance[i], np.log(a), (SPAN - into[i] - a) / SPAN, F.in_maj[i], F.body[i] == "S"]
            for k, g in zip(keys, groups):      # same room, same side in it, same sponsor, same law: share out by now, lately, and later-filed bills that went first
                o = g[k[i]]
                o = o[o != i]
                old, got = filed[o] < now - 30, reported[o] < now
                f += [((got & old).sum() + 3 * A.USUAL) / (old.sum() + 3), np.log1p((got & (reported[o] >= now - 60)).sum()), np.log1p((got & (filed[o] > filed[i])).sum())]
            X.append(f)
            who.append(i)
            age.append(a)
    return np.array(X, float), np.array(who), np.array(age)


def main() -> None:
    from sklearn.metrics import roc_auc_score
    F = A.V3.frame().reset_index(drop=True)
    s = sorted(F.session.unique())
    base = A.ahead(F, A.inputs(F), ["start"] + A.NEW, s[2:])
    X, i, age = rows(F, base)
    y, ses = F.out.to_numpy()[i], F.session.to_numpy()[i]
    p = {5: np.full(len(y), np.nan), X.shape[1]: np.full(len(y), np.nan)}
    for t in s[3:]:
        a, b = ses < t, ses == t
        for n in p:
            p[n][b] = A.fit(X[a][:, :n], y[a], np.array([A.DECAY ** (s.index(t) - s.index(x)) for x in ses[a]]), X[b][:, :n])
    wait, since = p.values()
    done = ~np.isnan(wait)
    for lab, q in [("all", done)] + [(t, ses == t) for t in s[3:]] + [(f"day {a}", done & (age == a)) for a in AGES]:
        u = np.unique(i[q], return_inverse=True)[1]
        m = np.bincount(u, (A.loss(wait, y) - A.loss(since, y))[q]) / np.bincount(u)
        print(f"{lab:8s} {q.sum():6d} later got out {y[q].mean():.3f}   ranking: filing day {roc_auc_score(y[q], X[q, 0]):.3f}, + waiting time {roc_auc_score(y[q], wait[q]):.3f}, "
              f"+ what happened since {roc_auc_score(y[q], since[q]):.3f} (z {m.mean() / (m.std(ddof=1) / len(m) ** .5):+.1f})")
    for a in AGES:
        q = done & (age == a)
        print(f"day {a}, said, happened, bills:", [(round(float(wait[z].mean()), 2), round(float(y[z].mean()), 2), int(z.sum())) for lo, hi in ((0, .05), (.05, .15), (.15, .3), (.3, .5), (.5, 1.01)) for z in [q & (wait >= lo) & (wait < hi)] if z.any()])


if __name__ == "__main__":
    main()
