"""Fill the dated history that the state's bulk history file is missing, from the state's per-bill event list.

WHY (2026-12-19, assumptions_audit #181): Virginia's `HISTORY.CSV` stopped updating on 29-30 July 2026, in EVERY
session (20261, 20262, 20271), while LIS's other bulk files (`BILLS.CSV`, `Sponsors.csv`, `Summaries.csv`,
`VOTE.CSV`) kept updating every night. So every bill prefiled since then had NO dated history on our site (67 of 510
on 2026-12-19, e.g. HB1532: LIS shows "Prefiled and ordered printed" and "Committee Referral Pending" on 9/23/2026,
we showed "pending" with no date), and every carried-over bill was missing its latest action ("Left in Committee
Rules", 11/17/2026 on all 443). Health said nothing: it counted `prefiled_no_history` but read it as normal.

HOW (structural only, no text matching):
  1. `behind`: the state's nightly bills file carries each bill's latest action date. A bill whose latest action
     there is NEWER than the newest row of its history is behind. Two of the state's own sources, compared by date.
  2. Only behind bills are fetched, one call each, from the state's per-bill event list (VA: LIS
     `GetPublicLegislationEventHistoryListAsync`, the same list LIS's own bill page shows). At most
     `FETCHES_PER_RUN` per run; the rest wait, counted, for the next run.
  3. What was fetched is cached in the `Bill_Events` tab, keyed by the bills file's signature for that bill
     (latest action id + date). A bill is fetched again only when that signature changes, so a quiet night
     costs zero calls.
  4. Merge: a bill with no history rows takes all its events; a bill with history rows takes only events dated
     AFTER its newest history row (strictly after, so nothing is ever duplicated; if the bulk file starts updating
     again, its rows win and the appended events fall away by themselves).
  5. `history_behind_lis` is counted AFTER the merge and published in the completeness payload. Health shows it,
     with 0 as the only healthy value. It is the instrument that was missing: it does not care WHY a bill is behind,
     so it also catches the next unknown way a source goes stale.

The state supplies `fetch_events(legislation_id) -> [row]` (rows already in history-row shape) through its adapter;
a state without one simply never fills, and `history_behind_lis` still reports the gap.
"""
import datetime
import json
import re
from typing import Any, Callable, Dict, List, Tuple

EVENTS_TAB = "Bill_Events"
EVENTS_HEADER = ["Bill", "Session", "Signature", "FetchedAtUTC", "Events"]
# LIS-safety: one GET per behind bill, never more than this per run. 150 drains the 2026-12-19 cold start (510 bills)
# in 4 runs, and the shared per-run cap (LIS_REQUEST_CAP, 15,000) is never approached.
FETCHES_PER_RUN = 150
# A Google Sheets cell holds at most 50,000 characters. A bill whose events would not fit is fetched and used this
# run but not cached, and counted (`events_cache_oversize`), so it can never break the tab write.
CELL_LIMIT = 49_000
# Part of every bill's signature. Raise it when the state adapter starts reading the events differently, so bills
# already in the cache are read once more instead of keeping what the old reading gave them.
READING = "3"   # 2: withdrawn events left out, roll-call numbers kept. 3: same-day actions in the state's own order


def _newest(rows, parse_date):
    """Newest parseable date among history rows, or None."""
    best = None
    for r in rows:
        d = parse_date(r.get("date", ""))
        if d is not None and (best is None or d > best):
            best = d
    return best


def is_behind(source_latest, rows, parse_date) -> bool:
    """True when the bills file says the bill has an action newer than anything in `rows`."""
    if source_latest is None:
        return False
    newest = _newest(rows, parse_date)
    return newest is None or source_latest > newest


def load_cache(grid: List[List[str]], session: str) -> Tuple[Dict[str, Dict[str, Any]], int]:
    """Rows of the `Bill_Events` tab -> ({bill: {"sig", "events"}}, unreadable_rows). Other sessions' rows are ignored
    (a rollover starts the cache over). An unreadable row is counted, never guessed, and the bill is fetched again."""
    cache, bad = {}, 0
    for row in grid[1:] if grid and grid[0][:1] == ["Bill"] else grid:
        cells = list(row) + [""] * (len(EVENTS_HEADER) - len(row))
        bill, sess, sig, at, events = (str(c) for c in cells[:5])
        if not bill or sess != session:
            continue
        try:
            parsed = json.loads(events)
            if not isinstance(parsed, list):
                raise ValueError("not a list")
        except ValueError:
            bad += 1
            continue
        cache[bill] = {"sig": sig, "events": parsed, "at": at}
    return cache, bad


