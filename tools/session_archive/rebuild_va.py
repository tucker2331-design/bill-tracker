#!/usr/bin/env python3
"""Build a finished Virginia session's bill list again from the state's own data, and save it like any finished session.

WHY. Virginia's 2026 list was replaced on 2026-12-15, before session_copy.py existed, and Google's old versions of the sheet no longer
reach back that far. LIS still serves the finished session, and bill_tracker.build_bill_records takes any session it is allowed to read,
so the list is built by the same code that built it the first time. Nothing here touches the live list.

  SESSION=20261 python3 tools/session_archive/rebuild_va.py --check   build it, say what it holds, write nothing
  SESSION=20261 python3 tools/session_archive/rebuild_va.py           ...and save it (session_copy.save: archive + the pages' copy)

LOAD ON LIS: one run of the ordinary bill job, under its guards (request cap, shared file cache, back-off). Actions LIS's history file
lacks are read bill by bill, at most bill_events_fill.FETCHES_PER_RUN a run, and kept on disk for the next run (EVENTS_FILE).
A bill carried over gets its closing action ("Left in Committee ...", November) in LIS's list for the NEXT session only, though the finished
session's bills file shows it as the last action. So bills still behind are asked for there too (`later_actions`), within the same limit.
ASSUMES LIS's list of a finished session is complete. BREAKS IF it drops bills later. Noticed by: `problems` compares with LIS's own count,
and refuses. A session LIS has not cleared us to read is refused (lis_authorization, a frozen list).
"""
import collections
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
        "events_fetched", "events_fetch_failed", "events_backlog", "outcome_unverified", "outcome_impeached", "patron_missing", "class_classified", "class_note", "checked_at_utc")


NOT_LISTED_LIMIT = 0.01   # share of a session LIS's class list may leave out before we call the list broken. Measured 2026-12-30: 8 of 3,645 (0.2%)


def class_problems(records, not_listed, note):
    """Why this list may not be saved for want of classes. [] when every bill has one, or LIS was asked for it by name and does not list it
    (2026: HR2002 to HR2009, resolutions laid on the Speaker's table). Those stay blank, which reads as unknown, and `main` names them."""
    without = {r["bill"] for r in records if not r["legislation_class"]}
    unread, unlisted = without - set(not_listed or ()), without & set(not_listed or ())
    out = []
    if note or not_listed is None:
        out.append(f"the class list was not read whole: {note or 'nobody knows which bills it left out'}")
    if unread:
        out.append(f"{len(unread)} of {len(records)} bills lack their class, such as {sorted(unread)[:5]}")
    if len(unlisted) > NOT_LISTED_LIMIT * len(records):
        out.append(f"LIS leaves {len(unlisted)} of {len(records)} bills out of its class list, more than a few")
    return out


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


def later_actions(cache, latest, ids, fetch, parse_date, cap):
    """Add to `cache` (in place) the actions a finished session's bills have only in the next session's list: newer than the bill's own list,
    and no later than its last action in the finished session's bills file (`latest`), so nothing done in the next session gets in.
    At most `cap` look-ups. -> what was asked, added, failed and still to ask."""
    short = sorted(b for b, e in cache.items() if ids.get(b) and bill_events_fill.is_behind(latest.get(b), e["events"], parse_date))
    out = {"asked": 0, "bills_completed": 0, "failed": [], "left_to_ask": max(0, len(short) - max(0, cap))}
    for bill in short[:max(0, cap)]:
        out["asked"] += 1
        try:
            found = fetch(ids[bill])
        except (OSError, ValueError) as err:   # network or a bad answer; the bill stays behind, is refused, and is asked again next run
            out["failed"].append(f"{bill}: {type(err).__name__}: {err}"[:200])
            continue
        own = cache[bill]["events"]
        dated = [(parse_date(e.get("date", "")), e) for e in found]
        new = [dict(e) for d, e in dated if d and d <= latest[bill] and bill_events_fill.is_behind(d, own, parse_date)]
        cache[bill] = dict(cache[bill], events=own + new, fresh=True)
        out["bills_completed"] += not bill_events_fill.is_behind(latest[bill], own + new, parse_date)
    return out


def ask_next_session(bt, http, session, live, cache, cap):
    """`later_actions` with LIS behind it: the bill ids, the last-action dates, and the live session's per-bill list."""
    resp = http.get(bt.BILL_LIST_URL, headers=bt.HEADERS, params={"sessionCode": session}, timeout=30)
    resp.raise_for_status()
    ids = {bt._clean_bill(b.get("LegislationNumber", "")): b.get("LegislationID") for b in resp.json().get("Legislations") or []}
    latest = {b: m.get("latest_action_date") for b, m in bt._build_bills_meta(session)[0].items()}
    return later_actions(cache, latest, ids, lambda i: bt._ADAPTER.fetch_bill_events(http, i, live), bt._parse_date, cap)


def keep_lists(path, cache, session):
    """Write the bills' own action lists down for the next run. No `cache` means the run failed before reading the old file into it: leave that."""
    if cache is None:
        return
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows, too_long = bill_events_fill.cache_rows(cache, session, set(cache), now)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(rows, f)
    print(f"{len(rows) - 1} bills' own action lists kept for the next run, {too_long} too long to keep")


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
    try:
        records, summary = bt.build_bill_records(http, session, extras)
        spare = bill_events_fill.FETCHES_PER_RUN - (summary.get("events_fetched") or 0) - (summary.get("events_fetch_failed") or 0)
        if live > session and summary.get("history_behind_lis") and not summary.get("events_backlog") and spare > 0:
            asked = ask_next_session(bt, http, session, live, extras["events_cache"], spare)
            print(f"asked session {live} for the actions {session} lacks: {json.dumps(asked)}")
            # Not built again here: the look-up limit is counted inside one build, so a second would get it afresh. The next run uses these.
            print(f"{asked['bills_completed']} bills now have their latest action; run again to build with them")
    finally:   # whatever failed, and wherever: what was read is kept, so the next run never asks LIS for it again
        keep_lists(path, extras.get("events_cache"), session)
    print(json.dumps({k: summary.get(k) for k in SHOW}, indent=1))
    print("outcomes:", json.dumps(collections.Counter(r["outcome"] for r in records), sort_keys=True))
    unlisted = sorted({r["bill"] for r in records if not r["legislation_class"]} & (extras.get("class_not_listed") or set()))
    print(f"class unknown, LIS does not list them: {len(unlisted)} {unlisted[:20]}")
    wrong = problems(session, live, summary) + class_problems(records, extras.get("class_not_listed"), summary.get("class_note"))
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
