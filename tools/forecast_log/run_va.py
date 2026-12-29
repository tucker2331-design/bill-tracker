#!/usr/bin/env python3
"""Virginia's half of the daily forecast record (run.py). SWITCHED OFF: no job starts it. It waits for the owner's yes, and for the War Room's 2027 job
(PR 396), whose tools/calibration/live_calls.py it imports. It is a file of its own so that Pennsylvania's scheduled job doesn't reach Virginia's sources.

  python3 tools/forecast_log/run_va.py [--dry]
"""
from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import run  # noqa: E402
import va_live as VL  # noqa: E402


def new_lists(entries: list, tab: list, year: str) -> tuple:
    """(rows for run.FIRST, answers for it) from the War Room's tab: an open bill's list, whenever it differs from the last one saved; a voted bill's recorded votes."""
    head = {c: i for i, c in enumerate(tab[0])}
    last = {(r["bill"], r["room"]): r["members"] for _at, s, rows in entries if s == run.FIRST for r in rows}
    out, answers = [], {}
    for r in tab[1:]:
        if not r[0] or r[head["Session"]] != year:
            continue
        bill, room, day, members = r[head["Bill"]], r[head["Room"]], r[head["VoteDate"]], json.loads(r[10])
        if day:
            answers |= {(bill, "", m["who"]): (int(m["actual"] == "yes"), day) for m in members if m["actual"] in ("yes", "no") and not m.get("added")}
        else:
            now = {m["who"]: m["p"] for m in members}
            if last.get((bill, room)) != now:
                out.append({"bill": bill, "room": room, "members": now})
    return out, answers


def only_new(entries: list, stream: str, rows: list) -> list:
    """Each approval is asked about once, on the first run after it."""
    asked = {(r["bill"], r["from"]) for _at, s, old in entries if s == stream for r in old}
    return [r for r in rows if (r["bill"], r["from"]) not in asked]


def virginia(dry: bool) -> int:
    """Reads what the War Room's own daily job reads (live_calls.live_inputs: LIS's two bulk files and our tabs) and the lists that job made."""
    import live_calls as LC
    sheet = run._sheet("SPREADSHEET_ID")
    inp = LC.live_inputs(sheet)
    if inp is None or inp["session"] < run.LOCKED_FOR[:4]:
        print("[INFO/TIMING_LAG] [forecast_log] no regular session the forecasts are locked for is running; nothing to save")
        return 0
    year = inp["session"]
    if year > run.LOCKED_FOR[:4]:
        print(f"::error::[WARN/DATA_ANOMALY] [forecast_log] the forecasts are locked for {run.LOCKED_FOR[:4]}, and the state has moved to {year}: lock new ones or switch this job off")
        return 1
    records = LC.records(year, inp["year"], inp["bills"], inp["hist"], inp["people"], VL.corpus.load())
    votes = VL.read_votes(year, VL.as_history(inp["hist"]), *VL.as_files(inp["votes"], inp["people"]))

    lost, seen = votes["counters"]["vote_without_history_row"], len(votes["events"])
    if lost > 200 and lost > seen:
        # as in 2026, when the state's action file froze: new votes would have no bill, and their questions would just not appear
        raise RuntimeError(f"DATA_ANOMALY: {lost} recorded votes have no bill and only {seen} have one; nothing added")

    def make(entries, _today):
        lists, first = new_lists(entries, sheet.worksheet(LC.SC.TAB).get_all_values(), year)
        got, counts = VL.forecast(year, records, votes)
        return ([(run.FIRST, lists)] + [(s, only_new(entries, s, rows)) for s, rows in got.items()],
                {"session": year, **counts, "first-vote lists new or changed": len(lists)}, VL.answers(year, records, votes) | {run.FIRST: first}, {})
    return run.keep("va", sheet, dry, make)


def main(argv: list) -> int:
    moved = VL.locked_ok()
    if moved:
        print(f"::error::[CRITICAL/DATA_ANOMALY] [forecast_log] locked forecast code changed: {moved[:5]}; nothing forecast")
        return 1
    return virginia("--dry" in argv)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
