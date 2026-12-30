"""Virginia's Legislators tab — one row per member, the legislator page's header (2026-12-19).

Virginia's bill tab already carries the member ids (Patron ID, e.g. H0308, and each co-patron's member_id: LIS member
numbers), so nothing here links a sponsor. It only writes the directory those ids point to, from the same source the
PA and CA jobs use (states/members.py: Open States people, CC0, a git checkout of data/va), keyed by the LIS number
Open States keeps in each member's links.

Why its own daily job and not inside bill_tracker.py: the bill job runs every 15 minutes in session and the directory
changes a few times a year; a checkout of the people data every 15 minutes would be waste (LIS-safety guardrail #5's
spirit: work tracks real change).

COVERAGE CHECK (published, never silent). Every Patron ID and co-patron member_id on the bill tab must have a row
here; ids without one are counted (`bill_ids_without_legislator`) and printed. Measured 2026-12-19: 138 of 138.

MEMBER STATS (2026-12-20). Then `Member_Stats` (legislators/va_job.py): each member's bills against the usual for
bills like theirs, contested floor votes, co-signing patterns, from LIS's closed sessions and the bill tab. The site
builds every legislator page from it at view time; nothing is stored per member. Never partial, never holds back the
other two tabs.

COMMITTEE ROSTER (2026-12-19). The same daily run writes `Committee_Roster` (states/va_roster.py: LIS's committee
member lists, with roles), the tab PA and CA already publish; the War Room and the legislator page read it. A roster
failure never holds back the directory, and a partial roster is never written (fetch_roster).

Usage:  python3 va_legislators.py            # read the bill tab, build, write (needs GCP_CREDENTIALS)
        python3 va_legislators.py --dry-run  # build from the checkout + the public bill tab, print, write nothing
"""
import datetime
import json
import os
import sys

import session_copy   # a committee list that would lose a committee is saved first
from states import members

SHEET = os.environ.get("VA_SPREADSHEET_ID", "1PQDtaTTUeYv781bx4_ZiehcvbEmUt8t7jFmZYJoJGKM")   # a sheet id: static config
PEOPLE_DIR = os.environ.get("VA_PEOPLE_DIR", os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                          ".openstates_people", "data", "va"))
BILL_TAB, TAB, ROSTER_TAB = "Bill_Tracker", "Legislators", "Committee_Roster"
STATS_TAB = "Member_Stats"      # legislators/va_job.py: every member's legislator-page numbers


def bill_ids(values):
    """Bill tab values -> (every member id it names, the session window from its history dates)."""
    if not values:
        raise ValueError("the bill tab is empty")
    head = values[0]
    pi, ci, hi = head.index("Patron ID"), head.index("Co-Patrons (JSON)"), head.index("History (JSON)")
    ids, dates, bad = set(), [], 0
    for r in values[1:]:
        if len(r) > pi and r[pi].strip():
            ids.add(r[pi].strip())
        for col, keyed in ((ci, "member_id"), (hi, "date")):
            cell = r[col].strip() if len(r) > col else ""
            if not cell.startswith("["):
                continue
            try:
                items = json.loads(cell)
            except ValueError:
                bad += 1           # counted below: a cell the bill job wrote that does not parse is its own failure
                items = []
            for x in items:
                v = (x.get(keyed) or "").strip() if isinstance(x, dict) else ""
                if v:
                    (ids.add(v) if keyed == "member_id" else dates.append(v))
    return ids, sorted(dates), bad


def build(values, people_dir, today, now_utc):
    ids, dates, bad = bill_ids(values)
    people, unreadable = members.load_people(people_dir, members.va_keys)
    start, end, undated = members.window(dates, today)
    directory = members.Directory(people, start, end)
    rows = members.legislator_rows(directory, today, ids, now_utc)
    listed = {r[0] for r in rows[1:]} | {k for r in rows[1:] for k in json.loads(r[8])}
    missing = sorted(ids - listed)
    stats = {"bill_member_ids": len(ids), "bill_ids_without_legislator": len(missing),
             "bill_ids_without_legislator_sample": missing[:10], "legislator_rows": len(rows) - 1,
             "members_people": len(people), "members_files_unreadable": len(unreadable),
             "bill_json_cells_unreadable": bad, "members_window": [start, end],
             "members_window_dates_unreadable": undated, **members.directory_gaps(rows)}
    return rows, stats


