#!/usr/bin/env python3
"""Let the Virginia first-vote forecast learn from its own surprises. A layer on top of the locked arm C, which it does not change.

What the misses of 2021 to 2026 have in common (docs/testing/first_vote.md, "What our misses share"): nothing lasting about a
member, room or sponsor, but inside one session a surprise on one bill is followed by the same kind of surprise on the
sponsor's other bills, in the same room, and on bills with alike titles, and the last of these carries over to later sessions.

How it works. A surprise is how far one party's votes in one room on one bill landed from the forecast. Each forecast is moved by the
surprises already seen, weighted by how much the two bills have in common (a Gaussian process on the log-odds scale). Only votes
from EARLIER DAYS are ever used: today's meetings never inform each other.

  * Assumption: every vote is public by the next morning. LAG_DAYS reruns it with votes known later. If Virginia publishes more
    slowly the gain shrinks; it cannot turn into a leak, because the day a vote was cast decides what may be used.
  * Assumption: the title is the one the bill was filed with. Open States keeps the latest. In 2022 and 2024,
    the years whose filed titles we hold for every bill, filed titles gained as much. `half` uses only the subject, before the semicolon.
  * Titles are words, so this is internal research and nothing from it goes on a site (Standard 3).

  blocks = session_memory.blocks(votes, bills)      # votes: (session, bill, who, party, date, room, p, y or None)
  new_p  = session_memory.adjust(votes, blocks, shift(blocks, target_session))
"""
from __future__ import annotations

import collections
import datetime
import math
import re

import numpy as np
from scipy.linalg import cholesky, solve_triangular

# Chosen on 2022 and 2024. This session: (weight, share that carries to the other party's votes)
KEYS = {"chamber": (.03, 0.), "subcommittee": (.03, 0.), "sponsor": (.1, 0.), "sponsor in room": (.2, 0.)}
TITLE = (.6, .5)                     # alike titles, this session and earlier ones
ALIKE = .3                           # an earlier session's bill is worth keeping when its title is at least this alike
SURE = .004                          # forecasts are held inside this distance of 0 and 1
FLAT = .04                           # smallest spread a forecast may claim, so one shock cannot dominate
LAG_DAYS = 1
STOP = set("a an and any are as at be by certain for from in is it its may not of on or other shall such that the their to under when which who will with".split())
lo = lambda p: np.log(p / (1 - p))   # noqa: E731
sg = lambda x: 1 / (1 + np.exp(-x))  # noqa: E731


def blocks(votes, bills) -> list:
    """One row per bill and party. bills: (session, bill) -> {title, sponsor, subcommittee}."""
    g = collections.OrderedDict()
    for s, b, _who, party, date, room, p, y in votes:
        k = g.setdefault((s, b, party), {"date": date, "room": room, "p": [], "y": []})
        k["p"].append(min(max(p, SURE), 1 - SURE))
        if y is not None:
            k["y"].append(y)
    out = []
    for (s, b, party), k in g.items():
        i = bills.get((s, b)) or {}
        p = float(np.mean(k["p"]))
        out.append({"session": s, "bill": b, "party": party, "date": k["date"], "room": k["room"], "p": p,
                    "y": float(np.mean(k["y"])) if k["y"] else None, "title": i.get("title") or "",
                    "sponsor": i.get("sponsor") or "", "subcommittee": i.get("subcommittee") or ""})
    return sorted(out, key=lambda r: (r["date"], r["session"], r["room"], r["bill"], r["party"]))


def _titles(texts) -> np.ndarray:
    words = [collections.Counter(w for w in re.findall(r"[a-z0-9]{2,}", t.lower()) if w not in STOP) for t in texts]
    df = collections.Counter(w for c in words for w in c)
    ix = {w: i for i, w in enumerate(w for w in df if df[w] > 1)}        # a word in one bill only cannot match anything
    A = np.zeros((len(texts), len(ix) + 1), np.float32)
    for r, c in enumerate(words):
        only = 0.
        for w, n in c.items():
            v = (1 + math.log(n)) * (math.log((1 + len(texts)) / (1 + df[w])) + 1)
            if w in ix:
                A[r, ix[w]] = v
            else:
                only += v * v
        A[r] /= math.sqrt(float((A[r] ** 2).sum()) + only) or 1.
    return A


def _same(rows, *cols):
    q = np.unique(["|".join(str(r[c]) for c in cols) for r in rows], return_inverse=True)[1]
    return q[:, None] == q[None, :]


