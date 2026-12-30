#!/usr/bin/env python3
"""Build a finished Virginia session's bill list again from the state's own data, and save it like any finished session.

WHY. Virginia's 2026 list was replaced on 2026-12-15, before session_copy.py existed, and Google's old versions of the sheet no longer
reach back that far. LIS still serves the finished session, and bill_tracker.build_bill_records takes any session it is allowed to read,
so the list is built by the same code that built it the first time. Nothing here touches the live list.

  SESSION=20261 python3 tools/session_archive/rebuild_va.py --check   build it, say what it holds, write nothing
  SESSION=20261 python3 tools/session_archive/rebuild_va.py           ...and save it (session_copy.save: archive + the pages' copy)

LOAD ON LIS: one run of the ordinary bill job, under its guards (request cap, shared file cache, back-off). Actions LIS's history file
lacks are read bill by bill, at most bill_events_fill.FETCHES_PER_RUN a run, and kept on disk for the next run (EVENTS_FILE).
ASSUMES LIS's list of a finished session is complete. BREAKS IF it drops bills later. Noticed by: `problems` compares with LIS's own count,
and refuses. A session LIS has not cleared us to read is refused (lis_authorization, a frozen list).
"""
import datetime
import json
import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, _ROOT)

import bill_events_fill  # noqa: E402
import session_copy  # noqa: E402
from bill_rows import bill_tracker_rows  # noqa: E402

SUMMARY_COL = 26   # AA, where the live tab keeps its summary (bill_tracker.COMPLETENESS_CELL); the pages find it there
SHOW = ("session_code", "session_display", "universe_count", "records_written", "history_behind_lis", "history_behind_lis_of", "events_due",
        "events_fetched", "events_fetch_failed", "events_backlog", "outcome_unverified", "outcome_impeached", "patron_missing", "checked_at_utc")


def grid(records, summary):
    """The tab as the live job lays it out: the rows, and the summary at AA1."""
    rows = [list(r) for r in bill_tracker_rows(records)]
    if len(rows[0]) > SUMMARY_COL:
        raise ValueError(f"the bill rows are {len(rows[0])} wide and would cover the summary")
    rows[0] += [""] * (SUMMARY_COL - len(rows[0])) + [json.dumps(summary, ensure_ascii=False)]
    return rows


def problems(session, live, summary):
    """Why this list may not be saved. [] when it is whole."""
    out = []
    if not live or session >= live:
        out.append(f"{session} is not finished: the live session is {live or 'unknown'}")
    if summary.get("session_code") != session:
        out.append(f"LIS answered for {summary.get('session_code')}, not {session}")
    if not summary.get("records_written") or summary.get("records_written") != summary.get("universe_count"):
        out.append(f"{summary.get('records_written')} of {summary.get('universe_count')} bills were built")
    behind = summary.get("history_behind_lis")
    if behind is None or behind:
        out.append(f"{'an unknown number of' if behind is None else behind} bills lack their latest action")
    return out


def main(argv):
    import bill_tracker as bt
    from lis_authorization import is_historical_authorized
    session = os.environ.get("SESSION", "").strip()
    if not is_historical_authorized(session):
        print(f"::error::{session or 'no session'} is not one LIS has cleared us to read")
        return 1
    http = bt.get_armored_session()
    info, ok, _ = bt.get_active_session_info(http)
    live = str((info or {}).get("code") or "") if ok else ""
    path = os.environ.get("EVENTS_FILE", ".va_finished_events.json")
    kept = [bill_events_fill.EVENTS_HEADER]
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            kept = json.load(f)
    extras = {"events_cache_grid": kept}
    records, summary = bt.build_bill_records(http, session, extras)
    rows, too_long = bill_events_fill.cache_rows(extras.get("events_cache") or {}, session, {r["bill"] for r in records}, summary["checked_at_utc"])
    with open(path, "w", encoding="utf-8") as f:
        json.dump(rows, f)
    print(json.dumps({k: summary.get(k) for k in SHOW}, indent=1))
    print(f"{len(rows) - 1} bills' own action lists kept for the next run, {too_long} too long to keep")
    wrong = problems(session, live, summary)
    for w in wrong:
        print(f"::{'warning' if '--check' in argv else 'error'}::{w}")
    if "--check" in argv or wrong:
        return 0 if "--check" in argv else 1
    from google.oauth2.service_account import Credentials
    import sheets_retry
    sheet = sheets_retry.authorize(Credentials.from_service_account_info(
        json.loads(os.environ["GCP_CREDENTIALS"]), scopes=["https://www.googleapis.com/auth/spreadsheets"])).open_by_key(bt.SPREADSHEET_ID)
    for line in session_copy.save(sheet, "VA", session, datetime.datetime.now(datetime.timezone.utc),
                                  grids={session_copy.SITE_TAB: grid(records, summary)}):
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