def plan(ids: Dict[str, Any], source: Dict[str, Dict[str, Any]], hist_by_bill: Dict[str, list],
         cache: Dict[str, Dict[str, Any]], parse_date: Callable, cap: int = FETCHES_PER_RUN):
    """Which behind bills to fetch this run, most useful first. Returns (to_fetch, stats).

    `source[bill]` = {"latest": date | None, "sig": str} from the bills file; `ids[bill]` = the state's id for the
    per-bill call. Order: bills with NO dated history first (the user sees no date at all), then the most recently
    moved. A bill whose cached signature already matches is not fetched again."""
    behind, no_id = [], 0
    for bill, src in source.items():
        rows = hist_by_bill.get(bill, [])
        if not is_behind(src.get("latest"), rows, parse_date):
            continue
        cached = cache.get(bill)
        if cached and cached.get("sig") == src.get("sig"):
            continue                       # already have the events for this exact state of the bill
        if not ids.get(bill):
            no_id += 1                     # cannot ask for it; counted (the bill still shows as behind)
            continue
        behind.append((0 if not rows else 1, -(src["latest"].toordinal()), bill))
    behind.sort()
    to_fetch = [b for _, _, b in behind[:max(0, cap)]]
    return to_fetch, {"events_due": len(behind), "events_backlog": max(0, len(behind) - len(to_fetch)),
                      "events_no_id": no_id}


def fetch(to_fetch: List[str], ids: Dict[str, Any], source: Dict[str, Dict[str, Any]],
          cache: Dict[str, Dict[str, Any]], fetch_events: Callable[[Any], List[dict]]):
    """Fetch each bill's events into `cache` (in place). One failure never stops the rest; every failure is counted
    with a sample, and the bill keeps whatever was cached before. Returns stats."""
    fetched, failed, sample = 0, 0, []
    left_out = {"skipped_no_date": 0, "skipped_withdrawn": 0, "vote_number_unclear": 0}
    for bill in to_fetch:
        try:
            events = fetch_events(ids[bill])
        except (OSError, ValueError) as err:   # network/HTTP (requests errors are OSError) or a bad body; a coding
            # error (KeyError, TypeError...) is NOT caught: it must crash loudly, not pose as an LIS outage (lesson #61)
            failed += 1
            if len(sample) < 5:
                sample.append(f"{bill}: {type(err).__name__}: {err}"[:200])
            continue
        for k in left_out:   # what the adapter left out of the list it returned
            left_out[k] += getattr(events, k, 0)
        cache[bill] = {"sig": source[bill].get("sig", ""), "events": list(events), "fresh": True}
        fetched += 1
    return {"events_fetched": fetched, "events_fetch_failed": failed, "events_fetch_failed_sample": sample,
            **{f"events_{k}": n for k, n in left_out.items()}}


def merge(hist_by_bill: Dict[str, list], cache: Dict[str, Dict[str, Any]], universe: set, parse_date: Callable):
    """Append cached events to `hist_by_bill` (in place): all of them for a bill with no history, only those dated
    after its newest history row otherwise. Returns stats."""
    filled_bills, rows_added = 0, 0
    for bill in sorted(universe):
        entry = cache.get(bill)
        if not entry:
            continue
        rows = hist_by_bill.get(bill, [])
        newest = _newest(rows, parse_date)
        add = [dict(e) for e in entry["events"]
               if newest is None or (parse_date(e.get("date", "")) or datetime.date.min) > newest]
        if add:
            hist_by_bill[bill] = rows + add
            filled_bills += 1
            rows_added += len(add)
    return {"events_filled_bills": filled_bills, "events_rows_added": rows_added}


def rows_newer_than(cache: Dict[str, Dict[str, Any]], newest: Dict[str, Any], parse_date: Callable) -> List[Tuple[str, str, str, str, dict]]:
    """The cached events the state's bulk history file lacks, as that file's own columns: (bill, date, description,
    refid), plus the event itself. `newest[bill]` is the bill's newest date in the file (absent = the file has nothing for it, so every event
    counts). Same rule as `merge`: strictly after, so a row the file already has is never repeated.

    The description carries the event's chamber letter in front ("H Left in Committee Rules"), because that is how the
    file writes it. An event whose chamber the state left blank, or that we could not read ("?"), gets none."""
    out = []
    for bill in sorted(cache):
        last = newest.get(bill)
        for e in cache[bill]["events"]:
            day = parse_date(e.get("date", ""))
            if day is None or (last is not None and day <= last):
                continue
            code = e.get("code", "")
            text = e.get("action", "")
            out.append((bill, e["date"], f"{code} {text}" if code in ("H", "S") else text, e.get("refid", ""), e))
    return out


# LIS's action number for "referred from one committee to another", the one onward move often made by voice vote.
_REFER_ONWARD = "14"


def onward_code(row: Dict[str, Any], code_for_id: Callable[[str], str]) -> str:
    """The committee an action sent the bill ON to, as LIS's code ("H02"), or "".

    "Reported from Agriculture and referred to Appropriations" is one action in LIS's per-bill list. HISTORY.CSV wrote a
    second row for where the bill went; the list names it by LIS's own number in what the action points at ("Vote:26").
    `code_for_id` turns that number into a code from LIS's live committee list.

    Guards, none of which reads the words: the action's code names a DIFFERENT committee of the SAME chamber, and the row
    carries that committee's recorded vote, or is LIS's own refer-onward action. A failed motion points onward too
    (SB228, 2/4/2026) and has neither; "Left in ..." rows carry a plain committee code instead, slips included.
    MEASURED on the re-read bills of 2026 and 2027 (testing/va_calendar_fill): never a committee other than the one the words
    name. Anything unknown gives "": the bill then stays where it last acted until its next action."""
    m = re.fullmatch(r"([HS]\d\d)(\d\d)", str(row.get("event_code") or ""))
    refid = str(row.get("refid") or "")
    if not m or not (re.match(r"[HS]\d+V\d+$", refid) or (m.group(2) == _REFER_ONWARD and not refid)):
        return ""
    code = code_for_id(str(row.get("to") or "").rpartition(":")[2]) or ""
    ok = re.fullmatch(r"[HS]\d\d", code) and code != m.group(1) and code[0] == m.group(1)[0]
    return code if ok else ""


