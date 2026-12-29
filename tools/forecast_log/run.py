#!/usr/bin/env python3
"""The daily forecast record: save what the locked forecasts say before the vote, seal it, and score what has been answered.
Design, rehearsal and what each number means: docs/testing/forecast_log.md. Internal: no page shows any of it.

  python3 tools/forecast_log/run.py --dry      fetch, forecast and score; print counts; write nothing anywhere
  python3 tools/forecast_log/run.py            the same, saved to the Forecast_Log and Forecast_Score tabs, seals to GitHub
  python3 tools/forecast_log/run.py --trial    the same as a real run, on whatever session is current, in tabs and seals of its own (..._Trial, refs/seals/pa-trial)

Order matters: the old record is checked before anything is added, the sheet is written and read back, and only then do the seals go out.
Every run ends with a `day` entry: what was read, what changed (often nothing), and what could not be read or found (whole.py). Anything new in that list goes to Slack.
Exit 0 = the day is saved, sealed, and every new problem reached Slack. Anything else is 1, and the job's last step and forecast_watch.yml both speak up.
"""
from __future__ import annotations

import collections
import datetime
import json
import os
import sys
import tempfile
import time
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..")
for _p in (ROOT, HERE):
    sys.path.insert(0, _p)
import ledger  # noqa: E402
import pa_live  # noqa: E402
import score  # noqa: E402
import seals  # noqa: E402
import watch  # noqa: E402
import whole  # noqa: E402

LOCKED_FOR = "2027_0"                       # the session the locks name; a later one needs new locks, and says so
FIRST = "VA · first vote, members"             # the War Room's lists, as they stood each day before the vote
LISTS = "PA · co-sponsor lists"
TRIAL = "_Trial"                            # a trial run writes to its own tabs and its own seals, never the record's
LOG, SCORE = "Forecast_Log", "Forecast_Score"
NOTE = "R1"                                 # the cell of the score tab that holds when it was written and what has been told
NAMES = {"pa": "PA · Votes · Update", "va": "VA · Votes · Update"}
SCORE_HEADER = ["Forecast", "Asked", "Answered", "Bills", "Right", "Right in testing, equally sure", "Sure", "Right when sure", "Worse than testing (standard errors)", "Warn", "Sure of", "Sure of in testing, lowest", "Vague", "Too late", "Never asked"]


def saved(rows: list) -> tuple:
    """(bills already forecast, {bill: last saved co-sponsor list}) from ledger.read()."""
    done, lists = set(), {}
    for _at, stream, items in rows:
        if stream == pa_live.STREAM:
            done |= {r["bill"] for r in items}
        elif stream == LISTS:
            lists |= {r["bill"]: r["names"] for r in items}
    return done, lists


def scoreboard(entries: list, answers: dict) -> dict:
    """{stream: score.judge()}. answers: {stream or its first part: {question: (yes or no, day)}}."""
    tables, out = score.tables(), {}
    for s, q in sorted(score.questions(entries, (FIRST,)).items()):
        ans = answers[s] if s in answers else answers[s.rsplit(" · ", 1)[0]]
        out[s] = score.judge(q, ans, tables[s][0], score.SETTLED if s in score.WHEN_SETTLED else 0, tables[s][1], score.DRIFT[s[:2]])
    return out


def score_rows(board: dict) -> list:
    keys = ["asked", "answered", "bills", "right", "right in testing, equally sure", "sure", "right when sure", "worse", "warn", "sure of", "sure of in testing, lowest", "vague", "answered before a forecast was public", "answered but never asked"]
    return [SCORE_HEADER] + [[s] + ["" if d.get(k) is None else str(d[k]) if isinstance(d[k], bool) else d[k] for k in keys] for s, d in board.items()]


