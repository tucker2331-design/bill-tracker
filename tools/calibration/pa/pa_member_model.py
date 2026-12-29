#!/usr/bin/env python3
"""How each member would vote when a committee takes up a bill: Pennsylvania's member model.

WHAT IT ANSWERS. "If this committee votes on this bill, does this member vote yes?" It does NOT say the committee will
vote: seven bills in ten never get one (pa_fate_v4 asks that question).

WHAT IT KNOWS. Only what was on record the day before: who sponsors, who co-sponsors and from which party, the law the
title opens with, and how this member, this party and this room voted before. Records are replayed by date.
  * Co-sponsors are PA's final list, undated, so tests on past bills are a little flattering. A live run reads today's.
  * Only the opening words of a title are read: PA's export carries the latest title, and later words can give away
    that a committee already changed the bill (docs/testing/pa_replication.md, round 4).

THE CALL. "yes" when the chance is at least YES_AT. Nothing is ever called "no": when the model leaned hard to no it was
right only about two times in three on 2025-26 and less on 2023-24, so those members stay "can't call".
Tested in pa_member_replay.py (docs/testing/pa_member_calls.md).
"""
from __future__ import annotations

import collections
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from pa_batch3 import norm, prior          # noqa: E402  the replay of a record, strictly before each date
from pa_drafting import law_key            # noqa: E402
from states.pa_roster import committee_key  # noqa: E402

YES_AT = 0.81                               # Virginia's own line (|p - .5| >= .31); PA measured at it: pa_member_replay.py
# After a chamber changes hands: in 2023 the House's first 25 committee votes, calls on the other party's bills were right
# 97 of 125 (78%); votes 26 to 150, 92%. So those calls wait. Refit weekly, House, 2023.
NEW_HANDS_VOTES = 25
CONTESTED = 0.10                            # a roll call with at least one no in ten
TITLE_WORDS = 45
PARAMS = dict(max_iter=250, learning_rate=0.03, max_depth=4, min_samples_leaf=300, l2_regularization=20.0, max_features=0.3)
SEEDS = (0, 1)
FACTS = ["same_party", "member_maj", "sponsor_maj_here", "senate", "own_body", "cosponsor", "n_cosp", "bipartisan",
         "cosp_mine", "cosp_theirs", "cosp_mine_share", "room_mine_cosp", "room_mine_share", "words"]
EVIDENCE = {"mpat": ["who", "p_key"], "mroom": ["who", "room"], "msubj": ["who", "law"]}   # the page's own keys


def bill_table(D):
    """{(session, 'HB 12'): facts} from pa_corpus' parse of PA's export."""
    out = {}
    for s, d in D.items():
        for b in d["bills"]:
            p = b["prime"] or {}
            cos = b["cosponsors"]
            by = collections.Counter(c["party"] for c in cos)
            out[s, f"{b['body']}B {b['number']}"] = {
                "body": b["body"], "p_party": p.get("party", ""), "p_key": f"{p.get('body') or b['body']}|{norm(p.get('surname', ''))}",
                "law": law_key(b["title"]) or "(none)", "head": " ".join(b["title"].split()[:TITLE_WORDS]),
                "n_cosp": len(cos), "by_party": by, "bipartisan": int(any(q and q != p.get("party") for q in by)),
                "names": {f"{c['body']}|{norm(c['surname'])}" for c in cos}}
    return out


def ballots(rolls, bills, majority):
    """One row per yes or no. majority: {(session, chamber): 'D'/'R'}. Roll calls on bills we don't know are counted."""
    rows, unknown = [], 0
    for i, r in enumerate(rolls):
        b = bills.get((r["session"], r["bill"]))
        if b is None:
            unknown += 1
            continue
        yes, no = r["yes"], r["no"]
        side = {}
        for p in "DR":
            y, n = sum(q == p for _w, q in yes), sum(q == p for _w, q in no)
            side[p] = None if y == n else y > n
        cont = len(no) / max(1, len(yes) + len(no)) >= CONTESTED
        room = committee_key("", r["room"]) if r["room"] else "FLOOR-" + r["chamber"]
        maj = majority[r["session"], r["chamber"]]
        for voted, lst in ((1, yes), (0, no)):
            for who, party in lst:
                rows.append((i, r["session"], r["bill"], r["date"], r["chamber"], bool(r["room"]), room, who, party, voted, cont,
                             0 if side[party] is None else int(bool(voted) != side[party]), b["p_party"], b["p_key"], b["law"],
                             int(party == maj), int(b["p_party"] == maj), int(party == b["p_party"])))
    A = pd.DataFrame(rows, columns=["eid", "session", "bill", "date", "chamber", "committee", "room", "who", "party", "y", "contested",
                                    "defect", "p_party", "p_key", "law", "member_maj", "sponsor_maj_here", "same_party"])
    A["date"] = pd.to_datetime(A.date)
    return A, unknown


def first_votes(A):
    """The ballots of each bill's first roll call in a chamber, when that roll call was a committee's."""
    first = A.drop_duplicates("eid").sort_values(["date", "eid"]).groupby(["session", "bill", "chamber"]).eid.first()
    return A[A.eid.isin(set(first)) & A.committee].copy()


