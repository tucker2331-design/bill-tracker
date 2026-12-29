"""Pennsylvania scheduled job — the PA intake written to PA's OWN spreadsheet, read by the PA site the same way the
Virginia site reads Virginia's (owner 2026-11-01: a fully separate site, same code).

  * Fetching: states/pa_fetch.PoliteFetcher (bulk feeds only, <=1 request per URL per hour, one at a time, honest
    User-Agent, a 403 stops the run). The cache directory persists between runs (actions/cache), so the hourly cap
    holds across runs, not just within one.
  * Building: states/pa_adapter.run_intake (session discovered from the data page; fail closed on a partial universe).
  * Writing: the SAME Bill_Tracker layout as Virginia (bill_rows.py) + the completeness payload at AA1, and one
    Metrics_History heartbeat row, to the sheet in PA_SPREADSHEET_ID. Nothing touches Virginia's sheet.

Usage:  python3 pa_bill_tracker.py            # fetch, build, write (needs PA_SPREADSHEET_ID + GCP_CREDENTIALS)
        python3 pa_bill_tracker.py --dry-run  # fetch + build, print the completeness payload, write nothing
"""
import datetime
import json
import os
import sys

import urllib.error
import xml.etree.ElementTree as ET

import pytz

import action_where
import sheet_replace   # a tab is replaced in ONE request (audit #179)
import publish_breaker   # never publish a smaller bill list within a session
import session_copy   # a finished session is saved before a new one replaces it
import sheets_retry
import cadence   # the speed switch (cadence_profiles.json)

from bill_rows import BILL_TRACKER_HEADER, bill_tracker_rows
from states import get_state
from states import members, pa_adapter, pa_calendar, pa_fetch, pa_roster

PA = get_state("PA")
TAB = "Bill_Tracker"
COMPLETENESS_CELL = "AA1"            # same reserved cell as Virginia (the site finds it by content anyway)
# The data columns must never reach the metadata cell (the VA layout's rule, checked at import like bill_tracker.py).
if len(BILL_TRACKER_HEADER) >= 27:
    raise RuntimeError(f"Bill_Tracker data ({len(BILL_TRACKER_HEADER)} cols) would reach {COMPLETENESS_CELL}")
STATUS_HEADER = "Status (PA General Assembly)"   # column C's label on PA's sheet (Virginia's says "Status (LIS)")
CALENDAR_TAB = "Sheet1"              # the layout the Calendar screen reads (VA's calendar subsystem output)
ROSTER_TAB = "Committee_Roster"     # the War Room's committee members (no vote calls in PA: no model)
LEGISLATORS_TAB = "Legislators"     # one row per member: the legislator page's header (states/members.py)
METRICS_TAB, METRICS_HEADER = "Metrics_History", ["RunTimestampUTC", "Status", "Origin", "Outcome"]
ORIGIN = "bill_system_metrics"       # the bill worker's heartbeat origin, so Health reads PA the same way


def link_members(records, extras, fetcher, today, now_utc, people_dir, out):
    """Sponsor -> PA member id (the bill tab's Patron ID, and each co-sponsor's member_id), and the Legislators tab
    (states/members.py). Each link is checked on PA's own members feed (already fetched by the roster: a cache hit):
    if the feed names a different member for the same seat and surname, the link is refused and counted."""
    seats = {}
    try:
        for ch, name in pa_roster.CHAMBERS.items():
            seats.update(pa_roster.member_seats(fetcher.get(PA.urls["members"].format(chamber=ch)), name))
        feed_status = "ok"
    except (urllib.error.URLError, ET.ParseError, OSError) as e:
        feed_status = f"unavailable: {type(e).__name__}"

    def check(ch, dist, printed):
        hit = seats.get((ch, str(dist).lstrip("0")))
        return hit[0] if hit and members.surname(hit[1]) == members.surname(printed) else ""

    stats = members.link_state(records, extras.get("sponsor_seats", {}), people_dir, members.pa_keys, today, now_utc,
                               out, check, "PA")
    stats["members_feed_check"] = feed_status
    return stats


