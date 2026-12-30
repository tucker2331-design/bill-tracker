#!/usr/bin/env python3
"""Predict every legislator's vote at a bill's FIRST recorded roll call -- the one a lobbyist needs before
the room votes. Owner, 2026-09-25: focus on the first vote ("after that we know its a lot easier"), don't
build something accurate where it is least useful, test dynamically, and try to break 95%.

PROTOCOL (borrowed from how model builders evaluate):
  train   first votes of 2020, 2021, 2022, 2024        (history for each = strictly before that vote)
  valid.  2025  -- every feature / model choice was judged here (~35 approaches), so it is a VALIDATION year,
                   not a test year (five-perspective panel, 2026-09-29); its numbers are slightly optimistic
  TEST    2026  -- locked; rules pre-registered in frozen/prereg_2026.json, scored ONCE by prereg_2026.py
  slices  always reported: same-party vs OTHER-party legislators, venue, and a party-position score,
          so a gain on the easy majority of ballots cannot hide a loss where it matters.
Every feature is knowable before the vote: earlier years, or earlier DATES in the same session.
"""
from __future__ import annotations
import sys, os, re, collections, pickle, math, random

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import numpy as np
from corpus import load, _party_lookup
import content_votes as CVT
import summary_memory as SM

PARTIES = CVT.PARTIES
# 2017 and 2018 are EXCLUDED from training: their committee roll calls carry counts but no NAMES in the
# source, so each bill's first NAMED vote is its FLOOR vote -- 81,528 and 84,443 floor ballots that would
# have been >half the training set and a different, easier population. 2019's first votes are committee and
# subcommittee votes, like the tuning and test years, so it stays.
TRAIN_YEARS = (2019, 2020, 2021, 2022, 2024)
CACHE = os.path.join(HERE, "first_vote_cache.pkl")
REF = re.compile(r"^referred to committee (?:on|for) (.+?)\.?$", re.I)
K = 15


def first_room(bill):
    for _d, t, _c in bill["actions"]:
        m = REF.match(t.strip())
        if m:
            return f'{bill["chamber"]}:{m.group(1)}'
    return None


def assemble():
    if os.path.exists(CACHE):
        return pickle.load(open(CACHE, "rb"))
    d = CVT.build()
    corpus = {(r["session"], r["bill"]): r for r in load()["bills"]}
    party, person = _party_lookup()
    rc = collections.defaultdict(list)                       # (s,b) -> sorted roll calls
    VORD = {"sub": 0, "com": 1, "floor": 2}
    for s, b, vid, date, ven, ballots in d["rolls"]:
        rc[(s, b)].append((date or "9999", VORD[ven], vid, ven, ballots))
    for k in rc:
        rc[k].sort()
    # content neighbours: earlier years AND the same session (date-filtered at use time)
    summ = SM.summaries()
    keys = [k for k in corpus if k in summ and k[0] in CVT.YEARS]
    sh = {k: SM.shingles(summ[k], corpus[k]["title"]) for k in keys}
    df = collections.Counter(g for k in keys for g in sh[k])
    inv = collections.defaultdict(list)
    for k in keys:
        for g in sh[k]:
            if df[g] <= 40:
                inv[g].append(k)
    nb = {}
    for k in keys:
        S = sh[k]
        if len(S) < 8:
            continue
        yr = int(k[0][:4])
        cand = {c for g in S if df[g] <= 40 for c in inv[g]
                if c != k and int(c[0][:4]) <= yr and not (c[1] == k[1] and 0 < yr - int(c[0][:4]) <= 1)}
        sc = sorted(((len(S & sh[c]) / len(S | sh[c]), c) for c in cand), reverse=True)[:K]
        nb[k] = [(c, j) for j, c in sc if j >= 0.05]
    data = {"rc": dict(rc), "nb": nb, "corpus_keys": list(corpus)}
    pickle.dump(data, open(CACHE, "wb"))
    return data


if __name__ == "__main__":
    import time
    t = time.time(); D = assemble(); print(f"assembled in {time.time()-t:.0f}s: {len(D['rc'])} bills with roll calls, "
                                          f"{len(D['nb'])} with content neighbours")


def _rate(s, n, prior, a):
    return (s + a * prior) / (n + a)


MERGED = re.compile(r"incorporated (?:by|into).*?\b(HB|SB)\s?(\d+)", re.I)
TWIN = .6                                                # filed summaries this alike, one in each chamber, are the same bill


def merged_later(corpus, rc):
    """{(session, bill): sponsors it gained by swallowing another bill on or after its own first vote}.

    Virginia then lists the swallowed bill's sponsor as a co-sponsor, with no date, and only bills that live on swallow others:
    428 of 453 such sponsors joined that late (2020-2026). Assumes no other late joiners: in 2025 the list matched the filed bill on
    all 1,663 checked (copatron_leak_check.py), and 2026 numbers its few late ones apart."""
    out = collections.defaultdict(set)
    for (s, b), bill in corpus.items():
        for d_, t, _c in bill["actions"]:
            m = MERGED.search(t)
            into = (s, f"{m[1].upper()} {m[2]}") if m else None
            if into in corpus and into in rc and (d_ or "9999") >= rc[into][0][0]:      # no date: taken as later
                out[into].add(bill["chief"])
    return out