class Setup:
    """Everything about a session that does not depend on the weights, so they can be tried quickly."""

    def __init__(self, rows, session, half=False, lag=LAG_DAYS):
        now = [r for r in rows if r["session"] == session]
        if not now:
            raise ValueError(f"no votes or forecasts for {session}: nothing to move")
        old = [r for r in rows if r["session"] < session and r["y"] is not None]
        name = (lambda r: r["title"].split(";")[0]) if half else (lambda r: r["title"])
        text = {}
        for r in old + now:
            text.setdefault((r["session"], r["bill"]), name(r))
        at = {k: i for i, k in enumerate(text)}
        A = _titles(list(text.values()))
        mine = sorted({at[r["session"], r["bill"]] for r in now})
        near = (A @ A[mine].T).max(1) > ALIKE
        old = [r for r in old if near[at[r["session"], r["bill"]]]]
        self.rows, self.now, self.n0 = old + now, now, len(old)
        i = np.array([at[r["session"], r["bill"]] for r in self.rows])
        self.title = A[i] @ A[i].T
        self.title *= self.title                              # squared: only close matches count
        self.side = _same(self.rows, "party")
        for r in now:
            r["chamber"] = r["room"][:1]
        self.keys = {k: _same(now, *c) for k, c in {"chamber": ("chamber",), "subcommittee": ("room", "subcommittee"),
                                                    "sponsor": ("sponsor",), "sponsor in room": ("sponsor", "room")}.items()}
        p = np.array([r["p"] for r in self.rows])
        self.v = np.maximum(p * (1 - p), FLAT)
        seen = np.array([r["y"] is not None for r in self.rows])
        self.z = np.where(seen, np.array([r["y"] or 0. for r in self.rows]) - p, 0.) / self.v
        day = np.array([datetime.date.fromisoformat(r["date"][:10]).toordinal() for r in now])
        self.day, self.known = day, {d: np.flatnonzero(np.r_[np.ones(self.n0, bool), day <= d - lag] & seen) for d in np.unique(day)}
        self.lag = lag

    def shift(self, keys=None, title=TITLE) -> np.ndarray:
        """How far to move each of this session's blocks, in log-odds."""
        # one matrix of about 20,000 squared by 2027 (3 GB), so it is built and solved in place
        n0, n = self.n0, len(self.rows)
        G = np.array(self.title, dtype=float, order="F")
        G *= title[0]
        G[~self.side] *= title[1]
        here = self.side[n0:, n0:]
        for k, (w, share) in (keys or KEYS).items():
            if w:
                G[n0:, n0:] += w * self.keys[k] * np.where(here, 1, share)
        f = np.zeros(len(self.now))
        order = max(self.known.values(), key=len)            # rows are in date order, so each day knows a prefix of this
        across = np.asfortranarray(G[np.ix_(order, np.arange(n0, n))])
        if len(order) < n:
            G = np.asfortranarray(G[np.ix_(order, order)])
        G[np.diag_indices(len(G))] += 1 / self.v[order]
        L = cholesky(G, lower=True, overwrite_a=True, check_finite=False)
        a = solve_triangular(L, self.z[order], lower=True, check_finite=False)
        # one factor serves every day: the first m rows of L are the factor of the first m rows of the matrix
        Li = solve_triangular(L, across, lower=True, overwrite_b=True, check_finite=False)
        for d, known in self.known.items():
            m = np.flatnonzero(self.day == d)
            f[m] = Li[:len(known), m].T @ a[:len(known)]
        return f


def adjust(votes, now, f) -> np.ndarray:
    move = {(r["session"], r["bill"], r["party"]): x for r, x in zip(now, f)}
    p = np.clip(np.array([v[6] for v in votes]), SURE, 1 - SURE)
    return sg(lo(p) + np.array([move.get((v[0], v[1], v[3]), 0.) for v in votes]))


def score(votes, q, line=.31) -> dict:
    """Against the forecast it started from. z counts each bill once."""
    p, y = np.clip(np.array([v[6] for v in votes]), SURE, 1 - SURE), np.array([v[7] for v in votes])
    ll = lambda x: -np.log(np.where(y == 1, x, 1 - x))       # noqa: E731
    b, hard, d = np.unique([v[1] for v in votes], return_inverse=True)[1], abs(p - .5) < line, ll(p) - ll(q)
    z = lambda v: float((lambda t: t.sum() / max(math.sqrt((t ** 2).sum()), 1e-9))(np.bincount(b, v)))   # noqa: E731
    right = lambda x, m: float(((x >= .5) == (y == 1))[m].mean())                                        # noqa: E731
    sure = lambda x: abs(x - .5) >= line                                                                 # noqa: E731
    every = np.ones(len(y), bool)
    return {"votes": len(y), "gain": float(d.mean()), "z": z(d), "z_hard": z(d * hard), "right": (right(p, every), right(q, every)),
            "hard_votes": int(hard.sum()), "hard_right": (right(p, hard), right(q, hard)),
            "calls": (int(sure(p).sum()), int(sure(q).sum())),
            "calls_wrong": (int((sure(p) & ((p >= .5) != (y == 1))).sum()), int((sure(q) & ((q >= .5) != (y == 1))).sum()))}