def told_before(sheet, tab: str) -> tuple:
    """({problem: day it was last told}, [lines Slack has not taken yet]), kept beside the scores. Lost or unreadable = tell again: too often is better than never."""
    import gspread
    try:
        note = json.loads(sheet.worksheet(tab).acell(NOTE).value or "{}")
        return dict(note.get("told") or {}), list(note.get("unsent") or [])
    except (gspread.exceptions.WorksheetNotFound, ValueError, AttributeError) as e:
        print(f"no list of problems already told ({type(e).__name__}); all of today's count as new")
        return {}, []


def tell(name: str, lines: list) -> bool:
    """Send new problems to Slack. True only if Slack took the message."""
    text = f"WARN [FORECAST_LOG/DATA_ANOMALY] {name}: today's forecast record is saved, but something in it needs a look. No site is affected.\n" + "\n".join(f"• {ln}" for ln in lines) + f"\n{os.environ.get('RUN_URL', '')}"
    for wait in (0, 10, 30):
        time.sleep(wait)
        try:
            watch.post(os.environ["SLACK_WEBHOOK_URL"], text)
            return True
        except watch.NET as e:       # the address is a secret, so only the kind of error is printed
            print(f"::warning::[WARN/API_FAILURE] [forecast_log] Slack did not take the message: {type(e).__name__}")
    return False


def _now():
    return datetime.datetime.now(datetime.timezone.utc)


def _sheet(key: str):
    if not os.environ.get("GCP_CREDENTIALS"):
        return None
    import sheets_retry
    from google.oauth2.service_account import Credentials
    return sheets_retry.authorize(Credentials.from_service_account_info(json.loads(os.environ["GCP_CREDENTIALS"]), scopes=["https://www.googleapis.com/auth/spreadsheets"])).open_by_key(os.environ[key])


def open_log(sheet, public: dict, create: bool, tab: str = LOG):
    """(the tab or None, its rows). A missing tab is a first run only if nothing was ever sealed; otherwise the record is gone and this stops."""
    import gspread
    try:
        ws = sheet.worksheet(tab)
    except gspread.exceptions.WorksheetNotFound:
        if public:
            raise RuntimeError(f"DATA_ANOMALY: {len(public)} entries were sealed but the {tab} tab is gone") from None
        if not create:
            return None, []
        ws = sheet.add_worksheet(title=tab, rows=200, cols=20)
        ws.update(values=[ledger.HEADER], range_name="A1", value_input_option="RAW")
    grid = ws.get_all_values()
    if not grid or grid[0][:len(ledger.HEADER)] != ledger.HEADER:
        raise RuntimeError(f"DATA_ANOMALY: {tab} is empty or its header changed; nothing added")
    return ws, [r for r in grid[1:] if any(r)]


