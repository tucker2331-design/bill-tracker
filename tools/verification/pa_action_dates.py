#!/usr/bin/env python3
"""PA action dates: does the export's <date> agree with the date PA writes at the end of its own prose line?

INTERNAL DIAGNOSTIC ONLY (Standard #3): it parses <fullAction> prose, so nothing here may feed the lobbyist path.
It exists to measure one question (docs/knowledge/pa_bill_history_xml.md, 2026-12-15): on the live 2025_0 export,
1,299 actions carry a <date> that differs from the date in their own text (212 outside journal-remarks rows), while
the closed 2023_0 export has 0. Hypothesis: PA rewrites <date> to the event date when a session closes. Re-run on the
2025_0 export in January 2027 to confirm or refute it.

Reads local Bill History zips only (bulk feed files already downloaded; it makes no request).
Run: python3 tools/verification/pa_action_dates.py tools/historical_cache/pa/2023_0/*.zip [more.zip ...]
"""
from __future__ import annotations

import collections
import datetime
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from states.pa_adapter import read_export  # noqa: E402

_MON = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}
_TEXT_DATE = re.compile(r"(Jan|Feb|Mar|Apr|May|June?|July?|Aug|Sept?|Oct|Nov|Dec)[a-z]*\.?\s+(\d{1,2}),\s+(\d{4})")
_FIELD_DATE = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{2}|\d{4})$")
_JOURNAL = ("(Remarks see House Journal Page", "(Remarks see Senate Journal Page")


def _field(d: str) -> datetime.date | None:
    m = _FIELD_DATE.match(d.strip())
    if not m:
        return None
    y = int(m.group(3))
    y = y if y > 99 else (1900 + y if y >= 69 else 2000 + y)   # strptime's %y pivot, as states/pa_adapter._iso
    try:
        return datetime.date(y, int(m.group(1)), int(m.group(2)))
    except ValueError:
        return None


def _text(full: str) -> datetime.date | None:
    found = _TEXT_DATE.findall(full)
    if not found:
        return None
    mon, day, year = found[-1]   # PA writes the action's date LAST on the line
    try:
        return datetime.date(int(year), _MON[mon[:3].lower()], int(day))
    except ValueError:
        return None


def measure(path: str) -> dict:
    # The adapter's own reader: picks the member by being .xml and fails closed unless there is exactly one (Gemini #293).
    with open(path, "rb") as fh:
        root = read_export(fh.read())
    out = {"export_date": root.get("exportDate", ""), "actions": 0, "compared": 0, "field_unreadable": 0,
           "disagree": 0, "disagree_journal": 0, "disagree_bills": set(), "gap_days": collections.Counter(),
           "by_verb": collections.Counter()}
    for b in root.iter("bill"):
        for a in b.iter("action"):
            out["actions"] += 1
            t = _text(a.findtext("fullAction") or "")
            if t is None:
                continue   # no date in the prose line: nothing to compare (counted as actions - compared)
            f = _field(a.findtext("date") or "")
            if f is None:
                out["field_unreadable"] += 1
                continue
            out["compared"] += 1
            if f != t:
                verb = (a.findtext("verb") or "").strip()
                out["disagree"] += 1
                out["disagree_journal"] += verb in _JOURNAL
                out["disagree_bills"].add(b.get("id"))
                out["gap_days"][(f - t).days] += 1
                out["by_verb"][verb] += 1
    return out


def main(paths: list[str]) -> int:
    if not paths:
        print(__doc__)
        return 2
    for p in paths:
        m = measure(p)
        gaps = sorted(m["gap_days"])
        print(f"{p}\n  export {m['export_date']}: {m['actions']} actions, {m['compared']} with a date in the text "
              f"({m['field_unreadable']} with an unreadable <date>)")
        print(f"  <date> != text date: {m['disagree']} on {len(m['disagree_bills'])} bills "
              f"({m['disagree_journal']} journal-remarks, {m['disagree'] - m['disagree_journal']} other)")
        if gaps:
            print(f"  gap in days (<date> minus text): min {gaps[0]}, max {gaps[-1]}, most common "
                  f"{m['gap_days'].most_common(3)}")
            print(f"  by verb: {m['by_verb'].most_common(8)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