def fetch_roster(legislator_rows, values):
    """Committee_Roster rows from LIS (states/va_roster.py) -> (grid, stats). grid is None when the previous tab must
    stay: no active session, an authorization halt, a committee LIS did not answer, or no seats at all. Never a
    partial roster: a committee missing from the tab would read as "no members", which is false.

    Session: the one LIS declares active, through the same gate the bill job uses (session_follow_gate, A-1), so the
    roster and the bill tab follow the same session. ~1 + one call per standing committee (~25), once a day."""
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools", "roster"))
    import roster as lis_roster
    from states import va_lis, va_roster
    http = va_lis.get_armored_session()
    info, ok, _auth_failed = va_lis.get_active_session_info(http)
    if not ok or not info or not info.get("code"):
        return None, {"roster_status": "kept: could not derive the active session", "roster_alarm": True}
    code = str(info["code"])
    proceed, why = va_lis.session_follow_gate(code, http)
    if not proceed:
        return None, {"roster_status": f"kept: LIS authorization halt for {code}: {why}", "roster_session": code,
                      "roster_alarm": True}
    fetcher = lis_roster.RosterFetcher(code, http.get, headers=va_lis.HEADERS, active_session=code)
    committees = [c for c in fetcher.committees() if c.get("parent_id") is None]
    rosters = {c["committee_id"]: fetcher.roster_for(c["committee_id"]) for c in committees}
    rows, stats = va_roster.build_roster(committees, rosters, va_roster.directory_of(legislator_rows))
    head = values[0]
    lc = head.index("Last Committee")
    stats.update(va_roster.coverage((r[lc].strip() for r in values[1:] if len(r) > lc), rows))
    stats.update({"roster_session": code, "roster_requests": fetcher.requests_made,
                  "roster_committee_miss": fetcher.stats["committee_miss"],
                  "roster_seats_left": fetcher.stats["seats_left"]})   # people LIS still lists after they left (#218)
    if not committees or fetcher.stats["committee_miss"]:
        stats["roster_status"] = (f"kept: LIS answered {len(committees)} standing committees with "
                                  f"{fetcher.stats['committee_miss']} miss(es); a partial roster is never written")
        stats["roster_alarm"] = True
        return None, stats
    if not rows:
        stats["roster_status"] = f"kept: LIS lists no committee members for {code} yet"
        stats["roster_alarm"] = False        # between sessions this is routine (Standard #8): a warning, no alarm
        return None, stats
    if stats["roster_committees_empty"]:
        # One committee answered with nobody while the others have members (Codex, PR #318): a miss, not a real zero.
        # Writing it would take that committee's seats off every member's page.
        empty = [c.get("number") or c.get("name") for c in committees if not rosters.get(c["committee_id"])]
        stats["roster_status"] = (f"kept: {len(empty)} standing committee(s) answered with no members while the rest "
                                  f"have them: {empty[:10]}; a partial roster is never written")
        stats["roster_alarm"] = True
        return None, stats
    stats["roster_status"], stats["roster_alarm"] = "ok", False
    return va_roster.roster_rows(rows), stats


ROSTER_MARK = "J1"   # which session the saved list is from; beside the table, where the site and the shape alarm read no column


def list_session(sheet):
    """The session the saved committee list is from, by its own mark. "" when there is no list, no mark, or one that does not read."""
    import gspread
    try:
        ws = sheet.worksheet(ROSTER_TAB)
    except gspread.exceptions.WorksheetNotFound:
        return ""
    raw = ws.acell(ROSTER_MARK).value if ws.col_count >= 10 else ""
    try:
        was = str(json.loads(raw).get("list_session") or "") if raw else ""
    except (ValueError, AttributeError):
        print(f"::warning::{ROSTER_TAB}: the mark at {ROSTER_MARK} does not read ({raw!r}); its session is unknown")
        return ""
    return was


def drop_older_roster(sheet, session):
    """No new list for `session`: keep the saved one, unless its mark names an OLDER session, whose members must not stand on this
    session's committees (assumptions_audit #223, #224). Returns (that older session or "", why it has no copy or ""). A list with no
    mark is kept."""
    import sheet_replace
    from states import va_roster
    was = list_session(sheet)
    if not was or not session or was >= session:
        return "", ""
    not_kept = session_copy.keep_members(sheet, "VA", ROSTER_TAB, va_roster.roster_rows([]), was)
    sheet_replace.replace_tab(sheet.worksheet(ROSTER_TAB), va_roster.roster_rows([]), width=8, cells={ROSTER_MARK: ""})
    return was, not_kept


def fetch_member_stats(legislator_rows, values):
    """Member_Stats grid from LIS's closed sessions + the bill tab (legislators/va_job.py) -> (grid, stats). grid is
    None when the previous tab must stay (no active session, an authorization halt); anything LIS fails to give whole
    raises, and main() turns that into a failed run."""
    from legislators import va_job
    from lis_authorization import LIS_HISTORICAL_AUTHORIZED
    from states import va_lis
    from states.va import VA
    http = va_lis.get_armored_session()
    info, ok, _auth_failed = va_lis.get_active_session_info(http)
    if not ok or not info or not info.get("code"):
        return None, {"member_stats_status": "kept: could not derive the active session", "member_stats_alarm": True}
    code = str(info["code"])
    proceed, why = va_lis.session_follow_gate(code, http)
    if not proceed:
        return None, {"member_stats_status": f"kept: LIS authorization halt for {code}: {why}", "member_stats_alarm": True}
    closed, lis_stats = va_job.gather(http, code, LIS_HISTORICAL_AUTHORIZED, headers=va_lis.HEADERS)
    grid, stats = va_job.build(values, legislator_rows, closed, code, va_job.now_utc(), VA.chambers)
    stats.update({"member_stats_lis": lis_stats, "member_stats_status": "ok", "member_stats_alarm": False})
    return grid, stats


