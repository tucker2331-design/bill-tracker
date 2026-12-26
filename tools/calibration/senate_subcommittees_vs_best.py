#!/usr/bin/env python3
"""Does hearing the Senate Finance subcommittee's recommendation beat the locked money-committee forecast? Results: docs/testing/committee_behaviour.md. Internal research.

  python3 tools/calibration/senate_subcommittees_vs_best.py CAPTION_DIR IA_ROWS.json

The forecast learns from 2022 to 2025 and is made for 2026. The recommendation is added on top by a five-way split of the 2026 bills."""
from __future__ import annotations

import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import money_committee as M  # noqa: E402
import senate_subcommittees as Z  # noqa: E402


def refit(Xs: np.ndarray, y: np.ndarray) -> np.ndarray:
    from sklearn.linear_model import LogisticRegression
    out = np.zeros(len(y))
    for seed in range(10):
        fold = np.random.default_rng(seed).permutation(len(y)) % 5
        for k in range(5):
            a, b = fold != k, fold == k
            one = len(np.unique(y[a])) < 2
            out[b] += (y[a].mean() if one else LogisticRegression(max_iter=2000).fit(Xs[a], y[a]).predict_proba(Xs[b])[:, 1]) / 10
    return np.clip(out, .01, .99)


def main(cap_dir: str, ia_rows: str) -> None:
    said = {(r["session"], r["bill"]): r for r in Z.heard(cap_dir, ia_rows) if r["parent"] == "Finance and Appropriations"}
    rs = M.rows()
    M.build(rs)
    E, yr = M.progress(rs), np.array([r["session"] for r in rs])
    tr, te = [r for r in rs if r["session"] < "2026"], [r for r in rs if r["session"] == "2026"]
    p = M.fit(tr, te, title=True, extra=(E[yr < "2026"], E[yr == "2026"]))
    use = [(q, r, said[(r["session"], r["bill"])]) for q, r in zip(p, te) if (r["session"], r["bill"]) in said and r["room"] == "Senate Finance"]
    print(len(use), "of", len(said), "bills heard by a Senate Finance subcommittee also have the locked forecast")
    for name, keep in (("all", lambda s: True), ("committee met on a later day", lambda s: s["wait"] >= 1)):
        v = [u for u in use if keep(u[2])]
        y = np.array([bool(r["ok"]) for _, r, _ in v], int)
        base = np.clip([q for q, _, _ in v], .01, .99)
        logit = np.log(base / (1 - base))
        Xs = np.column_stack([logit] + [[float(s["said"] == k) for _, _, s in v] for k in ("report", "put off", "stop", "later")])
        tuned, out = refit(Xs[:, :1], y), refit(Xs, y)       # the same fit with and without the recommendation, so re-tuning alone earns nothing
        loss = lambda q: -np.log(np.where(y == 1, q, 1 - q))  # noqa: E731
        d = loss(tuned) - loss(out)
        print(f"{name}: {len(v)} bills, {y.mean():.0%} reported")
        for lab, q in (("locked forecast", base), ("locked forecast, re-tuned on 2026", tuned), ("with the recommendation", out)):
            sure = (q >= .81) | (q <= .19)
            print(f"   {lab}: right side {np.mean((q > .5) == y):.1%}, loss {loss(q).mean():.3f}, sure on {sure.sum()}, right on {np.sum(((q > .5) == y) & sure)}")
        print(f"   gain per bill over the re-tuned forecast {d.mean():+.3f}, z {d.mean() / (d.std(ddof=1) / len(d) ** .5):+.1f}")


if __name__ == "__main__":
    main(*sys.argv[1:])
