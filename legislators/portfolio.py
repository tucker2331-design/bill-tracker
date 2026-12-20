"""A member's record across sessions, for the approved legislator page (web/approved_designs/legislator_page).

State-agnostic and pure: every state's loader (legislators/<st>_history.py) hands in the same normalized shapes and
this module computes the page's numbers with the definitions the approved demo used
(tools/calibration/pa/pa_legislator_example.py, pa_mock_v5.py), so a Virginia delegate and a Pennsylvania
representative are measured the same way (Standard #6).

Normalized inputs
-----------------
Session: {"code": "20261", "label": "2026", "open": bool, "bills": [Bill], "rollcalls": [RollCall],
          "party": {member_id: "D"|"R"|...}, "chamber_of": {member_id: "H"|"S"}}
Bill:    {"id": "HB 9", "origin": "H"|"S", "sponsor": member_id, "cosponsors": [member_id], "cmte": committee name
          or "" (the first committee it was referred to in its own chamber), "out": 0|1, "passed": 0|1, "law": 0|1,
          "end": "" | "dead" | "carried_dead" | "carried" | "vetoed" (how it ended other than in law; optional),
          "live": true when a later session still carries it (the site shows it; optional),
          "last": [iso date, "H"|"S"|"", action words, committee or ""] or None, "title": str, "name": str|None}
RollCall: {"chamber": "H"|"S", "votes": {member_id: "Y"|"N"|other}}

Definitions (the demo's, written once here)
-------------------------------------------
* Usual for bills like theirs (`expected`): for each bill, the out-of-committee rate of bills in EARLIER sessions
  with the same chamber, committee and sponsor standing (majority/minority); a key never seen before takes the
  earlier sessions' overall rate. Earlier sessions only: a session is never its own benchmark. A bill in the open
  session not yet referred to a committee takes its chamber and standing's rate across every committee.
* Contested roll call: 10% or more of those voting yes or no voted no. Crossing: voting against the majority of
  one's own party on that roll call (a party tie is no majority: nobody crosses). Rank: 1 + members of the same
  party and chamber who crossed LESS often, out of every such member with MIN_CONTESTED or more contested votes.
* Repeat co-signers (both ways): 10+ shared bills AND 1.5x or more that member's usual rate on comparable bills.
"""
from __future__ import annotations

import collections
from typing import Dict, Iterable, List, Optional

CONTESTED_NO_SHARE = 0.10
MIN_CONTESTED = 40            # tools/calibration/votes.py MIN_VOTES: below 40 votes a crossing rate is noise. A member who
                              # served part of a session (a replacement) is ranked only once they reach it, and is not
                              # a cohort member before then (VA 2026: 105 House members voted for 100 seats)
MIN_SHARED, MIN_TIMES = 10, 1.5
HABITUAL_SHARE = 0.6          # a co-signer on 60%+ of the member's bills who is not a pattern: signs nearly everything


def standing(session: dict, chamber: str, party: str) -> Optional[str]:
    """'majority' / 'minority' from the session's own seat counts; None when the party is unknown or seats tie."""
    if not party:
        return None
    seats = collections.Counter(p for m, p in session["party"].items() if session["chamber_of"].get(m) == chamber and p)
    if not seats:
        return None
    top = seats.most_common()
    if len(top) > 1 and top[0][1] == top[1][1]:
        return None
    return "majority" if top[0][0] == party else "minority"


def expected_rates(sessions: List[dict]) -> Dict[int, float]:
    """id(bill) -> the usual out-of-committee rate for bills like it, from earlier sessions only. A bill whose session
    has no earlier session is absent (no benchmark exists)."""
    acc = collections.defaultdict(lambda: [0, 0])
    wide = collections.defaultdict(lambda: [0, 0])        # (chamber, standing), every committee
    tot = [0, 0]
    out: Dict[int, float] = {}
    for s in sessions:
        keyed = []
        for b in s["bills"]:
            std = standing(s, b["origin"], s["party"].get(b["sponsor"], ""))
            k = (b["origin"], b["cmte"], std)
            keyed.append((b, k, (b["origin"], std)))
            if tot[1]:
                # a bill in the session under way that is not referred yet (a prefile) has no committee to compare
                # with: it takes the rate for its chamber and standing across every committee, never the rate of
                # earlier bills that ALSO show no committee (those never went to one; measured 2026-12-20: H0335's two
                # 2027 prefiles read "usual 1.6 of 2" that way)
                n, d = wide[k[0], std] if s.get("open") and not b["cmte"] else acc[k]
                out[id(b)] = n / d if d else tot[0] / tot[1]
        for b, k, w in keyed:
            for a in (acc[k], wide[w]):
                a[0] += b["out"]
                a[1] += 1
            tot[0] += b["out"]
            tot[1] += 1
    return out