def features(A, T, bills):
    """T (rows of `ballots`, y = -1 for a vote that has not happened) with every input the model reads."""
    T = T.copy()
    facts = [bills[k] for k in zip(T.session, T.bill)]
    T["own_body"] = [int(c == b["body"]) for c, b in zip(T.chamber, facts)]
    T["senate"] = (T.chamber == "S").astype(int)
    T["n_cosp"] = [b["n_cosp"] for b in facts]
    T["bipartisan"] = [b["bipartisan"] for b in facts]
    T["cosponsor"] = [int(w in b["names"]) for w, b in zip(T.who, facts)]
    T["cosp_mine"] = [b["by_party"][p] for p, b in zip(T.party, facts)]
    T["cosp_theirs"] = T.n_cosp - T.cosp_mine
    T["cosp_mine_share"] = T.cosp_mine / T.n_cosp.clip(lower=1)
    g = T.groupby(["eid", "party"]).cosponsor
    T["room_mine_cosp"] = g.transform("sum") - T.cosponsor        # the member's own signature is counted above
    T["room_mine_share"] = T.room_mine_cosp / g.transform("size")
    T["_i"] = np.arange(len(T))
    con, other, com = A[A.contested], A[A.same_party == 0], A[A.committee]
    for src, keys, name, alpha in (
            (A, ["party", "p_key"], "r_party_on_sponsor", 5), (con, ["party", "p_key"], "r_party_on_sponsor_contested", 5),
            (A, ["who", "p_key"], "r_member_on_sponsor", 5), (con, ["party", "room"], "r_party_in_room_contested", 5),
            (A, ["party", "law"], "r_party_on_law", 5), (con, ["party", "law"], "r_party_on_law_contested", 5),
            (A, ["who", "law"], "r_member_on_law", 5), (con, ["who"], "r_member_contested", 5),
            (other, ["party", "room"], "r_party_in_room_other", 5),
            (con, ["member_maj", "same_party", "room"], "r_standing_in_room_contested", 5),
            (con, ["member_maj", "same_party"], "r_standing_contested", 5), (con, ["who", "same_party"], "r_member_side_contested", 5),
            (con, ["who", "sponsor_maj_here"], "r_member_standing_contested", 5),
            (com[com.same_party == 0], ["who"], "r_member_in_committee_other", 5),
            (com, ["party", "p_key"], "r_party_on_sponsor_committee", 5),
            (com, ["party", "room", "same_party"], "r_room_side", 10), (com, ["party", "same_party", "chamber"], "r_chamber_side", 20),
            (com, ["party", "room", "same_party", "session"], "r_room_side_this_session", 10),
            (com, ["who", "same_party", "session"], "r_member_side_this_session", 10)):
        T = prior(src, T, keys, "y", name, alpha=float(alpha))
    T = prior(con, T, ["who"], "defect", "r_member_defects", base=0.05)
    return words(T, bills).sort_values("_i").drop(columns="_i").reset_index(drop=True)


def words(T, bills):
    """What a title's opening words say about each party's vote, learned only from quarters before the one scored."""
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    P = T.groupby(["eid", "party"]).agg(y=("y", "mean"), same=("same_party", "first"), date=("date", "first"),
                                        session=("session", "first"), bill=("bill", "first")).reset_index()
    P["text"] = [bills[k]["head"] for k in zip(P.session, P.bill)]
    P["q"], P["words"] = P.date.dt.to_period("Q"), np.nan
    for q in sorted(P.q.unique()):
        for same in (0, 1):
            tr = P[(P.date < q.start_time) & (P.same == same) & (P.y >= 0)]
            k = (P.q == q) & (P.same == same)
            t = (tr.y > 0.5).astype(int)
            if len(tr) < 200 or t.nunique() < 2 or not k.sum():
                continue                    # too little to learn from: the input stays empty, which the model can read
            v = TfidfVectorizer(min_df=5, ngram_range=(1, 2), sublinear_tf=True)
            m = LogisticRegression(max_iter=500).fit(v.fit_transform(tr.text), t)
            P.loc[k, "words"] = m.decision_function(v.transform(P.text[k]))
    return T.merge(P[["eid", "party", "words"]], on=["eid", "party"], how="left")


def columns(T):
    return FACTS + sorted(c for c in T.columns if c.startswith("r_"))


def fit_predict(train, test):
    """The chance of a yes for each row of `test`."""
    from sklearn.ensemble import HistGradientBoostingClassifier
    cols = columns(train)
    return np.mean([HistGradientBoostingClassifier(random_state=s, **PARAMS).fit(train[cols], train.y).predict_proba(test[cols])[:, 1]
                    for s in SEEDS], axis=0)


def call_of(p):
    return "yes" if p >= YES_AT else "cant_call"


SPENDING = "A"                          # PA's own code for a spending bill (the export's subType)


def spending_bills(D):
    """{(session, 'HB 614')} of the bills PA codes as spending bills. The other party is never called on one: a chamber takes
    them up as a package and the other party votes the whole package one way. On June 13, 2023 that made 150 calls of
    150 wrong in one room on one day, and no running count can see a single day coming (tested, docs/testing/pa_member_calls.md)."""
    return {(s, f"{b['body']}B {b['number']}") for s, d in D.items() for b in d["bills"] if b["subtype"] == SPENDING}


def evidence(A, T):
    """{key: ([yes], [of])}: the plain counts behind the chances, over every vote in A (all before the day asked)."""
    out = {}
    for key, cols in EVIDENCE.items():
        src = A[A.law != "(none)"] if key == "msubj" else A
        g = src.groupby(cols).y.agg(["sum", "size"])
        got = g.reindex(pd.MultiIndex.from_frame(T[cols])).fillna(0).astype(int)
        out[key] = (got["sum"].tolist(), got["size"].tolist())
    return out
