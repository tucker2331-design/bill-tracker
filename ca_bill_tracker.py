"""California scheduled job — the CA intake written to California's OWN spreadsheet, read by the CA site the same way
the Virginia and Pennsylvania sites read theirs (same Bill_Tracker layout, completeness payload at AA1, one
Metrics_History heartbeat row).

  * Fetching: states/ca_fetch.BulkFetcher — pubinfo bulk files only (the interactive leginfo site is never
    fetched), streamed to disk, at most once per URL per 20 h, honest User-Agent, a 401/403/429 stops the run.
  * Source file: the newest `pubinfo_daily_<Day>.zip` on the download index, by the index's own Last-modified column
    (discovered, never hardcoded). It is the FULL current session (every table the bill contract reads) rebuilt each
    day; the yearly `pubinfo_<year>.zip` is rebuilt only on Sunday, so reading it would miss Monday–Saturday (Codex
    #274). Records are stamped "as of" the file's own HTTP Last-Modified, never our clock — a source that stops
    publishing shows its true age on Health.
  * Building: states/ca_adapter.run_intake (fail closed on a partial universe); states/ca_calendar.build_calendar
    (committee hearings + floor sessions, from the same export) -> Sheet1, the layout the Calendar screen reads;
    states/ca_roster.build_roster (Open States' public-domain committee data, a git checkout) -> Committee_Roster.

Usage:  python3 ca_bill_tracker.py --dry-run   # fetch + build, print the completeness payload, write nothing
        python3 ca_bill_tracker.py             # also write (needs CA_SPREADSHEET_ID + GCP_CREDENTIALS)
"""
import datetime
import json
import os
import re
import sys

import pytz
import yaml

import action_where
import sheet_replace   # a tab is replaced in ONE request (audit #179)
import publish_breaker   # never publish a smaller bill list within a session
import session_copy   # a finished session is saved before a new one replaces it
import sheets_retry

from bill_rows import BILL_TRACKER_HEADER, bill_tracker_rows
from states import ca_adapter, ca_calendar, ca_pubinfo, ca_roster, get_state, members
from states.ca_fetch import BulkFetcher, newest_daily

CA = get_state("CA")
TAB = "Bill_Tracker"
COMPLETENESS_CELL = "AA1"
if len(BILL_TRACKER_HEADER) >= 27:
    raise RuntimeError(f"Bill_Tracker data ({len(BILL_TRACKER_HEADER)} cols) would reach {COMPLETENESS_CELL}")
STATUS_HEADER = "Status (California Legislature)"
ROSTER_TAB = "Committee_Roster"     # the War Room's committee members (the same tab Pennsylvania writes)
LEGISLATORS_TAB = "Legislators"     # one row per member: the legislator page's header (states/members.py)
PEOPLE_DIR = os.environ.get("CA_PEOPLE_DIR", os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                          ".openstates_people", "data", "ca"))
CALENDAR_TAB = "Sheet1"              # the layout the Calendar screen reads (shared with Virginia and Pennsylvania)
# every count that must be 0 on a healthy run (the same keys the site's Health screen checks, web/src/states/ca.ts)
CHECKS_AT_ZERO = ("end_status_unclassified", "members_directory_missing", "publish_held_runs", "rows_with_wrong_field_count_total", "committee_house_prefix_disagrees",
                  "calendar_floor_desc_unclassified", "calendar_slot_code_unknown", "calendar_agenda_bills_unmatched",
                  "calendar_hearings_without_agenda", "bills_committee_without_roster", "roster_files_unreadable",
                  "action_where_unknown")
METRICS_TAB, METRICS_HEADER = "Metrics_History", ["RunTimestampUTC", "Status", "Origin", "Outcome"]
ORIGIN = "bill_system_metrics"
CACHE = os.environ.get("CA_CACHE_DIR", os.path.join(os.path.dirname(os.path.abspath(__file__)), ".ca_cache"))