def features(future=None):
    """future: optional [(session, bill, venue, [(who, party)], date)] -- votes that have NOT happened, scored
    from the state after the LAST recorded day (y = -1). Used for forward predictions (e.g. 2027 carryovers)."""
    """Replay every roll call in DATE order. Features for a bill's first vote are computed from the state
    BEFORE that day; the state is updated only after every first vote of the day has been featurised."""
    D = assemble()
    corpus = {(r["session"], r["bill"]): r for r in load()["bills"]}
    party, person = _party_lookup()
    rc, nb = D["rc"], D["nb"]
    late = merged_later(corpus, rc)
    events = collections.defaultdict(list)
    for (s, b), lst in rc.items():
        for i, (date, vo, vid, ven, ballots) in enumerate(lst):
            if date and date != "9999":
                events[date].append((s, b, i, ven, ballots))
    # rolling state
    defect = collections.Counter()                       # (who,'n'|'d')
    room = collections.Counter()                         # (room, same, 'n'|'s')
    pat = collections.Counter()                          # (patron, same, 'n'|'s')
    mroom = collections.Counter()                        # (who, room, 'n'|'s')
    first_sup = {}                                       # (s,b) -> {party: support share} at first vote
    import json
    SUBJ = {}
    for k, v in json.load(open(os.path.join(HERE, "subject_labels.json")))["labels_coarse"].items():
        ss, bb = k.split("|", 1); SUBJ[(ss, bb)] = v
    sp = collections.Counter()                           # (subject, voter party, patron party, 'n'|'s')
    msub = collections.Counter()                         # (who, subject, same, 'n'|'s')
    subroom = collections.Counter()                      # (subroom, same, 'n'|'s')       all prior
    sroom_ses = collections.Counter()                    # (session, room-or-subroom, same, 'n'|'s')  THIS session
    mpat = collections.Counter()                         # (who, patron, 'n'|'s')
    mdef_ses = collections.Counter()                     # (session, who, 'n'|'d')
    SUBASG = re.compile(r"^assigned .+? sub:\s*(.+)$", re.I)
    def subroom_of(bill, date):
        sr = None
        for d_, t, _c in bill["actions"]:
            if d_ and d_ <= date:
                m = SUBASG.match(t.strip())
                if m:
                    sr = m.group(1).strip()
        return f"{first_room(bill) or '?'}/{sr}" if sr else None
    rows = []
    def _featurise(date, todays):
        """One day's FIRST votes, from the state as it stands (yesterday's). Also used for FUTURE votes."""
        for s, b, i, ven, ballots in todays:
            if i != 0:
                continue
            bill = corpus.get((s, b))
            if not bill or bill["chief_party"] not in PARTIES or not bill["standing"]:
                continue
            R = first_room(bill) or "?"
            P = person(bill["chief"]) or bill["chief"]
            cops = [(c, p) for c, p in zip(bill["cops"], bill["cop_parties"]) if c not in late[(s, b)]]
            patrons = {P} | {person(c) or c for c, _ in cops}
            copc = collections.Counter(p for _, p in cops if p in PARTIES)
            # content, date-filtered: neighbours' roll calls strictly before today
            no_w = w = 0.0
            psup = {p: [0.0, 0.0] for p in PARTIES}
            msup = collections.defaultdict(lambda: [0.0, 0.0])
            mcnt = collections.defaultdict(lambda: [0, 0])      # integer: similar bills this member backed / voted
            for c, j in nb.get((s, b), []):
                seen_c = set()
                for cd, _vo, _vid, _ven, cb in rc.get(c, []):
                    if not cd or cd >= date:
                        continue
                    for who2, _pp2, sup2 in cb:
                        if (who2, c) not in seen_c:
                            seen_c.add((who2, c)); mcnt[who2][1] += 1; mcnt[who2][0] += sup2
                    opp = 1 - sum(x[2] for x in cb) / len(cb)
                    no_w += opp * j; w += j
                    for who, pp, sup in cb:
                        psup[pp][0] += sup * j; psup[pp][1] += j
                        msup[who][0] += sup * j; msup[who][1] += j
            c_opp = no_w / w if w else None
            # ROOM MEMORY: neighbours whose FIRST vote was in this same room, before today -> party support
            rm = {p: [0.0, 0.0] for p in PARTIES}
            for c, j in nb.get((s, b), []):
                cb = corpus.get(c)
                if not cb or (first_room(cb) or "?") != R:
                    continue
                lst = rc.get(c, [])
                if lst and lst[0][0] and lst[0][0] < date:
                    for who2, pp2, sup2 in lst[0][4]:
                        rm[pp2][0] += sup2 * j; rm[pp2][1] += j
            # the bill's OWN history strictly before today (structural action records)
            before = [(d_, t.lower()) for d_, t, _c in bill["actions"] if d_ and d_ < date]
            refd = [d_ for d_, t in before if t.startswith("referred to committee") or t.startswith("rereferred")]
            import datetime as _dt
            def _days(a, b_):
                try:
                    return (_dt.date.fromisoformat(b_[:10]) - _dt.date.fromisoformat(a[:10])).days
                except ValueError:
                    return 0
            jan = _dt.date(int(s[:4]), 1, 1); start = jan + _dt.timedelta(days=(2 - jan.weekday()) % 7 + 7)
            # DUPLICATES in the same session (knowable at filing): the consensus-kill signal. A near-copy carried
            # by a MAJORITY patron is the one that survives (incorporation contest, 83%) -- so this one is
            # tabled or folded in, by everyone, including its own patron's party.
            dup_sim = dup_maj_other = dup_same_pat = comp_sim = 0.0
            for c, j in nb.get((s, b), []):
                if c[0] != s:
                    continue
                cb = corpus.get(c)
                if not cb:
                    continue
                if cb["chamber"] == bill["chamber"]:
                    if j > dup_sim:
                        dup_sim = j
                        cp_ = person(cb["chief"]) or cb["chief"]
                        dup_same_pat = float(cp_ == P)
                        dup_maj_other = float(cb.get("standing") == "majority" and cp_ != P
                                              and bill["standing"] != "majority")
                else:
                    comp_sim = max(comp_sim, j)
            pre = {"dup_sim": dup_sim, "dup_maj_other": dup_maj_other, "dup_same_pat": dup_same_pat,
                   "comp_sim": comp_sim,
                   "n_actions": min(len(before), 40) / 40,
                   "fiscal": int(any("impact statement" in t for _d, t in before)),
                   "sub_offered": int(any("substitute" in t or " offered" in t for _d, t in before)),
                   "n_refs": min(len(refd), 4),
                   "wait": min(_days(refd[0], date), 60) / 60 if refd else 0.0,
                   "day": min(max((_dt.date.fromisoformat(date[:10]) - start).days, -60), 90) / 90,
                   "senior": min(int(s[:4]) - (bill.get("chief_first_year") or int(s[:4])), 30) / 30,
                   "n_cops": min(len(cops), 40) / 40,
                   "pat_in_room": int(mroom[(P, R, "n")] > 0)}
            SR = subroom_of(bill, date) if ven == "sub" else None
            RK = SR or R                                   # the room this vote actually sits in
            # companion's own earlier first vote, party by party (other chamber, same session)
            comp = {p: None for p in PARTIES}; best = 0.3
            for c, j in nb.get((s, b), []):
                cb_ = corpus.get(c)
                if c[0] == s and cb_ and cb_["chamber"] != bill["chamber"] and j > best:
                    lst = rc.get(c, [])
                    if lst and lst[0][0] and lst[0][0] < date:
                        best = j
                        for p_ in PARTIES:
                            xs = [x[2] for x in lst[0][4] if x[1] == p_]
                            comp[p_] = sum(xs) / len(xs) if xs else None
            subs = SUBJ.get((s, b), [])
            def _sp(pp):
                n_ = sum(sp[(x, pp, bill["chief_party"], "n")] for x in subs)
                s_ = sum(sp[(x, pp, bill["chief_party"], "s")] for x in subs)
                return _rate(s_, n_, .75, 20), math.log1p(n_)
            for who, pp, sup in ballots:
                same = int(pp == bill["chief_party"])
                cp = psup[pp][0] / psup[pp][1] if psup[pp][1] else None
                sub_rate, sub_n = _sp(pp)
                mn = sum(msub[(who, x, same, "n")] for x in subs); ms_ = sum(msub[(who, x, same, "s")] for x in subs)
                ms = msup.get(who)
                dev = ((ms[0] + 3 * cp) / (ms[1] + 3) - cp) if (cp is not None and ms and ms[1]) else 0.0
                rows.append({
                    "yr": int(s[:4]), "y": int(sup) if sup is not None else -1, "same": same, "maj": int(bill["standing"] == "majority"),
                    "chamber_S": int(bill["chamber"] == "S"),
                    "ven_sub": int(ven == "sub"), "ven_com": int(ven == "com"),
                    "defect": _rate(defect[(who, "d")], defect[(who, "n")], .05, 20),
                    "room_rate": _rate(room[(R, same, "s")], room[(R, same, "n")], .85 if same else .55, 30),
                    "room_n": math.log1p(room[(R, same, "n")]),
                    "pat_rate": _rate(pat[(P, same, "s")], pat[(P, same, "n")], .85 if same else .55, 20),
                    "pat_n": math.log1p(pat[(P, same, "n")]),
                    "mroom_rate": _rate(mroom[(who, R, "s")], mroom[(who, R, "n")], .8, 10),
                    "mroom_n": math.log1p(mroom[(who, R, "n")]),
                    "has_c": int(c_opp is not None and cp is not None), "c_opp": c_opp or 0.0,
                    "c_party": cp if cp is not None else 0.5, "dev": dev, "has_mem": int(bool(ms and ms[1])),
                    "is_patron": int(who in patrons), "own_cops": min(copc.get(pp, 0), 10) / 10,
                    "other_cops": min(sum(v for k, v in copc.items() if k != pp), 10) / 10,
                    "companion": int(comp_sim >= TWIN),         # by filed text: titles are rewritten to match once a bill moves
                    "rm_has": int(rm[pp][1] > 0),
                    "rm_party": rm[pp][0] / rm[pp][1] if rm[pp][1] else 0.5,
                    "rm_other": (rm[[q for q in PARTIES if q != pp][0]][0] / rm[[q for q in PARTIES if q != pp][0]][1])
                                if rm[[q for q in PARTIES if q != pp][0]][1] else 0.5,
                    **pre,
                    "subj_has": int(bool(subs)), "subj_party": sub_rate, "subj_n": sub_n,
                    "is_subroom": int(SR is not None),
                    "subroom_rate": _rate(subroom[(SR, same, "s")], subroom[(SR, same, "n")], .85 if same else .55, 20) if SR else (.85 if same else .55),
                    "subroom_n": math.log1p(subroom[(SR, same, "n")]) if SR else 0.0,
                    "ses_rate": _rate(sroom_ses[(s, RK, same, "s")], sroom_ses[(s, RK, same, "n")], .85 if same else .55, 10),
                    "ses_n": math.log1p(sroom_ses[(s, RK, same, "n")]),
                    # raw counts kept for the lobbyist-facing REASON tags (targets.py) -- a tag must carry "k of n"
                    "k_mpat": mpat[(who, P, "s")], "n_mpat": mpat[(who, P, "n")],
                    "k_sim": mcnt[who][0], "n_sim": mcnt[who][1],
                    "k_mroom": mroom[(who, R, "s")], "n_mroom": mroom[(who, R, "n")],
                    "k_msubj": ms_, "n_msubj": mn,
                    "mpat_rate": _rate(mpat[(who, P, "s")], mpat[(who, P, "n")], .85 if same else .55, 5),
                    "mpat_n": math.log1p(mpat[(who, P, "n")]),
                    "mdef_ses": _rate(mdef_ses[(s, who, "d")], mdef_ses[(s, who, "n")], .05, 20),
                    "comp_has": int(comp[pp] is not None),
                    "comp_party": comp[pp] if comp[pp] is not None else 0.5,
                    "msubj": _rate(ms_, mn, sub_rate, 5), "msubj_n": math.log1p(mn),
                    "room": R, "who": who, "bill": (s, b), "party": pp,
                })

    for date in sorted(events):
        todays = events[date]
        # 1) featurise today's FIRST votes from yesterday's state
        _featurise(date, todays)
        # 2) then learn from EVERY roll call of the day
        for s, b, i, ven, ballots in todays:
            bill = corpus.get((s, b))
            maj = {}
            for p in PARTIES:
                xs = [x[2] for x in ballots if x[1] == p]
                if xs:
                    maj[p] = sum(xs) / len(xs) >= .5
            for who, pp, sup in ballots:
                if pp in maj:
                    defect[(who, "n")] += 1; defect[(who, "d")] += sup != maj[pp]
            if not bill or bill["chief_party"] not in PARTIES:
                continue
            R = first_room(bill) or "?"
            P = person(bill["chief"]) or bill["chief"]
            subs = SUBJ.get((s, b), [])
            SRu = subroom_of(bill, date) if ven == "sub" else None
            RKu = SRu or R
            for who, pp, sup in ballots:
                same = int(pp == bill["chief_party"])
                if pp in maj:
                    mdef_ses[(s, who, "n")] += 1; mdef_ses[(s, who, "d")] += sup != maj[pp]
                mpat[(who, P, "n")] += 1; mpat[(who, P, "s")] += sup
                if ven in ("sub", "com"):
                    sroom_ses[(s, RKu, same, "n")] += 1; sroom_ses[(s, RKu, same, "s")] += sup
                if SRu:
                    subroom[(SRu, same, "n")] += 1; subroom[(SRu, same, "s")] += sup
                for x in subs:
                    sp[(x, pp, bill["chief_party"], "n")] += 1; sp[(x, pp, bill["chief_party"], "s")] += sup
                    msub[(who, x, same, "n")] += 1; msub[(who, x, same, "s")] += sup
                if ven in ("sub", "com"):
                    room[(R, same, "n")] += 1; room[(R, same, "s")] += sup
                    mroom[(who, R, "n")] += 1; mroom[(who, R, "s")] += sup
                if i == 0:
                    pat[(P, same, "n")] += 1; pat[(P, same, "s")] += sup
    if future:
        for fs, fb, fven, members, fdate in future:
            _featurise(fdate, [(fs, fb, 0, fven, [(w, p_, None) for w, p_ in members])])
    return rows


