#!/usr/bin/env python3
"""The daily forecast record: save what the locked forecasts say before the vote, seal it, and score what has been answered.
Design, rehearsal and what each number means: docs/testing/forecast_log.md. Internal: no page shows any of it.

  python3 tools/forecast_log/run.py pa|va --dry      fetch, forecast and score; print counts; write nothing anywhere
  python3 tools/forecast_log/run.py pa|va            the same, saved to the Forecast_Log and Forecast_Score tabs, seals to GitHub
  python3 tools/forecast_log/run.py pa --trial            the same as a real run, on whatever session is current, in tabs and seals of its own (..._Trial, refs/seals/pa-trial)

Order matters: the old record is checked before anything is added, the sheet is written and read back, and only then do the seals go out.
"""
from __future__ import annotations

import datetime
import json
import os
import sys
import tempfile
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..")
for _p in (ROOT, HERE):
    sys.path.insert(0, _p)
import ledger  # noqa: E402
import pa_live  # noqa: E402
import score  # noqa: E402
import seals  # noqa: E402

LOCKED_FOR = "2027_0"                       # the session the locks name; a later one needs new locks, and says so
FIRST = "VA · first vote, members"             # the War Room's lists, as they stood each day before the vote
LISTS = "PA · co-sponsor lists"
SAVE_LISTS = False                          # the owner has said yes to the forecasts, not to this: off until they do (docs/testing/forecast_log.md)
TRIAL = "_Trial"                            # a trial run writes to its own tabs and its own seals, never the record's
LOG, SCORE = "Forecast_Log", "Forecast_Score"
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
    """One run for one state. make(saved entries, day, time) -> ([(stream, rows)], counts, answers for scoreboard())."""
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
    at, new = now.strftime("%Y-%m-%dT%H:%M:%SZ"), []
    made, counts, answers = make(ledger.read(old), now.astimezone(ZoneInfo("America/New_York")).date().isoformat())
    for stream, rows in made:
        if rows:
            new.append(ledger.entry(old + new, at, stream, rows))
    if not dry and new:
        wide = max(map(len, new))
        if ws.col_count < wide:
            ws.resize(cols=wide)
        ws.append_rows(new, value_input_option="RAW", table_range="A1")
        ws, old = open_log(sheet, public, False, log)
        wrong = ledger.check(old, public)
        if wrong or old[-1][4] != new[-1][4]:
            raise RuntimeError(f"DATA_ANOMALY: the entries did not read back as written: {wrong}")
    unsent = [ledger.line(r) for r in old if int(r[0]) not in public]
    if not dry and unsent:
        for i in range(0, len(unsent), 200):
            head = seals.add(name, unsent[i:i + 200], head)
        public = seals.read(name)[1]
    counted = ledger.read(old, public)
    if dry:
        counted += ledger.read(new)                 # as if they had just been sealed, so a rehearsal checks what it made
    board = scoreboard(counted, answers)
    # counts only: this repo's logs are public, and no single forecast belongs in them
    print(json.dumps({"day": at, **counts, "entries": len(old), "added": len(new), "seals sent": 0 if dry else len(unsent), "score": board}, indent=1, ensure_ascii=False))
    if not dry:
        import sheet_replace
        sheet_replace.replace_or_create(sheet, board_tab, score_rows(board), cells={"R1": json.dumps({"updated": at})})
    bad = [s for s, d in board.items() if d.get("warn") or d.get("vague")]
    for s in bad:
        print(f"::error::[WARN/DATA_ANOMALY] [forecast_log] {s} is doing worse than in testing, or is sure of far less: {board[s]}")
    return 1 if bad else 0


def pennsylvania(dry: bool, trial: bool = False) -> int:
    from states import pa_adapter, pa_fetch
    from states.pa import PA
    fetcher = pa_fetch.PoliteFetcher(os.environ.get("PA_CACHE_DIR", ".pa_cache"))
    session = pa_adapter.current_regular_session(fetcher.get(PA.urls["data_index"]).decode("utf-8", "replace"))
    if session < LOCKED_FOR and not trial:
        print(f"[INFO/TIMING_LAG] [forecast_log] the state's newest session is still {session}; the record starts with {LOCKED_FOR}")
        return 0
    if session > LOCKED_FOR:
        print(f"::error::[WARN/DATA_ANOMALY] [forecast_log] the forecasts are locked for {LOCKED_FOR}, and the state has moved to {session}: lock new ones or switch this job off")
        return 1
    export = fetcher.get(PA.urls["bill_history"].format(session=session))

    def make(entries, today):
        with tempfile.NamedTemporaryFile(suffix=".zip") as f:
            f.write(export)
            f.flush()
            done, lists = saved(entries)
            changed = []
            if SAVE_LISTS:
                names = pa_live.cosigners(session, f.name)
                if len(names) < .9 * len(lists):
                    raise RuntimeError(f"DATA_ANOMALY: the export holds {len(names)} bills, the record {len(lists)}; nothing added")
                changed = pa_live.changed_lists(lists, names)
            said, counts = pa_live.forecast(session, f.name, today, done)
            out_on = pa_live.outcomes(session, f.name)
        if counts["bills"] < .9 * len(done):
            raise RuntimeError(f"DATA_ANOMALY: the export holds {counts['bills']} bills, the record {len(done)}; nothing added")
        filed = {r["bill"]: r["filed"] for _at, s, rows in entries if s == pa_live.STREAM for r in rows}
        return ([(LISTS, changed), (pa_live.STREAM, said)],
                {"session": session, **counts, **({"co-sponsor lists new or changed": len(changed)} if SAVE_LISTS else {}), "reported with no readable day": sum(v == "unknown" for v in out_on.values())},
                {pa_live.STREAM: score.pa_answers(filed, out_on, today)})
    return keep("pa", _sheet("PA_SPREADSHEET_ID"), dry, make, trial)


