#!/usr/bin/env python3
"""When a state's action list contradicts itself (the row says one chamber, its committee is in the other), settle it from the
state's OTHER official record of the same bill, or say it is not settled. Codes and dates only, no wording, no bill numbers.

  python3 tools/reconciliation/chamber_conflict.py      replays real Virginia sessions with planted slips and planted real errors

NOT WIRED IN: nothing on Health uses `settles` yet (docs/architecture/state_health.md, "The two Virginia lines").

The other record, for Virginia, is the nightly bills file (BILLS.CSV, already read on every run): for each chamber, the bill's
last action there (date and action code) and its last committee there. `settles` is True only if one of these holds:
  EXACT  its last action in the row's own chamber IS this action (same date, same code), it names a committee of that chamber,
         and it shows nothing in the other chamber that day; or
  NEVER  it already covers a later day than this row, and shows no action and no committee in the other chamber at all.
Everything else is not settled and alarms, including a record that is missing, older than the row, or silent.
ASSUMES the two files are kept separately. BREAKS if one mistake is copied into both: no comparison of the two can see that."""
from __future__ import annotations

import collections
import csv
import datetime
import gzip
import os
import sys
from typing import NamedTuple, Optional

CACHE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "historical_cache", "va")


class Last(NamedTuple):
    """One chamber's side of the other record."""
    day: Optional[datetime.date] = None
    code: str = ""
    committee: str = ""


def settles(chamber: str, day: Optional[datetime.date], code: str, record: Optional[dict[str, Last]]) -> str:
    """"exact", "never" or "" (not settled: alarm). `record` maps every chamber letter to its Last."""
    if not record or chamber not in record or day is None:
        return ""
    own, others = record[chamber], [v for k, v in record.items() if k != chamber]
    if not others:
        return ""
    if code and (own.day, own.code) == (day, code) and own.committee[:1] == chamber and all(o.day != day for o in others):
        return "exact"
    if own.day and own.day > day and not any(o.day or o.code or o.committee for o in others):
        return "never"
    return ""


def _rows(session: str, name: str) -> list[dict]:
    with gzip.open(os.path.join(CACHE, session, name), "rt", encoding="utf-8-sig", errors="replace") as fh:
        return list(csv.DictReader(fh))


def _day(s: str) -> Optional[datetime.date]:
    try:
        m, d, y = (int(x) for x in s.split("/"))
        return datetime.date(y + 2000 if y < 100 else y, m, d)
    except ValueError:
        return None


def replay(session: str) -> collections.Counter:
    """Every real committee row of a past session, judged against the other record as it stood that night and at the end.
    slip = the committee's chamber letter is wrong (what Virginia did to SB102). error = the row's chamber is wrong, the bill
    really was in the other one. SIMULATED: past files carry no action code per row, so the action's own text stands in for
    it, and the nightly record is rebuilt from the history file; `end` uses Virginia's real bills file."""
    c: collections.Counter = collections.Counter()
    bills = {r["Bill_id"]: r for r in _rows(session, "Bills.csv.gz")}
    by_bill = collections.defaultdict(list)
    for r in _rows(session, "History.csv.gz"):
        text = r["History_description"]
        by_bill[r["Bill_id"]].append((_day(r["History_date"]), text[:1], text[2:].strip(), (r["History_refid"] or "").strip().upper()))
    for bill, rows in by_bill.items():
        b = bills.get(bill)
        end = b and {ch: Last(_day(b[f"Last_{n}_action_date"]), b[f"Last_{n}_action"].strip(), b[f"Last_{n}_committee_id"].strip())
                     for ch, n in (("H", "house"), ("S", "senate"))}
        nights, now = [], {"H": Last(), "S": Last()}
        for d, ch, text, ref in rows:                   # the other record after each single action, so mid-day copies too
            if ch in now:
                now = {**now, ch: Last(d, text, ref[:3] if ref[:1] == ch and ref[1:3].isdigit() else now[ch].committee)}
            nights.append(now)
        for i, (d, ch, text, ref) in enumerate(rows):
            if ch not in "HS" or not ch or ref[:1] != ch or not ref[1:3].isdigit() or d is None:
                continue
            other = "S" if ch == "H" else "H"
            tonight = nights[max(j for j, r in enumerate(rows) if r[0] == d)]
            c["rows"] += 1
            c["slip settled that night"] += bool(settles(ch, d, text, tonight))
            c["slip settled at the end"] += bool(settles(ch, d, text, end))
            later = [n for j, n in enumerate(nights) if j + 1 == len(rows) or rows[j + 1][0] != rows[j][0]]      # one a night
            c["slip settled on some night"] += any(settles(ch, d, text, n) for n in later)
            # a real error must never be settled: not by a copy from before it, during that day, or any time after
            c["real error MISSED"] += any(settles(other, d, text, n) for n in [{"H": Last(), "S": Last()}, *nights, end])
            c["settled by a copy from before the action"] += bool(i and rows[i - 1][0] != d and settles(ch, d, text, nights[i - 1]))
    return c


def main() -> int:
    missed = 0
    for s in ("231", "241", "242"):
        c = replay(s)
        missed += c["real error MISSED"]
        print(s, dict(c))
    return 1 if missed else 0


if __name__ == "__main__":
    sys.exit(main())