def places_unknown(events: List[Tuple[str, Dict[str, Any]]], name_for_code: Callable[[str], str],
                   code_for_id: Callable[[str], str]) -> List[str]:
    """Bills LIS's fields don't place, as "HB1 (why)"; a check only, nothing shown depends on it. `events` = (bill, event) in order.
      * an action whose code carries a committee number we don't know. Committee numbers are under 40 (all 5,176 events on
        2026-12-29: committees 01 to 24, everything else 40 and up); "Committee Referral Pending" points at a blank committee.
      * the bill's LAST committee action says in words that it went on to another committee, and `onward_code` finds none (HB1465:
        LIS pointed at the vote, not the committee). The words only raise the count; a later committee action settles it."""
    out, onward = {}, {}
    for bill, e in events:
        m = re.fullmatch(r"([HS]\d\d)\d\d", str(e.get("event_code") or ""))
        if not m or int(m.group(1)[1:]) >= 40:
            continue
        to = str(e.get("to") or "")
        if to == "Committee:":
            continue
        if not name_for_code(m.group(1)):
            out[bill] = f"unknown committee number {m.group(1)}"
        sub_vote = re.match(r"[HS]\d+?\d{3}V", str(e.get("refid") or ""))
        said = re.search(r"referred to ", str(e.get("action") or ""), re.I) and not to.startswith("Committee:") and not sub_vote
        onward[bill] = bool(said) and not onward_code(e, code_for_id)
    out.update({b: "sent on, committee not given" for b, lost in onward.items() if lost and b not in out})
    return [f"{b} ({why})" for b, why in sorted(out.items())]


def count_behind(source: Dict[str, Dict[str, Any]], hist_by_bill: Dict[str, list], parse_date: Callable,
                 sample_size: int = 10) -> Tuple[int, List[str]]:
    """The Health instrument: bills whose latest action in the bills file is still newer than our history."""
    behind = sorted(b for b, src in source.items()
                    if is_behind(src.get("latest"), hist_by_bill.get(b, []), parse_date))
    return len(behind), behind[:sample_size]


def cache_rows(cache: Dict[str, Dict[str, Any]], session: str, universe: set,
               now_utc: str) -> Tuple[List[List[str]], int]:
    """The `Bill_Events` tab to write: one row per cached bill still in the universe. Returns (grid, oversize)."""
    grid, oversize = [EVENTS_HEADER], 0
    for bill in sorted(b for b in cache if b in universe):
        entry = cache[bill]
        text = json.dumps(entry["events"], ensure_ascii=False, separators=(",", ":"))
        if len(text) > CELL_LIMIT:
            oversize += 1
            continue
        at = now_utc if entry.get("fresh") else entry.get("at", "")
        grid.append([bill, session, entry.get("sig", ""), at, text])
    return grid, oversize


def keep_finished(sheet, grid: List[List[str]], session: str) -> Dict[str, int]:
    """Before the tab is written for `session`, copy any OTHER session's rows to a tab of their own (`Bill_Events_20271`), so a
    finished session's actions outlive it (open_anti_patterns #25). Returns {session: bills kept}. Bills already in that tab and not in
    `grid` stay. The copy is read back; a copy that differs raises, and the caller must not write over the rows."""
    import gspread

    import sheet_replace
    width, done = len(EVENTS_HEADER), {}
    old = [[str(c) for c in (list(r) + [""] * width)[:width]] for r in grid[1:] if len(r) > 1 and r[0] and r[1] and r[1] != session]
    for code in sorted({r[1] for r in old}):
        tab = f"{EVENTS_TAB}_{code}"
        try:
            saved = sheet.worksheet(tab).get_all_values()[1:]
        except gspread.exceptions.WorksheetNotFound:
            saved = []
        rows = {r[0]: list(r)[:width] for r in saved if r and r[0]}
        rows.update({r[0]: r for r in old if r[1] == code})
        want = [EVENTS_HEADER] + [rows[b] for b in sorted(rows)]
        sheet_replace.replace_or_create(sheet, tab, want, width=width)
        back = [list(r)[:width] for r in sheet.worksheet(tab).get_all_values() if r and r[0]]
        if back != want:
            raise ValueError(f"{tab}: the copy read back differs ({len(back) - 1} of {len(want) - 1} bills); {EVENTS_TAB} is left as it was")
        done[code] = len(rows)
    return done