def carry(member: str, sessions: List[dict], rates: Dict[int, float]) -> List[dict]:
    """One row per session that has a benchmark: bills, out of committee, usual for bills like theirs, passed, law."""
    rows = []
    for s in sessions:
        mine = [b for b in s["bills"] if b["sponsor"] == member]
        if not mine or not all(id(b) in rates for b in mine):
            continue
        ch = mine[0]["origin"]
        rows.append({"session": s["label"], "bills": len(mine), "out": sum(b["out"] for b in mine),
                     "expected": round(sum(rates[id(b)] for b in mine), 1), "passed": sum(b["passed"] for b in mine),
                     "law": sum(b["law"] for b in mine), "open": bool(s.get("open")),
                     "standing": standing(s, ch, s["party"].get(member, ""))})
    return rows


def bill_rows(member: str, sessions: List[dict], shown: Iterable[str]) -> List[dict]:
    """The page's bill list (BILLS): every bill they sponsored in the sessions the carry table shows."""
    keep = set(shown)
    return [{"s": s["label"], "id": b["id"], "name": b.get("name"), "title": b["title"], "cmte": b["cmte"],
             "out": b["out"], "passed": b["passed"], "law": b["law"], "end": b.get("end", ""),
             "live": bool(b.get("live")), "last": b["last"]}
            for s in sessions if s["label"] in keep for b in s["bills"] if b["sponsor"] == member]


def contested_votes(session: dict) -> Dict[str, dict]:
    """member -> {contested_votes, with_party, crossed} for one session's contested roll calls."""
    tally = collections.defaultdict(lambda: [0, 0])          # [contested votes cast yes/no, crossed]
    for rc in session["rollcalls"]:
        yn = {m: v for m, v in rc["votes"].items() if v in ("Y", "N")}
        no = sum(1 for v in yn.values() if v == "N")
        if not yn or no / len(yn) < CONTESTED_NO_SHARE:
            continue
        by_party = collections.defaultdict(collections.Counter)
        for m, v in yn.items():
            p = session["party"].get(m)
            if p:
                by_party[p][v] += 1
        for m, v in yn.items():
            p = session["party"].get(m)
            if not p:
                continue
            c = by_party[p]
            if c["Y"] == c["N"]:
                tally[m][0] += 1                               # cast, but the party had no majority to cross
                continue
            tally[m][0] += 1
            tally[m][1] += int(v != ("Y" if c["Y"] > c["N"] else "N"))
    return {m: {"contested_votes": n, "with_party": n - x, "crossed": x} for m, (n, x) in tally.items()}


def votes(member: str, sessions: List[dict]) -> List[dict]:
    """The page's 'How they vote' rows: per session they voted in, crossed k of n contested votes and their rank in
    their party and chamber (1 = crossed least)."""
    rows = []
    for s in sessions:
        if not s["rollcalls"]:
            continue
        stats = contested_votes(s)
        me = stats.get(member)
        if not me or me["contested_votes"] < MIN_CONTESTED:
            continue
        party, ch = s["party"].get(member), s["chamber_of"].get(member)
        rate = lambda m: stats[m]["crossed"] / stats[m]["contested_votes"]
        cohort = [m for m in stats if s["party"].get(m) == party and s["chamber_of"].get(m) == ch
                  and stats[m]["contested_votes"] >= MIN_CONTESTED]
        rank = 1 + sum(1 for m in cohort if rate(m) < rate(member))
        rows.append({"session": s["label"], **me, "rank_in_party": f"{rank} of {len(cohort)} (1 = most loyal)"})
    return rows


def first_session(member: str, sessions: List[dict]) -> Optional[str]:
    """The first session in the data in which they sponsored a bill (a lower bound: the data has a start)."""
    for s in sessions:
        if any(b["sponsor"] == member for b in s["bills"]):
            return s["code"]
    return None


def _top_cmte(bills: List[dict]):
    c = collections.Counter(b["cmte"] for b in bills if b["cmte"])
    return c.most_common(1)[0] if c else ("", 0)


