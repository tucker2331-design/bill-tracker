"""Pennsylvania's Member_Stats tab: every member's legislator-page numbers, rebuilt daily by "PA · Legislators ·
Update" (owner 2026-12-20: "the legislator pages still havent been shipped either").

The PA bill job already writes the Legislators and Committee_Roster tabs (pa_bill_tracker.py links sponsors there);
this job only adds Member_Stats, the tab the approved legislator page is assembled from at view time
(web/src/data/legislator_pages.ts). The numbers: legislators/pa_job.py (definitions shared with Virginia in
legislators/portfolio.py).

What it reads, bulk files only (owner rule for PA: never a per-bill page):
  * PA's data index (which regular session is current) and the Bill History export of the current session and the
    three before it (states/pa_fetch.PoliteFetcher: one request per URL per hour at most; a CLOSED session's export
    is asked for at most once a week, since it no longer changes);
  * Open States' per-session CSV for floor votes (states/openstates_csv: the current session's file at most once a
    day, a closed one once a week);
  * Open States people (the checkout the PA bill job uses) to link sponsors and voters to PA member ids;
  * the Legislators tab the bill job wrote (who to write a row for, and today's names).

Why not inside the bill job: it runs hourly on weekdays and reads one export; this reads four exports and ~180 MB of
vote files, and the numbers change at most daily.

FAILS LOUD, NEVER PARTIAL. Any source that cannot be read whole raises; the previous tab stays and the run fails
(Slack). Votes of a session whose voters cannot be identified are withheld, and the run says so.

Usage:  python3 pa_legislators.py            # build and write (needs PA_SPREADSHEET_ID and GCP_CREDENTIALS)
        python3 pa_legislators.py --dry-run  # build from the public Legislators tab, print, write nothing
"""
import csv
import datetime
import io
import json
import os
import sys
import urllib.request

import pytz

from legislators import member_stats as MS
from legislators import pa_job as PJ
from states import members as M
from states import openstates_csv
from states import pa_adapter as A
from states import pa_fetch
from states.pa import PA

# The PA sheet's id is in wrangler.pa.toml (public); the job takes the secret when set, so both name one sheet.
SHEET = os.environ.get("PA_SPREADSHEET_ID") or "1ubknsyuzd0Oxl1t9t5FebcNa26zZzCqBnW-N_-sfaAg"
TAB = MS.TAB
LEGISLATORS_TAB = "Legislators"
WEEK, DAY = 7 * 86400, 20 * 3600          # 20 h, so a daily run a little early still reads a fresh file


def legislators_public(sheet_id: str) -> list:
    """The Legislators tab read through the public gviz CSV (dry runs). gviz answers a missing tab with the FIRST
    tab's rows, so the header is checked (no "Member ID" = not this tab)."""
    url = f"https://docs.google.com/spreadsheets/d/{sheet_id}/gviz/tq?tqx=out:csv&sheet={LEGISLATORS_TAB}&headers=1"
    with urllib.request.urlopen(url, timeout=60) as resp:
        rows = list(csv.reader(io.StringIO(resp.read().decode("utf-8"))))
    if not rows or "Member ID" not in rows[0]:
        raise RuntimeError(f"DATA_ANOMALY: the public read of {LEGISLATORS_TAB} is not that tab (header {rows[:1]})")
    return rows


def run(legislators: list, now: datetime.datetime, cache_dir: str, os_cache_dir: str, people_dir: str):
    """(grid, stats). Raises on any source that cannot be read whole."""
    today = now.astimezone(pytz.timezone(PA.timezone)).date()
    if len(legislators) < 2:
        raise RuntimeError(f"DATA_ANOMALY: the {LEGISLATORS_TAB} tab lists no members; nothing to build")
    people, unreadable = M.load_people(people_dir, M.pa_keys)
    if not people:
        raise RuntimeError(f"DATA_ANOMALY: the Open States checkout at {people_dir} lists nobody")
    fetcher = pa_fetch.PoliteFetcher(cache_dir)
    active = A.regular_sessions(fetcher.get(PA.urls["data_index"]).decode("utf-8", "replace"), today)[0][0]

    def get_export(code):
        url = PA.urls["bill_history"].format(session=code)
        return fetcher.get(url) if code == active else fetcher.get(url, min_interval=WEEK)

    def get_votes(url):
        current = PJ.OPENSTATES_FILES.get(active) == url
        return openstates_csv.get(url, os_cache_dir, DAY if current else WEEK)

    shown, bench, voted, gstats = PJ.gather(get_export, get_votes, active, people, today)
    grid, stats = PJ.build(legislators, shown, bench, voted, now.strftime("%Y-%m-%dT%H:%M:%SZ"))
    stats.update({"member_stats_session": active, "member_stats_votes": {
        c: (v if isinstance(v, str) else {k: v[k] for k in ("status", "floor_rollcalls", "floor_votes",
                                                            "floor_votes_without_member_id")})
        for c, v in gstats["votes"].items()},
        "member_stats_sponsor_links": {c: s["sponsor_links"] for c, s in gstats["sessions"].items()},
        "members_people": len(people), "members_files_unreadable": len(unreadable),
        "requests_made": fetcher.requests_made, "source_retries": fetcher.retries_made})
    return grid, stats


def main(argv):
    dry = "--dry-run" in argv
    now = datetime.datetime.now(datetime.timezone.utc)
    creds = os.environ.get("GCP_CREDENTIALS")
    sheet = None
    if dry and not creds:
        legislators = legislators_public(SHEET)
    else:
        if not creds or not os.environ.get("PA_SPREADSHEET_ID"):
            print("::error::PA_SPREADSHEET_ID and GCP_CREDENTIALS must both be set to write; nothing was written")
            return 1
        import sheets_retry
        from google.oauth2.service_account import Credentials
        gc = sheets_retry.authorize(Credentials.from_service_account_info(
            json.loads(creds), scopes=["https://www.googleapis.com/auth/spreadsheets"]))
        sheet = gc.open_by_key(SHEET)
        legislators = sheet.worksheet(LEGISLATORS_TAB).get_all_values()
    grid, stats = run(legislators, now, os.environ.get("PA_CACHE_DIR", ".pa_cache"),
                      os.environ.get("OPENSTATES_CACHE_DIR", ".openstates_csv"),
                      os.environ.get("PA_PEOPLE_DIR", os.path.join(".openstates_people", "data", "pa")))
    print(json.dumps(stats, ensure_ascii=False))
    for code, v in stats["member_stats_votes"].items():
        if isinstance(v, str) or v["status"] != "shown":
            print(f"::warning::{code} floor votes not shown: {v if isinstance(v, str) else v['status']}")
    if dry or sheet is None:
        return 0
    import sheet_replace
    sheet_replace.replace_or_create(sheet, TAB, grid)   # ONE request; every column (no stale "Stats 2")
    print(f"{TAB}: ok ({stats['member_stats_rows']} members, term {stats['member_stats_term']})")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