NUM = ["same", "maj", "chamber_S", "ven_sub", "ven_com", "defect", "room_rate", "room_n", "pat_rate", "pat_n",
       "mroom_rate", "mroom_n", "has_c", "c_opp", "c_party", "dev", "has_mem", "is_patron", "own_cops",
       "other_cops", "companion", "rm_has", "rm_party", "rm_other", "n_actions", "fiscal", "sub_offered",
       "n_refs", "wait", "day", "senior", "n_cops", "pat_in_room", "dup_sim", "dup_maj_other", "dup_same_pat",
       "comp_sim", "txt_has", "txt_party", "txt_other", "subj_has", "subj_party", "subj_n", "msubj", "msubj_n",
       "is_subroom", "subroom_rate", "subroom_n", "ses_rate", "ses_n", "mpat_rate", "mpat_n", "mdef_ses",
       "comp_has", "comp_party"]
GROUPS = {
    "party & standing": ["same", "maj", "chamber_S"],
    "venue": ["ven_sub", "ven_com"],
    "general defection": ["defect"],
    "the committee's record": ["room_rate", "room_n"],
    "the patron's record": ["pat_rate", "pat_n"],
    "legislator in this committee": ["mroom_rate", "mroom_n"],
    "content (bill, party, legislator)": ["has_c", "c_opp", "c_party", "dev", "has_mem"],
    "co-patrons & companion": ["is_patron", "own_cops", "other_cops", "companion", "n_cops"],
    "room memory (similar bills, this room)": ["rm_has", "rm_party", "rm_other"],
    "the bill's own history before the vote": ["n_actions", "fiscal", "sub_offered", "n_refs", "wait", "day"],
    "patron seniority & seat on committee": ["senior", "pat_in_room"],
    "duplicates & companion match": ["dup_sim", "dup_maj_other", "dup_same_pat", "comp_sim"],
    "summary words (party-position classifier)": ["txt_has", "txt_party", "txt_other"],
    "subject (party and legislator)": ["subj_has", "subj_party", "subj_n", "msubj", "msubj_n",
       "is_subroom", "subroom_rate", "subroom_n", "ses_rate", "ses_n", "mpat_rate", "mpat_n", "mdef_ses",
       "comp_has", "comp_party"],
}