def ties(member: str, sessions: List[dict], name_of: Dict[str, str]) -> dict:
    """Repeat co-signers both ways, over every session given (the demo's v5 rule)."""
    chamber = next((s["chamber_of"][member] for s in reversed(sessions) if member in s["chamber_of"]), None)
    party = next((s["party"][member] for s in reversed(sessions) if s["party"].get(member)), None)
    pool = [(s, b) for s in sessions for b in s["bills"] if b["origin"] == chamber]
    party_of = lambda s, m: s["party"].get(m)
    mine = [b for s, b in pool if b["sponsor"] == member]
    same = [b for s, b in pool if b["sponsor"] != member and party_of(s, b["sponsor"]) == party]
    signed_pool = collections.Counter(c for b in same for c in set(b["cosponsors"]))
    signed_mine = collections.Counter(c for b in mine for c in set(b["cosponsors"]) if c != member)
    signers = []
    chamber_now = lambda m: next((s["chamber_of"][m] for s in reversed(sessions) if m in s["chamber_of"]), None)
    for k, n in signed_mine.items():
        if chamber_now(k) != chamber:          # a co-signer from the other chamber: compared within a chamber only
            continue
        shared = [b for b in mine if k in b["cosponsors"]]
        # no same-party bills to compare with: there is no usual rate (None), never a rate of 0
        usual = signed_pool[k] / len(same) if same else None
        share = n / len(mine)
        tc, tn = _top_cmte(shared)
        signers.append({"key": k, "id": k, "name": name_of.get(k, k), "n": n, "of": len(mine), "share": round(share, 3),
                        "usual": None if usual is None else round(usual, 3), "times": round(share / usual, 1) if usual else None,
                        "top_cmte": tc, "top_cmte_n": tn})
    # whose bills they sign: per sponsor, the share of that sponsor's bills they signed vs their usual rate on that
    # party's other bills
    by_sponsor = collections.defaultdict(list)
    for s, b in pool:
        if b["sponsor"] != member:
            by_sponsor[b["sponsor"]].append((s, b))
    i_sign = []
    for sp, bs in by_sponsor.items():
        theirs = [b for _, b in bs]
        got = [b for b in theirs if member in b["cosponsors"]]
        if not got:
            continue
        p = party_of(bs[-1][0], sp)
        others = [b for s, b in pool if b["sponsor"] not in (sp, member) and party_of(s, b["sponsor"]) == p]
        usual = sum(1 for b in others if member in b["cosponsors"]) / len(others) if others else None
        share = len(got) / len(theirs)
        tc, tn = _top_cmte(got)
        i_sign.append({"key": sp, "id": sp, "name": name_of.get(sp, sp), "party": p, "n": len(got), "of": len(theirs),
                       "share": round(share, 3), "usual": None if usual is None else round(usual, 3), "times": round(share / usual, 1) if usual else None,
                       "top_cmte": tc, "top_cmte_n": tn})
    last_party = lambda m: next((s["party"][m] for s in reversed(sessions) if s["party"].get(m)), None)
    for x in signers:
        x["party"] = last_party(x["key"])
    pat = lambda xs: sorted([x for x in xs if x["n"] >= MIN_SHARED and (x["times"] or 0) >= MIN_TIMES],
                            key=lambda x: (-(x["times"] or 0), x["key"]))
    habitual = sorted([x for x in signers if x["share"] >= HABITUAL_SHARE and (x["times"] or 9) < MIN_TIMES],
                      key=lambda x: (-x["n"], x["key"]))
    i_signed_bills = sum(1 for _, b in pool if b["sponsor"] != member and member in b["cosponsors"])
    cross_on_mine = sum(n for k, n in signed_mine.items() if last_party(k) not in (party, None))
    tot_on_mine = sum(signed_mine.values())
    cross_i = sum(x["n"] for x in i_sign if x["party"] not in (party, None))
    tot_i = sum(x["n"] for x in i_sign)
    return {
        "legislator": {"member": member, "sessions": [s["code"] for s in sessions], "her_bills": len(mine),
                       "rule": {"min_shared": MIN_SHARED, "min_times": MIN_TIMES},
                       "signers_pattern": pat(signers)[:10], "signers_pattern_count": len(pat(signers)),
                       "signers_total": len(signers), "signers_habitual": [x["name"] for x in habitual],
                       "i_sign_pattern": pat(i_sign)[:10], "i_sign_pattern_count": len(pat(i_sign)),
                       "i_sign_sponsors": len(i_sign), "i_sign_bills": i_signed_bills},
        "work": {"cross_party_on_hers": f"{cross_on_mine} of {tot_on_mine}", "cross_party_she_signs": f"{cross_i} of {tot_i}"},
    }
