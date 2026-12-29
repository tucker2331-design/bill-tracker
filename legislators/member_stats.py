"""The Member_Stats tab, every state: one row per member with the numbers the approved legislator page reads
(web/src/data/legislator_assemble.ts parses it; legislators/portfolio.py computes it). Each state's job supplies its
sessions in portfolio's normalized shapes (legislators/<st>_history.py) and calls `grid`.

Row: Member ID, Data As Of (UTC), Stats 1..n — the member's JSON split at CELL_CHARS (Google Sheets holds 50,000
characters a cell); the site joins the cells. Width is the widest row, so every row has every column.
"""
from __future__ import annotations

import json
from typing import Dict, List, Optional, Tuple

from . import portfolio as P

TAB = "Member_Stats"
CELL_CHARS = 45000


def grid(order: List[str], sessions: List[dict], vote_sessions: List[dict], names: Dict[str, str], now_utc: str,
         benchmark: Optional[List[dict]] = None, words: Optional[Dict[str, str]] = None) -> Tuple[List[list], dict]:
    """`sessions`: the terms the page shows (carry, co-signers, bills, first session), oldest first; `vote_sessions`:
    those whose floor roll calls are complete enough to rank members; `benchmark`: earlier sessions that only feed the
    usual rate for bills like theirs (never shown); `words`: page words derived from what was read (the years shown),
    which the site lays over the state's own (legislator_assemble.jobWords). Pure."""
    rates = P.expected_rates((benchmark or []) + sessions)
    rows, sizes, empty = [], [], 0
    for m in order:
        carry = P.carry(m, sessions, rates)
        t = P.ties(m, sessions, names)
        body = {"id": m, "first_session": P.first_session(m, sessions), "carry": carry,
                "votes": P.votes(m, vote_sessions), "work": t["work"], "ties": t["legislator"],
                # which sessions' votes were read: the page must tell "too few votes" from "no votes could be read"
                "vote_rule": {"sessions": [s["label"] for s in vote_sessions if s["rollcalls"]], "min": P.MIN_CONTESTED},
                "bills": P.bill_rows(m, sessions, [c["session"] for c in carry])}
        if words:
            body["words"] = words
        if not carry and not body["votes"] and not body["bills"]:
            empty += 1
        text = json.dumps(body, ensure_ascii=False, separators=(",", ":"))
        sizes.append(len(text))
        rows.append([m, now_utc] + [text[i:i + CELL_CHARS] for i in range(0, len(text), CELL_CHARS)])
    width = max([len(r) for r in rows] + [3])
    head = ["Member ID", "Data As Of (UTC)"] + [f"Stats {i}" for i in range(1, width - 1)]
    stats = {"member_stats_rows": len(rows), "member_stats_empty": empty, "member_stats_largest_chars": max(sizes or [0])}
    return [head] + [r + [""] * (width - len(r)) for r in rows], stats


def legislator_rows(legislators: List[list]) -> Tuple[Dict[str, dict], List[str]]:
    """The Legislators tab (header first) -> ({member id: row as a dict}, ids in the tab's order)."""
    head = legislators[0]
    need = ["Member ID", "Name", "Chamber", "District", "Party"]
    missing = [n for n in need if n not in head]
    if missing:
        raise RuntimeError(f"Legislators tab has no {missing} column")
    rows = [dict(zip(head, r)) for r in legislators[1:] if r and r[0].strip()]
    return {r["Member ID"].strip(): r for r in rows}, [r["Member ID"].strip() for r in rows]