def _auc(p, y):
    idx = np.argsort(p, kind="mergesort"); r = np.empty(len(p)); i = 0
    while i < len(p):
        j = i
        while j + 1 < len(p) and p[idx[j + 1]] == p[idx[i]]:
            j += 1
        r[idx[i:j + 1]] = (i + j) / 2 + 1; i = j + 1
    n1 = y.sum(); n0 = len(y) - n1
    return (r[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0) if n1 and n0 else float("nan")


def scorecard(p, rows, label):
    y = np.array([r["y"] for r in rows]); yhat = p >= .5
    def s(m):
        yy, pp, hh = y[m], p[m], yhat[m]
        bal = .5 * (hh[yy == 1].mean() + (~hh[yy == 0]).mean())
        return f"acc {(hh == yy).mean():5.1%} (base {max(yy.mean(), 1 - yy.mean()):5.1%}) bal {bal:5.1%} rank {_auc(pp, yy):.3f}"
    same = np.array([bool(r["same"]) for r in rows])
    # party-position score: per roll call x party, does the predicted party majority match the real one?
    grp = collections.defaultdict(list)
    for i, r in enumerate(rows):
        grp[(r["bill"], r["same"])].append(i)
    hits = [((p[ix].mean() >= .5) == (y[ix].mean() >= .5)) for ix in grp.values()]
    print(f"  {label:34s} ALL {s(np.ones(len(y), bool))}")
    print(f"  {'':34s} OTHER-party {s(~same)}")
    print(f"  {'':34s} same-party  {s(same)}   | party-position right {np.mean(hits):5.1%} of {len(hits)}")
    o = np.argsort(np.abs(p - .5)); h = o[:len(o) // 3]; e = o[len(o) // 3:]
    print(f"  {'':34s} HARDEST THIRD acc {(yhat[h] == y[h]).mean():5.1%} | easier two-thirds {(yhat[e] == y[e]).mean():5.1%}")


def fit_predict(kind, cols, tr, va, te=None, **kw):
    X = lambda rs: np.array([[r[c] for c in cols] for r in rs], float)
    ytr = np.array([r["y"] for r in tr]); yva = np.array([r["y"] for r in va])
    if kind == "logit":
        import stats
        f = stats.logit(X(tr), ytr, cols, ridge=1e-3)
        b = np.array([f[k][0] for k in ["const"] + cols])
        def pr(rs):
            with np.errstate(all="ignore"):          # the known Accelerate false flag; stats.py explains
                return 1 / (1 + np.exp(-(np.column_stack([np.ones(len(rs)), X(rs)]) @ b)))
        return pr(va), (pr(te) if te else None), None
    import gbm
    m = gbm.GBM(**kw).fit(X(tr), ytr, X(va), yva)
    return m.predict(X(va)), (m.predict(X(te)) if te else None), m


def add_text(rows):
    """Attach the summary-word party scores (text_party.py) -- leakage-safe by construction there."""
    import text_party as TP
    sc, _lab, _docs = TP.scores()
    other = {PARTIES[0]: PARTIES[1], PARTIES[1]: PARTIES[0]}
    for r in rows:
        s, b = r["bill"]
        mine = r.get("party")
        a = sc.get((s, b, mine)); o = sc.get((s, b, other.get(mine, "")))
        r["txt_has"] = int(a is not None)
        r["txt_party"] = a if a is not None else 0.5
        r["txt_other"] = o if o is not None else 0.5
    return rows


def tune():
    rows = pickle.load(open(ROWS, "rb")) if os.path.exists(ROWS) else features()
    tr = [r for r in rows if r["yr"] in TRAIN_YEARS]
    va = [r for r in rows if r["yr"] == 2025]
    print(f"train {len(tr)} ballots, tune (2025) {len(va)}   -- 2026 NOT loaded into any model\n")
    base_cols = GROUPS["party & standing"] + GROUPS["venue"]
    p, _, _ = fit_predict("logit", base_cols, tr, va); scorecard(p, va, "logit: party+standing+venue")
    p, _, _ = fit_predict("logit", NUM, tr, va); scorecard(p, va, "logit: everything")
    p, _, m = fit_predict("gbm", NUM, tr, va); scorecard(p, va, f"GBM: everything ({len(m.trees)} trees)")
    imp = m.importance(len(NUM)); order = np.argsort(-imp)
    print("  GBM split share: " + ", ".join(f"{NUM[i]} {imp[i]/imp.sum():.0%}" for i in order[:10]))
    return rows


# The feature table lives in a gitignored cache INSIDE the repo. It used to sit in a session temp folder, which the OS
# wiped between sessions (2026-10-14) -- rebuild with `python3 first_vote.py --rebuild-rows` (replays every vote).
CACHE_DIR = os.path.join(HERE, ".cache")
ROWS = os.path.join(CACHE_DIR, "fv_rows.pkl")


def rebuild_rows():
    rows = add_room_aggregates(add_districts(add_ideal(add_text(features()))))
    os.makedirs(CACHE_DIR, exist_ok=True)
    pickle.dump(rows, open(ROWS, "wb"))
    return rows


BILL_COLS = [c for c in NUM if c not in ("defect", "mroom_rate", "mroom_n", "dev", "has_mem", "is_patron")]


def two_stage(tr, va, te=None, **kw):
    """Stage 1: one row per (bill, party) -> P(that party's majority backs the bill). Bill-level features only,
    averaged over the party's ballots (they are identical per party except member columns, which are dropped).
    Stage 2: per ballot, the stage-1 score + the member's own columns -> P(this legislator backs it)."""
    import gbm
    def party_rows(rows):
        g = collections.defaultdict(list)
        for r in rows:
            g[(r["bill"], r["party"])].append(r)
        keys = list(g)
        X = np.array([[g[k][0][c] for c in BILL_COLS] for k in keys], float)
        y = np.array([np.mean([r["y"] for r in g[k]]) >= .5 for k in keys], float)
        w = np.array([len(g[k]) for k in keys], float)
        return keys, X, y, w
    ktr, Xtr, ytr, _ = party_rows(tr); kva, Xva, yva, _ = party_rows(va)
    m1 = gbm.GBM(**kw).fit(Xtr, ytr, Xva, yva)
    def attach(rows, keys, m):
        sc = dict(zip(keys, m.predict(np.array([[next(r for r in rows if (r["bill"], r["party"]) == k)[c]
                                                 for c in BILL_COLS] for k in keys], float)))) if False else None
        return sc
    s_tr = dict(zip(ktr, m1.predict(Xtr))); s_va = dict(zip(kva, m1.predict(Xva)))
    mem = ["same", "defect", "mroom_rate", "mroom_n", "dev", "has_mem", "is_patron", "ven_sub", "ven_com"]
    X2 = lambda rows, sc: np.array([[sc[(r["bill"], r["party"])]] + [r[c] for c in mem] for r in rows], float)
    y2tr = np.array([r["y"] for r in tr], float); y2va = np.array([r["y"] for r in va], float)
    m2 = gbm.GBM(depth=3, **{k: v for k, v in kw.items() if k != "depth"}).fit(X2(tr, s_tr), y2tr, X2(va, s_va), y2va)
    pva = m2.predict(X2(va, s_va))
    pte = None
    if te:
        kte, Xte, _yte, _ = party_rows(te); s_te = dict(zip(kte, m1.predict(Xte)))
        pte = m2.predict(X2(te, s_te))
    return pva, pte, (m1, m2)


def tune2():
    rows = pickle.load(open(ROWS, "rb"))
    if "ip_m1" not in rows[0]:
        rows = add_ideal(rows); pickle.dump(rows, open(ROWS, "wb"))
    tr = [r for r in rows if r["yr"] in TRAIN_YEARS]
    va = [r for r in rows if r["yr"] == 2025]
    for kw in ({"depth": 6, "lr": .03},):
        p, _, m = fit_predict("gbm", NUM, tr, va, **kw)
        scorecard(p, va, f"ONE-STAGE GBM {kw} ({len(m.trees)})")


def add_fulltext(rows):
    import text_features as TF
    cache = {}
    for r in rows:
        k = r["bill"]
        if k not in cache:
            cache[k] = TF.features(k[0], k[1]) if k[0] in ("2025", "2026") else None
        r.update(cache[k] or TF.EMPTY)
    return rows


def text_layer_tune(base_kw=None):
    """Full text exists only for 2025-26, so its effects can only be LEARNED from 2025.
       base  : GBM on 2020-24 (no text)  -> a live-like score for every 2025 ballot
       layer : GBM on [base score + text + key features], trained on 2025 first votes BEFORE the 2025
               median date, validated on those AFTER it. 2026 is still untouched."""
    import gbm, text_features as TF
    base_kw = base_kw or {}
    rows = text_neighbour_features(add_fulltext(pickle.load(open(ROWS, "rb"))))
    tr = [r for r in rows if r["yr"] in TRAIN_YEARS]
    y25 = [r for r in rows if r["yr"] == 2025]
    X = lambda rs, cols: np.array([[r[c] for c in cols] for r in rs], float)
    base = gbm.GBM(**base_kw).fit(X(tr, NUM), np.array([r["y"] for r in tr], float),
                                  X(y25, NUM), np.array([r["y"] for r in y25], float))
    for r, p in zip(y25, base.predict(X(y25, NUM))):
        r["base"] = float(p)
    dates = {}
    D = assemble()
    for r in y25:
        dates[r["bill"]] = D["rc"][r["bill"]][0][0]
    med = sorted(dates.values())[len(dates) // 2]
    early = [r for r in y25 if dates[r["bill"]] < med]; late = [r for r in y25 if dates[r["bill"]] >= med]
    print(f"2025 split at {med}: early {len(early)} ballots (text coverage "
          f"{np.mean([r['tx_has'] for r in early]):.0%}), late {len(late)} ({np.mean([r['tx_has'] for r in late]):.0%})")
    cols_no = ["base", "same", "party_D"]
    cols_tx = cols_no + TF.TX_COLS
    cols_ftn = cols_no + FTN_COLS
    cols_all = cols_no + TF.TX_COLS + FTN_COLS
    for r in y25:
        r["party_D"] = int(r["party"] == PARTIES[0])
    ye = np.array([r["y"] for r in early], float); yl = np.array([r["y"] for r in late], float)
    scorecard(np.array([r["base"] for r in late]), late, "base model alone (late 2025)")
    print(f"  late-2025 ballots with an EARLIER full-text neighbour: {np.mean([r['ftn_has'] for r in late]):.0%}"
          f" (same room {np.mean([r['ftn_room_has'] for r in late]):.0%})")
    for name, cols in (("layer WITHOUT text", cols_no), ("layer + text flags", cols_tx),
                       ("layer + full-text neighbours", cols_ftn), ("layer + both", cols_all)):
        m = gbm.GBM(depth=3, lr=.05).fit(X(early, cols), ye, X(late, cols), yl)
        scorecard(m.predict(X(late, cols)), late, f"{name} ({len(m.trees)} trees)")


def fulltext_neighbours(min_j=0.10, k=10):
    """Similar bills by FULL introduced text (2025-26 only). Word 5-shingles with Code-section numbers and
    boilerplate dropped; candidates through an inverted index on rare shingles. Returns (s,b) -> [(c, j)]."""
    import text_features as TF
    docs = {}
    for s in ("2025", "2026"):
        d = os.path.join(TF.CORPUS, s)
        if not os.path.isdir(d):
            continue
        for f in os.listdir(d):
            b = re.sub(r"^([HS]B)(\d+)\.html$", r"\1 \2", f)
            t = TF._text(os.path.join(d, f)).lower()
            t = re.sub(r"§+\s*[\d.:-]+", " ", t)
            t = re.sub(r"\b(be it enacted by the general assembly of virginia|code of virginia|as follows)\b", " ", t)
            w = re.findall(r"[a-z]+", t)
            docs[(s, b)] = {" ".join(w[i:i + 5]) for i in range(0, max(0, len(w) - 4))}
    df = collections.Counter(g for S in docs.values() for g in S)
    inv = collections.defaultdict(list)
    for key, S in docs.items():
        for g in S:
            if df[g] <= 20:
                inv[g].append(key)
    out = {}
    for key, S in docs.items():
        if len(S) < 20:
            continue
        cnt = collections.Counter(c for g in S if df[g] <= 20 for c in inv[g] if c != key)
        sc = []
        for c, _n in cnt.most_common(60):
            T = docs[c]; j = len(S & T) / len(S | T)
            if j >= min_j:
                sc.append((j, c))
        out[key] = [(c, j) for j, c in sorted(sc, reverse=True)[:k]]
    return out


def text_neighbour_features(rows):
    """For each first-vote ballot: party support at the EARLIER first votes of full-text neighbours
    (strictly earlier dates), overall and in the same room."""
    D = assemble(); rc = D["rc"]
    corpus = {(r["session"], r["bill"]): r for r in load()["bills"]}
    nb = fulltext_neighbours()
    cache = {}
    for r in rows:
        key = r["bill"]
        if key not in cache:
            date = rc[key][0][0] if key in rc else None
            agg = {p: [0.0, 0.0, 0.0, 0.0] for p in PARTIES}     # all: s,w  same-room: s,w
            best = 0.0
            if date:
                R = first_room(corpus[key]) if key in corpus else None
                for c, j in nb.get(key, []):
                    lst = rc.get(c, [])
                    if not lst or not lst[0][0] or lst[0][0] >= date:
                        continue
                    best = max(best, j)
                    sameR = corpus.get(c) is not None and first_room(corpus[c]) == R
                    for p in PARTIES:
                        xs = [x[2] for x in lst[0][4] if x[1] == p]
                        if xs:
                            v = sum(xs) / len(xs)
                            agg[p][0] += v * j; agg[p][1] += j
                            if sameR:
                                agg[p][2] += v * j; agg[p][3] += j
            cache[key] = (agg, best)
        agg, best = cache[key]
        a = agg[r["party"]]
        r["ftn_has"] = int(a[1] > 0); r["ftn_party"] = a[0] / a[1] if a[1] else 0.5
        r["ftn_room_has"] = int(a[3] > 0); r["ftn_room"] = a[2] / a[3] if a[3] else 0.5
        r["ftn_best"] = best
    return rows


FTN_COLS = ["ftn_has", "ftn_party", "ftn_room_has", "ftn_room", "ftn_best"]


# ------------------------------------------------------------------------------------------------------
# IDEAL POINTS -- every legislator's position on the political map, from their own past votes, and every
# bill's position from its patron and co-patrons (co-sponsorship reveals the coalition). Owner, 2026-09-25:
# "consider things like district location composition etc to decide this person simply would never vote
# this way" -- a district's pull shows up in its member's voting record, so this is the district proxy until
# Census data is available (needs a key only the owner can register).
# Fitted per target YEAR on strictly earlier years; contested roll calls only (>=10% on the losing side).
# ------------------------------------------------------------------------------------------------------
def ideal_points():
    """Per CHAMBER: the two chambers never vote on the same roll calls, so one combined SVD lets the larger
    House block swamp the Senate (first version: every 'moderate' it found was a senator sitting near 0)."""
    import json
    from corpus import PEOPLE
    people = json.load(open(PEOPLE))
    chamber_of = {k: ("H" if v.get("chamber") == "lower" else "S") for k, v in people.items() if isinstance(v, dict)}
    d = CVT.build()
    by = collections.defaultdict(list)                       # (year, chamber) -> contested ballots
    for s, b, vid, date, ven, ballots in d["rolls"]:
        sup = sum(x[2] for x in ballots) / len(ballots)
        if .10 <= sup <= .90:
            chs = collections.Counter(chamber_of.get(w) for w, _p, _s in ballots if chamber_of.get(w))
            ch = chs.most_common(1)[0][0] if chs else b[0]    # the chamber of the people who voted
            by[(int(s[:4]), ch)].append(ballots)
    out = {}
    for Y in (2018, 2019, 2020, 2021, 2022, 2024, 2025, 2026):
        pts_all = {}
        for ch in ("H", "S"):
            rolls = [bl for (y, c), lst in by.items() if y < Y and c == ch for bl in lst]
            if not rolls:
                continue
            mem = sorted({w for bl in rolls for w, _p, _s in bl})
            mi = {w: i for i, w in enumerate(mem)}
            M = np.zeros((len(mem), len(rolls)))       # full precision: see STEADY
            pm = {}
            for j, bl in enumerate(rolls):
                for w, p_, s_ in bl:
                    M[mi[w], j] = 1.0 if s_ else -1.0; pm[w] = p_
            cnt = (M != 0).sum(0); cnt[cnt == 0] = 1
            M = np.where(M != 0, M - (M.sum(0) / cnt), 0)
            U, S, _Vt = np.linalg.svd(M, full_matrices=False)
            X = U[:, :2] * S[:2]
            nv = (M != 0).sum(1)
            if np.mean([X[mi[w], 0] for w in mem if pm.get(w) == PARTIES[0]] or [0]) > 0:
                X[:, 0] = -X[:, 0]
            X = X / (X.std(0) + 1e-9)
            for w, i in mi.items():
                pts_all[w] = (float(X[i, 0]), float(X[i, 1]), int(nv[i]))
        out[Y] = pts_all
    return out


def add_ideal(rows):
    IP = ideal_points()
    corpus = {(r["session"], r["bill"]): r for r in load()["bills"]}
    party, person = _party_lookup()
    pmean = {}
    for Y, pts in IP.items():
        for p in PARTIES:
            pass
    for r in rows:
        pts = IP.get(r["yr"])
        if pts is None:
            r.update(ip_has=0, ip_m1=0.0, ip_m2=0.0, ip_b1=0.0, ip_b2=0.0, ip_dist=0.0, ip_toward=0.0,
                     ip_spread=0.0, ip_bhas=0, ip_n=0.0)
            continue
        bill = corpus[r["bill"]]
        m = pts.get(r["who"])
        coal = [pts[k] for k in {person(bill["chief"]) or bill["chief"]} | {person(c) or c for c in bill["cops"]}
                if k in pts]
        b1 = float(np.mean([c[0] for c in coal])) if coal else 0.0
        b2 = float(np.mean([c[1] for c in coal])) if coal else 0.0
        spread = float(np.ptp([c[0] for c in coal])) if len(coal) > 1 else 0.0
        if m:
            r.update(ip_has=1, ip_m1=m[0], ip_m2=m[1], ip_n=math.log1p(m[2]),
                     ip_dist=float(math.hypot(m[0] - b1, m[1] - b2)) if coal else 0.0,
                     ip_toward=float(-abs(m[0] - b1)) if coal else 0.0)
        else:
            r.update(ip_has=0, ip_m1=0.0, ip_m2=0.0, ip_dist=0.0, ip_toward=0.0, ip_n=0.0)
        r.update(ip_b1=b1, ip_b2=b2, ip_spread=spread, ip_bhas=int(bool(coal)))
    return rows


IP_COLS = ["ip_has", "ip_m1", "ip_m2", "ip_b1", "ip_b2", "ip_dist", "ip_toward", "ip_spread", "ip_bhas", "ip_n"]
NUM = NUM + IP_COLS
GROUPS["ideal points (legislator & bill position)"] = IP_COLS


# ------------------------------------------------------------------------------------------------------
# DISTRICT COMPOSITION (Census ACS 2023 5-year, 2022 maps). Owner, 2026-09-25: "consider things like district
# location composition etc to decide this person simply would never vote this way". The 2022 maps took effect
# with the 2023 elections, so these join ONLY to sessions 2024+; a member whose last district was on the old
# map is not joined (their number means a different place).
# ------------------------------------------------------------------------------------------------------
def districts():
    import gzip, json
    from corpus import PEOPLE
    base = os.path.join(HERE, "..", "historical_cache", "va_districts")
    acs = {}
    for tag, ch in (("lower", "H"), ("upper", "S")):
        rows = json.load(gzip.open(os.path.join(base, f"acs_{tag}.json.gz"), "rt"))
        h = rows[0]
        for r in rows[1:]:
            d = dict(zip(h, r)); f = lambda k: float(d[k]) if d[k] not in (None, "", "-666666666") else float("nan")
            pop = f("B03002_001E"); ed = f("B15003_001E"); pv = f("B17001_001E"); hh = f("B25003_001E")
            acs[(ch, int(d[h[-1]]))] = {
                "d_white": f("B03002_003E") / pop, "d_black": f("B03002_004E") / pop,
                "d_hisp": f("B03002_012E") / pop, "d_income": f("B19013_001E") / 1e5,
                "d_college": sum(f(k) for k in ("B15003_022E", "B15003_023E", "B15003_024E", "B15003_025E")) / ed,
                "d_poverty": f("B17001_002E") / pv, "d_owner": f("B25003_002E") / hh, "d_age": f("B01002_001E") / 100}
    # WHICH DISTRICT each member holds: NOT the people file -- it mixes old- and new-map numbers for SITTING
    # members (Sickles is listed as 43, his pre-2022 district; he holds 17), which would put about half the
    # legislature in the wrong place. Instead: the ELECT candidate filings for the Nov 2023 elections (run on
    # the 2022 maps), joined to LIS Members.csv by finance.join_members. Verified: Sickles 17, Kilgore 45,
    # Shin 8, Tran 18. Zero LIS requests; members not in those filings get no district (flagged d_has=0).
    import csv as _csv
    sys.path.insert(0, os.path.join(HERE, "..", "historical_cache"))
    import finance as F
    _party, person = _party_lookup()
    coms = F.committees(["2023_10", "2024_01"])
    who = {}
    for sess in ("20251", "20261"):
        with gzip.open(os.path.join(HERE, "..", "historical_cache", "va", sess, "Members.csv.gz"), "rt") as fh:
            mem = [(r["MBR_HOU"], r["MBR_NAME"].strip()) for r in _csv.DictReader(fh)]
        m, _a, _x = F.join_members(coms, mem)
        for (ch, nm), code in m.items():
            c = coms[code]
            # office_unreadable ("0.00") rows cannot be checked for an old-map marker, so their district is
            # untrustworthy: Barry Knight's filing says 81 (old map) and joined him to a Black-majority
            # Chesapeake district. Excluded, not guessed.
            if c["old_map"] or not c["district"] or c.get("office_unreadable"):
                continue
            key = person(nm) or nm
            who.setdefault(key, acs.get((ch, c["district"])))
    return who


DIST_COLS = ["d_has", "d_white", "d_black", "d_hisp", "d_income", "d_college", "d_poverty", "d_owner", "d_age"]


def add_districts(rows):
    W = districts()
    for r in rows:
        v = W.get(r["who"]) if r["yr"] >= 2024 else None
        if v and all(x == x for x in v.values()):
            r["d_has"] = 1; r.update(v)
        else:
            r["d_has"] = 0; r.update({c: 0.0 for c in DIST_COLS[1:]})
    return rows


NUM = NUM + DIST_COLS
GROUPS["district composition (Census)"] = DIST_COLS


ROOM_AGG = ["mpat_rate", "msubj", "mroom_rate", "dev", "ip_m1", "d_college", "d_white", "defect"]


STEADY = 6      # decimals kept. Two computers add the same numbers in another order and differ in the 15th; a tree cut can turn that into 40 other calls


def add_room_aggregates(rows):
    """The room decides as a GROUP. For each first vote, the average record of the members of EACH side who
    are seated in this room (patron's party / the other party): on this patron, this subject, this room,
    similar bills, their map position, their districts. Specific to these people on this day -- sharper than
    the committee's all-time record or the party's chamber-wide stance. Roster = members voting."""
    g = collections.defaultdict(list)
    for r in rows:
        r.update({k: round(v, STEADY) for k, v in r.items() if isinstance(v, float)})      # the last step that every set of rows goes through
        g[r["bill"]].append(r)
    for rs in g.values():
        agg = {}
        for side in (1, 0):
            mem = [r for r in rs if r["same"] == side]
            for c in ROOM_AGG:
                agg[(side, c)] = round(float(np.mean([r[c] for r in mem])), STEADY) if mem else 0.0
            agg[(side, "n")] = len(mem)
        for r in rs:
            for c in ROOM_AGG:
                r["ra_own_" + c] = agg[(r["same"], c)]
                r["ra_oth_" + c] = agg[(1 - r["same"], c)]
            r["ra_own_n"] = agg[(r["same"], "n")]; r["ra_oth_n"] = agg[(1 - r["same"], "n")]
            r["ra_margin"] = agg[(1, "n")] - agg[(0, "n")]      # patron's side minus the other side, seats
    return rows


RA_COLS = [f"ra_{s}_{c}" for s in ("own", "oth") for c in ROOM_AGG] + ["ra_own_n", "ra_oth_n", "ra_margin"]
NUM = NUM + RA_COLS
GROUPS["the room's members, as a group"] = RA_COLS