def main(argv):
    now = datetime.datetime.now(datetime.timezone.utc)
    today = now.date()
    dry = "--dry-run" in argv
    creds = os.environ.get("GCP_CREDENTIALS")
    if dry and not creds:
        import csv
        import io
        import urllib.request
        url = f"https://docs.google.com/spreadsheets/d/{SHEET}/gviz/tq?tqx=out:csv&sheet={BILL_TAB}"
        with urllib.request.urlopen(url, timeout=60) as resp:
            values = list(csv.reader(io.StringIO(resp.read().decode("utf-8"))))
        sheet = None
    else:
        if not creds:
            print("::error::GCP_CREDENTIALS must be set to write; nothing was written")
            return 1
        import sheets_retry
        from google.oauth2.service_account import Credentials
        gc = sheets_retry.authorize(Credentials.from_service_account_info(
            json.loads(creds), scopes=["https://www.googleapis.com/auth/spreadsheets"]))
        sheet = gc.open_by_key(SHEET)
        values = sheet.worksheet(BILL_TAB).get_all_values()
    rows, stats = build(values, PEOPLE_DIR, today, now.strftime("%Y-%m-%dT%H:%M:%SZ"))
    print(json.dumps(stats))
    if stats["bill_ids_without_legislator"]:
        print(f"::warning::{stats['bill_ids_without_legislator']} member id(s) on the bill tab have no Legislators "
              f"row: {stats['bill_ids_without_legislator_sample']} (Open States has not listed them yet)")
    if stats["members_party_missing"]:      # the War Room counts votes by party: an unknown one is never quiet
        print(f"::error::DATA_ANOMALY {stats['members_party_missing']} serving member(s) have no party on record")
    # The directory is written FIRST, so nothing in the roster step can hold it back (Gemini, PR #318: the roster step
    # then needs no broad except — only the errors it can expect are caught, and a code bug fails loudly, #105).
    status = "dry run"
    if not dry and sheet is not None:
        status = members.write_tab(sheet, rows, TAB)
        print(f"{TAB}: {status} ({stats['legislator_rows']} members)")
    try:
        roster_grid, roster_stats = fetch_roster(rows, values)
    except (OSError, ValueError) as e:    # OSError covers requests' errors; categorised and fails the run (Slack)
        roster_grid, roster_stats = None, {"roster_status": f"failed: API_FAILURE {type(e).__name__}: {e}",
                                           "roster_alarm": True}
    print(json.dumps(roster_stats))
    # An alarm (LIS failed us: no session, an authorization halt, a committee unanswered or answered empty, an I/O
    # error) fails the run so Slack is told; a kept tab is otherwise silent staleness. "No members yet" across every
    # committee is routine between sessions: a warning, no alarm.
    roster_failed = roster_stats["roster_alarm"]
    if roster_grid is None:
        print(f"::warning::{ROSTER_TAB}: {roster_stats['roster_status']} (the previous tab stays)")
    elif roster_stats.get("bills_committee_without_roster"):
        print(f"::warning::{roster_stats['bills_committee_without_roster']} bill(s) sit in a committee with no roster: "
              f"{roster_stats['committees_without_roster_sample']}")
    try:
        stats_grid, ms_stats = fetch_member_stats(rows, values)
    except (OSError, ValueError, RuntimeError) as e:    # LIS short or anomalous (categorised in the message): fail
        stats_grid, ms_stats = None, {"member_stats_status": f"failed: {type(e).__name__}: {e}", "member_stats_alarm": True}
    print(json.dumps(ms_stats, ensure_ascii=False))
    stats_failed = ms_stats["member_stats_alarm"]
    if stats_grid is None:
        print(f"::warning::{STATS_TAB}: {ms_stats['member_stats_status']} (the previous tab stays)")
    if dry or sheet is None:
        return 1 if roster_failed or stats_failed else 0
    import sheet_replace
    not_kept = ""   # why the old committee list has no copy, when it needed one
    if roster_grid is None:
        dropped, not_kept = drop_older_roster(sheet, roster_stats.get("roster_session", ""))
        if dropped:
            print(f"::warning::{ROSTER_TAB}: the members of {dropped} are not shown for {roster_stats['roster_session']}")
    else:
        not_kept = session_copy.keep_members(sheet, "VA", ROSTER_TAB, roster_grid, list_session(sheet))
        sheet_replace.replace_or_create(sheet, ROSTER_TAB, roster_grid, width=8,   # ONE request (audit #179)
                                        cells={ROSTER_MARK: json.dumps({"list_session": roster_stats.get("roster_session", "")})})
        print(f"{ROSTER_TAB}: ok ({roster_stats['roster_seats']} seats, {roster_stats['roster_committees']} committees)")
    if stats_grid is not None:
        sheet_replace.replace_or_create(sheet, STATS_TAB, stats_grid)   # ONE request; every column (no stale "Stats 2")
        print(f"{STATS_TAB}: ok ({ms_stats['member_stats_rows']} members, sessions {ms_stats['member_stats_sessions']})")
    return 0 if status == "ok" and not roster_failed and not stats_failed and not not_kept else 1

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