def build(fetcher, now=None, people_dir=None, out=None):
    """people_dir: the Open States data/pa checkout (PA_PEOPLE_DIR); out: receives the Legislators rows."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    today = now.astimezone(pytz.timezone(PA.timezone)).date()
    extras: dict = {}
    records, comp, export, meetings = pa_adapter.run_intake_full(fetcher, None, today, now.strftime("%Y-%m-%dT%H:%M:%SZ"),
                                                                 extras)
    year = int(comp["session_code"].split("_")[0])
    comp.update({
        # the keys the site's header + Health already read for Virginia
        "universe_count": comp["universe_declared"],
        "in_history_not_in_universe": [],
        "session_display": f"{year}-{year + 1} Regular Session" if comp["session_code"].endswith("_0")
                           else f"{year}-{year + 1} Special Session {comp['session_code'].split('_')[1]}",
    })
    # Committee rosters. A refusal (FeedRefused) still stops the whole run (owner rule); a broken or unreachable
    # roster feed does NOT hold back the bills — it is published as roster_status and the old tab is left alone.
    roster = None
    try:
        roster, rstats = pa_roster.run_roster(fetcher, PA.urls)
        comp.update(rstats)
        if not roster:
            # The feeds answered and listed nobody. PA's assignment feeds switch to the NEXT session on Dec 1 and stay
            # empty until it organises: on 2026-12-02 that empty answer replaced the roster, 5,207 of 5,290 bills lost
            # their member list, and the status still said "ok" (audit #178). An empty answer is not a roster: the
            # previous tab stays, and the coverage number is left out (the bill page reads the kept tab, which this
            # run did not measure), so Health shows "no result" beside this status instead of a number.
            roster = None
            comp["roster_status"] = "feed_empty: the previous tab stays"
            comp["roster_waiting"] = pa_roster.waiting_reason(rstats["roster_feed_terms"], year,
                                                              any(r.get("last_committee") for r in records))
            print(f"::notice::PA committee roster not due: {comp['roster_waiting']}; the previous tab stays"
                  if comp["roster_waiting"] else
                  "::error::PA committee roster feeds listed no members and gave no reason; the previous tab stays")
        else:
            comp.update(pa_roster.coverage(records, roster))
            comp["roster_status"] = "ok"
    except (urllib.error.URLError, ET.ParseError, OSError) as e:
        comp["roster_status"] = f"unavailable: {type(e).__name__}"
        print(f"::error::PA committee roster not refreshed ({type(e).__name__}: {e}); the previous tab stays")
    # Calendar: committee meetings (schedule RSS) + past session days (the export's floor actions). Reuses what the
    # intake already parsed; the roster only supplies display names, so a missing roster keeps the source's names.
    calendar, cstats = pa_calendar.build_calendar(export, meetings, roster, {r["bill"] for r in records})
    comp.update(cstats)
    # What's new: where each action happened (@actionChamber) + a short line from the structural fields.
    display = {x["key"]: x["committee"] for x in (roster or [])}
    where, short, from_full = {}, {}, 0
    reasons: dict = {}
    for bill, parts in extras.get("action_parts", {}).items():
        where[bill] = "".join(p["where"] for p in parts)
        lines = [pa_adapter.short_line(p, display) for p in parts]
        short[bill] = [ln for ln, _ in lines]
        for p, (_, f) in zip(parts, lines):
            if f:
                from_full += 1
                r = pa_adapter.keep_full_reason(p) or "none"
                reasons[r] = reasons.get(r, 0) + 1
    # CENSUS: every line kept as the source wrote it has a listed reason ("none" must stay 0 — a Health check)
    comp.update({"action_where_unknown": sum(c.count(action_where.UNKNOWN) for c in where.values()),
                 "action_short_from_full_action": from_full,
                 "action_short_from_full_by_reason": dict(sorted(reasons.items())),
                 "action_short_from_full_unexplained": reasons.get("none", 0)})
    comp.update(link_members(records, extras, fetcher, today, now.strftime("%Y-%m-%dT%H:%M:%SZ"), people_dir,
                             out if out is not None else {}))
    comp["requests_made"] = getattr(fetcher, "requests_made", None)
    comp["source_retries"] = getattr(fetcher, "retries_made", None)   # timeouts tried once more (states/pa_fetch.py)
    return records, comp, roster, calendar, action_where.rows_for(where, short)


def write(records, comp, sheet, roster=None, calendar=None, where_grid=None, legislators=None):
    import gspread
    rows = bill_tracker_rows(records, status_label=STATUS_HEADER, pipeline=True, links=True)
    # Publish breaker (publish_breaker.py): never a smaller bill list within the session, never an older session. On
    # HOLD the rows stay, the prior payload is stamped (Health counts publish_held_runs), and NOTHING ELSE built from this
    # run publishes either (calendar, What's new places, roster): a run whose bill list is anomalous is suspect as a
    # whole, and Action_Where is keyed to the rows it guards (Codex #317). The Legislators directory comes from Open
    # States, not this run, so it still publishes; the heartbeat always does.
    try:
        _bt = sheet.worksheet(TAB)
        prior = publish_breaker.read_prior(_bt, COMPLETENESS_CELL)
    except gspread.exceptions.WorksheetNotFound:
        _bt, prior = None, None
    ok, why, held = publish_breaker.judge(prior, comp.get("session_code"), comp.get("records_written", len(records)),
                                          state="PA", today=datetime.datetime.now(pytz.timezone(PA.timezone)).date(),
                                          new_bills=[r[0] for r in rows[1:]],
                                          published=(lambda: _bt.col_values(1)[1:]) if _bt is not None else None)
    ok, why, held = session_copy.gate((ok, why, held), _bt, "PA", prior, comp.get("session_code"), comp.get("records_written", len(records)),
                                      datetime.datetime.now(pytz.timezone(PA.timezone)).date(), skip=PA.session_copy_skip)
    if not ok:
        publish_breaker.hold(_bt, COMPLETENESS_CELL, prior, held, why, comp["checked_at_utc"])
        comp["publish_held_runs"] = held["runs"]
        print(f"::error::PA {TAB} NOT replaced: {why}; the previous {prior.get('records_written')} bills stay on the site")
    else:
        rows = publish_breaker.keep_rows(_bt, rows, held)
        publish_breaker.note(comp, why, held, comp["checked_at_utc"])
        if held or why.startswith("ok, but"):
            print(f"::warning::PA {TAB}: {why}")
        old_roster = publish_breaker.roster_outdated(comp, prior, roster is not None)
        # ONE request (audit #179): rows over A..W with blanks down to the last row (old rows past today's universe go),
        # plus the completeness payload. Clear-then-write left the site empty whenever the write failed.
        sheet_replace.replace_or_create(sheet, TAB, rows, width=23, cells={
            COMPLETENESS_CELL: json.dumps(comp, ensure_ascii=False)}, spare_rows=50)
    if not ok:
        calendar = where_grid = roster = None
        old_roster = False
    if calendar is not None:
        # AA1 = the calendar's freshness clock (the site's header reads it, as it does Virginia's Sheet1!AA1)
        # ONE request (audit #179): the calendar over A..Q, blanks below, and the AA1 clock.
        sheet_replace.replace_or_create(sheet, CALENDAR_TAB, calendar, width=17, cells={COMPLETENESS_CELL: comp["checked_at_utc"]},
                                        spare_rows=50)
    pending = []   # side tabs whose write failed; one last try before the heartbeat (sheets_retry.settle)
    if where_grid is not None:
        try:
            action_where.write(sheet, where_grid)   # enrichment: never blocks the roster, calendar or heartbeat
        except (gspread.exceptions.APIError, gspread.exceptions.GSpreadException) as e:
            comp["action_where_status"] = f"write failed: {type(e).__name__}"   # rides in the heartbeat below
            pending.append(("action_where_status", action_where.ACTION_WHERE_TAB, lambda: action_where.write(sheet, where_grid) and None))
            print(f"::warning::PA {action_where.ACTION_WHERE_TAB} write failed ({type(e).__name__}: {e}); "
                  f"What's new shows actions without where they happened (Gemini #260)")
    if roster is not None:
        rrows = pa_roster.roster_rows(roster)
        sheet_replace.replace_or_create(sheet, ROSTER_TAB, rrows, width=8)   # ONE request (audit #179)
        publish_breaker.roster_saved(sheet, TAB, COMPLETENESS_CELL, comp)
    elif old_roster:   # another session's members: none is honest, theirs is wrong (assumptions_audit #223)
        sheet_replace.replace_or_create(sheet, ROSTER_TAB, pa_roster.roster_rows([]), width=8)
    if legislators is not None:
        try:
            comp["legislators_status"] = members.write_tab(sheet, legislators, LEGISLATORS_TAB)
        except (gspread.exceptions.APIError, gspread.exceptions.GSpreadException) as e:
            comp["legislators_status"] = f"write failed: {type(e).__name__}"   # rides in the heartbeat below
            pending.append(("legislators_status", LEGISLATORS_TAB, lambda: members.write_tab(sheet, legislators, LEGISLATORS_TAB)))
            print(f"::warning::PA {LEGISLATORS_TAB} write failed ({type(e).__name__}: {e}); the previous tab stays")
    failed = sheets_retry.settle(pending, comp, (gspread.exceptions.APIError, gspread.exceptions.GSpreadException), "PA")
    try:
        mh = sheet.worksheet(METRICS_TAB)
    except gspread.exceptions.WorksheetNotFound:
        mh = sheet.add_worksheet(title=METRICS_TAB, rows=1000, cols=4)
        mh.update(values=[METRICS_HEADER], range_name="A1")
    beat = {k: comp[k] for k in ("records_written", "universe_count", "verbs_unclassified", "undefined_actions",
                                 "action_dates_unreadable", "schedule_bill_refs_unmatched", "requests_made",
                                 "links_rejected", "bills_with_text_link")}
    beat.update({k: comp[k] for k in ("roster_status", "action_where_status", "bills_committee_without_roster", "calendar_meetings",
                                      "calendar_meetings_without_bills", "calendar_session_days", "action_where_unknown",
                                      "action_short_from_full_unexplained", "calendar_committee_not_in_roster",
                                      "calendar_no_bills_not_from_source", "members_status", "members_linked",
                                      "members_unlinked", "members_directory_missing", "legislators_status",
                                      "publish_breaker", "publish_held_runs", "source_retries") if k in comp})
    mh.append_rows([[comp["checked_at_utc"], "WARN" if failed else "OK", ORIGIN, json.dumps(beat, ensure_ascii=False)]])
    return failed


def slow_skip(now_utc: datetime.datetime, last_checked: str, hours: int) -> bool:
    """The speed switch's PA rule (cadence_profiles.json "slow"): skip a scheduled run when the last published run
    (Bill_Tracker AA1 `checked_at_utc`) is younger than `hours`. An unreadable stamp -> run (never a silent stop)."""
    try:
        last = datetime.datetime.fromisoformat(str(last_checked).replace("Z", "+00:00"))
    except ValueError:
        return False
    if last.tzinfo is None:
        return False
    elapsed = (now_utc - last).total_seconds()
    # a stamp in the FUTURE (bad clock / corrupt marker) -> run, so the job republishes a good one (Codex #273),
    # the same rule as cadence.should_run's future-marker handling
    return 0 <= elapsed < hours * 3600


def _slow_gate() -> bool:
    """True = skip this scheduled run (PA set to a speed with an hour gap — daily / 4h / slow — and published within
    it). fast and instant run every scheduled tick (PA's export updates hourly: its own floor). Fails OPEN."""
    speed = cadence.profile_for(PA.code)
    hours = cadence.JOB_HOURS.get(speed)
    if os.environ.get("GITHUB_EVENT_NAME") != "schedule" or not hours:
        return False
    sid, creds = os.environ.get("PA_SPREADSHEET_ID"), os.environ.get("GCP_CREDENTIALS")
    try:
        import sheets_retry
        from google.oauth2.service_account import Credentials
        gc = sheets_retry.authorize(Credentials.from_service_account_info(
            json.loads(creds), scopes=["https://www.googleapis.com/auth/spreadsheets"]))
        raw = gc.open_by_key(sid).worksheet(TAB).acell(COMPLETENESS_CELL).value or ""
        stamp = json.loads(raw).get("checked_at_utc", "") if raw.strip().startswith("{") else ""
    except Exception as e:   # fail OPEN: a read problem must never silence the job
        print(f"⏱️ Speed switch: PA is {speed} but its last run time is unreadable ({type(e).__name__}) — running")
        return False
    now = datetime.datetime.now(datetime.timezone.utc)
    if slow_skip(now, stamp, hours):
        print(f"⏱️ Speed switch: PA = {speed} — last published {stamp}, under {hours} h ago; skipping (no PA request)")
        return True
    print(f"⏱️ Speed switch: PA = {speed} — last published {stamp or 'unknown'}; running")
    return False


def main(argv):
    if _slow_gate():
        return 0
    fetcher = pa_fetch.PoliteFetcher(os.environ.get("PA_CACHE_DIR", ".pa_cache"))
    side: dict = {}
    records, comp, roster, calendar, where_grid = build(fetcher, people_dir=os.environ.get("PA_PEOPLE_DIR"), out=side)
    print(json.dumps({k: v for k, v in comp.items() if k != "verbs_unclassified_sample"}, ensure_ascii=False))
    if comp["verbs_unclassified"]:
        # Counted and published, never guessed — but a new verb is PA changing its vocabulary: say so loudly.
        print(f"::warning::PA export has {comp['verbs_unclassified']} actions with unclassified verbs "
              f"{comp['verbs_unclassified_sample']} — add them to states/pa_adapter.VERB_CLASS")
    if "--dry-run" in argv:
        return 0
    sid, creds = os.environ.get("PA_SPREADSHEET_ID"), os.environ.get("GCP_CREDENTIALS")
    if not sid or not creds:
        print("::error::PA_SPREADSHEET_ID and GCP_CREDENTIALS must both be set to write; nothing was written")
        return 1
    from google.oauth2.service_account import Credentials
    gc = sheets_retry.authorize(Credentials.from_service_account_info(
        json.loads(creds), scopes=["https://www.googleapis.com/auth/spreadsheets"]))
    not_written = write(records, comp, gc.open_by_key(sid), roster, calendar, where_grid, side.get("legislators"))
    print(f"wrote {len(records)} PA records to {TAB} (sheet {sid[:6]}…)")
    if sheets_retry.retries():   # visible, never silent: the limit was hit and waited out
        print(f"::notice::Sheets rate limit hit {sheets_retry.retries()} time(s) this run; every call recovered on retry")
    if sheets_retry.server_retries():
        print(f"::notice::Google Sheets answered 5xx {sheets_retry.server_retries()} time(s) this run; every call recovered on retry")
    return 1 if not_written else 0   # a tab left old is a failed run, not a green one (audit #212)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
