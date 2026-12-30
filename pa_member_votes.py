"""Pennsylvania's Member_Votes tab: the committee and floor votes of this session, with who voted which way.

NOT SCHEDULED. "PA · Votes · Update" runs by hand until the owner turns it on. No page reads the tab; the 2027 member
calls (tools/calibration/pa/pa_live_calls.py) will.

What it asks for each run: the bills Open States changed since the last run (free key; at most pa_votes_feed.MAX_PAGES
requests), PA's own floor-vote feed for both chambers, PA's Bill History export and members feed (states/pa_fetch, one
request per address per hour at most). Then, for votes PA lists and we still lack, up to REPAIRS_A_RUN bills by number.

ORDER: the rows are written first, then the alarms fail the run. A name nobody recognises never holds back a vote.
A source that cannot be read whole raises before anything is written; the tab stays and the next run asks again from
the same mark, so nothing is skipped.

Usage:  python3 pa_member_votes.py --dry-run      # read, compare, print counts, write nothing
        python3 pa_member_votes.py --dry-run --since=2026-11-09   # the same, only bills changed since that day
        python3 pa_member_votes.py                # write (PA_SPREADSHEET_ID and GCP_CREDENTIALS)
"""
import collections
import datetime
import json
import os
import re
import sys
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.append(os.path.join(ROOT, "tools", "text_corpus"))
from openstates import OpenStates, OpenStatesError   # noqa: E402
from legislators import pa_member_votes as V   # noqa: E402
from legislators import pa_votes_feed as F     # noqa: E402
from states import members as M                # noqa: E402
from states import pa_adapter as A             # noqa: E402
from states import pa_fetch, pa_roster         # noqa: E402
from states.pa import PA                       # noqa: E402

BILL_TITLE = re.compile(r" - +([HS][BR]) (\d+) PN \d+")   # PA's floor feed names the bill only here; an internal check
SILENT_AFTER = 50                                         # committee reports PA lists while we hold no vote at all


def bill_of(title):
    m = BILL_TITLE.search(title)
    return m[1] + str(int(m[2])) if m else None


def os_session(code):
    """PA's code "2027_0" -> Open States' name "2027-2028"."""
    y = int(code[:4])
    return f"{y}-{y + 1}"


LOST = (OpenStatesError, OSError)


def collect(client, pa, people, old_rows, state, now, first=""):
    """(code, all rows, summary). `state`: what the last run left ({} on the first)."""
    today = now.astimezone(ZoneInfo(PA.timezone)).date()
    extras = {}
    records, comp, _export, _meetings = A.run_intake_full(pa, None, today, now.strftime("%Y-%m-%dT%H:%M:%SZ"), extras)
    code = comp["session_code"]
    official = V.official_moves(extras.get("action_parts", {}), {r["bill"]: r["history"] for r in records}, A.VERB_CLASS)
    feed = {}
    for ch, name in pa_roster.CHAMBERS.items():
        for mid, printed in pa_roster.member_seats(pa.get(PA.urls["members"].format(chamber=ch)), name).values():
            feed[mid] = (name[0], printed)
    voters = V.Voters(people, feed)
    floor = {}
    for ch in pa_roster.CHAMBERS:
        floor.update({k: o for k, o in F.official_floor(pa.get(F.RSS.format(chamber=ch))).items() if o["session"] == code})

    since = state.get("mark") if state.get("session") == code else first or f"{code[:4]}-01-01T00:00:00+00:00"
    if state.get("session") == code:              # look back a little: a bill can be stamped before its vote is in
        since = (datetime.datetime.fromisoformat(since) - datetime.timedelta(days=V.OVERLAP_DAYS)).isoformat()
    bills, mark, stopped = F.changed_bills(client, os_session(code), since, lost=LOST)
    if stopped and state.get("mark", "") >= mark:   # the look-back alone filled the run: go on from the mark instead
        bills, mark, stopped = F.changed_bills(client, os_session(code), state["mark"], lost=LOST)
    n, no_link = collections.Counter(), 0

    def take(found):
        nonlocal no_link
        rolls, c = F.roll_calls(found)
        no_link += c["no_pa_link"]
        return [V.row_of(code, k, b, r, voters, official, n) for (k, b), r in rolls.items()]
    rows = V.merge(old_rows, take(bills))
    mine = [r for r in rows if r[0] == code]
    lo, hi = (today - datetime.timedelta(days=d) for d in (V.GIVE_UP_DAYS, V.LATE_DAYS))
    want = [b for _k, b, _w in V.floor_gaps(mine, floor, bill_of)["missing"]]
    want += [b for b, day in V.reports_without_vote(mine, official, hi.isoformat())[1] if day >= lo.isoformat()]
    asked = list(dict.fromkeys(b for b in want if b in official))[:V.REPAIRS_A_RUN] if mine and not stopped else []
    if asked:
        rows = V.merge(rows, take([F.one_bill(client, os_session(code), b) for b in asked]))
        mine = [r for r in rows if r[0] == code]
    V.recheck(mine, official)
    s = V.summary(mine, official, V.floor_gaps(mine, floor, bill_of), no_link, today)
    s.update({"session": code, "mark": mark, "stopped_early": stopped, "bills_read": len(bills), "bills_asked_again": len(asked),
              "checked_at_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "openstates_requests": client.budget_snapshot()["used"],
              "pa_requests": pa.requests_made, "matched_by": {k[7:]: v for k, v in sorted(n.items())}})
    return code, rows, s