def keep(name: str, sheet, dry: bool, make, trial: bool = False) -> int:
    """One run for one state. make(saved entries, day) -> ([(stream, rows)], counts, answers for scoreboard(), {problem: (kind, bill, text)} as in whole.py)."""
    log, board_tab = (LOG + TRIAL, SCORE + TRIAL) if trial else (LOG, SCORE)
    name += "-trial" if trial else ""
    if sheet is None and not dry:
        raise RuntimeError("the sheet's credentials must be set to write")
    head, public = seals.read(name) if os.environ.get("GITHUB_TOKEN") else ("", {})
    if not dry and not os.environ.get("GITHUB_TOKEN"):
        raise RuntimeError("GITHUB_TOKEN must be set to write: an entry nobody can date is not a record")
    ws, old = open_log(sheet, public, not dry, log) if sheet else (None, [])
    wrong = ledger.check(old, public)
    if wrong:
        print(f"::error::[CRITICAL/DATA_ANOMALY] [forecast_log] the saved record can't be trusted: {wrong}; nothing added")
        return 1
    now = _now()
    at, today = now.strftime("%Y-%m-%dT%H:%M:%SZ"), now.astimezone(ZoneInfo("America/New_York")).date().isoformat()
    added = sent = 0

    def save(made: list) -> list:
        """Add entries, read them back, seal them. Returns what counts so far, as ledger.read() gives it."""
        nonlocal old, ws, head, public, added, sent
        new: list = []
        for stream, rows in made:
            if rows:
                new.append(ledger.entry(old + new, at, stream, rows))
        added += len(new)
        if dry:
            old = old + new
            return ledger.read(old)                 # as if they had just been sealed, so a rehearsal checks what it made
        if new:
            wide = max(map(len, new))
            if ws.col_count < wide:
                ws.resize(cols=wide)
            ws.append_rows(new, value_input_option="RAW", table_range="A1")
            ws, old = open_log(sheet, public, False, log)
            wrong = ledger.check(old, public)
            if wrong or old[-1][4] != new[-1][4]:
                raise RuntimeError(f"DATA_ANOMALY: the entries did not read back as written: {wrong}")
        unsent = [ledger.line(r) for r in old if int(r[0]) not in public]
        for i in range(0, len(unsent), 200):
            head = seals.add(name, unsent[i:i + 200], head)
        if unsent:
            public = seals.read(name)[1]
        sent += len(unsent)
        return ledger.read(old, public)

    made, counts, answers, found = make(ledger.read(old), today)
    counted = save(made)
    board = scoreboard(counted, answers)
    for s, d in board.items():
        if d.get("warn"):
            found[f"warn {s}"] = ("warn", "", f"{s} is doing worse than in testing: right on {d['right']:.0%} of {d['answered']} answered")
        if d.get("vague"):
            found[f"vague {s}"] = ("vague", "", f"{s} is sure of {d['sure of']:.0%} of its bills, far fewer than in testing")
    told, unsent = told_before(sheet, board_tab) if sheet else ({}, [])
    lines, told_now = whole.to_tell(found, told, today)
    lines = [ln for ln in unsent if ln not in lines] + lines       # kept word for word: some problems show only on the day they happen
    for ln in lines:
        print(f"::warning::[WARN/DATA_ANOMALY] [forecast_log] {ln}")

    def note(waiting: list):
        import sheet_replace
        sheet_replace.replace_or_create(sheet, board_tab, score_rows(board), cells={NOTE: json.dumps({"updated": at, "told": told_now, "unsent": waiting})})
    if not dry:
        note(lines)                 # before the day is closed and before Slack is asked, so a stop at any point after this loses no message
    # last, so it can only say what is true of the whole run, and so its seal means the run got this far (watch.py looks for it)
    save([(watch.day_stream(name), [{"day": today, **counts, "saved": {s: len(rows) for s, rows in made}, "problems": sorted(found)}])])
    # counts only: this repo's logs are public, and no single forecast belongs in them
    print(json.dumps({"day": at, **counts, "entries": len(old), "added": added, "seals sent": sent, "score": board, "problems": sorted(found)}, indent=1, ensure_ascii=False))
    if dry:
        return 1 if lines else 0
    if not lines:
        return 0
    if not tell(NAMES[name[:2]] + (" (trial)" if trial else ""), lines):
        print(f"::error::[CRITICAL/API_FAILURE] [forecast_log] today's record is saved, but {len(lines)} problem(s) did not reach Slack; they are kept and the next run sends them")
        return 1
    note([])
    return 0


