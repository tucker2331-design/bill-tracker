#!/usr/bin/env python3
"""Virginia bills as they stood when filed, for tests that read the bill list itself: titles, twins and co-sponsors.

Our bill list is a copy taken after each session. Titles are rewritten when a bill moves, twins were matched on those titles, and the sponsor of a bill
merged into another is listed as its co-sponsor, with no date. A test on that copy is told a little of the result (docs/testing/first_vote.md, 2026-12-30).

  install()                                              corpus.load() then gives filed titles, twins by filed text, and no sponsors gained by a later merger
  python3 tools/calibration/filed_only.py party          next_party_vote.py's test on those bills
  python3 tools/calibration/filed_only.py weekly         next_party_vote_weekly.py's
  python3 tools/calibration/filed_only.py score2027      after the session: both locked forecasts, scored on 2027 bills as filed

Limit: no filed text is held for 2023 or before 2020, so those bills keep the titles and twins of the copy. They only teach; they are never scored.
"""
from __future__ import annotations

import collections
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import corpus  # noqa: E402
import first_vote as FV  # noqa: E402
import summary_memory as SM  # noqa: E402


def as_filed(bills: list, votes: dict, alike: dict, text: dict) -> tuple[list, collections.Counter]:
    """(bills, what changed). votes and alike: first_vote.assemble()'s "rc" and "nb". text: {(session, bill): filed summary with its title line}."""
    by = {(b["session"], b["bill"]): b for b in bills}
    late, out, n = FV.merged_later(by, votes), [], collections.Counter()
    for k, b in by.items():
        keep = [(c, p) for c, p in zip(b["cops"], b["cop_parties"]) if c not in late.get(k, ())]
        new = {**b, "cops": [c for c, _ in keep], "cop_parties": [p for _, p in keep]}
        if k in text:
            twins = [(near, c[1]) for c, near in alike.get(k, []) if c[0] == k[0] and c in by and by[c]["chamber"] != b["chamber"] and near >= FV.TWIN]
            new |= {"title": SM.SENTENCE.split(text[k])[0], "companion": max(twins)[1] if twins else None}
        n["bills"] += 1
        n["with filed text"] += k in text
        n["sponsors dropped"] += len(b["cops"]) - len(keep)
        n["twin changed"] += new["companion"] != b["companion"]
        n["title changed"] += new["title"] != b["title"]
        out.append(new)
    return out, n


def install() -> None:
    whole, d = corpus.load(), FV.assemble()
    bills, n = as_filed(whole["bills"], d["rc"], d["nb"], SM.summaries(heading=True))
    print("[filed_only]", dict(n))
    corpus.load = FV.load = lambda *a, **k: {**whole, "bills": bills}       # first_vote took its own copy of the name when it was imported


def main(argv) -> None:
    install()                                    # before the tests are imported, so that none of them keeps the old list
    import next_party_vote as N
    import next_party_vote_weekly as W
    if argv == ["party"]:
        N.main()
    elif argv == ["weekly"]:
        W.report(("2024", "2025", "2026"))
    elif argv == ["score2027"]:
        N.score2027()
        W.score2027()
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