def main(argv):
    dry, now = "--dry-run" in argv, datetime.datetime.now(datetime.timezone.utc)
    people, bad = M.load_people(os.environ.get("PA_PEOPLE_DIR", ".openstates_people/data/pa"), M.pa_keys)
    if bad:
        print(f"::warning::{len(bad)} people files could not be read")
    ws, old, state = None, [], {}
    if not dry:
        import gspread
        import sheets_retry
        from google.oauth2.service_account import Credentials
        gc = sheets_retry.authorize(Credentials.from_service_account_info(
            json.loads(os.environ["GCP_CREDENTIALS"]), scopes=["https://www.googleapis.com/auth/spreadsheets"]))
        sheet = gc.open_by_key(os.environ["PA_SPREADSHEET_ID"])
        try:
            ws = sheet.worksheet(V.TAB)
            grid = ws.get_all_values()
            if grid and grid[0][:len(V.HEADER)] != V.HEADER:
                raise RuntimeError(f"DATA_ANOMALY: the {V.TAB} tab does not have our columns; nothing was written")
            old = [r[:len(V.HEADER)] for r in grid[1:] if any(r)]
            state = json.loads(ws.acell(V.STATE_CELL).value or "{}")
            if old and not state.get("mark"):
                raise RuntimeError(f"DATA_ANOMALY: {V.TAB} has rows but no mark to go on from; nothing was written")
        except gspread.exceptions.WorksheetNotFound:
            ws = sheet.add_worksheet(title=V.TAB, rows=200, cols=14)
    before = [list(r) for r in old]
    first = next((a.split("=", 1)[1] for a in argv if a.startswith("--since=")), "")
    code, rows, s = collect(OpenStates(), pa_fetch.PoliteFetcher(os.environ.get("PA_CACHE_DIR", ".pa_cache")), people, old, state, now, first if dry else "")
    print(json.dumps(s, ensure_ascii=False))
    if s["stopped_early"]:
        print(f"::warning::{s['stopped_early']}")
    why = V.alarms(s)
    if s["reports"] >= SILENT_AFTER and not s["roll_calls"]:
        why.append(f"API_FAILURE: Pennsylvania lists {s['reports']} committee reports and Open States gave no vote for {code}")
    if not dry:
        need = len(rows) + 1
        if ws.row_count < need:
            ws.resize(rows=need + 500)
        ws.batch_update([{"range": f"A1:{chr(64 + len(V.HEADER))}1", "values": [V.HEADER]}] + V.changes(before, rows)
                        + [{"range": V.STATE_CELL, "values": [[json.dumps(s, ensure_ascii=False)]]}], value_input_option="RAW")
        print(f"{V.TAB}: {len(rows)} roll calls ({len(rows) - len(before)} new)")
    for w in why:
        print(f"::{'warning' if dry else 'error'}::{w}")
    return 1 if why and not dry else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