def watcher() -> dict:
    """The check that notices a missed day (forecast_watch.yml) can stop too, so this job looks back at it."""
    if not os.environ.get("GITHUB_TOKEN"):
        return {}
    try:
        ok = [watch.when(r["created_at"]) for r in watch.runs(os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_TOKEN"], watch.SELF) if r["conclusion"] == "success"]
    except watch.NET as e:       # told, by name
        return {"watcher unknown": ("watcher", "", f"Could not see whether the check for missed days is running ({type(e).__name__})")}
    if ok and _now() - max(ok) <= datetime.timedelta(hours=watch.LATE_H):
        return {}
    return {"watcher": ("watcher", "", f"The check for missed days has not finished a run in {watch.LATE_H} hours, so a missed day could go unnoticed")}


def pennsylvania(dry: bool, trial: bool = False) -> int:
    from states import pa_adapter, pa_fetch
    from states.pa import PA
    fetcher = pa_fetch.PoliteFetcher(os.environ.get("PA_CACHE_DIR", ".pa_cache"))
    session = pa_adapter.current_regular_session(fetcher.get(PA.urls["data_index"]).decode("utf-8", "replace"))
    if session != LOCKED_FOR and not trial:
        if session < LOCKED_FOR:
            print(f"[INFO/TIMING_LAG] [forecast_log] the state's newest session is still {session}; the record starts with {LOCKED_FOR}")

        def waiting(_entries, today):
            late = whole.not_listed(session, LOCKED_FOR, datetime.date.fromisoformat(today)) if session < LOCKED_FOR else \
                {"moved on": ("moved on", "", f"The forecasts are locked for {LOCKED_FOR} and the state has moved to {session}: lock new ones or switch this job off")}
            return [], {"session": session, "forecasts": "none: another session is current"}, collections.defaultdict(dict), {**late, **watcher()}
        return keep("pa", _sheet("PA_SPREADSHEET_ID"), dry, waiting)
    export = fetcher.get(PA.urls["bill_history"].format(session=session))

    def make(entries, today):
        with tempfile.NamedTemporaryFile(suffix=".zip") as f:
            f.write(export)
            f.flush()
            return read_day(entries, today, session, f.name, _now())
    return keep("pa", _sheet("PA_SPREADSHEET_ID"), dry, make, trial)


def read_day(entries: list, today: str, session: str, path: str, now) -> tuple:
    """Pennsylvania's part of keep()'s make(): one export in, everything it says and everything wrong with it out."""
    done, lists = saved(entries)
    got = whole.read(session, path)
    changed, _, gone = whole.compare(got, lists)
    # what was lost is counted from the last finished day, not from the last save: a run that stopped halfway may have saved the short lists already
    ends = [i for i, (_at, s, _rows) in enumerate(entries) if s == watch.day_stream("pa")]
    left = whole.compare(got, saved(entries[:ends[-1]])[1])[1] if ends else {}
    said, counts, lost = pa_live.forecast(session, path, today, done)
    filed, out_on = pa_live.outcomes(session, path)
    parts = sum(v for k, v in counts.items() if k != "bills")
    if not counts["bills"] == parts == len(got["lists"]) + len(got["unreadable"]):
        raise RuntimeError(f"DATA_ANOMALY: {counts['bills']} bills, but {parts} accounted for and {len(got['lists']) + len(got['unreadable'])} in the file; nothing saved")
    lost["unknown day"] = [b for b, d in out_on.items() if d == "unknown"]
    at_filing = {**filed, **{r["bill"]: r["filed"] for _at, s, rows in entries if s == pa_live.STREAM for r in rows}}     # every bill, so one never forecast counts as never asked
    counts = {"session": session, "state's file made": got["stamp"], "documents": got["documents"], **counts, "co-sponsor lists read": len(got["lists"]), "co-sponsor lists unreadable": len(got["unreadable"]),
              "co-sponsor lists new or changed": len(changed), "bills that lost a co-sponsor": len(left), "bills gone from the file": len(gone)}
    return [(LISTS, changed), (pa_live.STREAM, said)], counts, {pa_live.STREAM: score.pa_answers(at_filing, out_on, today)}, {**whole.problems(got, left, gone, lost, now), **watcher()}


def main(argv: list) -> int:
    moved = pa_live.locked_ok()
    if moved:
        print(f"::error::[CRITICAL/DATA_ANOMALY] [forecast_log] locked forecast code changed: {moved[:5]}; nothing forecast")
        return 1
    return pennsylvania("--dry" in argv, "--trial" in argv)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