def new_lists(entries: list, tab: list, year: str) -> tuple:
    """(rows for FIRST, answers for it) from the War Room's tab: an open bill's list, whenever it differs from the last one saved; a voted bill's recorded votes."""
    head = {c: i for i, c in enumerate(tab[0])}
    last = {(r["bill"], r["room"]): r["members"] for _at, s, rows in entries if s == FIRST for r in rows}
    out, answers = [], {}
    for r in tab[1:]:
        if not r[0] or r[head["Session"]] != year:
            continue
        bill, room, day, members = r[head["Bill"]], r[head["Room"]], r[head["VoteDate"]], json.loads(r[10])
        if day:
            answers |= {(bill, "", m["who"]): (int(m["actual"] == "yes"), day) for m in members if m["actual"] in ("yes", "no") and not m.get("added")}
        else:
            now = {m["who"]: m["p"] for m in members}
            if last.get((bill, room)) != now:
                out.append({"bill": bill, "room": room, "members": now})
    return out, answers


def only_new(entries: list, stream: str, rows: list) -> list:
    """Each approval is asked about once, on the first run after it."""
    asked = {(r["bill"], r["from"]) for _at, s, old in entries if s == stream for r in old}
    return [r for r in rows if (r["bill"], r["from"]) not in asked]


def virginia(dry: bool) -> int:
    """Reads what the War Room's own daily job reads (live_calls.live_inputs: LIS's two bulk files and our tabs) and the lists that job made."""
    import live_calls as LC
    import va_live as VL
    sheet = _sheet("SPREADSHEET_ID")
    inp = LC.live_inputs(sheet)
    if inp is None or inp["session"] < LOCKED_FOR[:4]:
        print("[INFO/TIMING_LAG] [forecast_log] no regular session the forecasts are locked for is running; nothing to save")
        return 0
    year = inp["session"]
    if year > LOCKED_FOR[:4]:
        print(f"::error::[WARN/DATA_ANOMALY] [forecast_log] the forecasts are locked for {LOCKED_FOR[:4]}, and the state has moved to {year}: lock new ones or switch this job off")
        return 1
    records = LC.records(year, inp["year"], inp["bills"], inp["hist"], inp["people"], VL.corpus.load())
    votes = VL.read_votes(year, VL.as_history(inp["hist"]), *VL.as_files(inp["votes"], inp["people"]))

    lost, seen = votes["counters"]["vote_without_history_row"], len(votes["events"])
    if lost > 200 and lost > seen:
        # as in 2026, when the state's action file froze: new votes would have no bill, and their questions would just not appear
        raise RuntimeError(f"DATA_ANOMALY: {lost} recorded votes have no bill and only {seen} have one; nothing added")

    def make(entries, _today):
        lists, first = new_lists(entries, sheet.worksheet(LC.SC.TAB).get_all_values(), year)
        got, counts = VL.forecast(year, records, votes)
        return ([(FIRST, lists)] + [(s, only_new(entries, s, rows)) for s, rows in got.items()],
                {"session": year, **counts, "first-vote lists new or changed": len(lists)}, VL.answers(year, records, votes) | {FIRST: first})
    return keep("va", sheet, dry, make)


def main(argv: list) -> int:
    state = argv[0] if argv else ""
    if state not in ("pa", "va"):
        print(__doc__)
        return 2
    if state == "va":
        import va_live
        moved = va_live.locked_ok()
    else:
        moved = pa_live.locked_ok()
    if moved:
        print(f"::error::[CRITICAL/DATA_ANOMALY] [forecast_log] locked forecast code changed: {moved[:5]}; nothing forecast")
        return 1
    if state == "va":
        return virginia("--dry" in argv)
    return pennsylvania("--dry" in argv, "--trial" in argv)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
