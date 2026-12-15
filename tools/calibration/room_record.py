#!/usr/bin/env python3
"""A committee's record for one session — the three War Room "room" tiles, reproducible from files in the repo.

WHY (owner 2026-12-15, on the HB 1515 War Room draft): "somewhere we need to know what sessions or timeline you're
referring to … I need to know out of what." The draft's room tiles (68 of 1,693 · 102 of 309 · 72 of 312) had no
recorded script or window, and two of them could not be reproduced from any session's files. This script is the
source now; every tile carries its session.

THE THREE NUMBERS (one committee, one session, chamber-level comparison):
  no_votes   member votes cast N, of member votes cast Y or N, in the committee AND its subcommittees
             (VOTE.CSV rows whose id is `<com>V…` or `<com><sub>V…`; abstain/not-voting excluded; a vote id is
             counted once). Rank: among the chamber's committees, lowest share first.
  reported   bills of the chamber's own type (HB in the House, SB in the Senate) FIRST referred to the committee
             that were later "Reported from <committee>"; compared with every other committee of the chamber.
  left       the same bills that carry LIS's end-of-session mark "Left in <committee>" (never voted out).
             Rank: among the chamber's committees, highest share first.

ASSUMES: LIS's 2025+ blob format (HISTORY.CSV Bill_id/History_description/History_refid; VOTE.CSV id then
member/vote pairs) — the files cached in tools/historical_cache/va/<session>/. Committee identity by the referral
text "Referred to Committee on <name>" and the `Hxx`/`Sxx` vote prefix the referral row's refid carries.
BREAKS IF: LIS renames a committee mid-session (the referral text and outcome text would disagree — the bill then
counts as referred, neither reported nor left, and the three shares stop summing near 100%; the script prints
the remainder so that drift is visible, never hidden).
"""
from __future__ import annotations

import argparse
import collections
import csv
import gzip
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(os.path.dirname(HERE), "historical_cache", "va")
_REFERRED = re.compile(r"^([HS]) Referred to Committee (?:on |for )?(.+?)\s*$")


def load_history(session: str) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = collections.defaultdict(list)
    with gzip.open(os.path.join(CACHE, session, "HISTORY.CSV.gz"), "rt", errors="replace") as f:
        for r in csv.DictReader(f):
            out[r["Bill_id"]].append(r)
    return out


def bill_outcomes(history: dict[str, list[dict]], chamber: str) -> dict[str, dict]:
    """Per committee of `chamber` ('H'/'S'): bills first referred there, reported, left; and its vote prefix."""
    own = "HB" if chamber == "H" else "SB"
    stats: dict[str, dict] = collections.defaultdict(lambda: {"n": 0, "reported": 0, "left": 0, "code": None})
    for bill, rows in history.items():
        if not bill.startswith(own):
            continue
        first = next(((m.group(2), r["History_refid"]) for r in rows
                      if (m := _REFERRED.match(r["History_description"])) and m.group(1) == chamber), None)
        if first is None:
            continue
        com, code = first
        s = stats[com]
        s["n"] += 1
        if code and re.fullmatch(r"[HS]\d\d", code):
            s["code"] = code
        texts = [r["History_description"] for r in rows if r["History_description"].startswith(chamber + " ")]
        if any(t.startswith(f"{chamber} Reported from {com}") for t in texts):
            s["reported"] += 1
        if any(re.search(r"Left in (?:Committee )?" + re.escape(com) + r"\b", t) for t in texts):
            s["left"] += 1
    return stats


def member_votes(session: str) -> dict[str, list[int]]:
    """committee code -> [no votes, yes+no votes], committee and subcommittees together, each vote id once."""
    out: dict[str, list[int]] = collections.defaultdict(lambda: [0, 0])
    seen = set()
    with gzip.open(os.path.join(CACHE, session, "VOTE.CSV.gz"), "rt", errors="replace") as f:
        for row in csv.reader(f):
            m = re.match(r"([HS]\d\d)(?:\d{3})?V", row[0]) if row else None
            if not m or row[0] in seen:
                continue
            seen.add(row[0])
            for i in range(1, len(row) - 1, 2):
                if row[i + 1] in ("Y", "N"):
                    out[m.group(1)][1] += 1
                    out[m.group(1)][0] += row[i + 1] == "N"
    return out


def pct(k: int, n: int) -> str:
    return f"{round(100 * k / n)}%" if n else "—"


def record(session: str, committee: str) -> dict:
    chamber = committee[0]
    stats = bill_outcomes(load_history(session), chamber)
    by_code = {s["code"]: name for name, s in stats.items() if s["code"]}
    name = by_code.get(committee)
    if name is None:
        raise SystemExit(f"{committee} not found among {chamber} referrals in {session}: {sorted(by_code)}")
    votes = member_votes(session)
    chamber_codes = [c for c in votes if c.startswith(chamber) and c in by_code]
    s = stats[name]
    others = [v for k, v in stats.items() if k != name]
    on, ot = sum(v["reported"] for v in others), sum(v["n"] for v in others)
    no_rank = sorted(chamber_codes, key=lambda c: votes[c][0] / votes[c][1]).index(committee) + 1
    left_rank = sorted(stats, key=lambda k: -stats[k]["left"] / stats[k]["n"]).index(name) + 1
    return {"session": session, "committee": name, "code": committee, "chamber_committees": len(stats),
            "no_votes": votes[committee], "no_rank_lowest_first": no_rank, "vote_committees": len(chamber_codes),
            "bills": s["n"], "reported": s["reported"], "left": s["left"],
            "other_reported": [on, ot], "left_rank_highest_first": left_rank,
            "neither": s["n"] - s["reported"] - s["left"]}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--session", default="20261")
    ap.add_argument("--committee", default="H20")
    r = record(**vars(ap.parse_args()))
    n, t = r["no_votes"]
    print(f"{r['committee']} ({r['code']}), session {r['session']}")
    print(f"  members' votes no      {n:,} of {t:,} · {pct(n, t)} · rank {r['no_rank_lowest_first']} lowest of "
          f"{r['vote_committees']} committees")
    print(f"  bills reported         {r['reported']} of {r['bills']} · {pct(r['reported'], r['bills'])} · other "
          f"committees {pct(*r['other_reported'])} ({r['other_reported'][0]:,} of {r['other_reported'][1]:,})")
    print(f"  bills left in committee {r['left']} of {r['bills']} · {pct(r['left'], r['bills'])} · rank "
          f"{r['left_rank_highest_first']} highest of {r['chamber_committees']}")
    print(f"  neither (continued, tabled, incorporated, still open): {r['neither']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
