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

Usage:  python3 va_legislators.py            # read the bill tab, build, write (needs GCP_CREDENTIALS)
        python3 va_legislators.py --dry-run  # build from the checkout + the public bill tab, print, write nothing
"""
import datetime
import json
import os
import sys

from states import members

SHEET = os.environ.get("VA_SPREADSHEET_ID", "1PQDtaTTUeYv781bx4_ZiehcvbEmUt8t7jFmZYJoJGKM")   # a sheet id: static config
PEOPLE_DIR = os.environ.get("VA_PEOPLE_DIR", os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                          ".openstates_people", "data", "va"))
BILL_TAB, TAB = "Bill_Tracker", "Legislators"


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
             "members_window_dates_unreadable": undated}
    return rows, stats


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
    if dry or sheet is None:
        return 0
    status = members.write_tab(sheet, rows, TAB)
    print(f"{TAB}: {status} ({stats['legislator_rows']} members)")
    return 0 if status == "ok" else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