def build(fetcher: BulkFetcher, now=None, out=None):
    """out: receives the Legislators rows (states/members.py)."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    today = now.astimezone(pytz.timezone(CA.timezone)).date()
    name = newest_daily(fetcher.get(CA.urls["index"]).decode("utf-8", "replace"))
    url = CA.urls["index"] + name
    schema = ca_pubinfo.load_schema(fetcher.get(CA.urls["index"] + "pubinfo_load.zip"))
    ex = ca_pubinfo.Export(fetcher.path(url), schema)
    published = fetcher.published_utc(url)
    if not published:
        raise ValueError(f"{name} came with no Last-Modified — the export's own date is unknown; refusing to stamp it "
                         f"with our clock (fail closed)")
    extras: dict = {}
    records, comp = ca_adapter.run_intake(ex, today, now.strftime("%Y-%m-%dT%H:%M:%SZ"), as_of_utc=published,
                                          extras=extras)
    # Calendar: committee hearings + floor sessions from the same export (no new request)
    calendar, cstats = ca_calendar.build_calendar(ex, extras)
    comp.update(cstats)
    # the calendar reads tables the intake did not (motions, meeting slots): re-publish the malformed-row counts so a
    # source error first met there reaches Health and the heartbeat (Codex #275)
    comp["rows_with_wrong_field_count"] = dict(ex.bad_rows)
    comp["rows_with_wrong_field_count_total"] = sum(ex.bad_rows.values())
    # Committee rosters: Open States' public-domain people data (a git checkout the workflow makes). A missing or
    # broken checkout never holds back the bills: roster_status says why and the previous tab stays.
    roster = None
    try:
        roster, rstats = ca_roster.build_roster(PEOPLE_DIR, extras["committees"], today)
        comp.update(rstats)
        if not roster:
            # A checkout that lists nobody is not a roster (PA's empty between-session feed wiped its tab on
            # 2026-12-02, audit #178): the previous tab stays and the coverage number is left out.
            roster = None
            comp["roster_status"] = "feed_empty: the previous tab stays"
            print("::error::CA committee roster listed no members; the previous tab stays")
        else:
            comp.update(ca_roster.coverage(records, roster))
            comp["roster_status"] = "ok"
    except (OSError, KeyError, yaml.YAMLError) as e:  # missing checkout, a file without a field, unparseable YAML
        comp["roster_status"] = f"unavailable: {type(e).__name__}"
        print(f"::error::CA committee roster not refreshed ({type(e).__name__}: {e}); the previous tab stays")
    # Sponsor -> member id (Open States person id: pubinfo has no member id, and CA's roster already keys on it)
    comp.update(members.link_state(records, extras.get("sponsor_seats", {}), PEOPLE_DIR, members.ocd_keys, today,
                                   now.strftime("%Y-%m-%dT%H:%M:%SZ"), out if out is not None else {}, label="CA"))
    comp.update({"source_file": name, "source_published_utc": published, "requests_made": fetcher.requests_made})
    where_grid = action_where.rows_for(extras["action_where"])     # What's new: where each action happened
    return records, comp, calendar, roster, where_grid


def write(records, comp, sheet, calendar=None, roster=None, where_grid=None, legislators=None):
    import gspread
    rows = bill_tracker_rows(records, status_label=STATUS_HEADER, pipeline=True)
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
                                          state="CA", today=datetime.datetime.now(pytz.timezone(CA.timezone)).date(),
                                          new_bills=[r[0] for r in rows[1:]],
                                          published=(lambda: _bt.col_values(1)[1:]) if _bt is not None else None)
    ok, why, held = session_copy.gate((ok, why, held), _bt, "CA", prior, comp.get("session_code"), comp.get("records_written", len(records)),
                                      datetime.datetime.now(pytz.timezone(CA.timezone)).date(), skip=CA.session_copy_skip)
    if not ok:
        publish_breaker.hold(_bt, COMPLETENESS_CELL, prior, held, why, comp["checked_at_utc"])
        comp["publish_held_runs"] = held["runs"]
        print(f"::error::CA {TAB} NOT replaced: {why}; the previous {prior.get('records_written')} bills stay on the site")
    else:
        rows = publish_breaker.keep_rows(_bt, rows, held)
        publish_breaker.note(comp, why, held, comp["checked_at_utc"])
        if held or why.startswith("ok, but"):
            print(f"::warning::CA {TAB}: {why}")
        old_roster = publish_breaker.roster_outdated(comp, prior, roster is not None)
        # ONE request (audit #179): rows over A..V with blanks down to the last row (old rows past today's universe go),
        # plus the completeness payload. Clear-then-write left the site empty whenever the write failed.
        sheet_replace.replace_or_create(sheet, TAB, rows, width=22, cells={
            COMPLETENESS_CELL: json.dumps(comp, ensure_ascii=False)}, spare_rows=50)
    if not ok:
        calendar = where_grid = roster = None
        old_roster = False
    if calendar is not None:
        # AA1 = the calendar's freshness clock. It is the EXPORT's publication time, not our check time: a source that
        # stops publishing must show its real age on the calendar too, as it does on the bills (Codex #275)
        # ONE request (audit #179): the calendar over A..Q, blanks below, and the AA1 clock.
        sheet_replace.replace_or_create(sheet, CALENDAR_TAB, calendar, width=17, cells={COMPLETENESS_CELL: comp["source_published_utc"]},
                                        spare_rows=50)
    pending = []   # side tabs whose write failed; one last try before the heartbeat (sheets_retry.settle)
    if where_grid is not None:
        try:
            action_where.write(sheet, where_grid)   # enrichment: never blocks the roster or the heartbeat (as for PA)
            comp["action_where_status"] = "ok"
        except (gspread.exceptions.APIError, gspread.exceptions.GSpreadException) as e:
            comp["action_where_status"] = f"write failed: {type(e).__name__}"   # rides in the heartbeat below
            pending.append(("action_where_status", action_where.ACTION_WHERE_TAB, lambda: action_where.write(sheet, where_grid) and None))
            print(f"::warning::CA {action_where.ACTION_WHERE_TAB} write failed ({type(e).__name__}: {e}); "
                  f"What's new shows actions without where they happened")
    not_kept = ""   # why the old committee list has no copy, when it needed one
    if roster is not None or old_roster:
        not_kept = session_copy.keep_members(sheet, "CA", ROSTER_TAB, ca_roster.roster_rows(roster or []), comp.get("roster_session"))
    if roster is not None:
        rrows = ca_roster.roster_rows(roster)
        sheet_replace.replace_or_create(sheet, ROSTER_TAB, rrows, width=8)   # ONE request (audit #179)
        publish_breaker.roster_saved(sheet, TAB, COMPLETENESS_CELL, comp)
    elif old_roster:   # another session's members: none is honest, theirs is wrong (assumptions_audit #223)
        sheet_replace.replace_or_create(sheet, ROSTER_TAB, ca_roster.roster_rows([]), width=8)
    if legislators is not None:
        try:
            comp["legislators_status"] = members.write_tab(sheet, legislators, LEGISLATORS_TAB)
        except (gspread.exceptions.APIError, gspread.exceptions.GSpreadException) as e:
            comp["legislators_status"] = f"write failed: {type(e).__name__}"   # rides in the heartbeat below
            pending.append(("legislators_status", LEGISLATORS_TAB, lambda: members.write_tab(sheet, legislators, LEGISLATORS_TAB)))
            print(f"::warning::CA {LEGISLATORS_TAB} write failed ({type(e).__name__}: {e}); the previous tab stays")
    failed = sheets_retry.settle(pending, comp, (gspread.exceptions.APIError, gspread.exceptions.GSpreadException), "CA")
    if not_kept:   # fails the run, so Slack is told; the new list is on the site as before
        failed = [*failed, f"{ROSTER_TAB} copy"]
    try:
        mh = sheet.worksheet(METRICS_TAB)
    except gspread.exceptions.WorksheetNotFound:
        mh = sheet.add_worksheet(title=METRICS_TAB, rows=1000, cols=4)
        mh.update(values=[METRICS_HEADER], range_name="A1")
    status = "OK" if not failed and not any(comp.get(k) for k in CHECKS_AT_ZERO) else "WARN"
    mh.append_row([comp["checked_at_utc"], status, ORIGIN, json.dumps({k: comp[k] for k in (
        "records_written", "end_status_unclassified", "actions_rescinded", "end_status_blank", "calendar_meetings",
        "calendar_floor_sessions", "calendar_bill_rows_with_vote", "roster_status", "roster_seats",
        "bills_committee_without_roster", "action_where_status", "action_where_unknown", "members_status",
        "members_linked", "members_unlinked", "members_directory_missing", "legislators_status", "publish_breaker",
        "publish_held_runs") if k in comp})])
    return failed


def sheet_id() -> str:
    """CA_SPREADSHEET_ID if set, else wrangler.ca.toml's SPREADSHEET_ID (not a secret: the sheet's sharing and the
    Worker's sign-in check guard it, as for Pennsylvania). Empty = refuse to write."""
    sid = os.environ.get("CA_SPREADSHEET_ID", "").strip()
    if sid:
        return sid
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "wrangler.ca.toml"), encoding="utf-8") as f:
            m = re.search(r'^SPREADSHEET_ID\s*=\s*"([^"]*)"', f.read(), re.M)
        return m.group(1).strip() if m else ""
    except OSError:
        return ""


def main(argv):
    fetcher = BulkFetcher(CACHE)
    try:
        side: dict = {}
        records, comp, calendar, roster, where_grid = build(fetcher, out=side)
    finally:
        print(f"CA fetch cache: removed {fetcher.prune_untouched()} file(s) this run did not use")
    print(json.dumps(comp, indent=1))
    if "--dry-run" in argv:
        return 0
    sid = sheet_id()
    creds = os.environ.get("GCP_CREDENTIALS")
    if not sid or not creds:
        print("::error::the CA sheet id (wrangler.ca.toml) and GCP_CREDENTIALS are required to write")
        return 1
    from google.oauth2.service_account import Credentials
    # the same rate-limit waits as every other job on this service account (California had none)
    gc = sheets_retry.authorize(Credentials.from_service_account_info(
        json.loads(creds), scopes=["https://www.googleapis.com/auth/spreadsheets"]))
    not_written = write(records, comp, gc.open_by_key(sid), calendar, roster, where_grid, side.get("legislators"))
    print(f"CA: wrote {len(records)} bills and {len(calendar) - 1} calendar rows")
    return 1 if not_written else 0   # a tab left old is a failed run, not a green one (audit #212)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
