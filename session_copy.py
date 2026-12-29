#!/usr/bin/env python3
"""A finished session is saved, and proved saved, before the next one replaces it. Every state. (2026-12-29)

WHY. Each state's sheet holds ONE session. When the state starts a new one the bill job replaces every tab, and the finished
session is gone from our side. California's went that way on 2026-12-14. Virginia's calendar already saved itself
(calendar_worker._archive_completed_session); nothing saved a bill list, in any state.

WHAT. `save` copies every tab of a state's sheet that holds the session into the archive workbook, reads each copy back and compares
it with the original cell for cell, and only then writes a line in `Session_Copies` (in the Ops workbook) with the copy's
fingerprint. `gate` is called by each bill job in the moment before a new session replaces the old: if the old one can't be saved
and proved, nothing is replaced, the finished session stays on the site and the job reports it the way it reports any refused
publish (Health turns red, `publish_held_runs`).

RULES
  * Nothing is ever deleted or overwritten. A tab that changed since its last copy gets a second, dated copy beside the first,
    so a tab that is emptied before the rollover can't replace a good copy (open_anti_patterns #19: that has happened).
  * A tab nobody has listed IS copied. Only the names in LOGS and a state's `session_copy_skip` are left out, so a new tab is safe
    by default. The skipped names are printed on every run.
  * No job writes to a copy, and each is locked in the sheet for everyone but the workbook's owner and this job.
ASSUMES the session on the bill tab's own summary is the session of every other tab. BREAKS IF another job moves its tab to the new
session first; the copy made ahead of time by hand still holds the old one. Noticed by: Session_Copies shows the two versions.

  python3 session_copy.py save        copy now (STATE=PA; needs GCP_CREDENTIALS and the state's sheet id)
  python3 session_copy.py check       read every listed copy back and compare its fingerprint; writes nothing
  python3 session_copy.py history     Google's saved versions of the state's sheet; with REVISION=<id>, what that one holds
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

import session_gate

_ROOT = os.path.dirname(os.path.abspath(__file__))
ARCHIVE_ID = "1AA-dCUDAPvq59Hv01DqteEquBJ1kkqI0QR5ECd10QeA"   # "VA · Archive": the archive workbook, its own 10M cells
OPS_ID = "1X7wa4brFROP9Bn81Esf4z3zjlxTZvpKeUdPWpyBkD3c"       # "VA · Ops": where the list of copies lives
LIST_TAB = "Session_Copies"
LIST_HEADER = ["State", "Session", "Tab", "WorkbookId", "CopyTab", "SavedUTC", "Rows", "Fingerprint"]
# Tabs that are logs of our own jobs, kept across sessions by the jobs that write them; they hold no session's bills.
LOGS = frozenset({"Metrics_History", "Guard_Status", "Incident_Log", "Shape_History", "Check_Results", "Tick_Gate", "Bug_Logs",
                  "Forecast_Log", "Forecast_Log_Trial", "Forecast_Score", "Forecast_Score_Trial"})
HELD = "session_not_saved"
UNKNOWN = "unknown"   # the label when the bill tab holds bills and its own summary no longer says which session they are
TRIES = 3


class NotSaved(RuntimeError):
    """A tab could not be copied, or its copy did not match. Nothing may replace the original."""


def tidy(grid: Sequence[Sequence[Any]]) -> List[List[Any]]:
    """The cells without trailing blanks, so two readings of the same tab are equal whatever its empty margin."""
    out = []
    for row in grid:
        r = list(row)
        while r and r[-1] in ("", None):
            r.pop()
        out.append(r)
    while out and not out[-1]:
        out.pop()
    return out


def read(ws) -> List[List[Any]]:
    return tidy(ws.get_values(value_render_option="UNFORMATTED_VALUE"))


def _own_note(cell: Any) -> bool:
    """A job's summary cell: a JSON object. It is rewritten on every run, a refused one included."""
    return isinstance(cell, str) and cell.startswith("{") and cell.endswith("}")


def fingerprint(grid: Sequence[Sequence[Any]]) -> str:
    """Of the session's data, to tell whether a tab is already saved. The summary cells in the first row are left out: a refused run stamps
    itself there, and counting that as a change would copy the whole tab again on every retry until the archive is full. (The copy itself
    has the summary, and `difference` proves every cell of it.)"""
    rows = tidy(grid)
    if rows:
        rows = tidy([["" if _own_note(c) else c for c in rows[0]]] + rows[1:])
    return hashlib.sha256(json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()


def difference(a: List[List[Any]], b: List[List[Any]]) -> str:
    """'' when equal, else where they part, in words."""
    if a == b:
        return ""
    if len(a) != len(b):
        return f"{len(b)} of {len(a)} rows"
    bad = [i + 1 for i, (x, y) in enumerate(zip(a, b)) if x != y]
    return f"{len(bad)} of {len(a)} rows differ, first at row {bad[0]}"


def book_of(sheet, key: str):
    """Another workbook on the same sign-in (gspread 6: `sheet.client` is the transport, calendar_worker._open_book_by_key)."""
    client = getattr(sheet, "client", None)
    if hasattr(client, "open_by_key"):
        return client.open_by_key(key)
    import gspread
    return gspread.Spreadsheet(client, {"id": key})


def _list_tab(ops, create: bool = True):
    import gspread
    try:
        return ops.worksheet(LIST_TAB)
    except gspread.exceptions.WorksheetNotFound:
        if not create:
            return None
        ws = ops.add_worksheet(title=LIST_TAB, rows=200, cols=len(LIST_HEADER))
        ws.update(values=[LIST_HEADER], range_name="A1")
        return ws


def listed(values: Sequence[Sequence[Any]]) -> List[Dict[str, str]]:
    """The rows of Session_Copies, by column name. A list whose columns moved raises: guessing would call a copy safe."""
    if not values:
        return []
    header = [str(h).strip() for h in values[0]]
    lost = [h for h in LIST_HEADER if h not in header]
    if lost:
        raise NotSaved(f"{LIST_TAB} has lost its column(s) {', '.join(lost)}")
    at = {h: header.index(h) for h in LIST_HEADER}
    return [{h: str(r[i]).strip() if i < len(r) else "" for h, i in at.items()} for r in values[1:] if any(str(c).strip() for c in r)]


def _capacity():
    d = os.path.join(_ROOT, "tools", "session_archive")
    if d not in sys.path:
        sys.path.insert(0, d)
    import capacity
    return capacity


def _copy_matches(archive, rec: Dict[str, str], want: str) -> bool:
    import gspread
    try:
        return fingerprint(read(archive.worksheet(rec["CopyTab"]))) == want
    except gspread.exceptions.WorksheetNotFound:
        return False


def _keep(archive, ident: int, name: str) -> None:
    """Give a proved copy its name and lock it."""
    archive.batch_update({"requests": [
        {"updateSheetProperties": {"properties": {"sheetId": ident, "title": name}, "fields": "title"}},
        {"addProtectedRange": {"protectedRange": {"range": {"sheetId": ident}, "warningOnly": False,
                                                  "description": "A finished session, saved. Do not change."}}}]})


def _google_errors() -> tuple:
    """What Google Sheets or the network can raise (requests' errors are OSErrors). Anything else is a fault of ours: it stops the job."""
    import gspread
    return (gspread.exceptions.GSpreadException, OSError)


def _discard(archive, ident: int) -> None:
    """Remove the unproved copy we just made, nothing else. If Google fails here too, the next run finds it and uses it (`save`)."""
    try:
        archive.batch_update({"requests": [{"deleteSheet": {"sheetId": ident}}]})
    except _google_errors() as e:   # the failure that brought us here is the one that is raised
        print(f"::warning::an unfinished copy (tab id {ident}) is still in the archive workbook ({type(e).__name__}: {e})")


def _copy_one(ws, archive, name: str) -> Tuple[str, int]:
    """Copy one tab and prove it. (fingerprint, rows). The copy takes its name only after it matched. The original may be rewritten by
    its own job meanwhile, so the copy must equal the reading before or after it."""
    problem = ""
    for _ in range(TRIES):
        before, proved = read(ws), False
        new_id = int(ws.copy_to(archive.id)["sheetId"])
        try:
            got = read(archive.get_worksheet_by_id(new_id))
            problem = difference(before, got)
            if problem and not difference(read(ws), got):
                problem = ""
            if not problem:
                _keep(archive, new_id, name)
                proved = True
                return fingerprint(got), len(got)
        finally:
            if not proved:
                _discard(archive, new_id)
    raise NotSaved(f"the copy of {ws.title} does not match the original after {TRIES} tries ({problem})")


def save(sheet, state: str, session: str, now: datetime.datetime, skip: Sequence[str] = ()) -> List[str]:
    """Copy and prove every tab of `sheet` that holds `session`. Returns one line per tab; raises NotSaved (or Google's own error)
    when any tab is not safely saved."""
    if session != UNKNOWN and session_gate.opens(state, session) is None:
        raise NotSaved(f"{session!r} is not a session of {state}")
    archive, ops = book_of(sheet, ARCHIVE_ID), book_of(sheet, OPS_ID)
    list_ws = _list_tab(ops)
    list_grid = list_ws.get_all_values()
    if not list_grid or not any(list_grid[0]):
        raise NotSaved(f"{LIST_TAB} has no header row")
    everything = listed(list_grid)
    known = {r["CopyTab"] for r in everything}
    mine = [r for r in everything if r["State"] == state and r["Session"] == session]
    tabs = [w for w in sheet.worksheets() if w.title not in LOGS and w.title not in skip]
    if not tabs:
        raise NotSaved(f"{state}'s sheet has no tab to save")
    cap, held = _capacity(), archive.worksheets()
    used = cap.workbook_cells((w.row_count, w.col_count) for w in held)
    names = {w.title for w in held}
    out = []
    for ws in tabs:
        old = [r for r in mine if r["Tab"] == ws.title]
        now_fp = fingerprint(read(ws))
        same = [r for r in old if r["Fingerprint"] == now_fp]
        if any(_copy_matches(archive, r, now_fp) for r in same):
            out.append(f"{ws.title}: already saved")
            continue
        base = f"{state} {session} {ws.title} {now:%Y%m%d}"[:90]
        name, n = base, 2
        while name in names:
            name, n = f"{base} {n}", n + 1
        # A run that died half way can leave an unlisted copy. The same comparison as above finds it, and it is used before any new copy
        # is made or any room asked for, so an outage can't fill the archive.
        found = next((g for w in held if w.title not in known and w.title.startswith((f"Copy of {ws.title}", f"{state} {session} {ws.title} "))
                      for g in [(w, read(w))] if fingerprint(g[1]) == now_fp), None)
        if found:
            _keep(archive, int(found[0].id), name)
            fp, rows = now_fp, len(found[1])
        else:
            size = cap.cells(ws.row_count, ws.col_count)
            if not cap.fits(used, size):
                raise NotSaved(f"no room in the archive workbook for {ws.title}: {cap.describe(used, size)}")
            fp, rows = _copy_one(ws, archive, name)
            used += size
        names.add(name)
        line = dict(zip(LIST_HEADER, [state, session, ws.title, ARCHIVE_ID, name, f"{now:%Y-%m-%dT%H:%M:%SZ}", rows, fp]))
        list_ws.append_row([line.get(str(h).strip(), "") for h in list_grid[0]], value_input_option="RAW")   # in the list's own column order
        note = " (the listed copy was missing or changed)" if same else " (changed since the last copy, which is kept)" if old else ""
        out.append(f"{ws.title}: saved as '{name}', {rows} rows, every cell matches{note}"
                   + ("; IT HOLDS NO ROWS under its header" if rows <= 1 else ""))
    return out


def gate(verdict: Tuple[bool, str, Optional[Dict[str, Any]]], ws, state: str, prior: Optional[Dict[str, Any]], session: Any, count: int,
         today: datetime.date, session_key: str = "session_code", skip: Sequence[str] = ()):
    """publish_breaker.judge's verdict, turned into a refusal when a new session is about to replace one that is not safely saved.
    `ws` is the bill tab. A session that can't have begun was a wrong reading, so there is nothing of it to save."""
    ok, _why, _held = verdict
    if not ok or ws is None:
        return verdict
    old = str((prior or {}).get(session_key) or "")
    if not old:   # an unreadable summary: the breaker lets the job publish, so whatever is on the tab is saved first, or the job stops
        if any(str(b).strip() for b in ws.col_values(1)[1:]):
            for line in save(ws.spreadsheet, state, UNKNOWN, datetime.datetime.now(datetime.timezone.utc), skip):
                print(f"::warning::{state}: the tab's summary names no session, so it was saved before being replaced. {line}")
        return verdict
    if old == str(session or "") or not session_gate.begun(state, old, today):
        return verdict
    try:
        for line in save(ws.spreadsheet, state, old, datetime.datetime.now(datetime.timezone.utc), skip):
            print(f"session {old} saved before {session} replaces it. {line}")
        return verdict
    except (NotSaved, ValueError, *_google_errors()) as e:   # refused, and counted on Health. A fault of our own stops the job before it writes
        was = (prior or {}).get("publish_held")
        runs = int(was.get("runs", 0)) + 1 if isinstance(was, dict) and was.get("kind") == HELD else 1
        return False, f"the finished session {old} could not be saved first ({type(e).__name__}: {e}); {session} waits", {
            "kind": HELD, "session": str(session), "from_session": old, "count": count, "runs": runs}


def check(sheet) -> List[str]:
    """Every saved version with no copy left that matches its fingerprint."""
    ops, books, good, bad = book_of(sheet, OPS_ID), {}, set(), {}
    ws = _list_tab(ops, create=False)
    recs = listed(ws.get_all_values()) if ws is not None else []
    for r in recs:
        version = (r["State"], r["Session"], r["Tab"], r["Fingerprint"])
        if r["WorkbookId"] not in books:
            books[r["WorkbookId"]] = book_of(sheet, r["WorkbookId"])
        if _copy_matches(books[r["WorkbookId"]], r, r["Fingerprint"]):
            good.add(version)
        else:
            bad[version] = f"{r['State']} {r['Session']} {r['Tab']}: '{r['CopyTab']}' is missing or has changed"
    bad = [words for version, words in bad.items() if version not in good]
    print(f"{len(recs)} saved tab(s) listed, {len(bad)} missing or changed")
    return bad


# ── the command, run by .github/workflows/session_copy.yml ──
def _where(state: str) -> Tuple[str, str, str, str]:
    """(sheet id, bill tab, summary cell, session key) of a state."""
    sid = os.environ.get(f"{state}_SPREADSHEET_ID", "").strip()
    toml = os.path.join(_ROOT, "wrangler.toml" if state == "VA" else f"wrangler.{state.lower()}.toml")
    if not sid and os.path.exists(toml):
        with open(toml, encoding="utf-8") as f:
            m = re.search(r'^SPREADSHEET_ID\s*=\s*"([^"]+)"', f.read(), re.M)
        sid = m.group(1) if m else ""
    if not sid:
        raise SystemExit(f"::error::no sheet id for {state}")
    return (sid, "NY_Bill_Tracker", "R1", "session_year") if state == "NY" else (sid, "Bill_Tracker", "AA1", "session_code")


def _history(creds, sid: str, revision: str) -> int:
    """Read-only: Google's own saved versions of a sheet, and what one of them holds."""
    from google.auth.transport.requests import AuthorizedSession
    s, revs, token = AuthorizedSession(creds), [], None
    while True:
        r = s.get(f"https://www.googleapis.com/drive/v3/files/{sid}/revisions", timeout=60, params={
            "fields": "nextPageToken,revisions(id,modifiedTime,exportLinks)", "pageSize": 200, **({"pageToken": token} if token else {})})
        if r.status_code != 200:
            print(f"::error::Google would not list the versions: HTTP {r.status_code}: {r.text[:300]}")
            return 1
        body = r.json()
        revs, token = revs + body.get("revisions", []), body.get("nextPageToken")
        if not token:
            break
    if not revision:
        for v in revs:
            print(f"version {v['id']}  {v['modifiedTime']}")
        print(f"{len(revs)} saved version(s)")
        return 0
    link = next(((v.get("exportLinks") or {}).get("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
                 for v in revs if str(v["id"]) == revision), None)
    r = s.get(link, timeout=300) if link else None
    if r is None or r.status_code != 200:
        print(f"::error::version {revision} can't be opened ({'no link' if r is None else r.status_code})")
        return 1
    import io
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(r.content), read_only=True, data_only=True)
    for name in wb.sheetnames:
        rows = [x for x in wb[name].iter_rows(values_only=True) if any(c not in (None, "") for c in x)]
        summary = next((str(c) for x in rows[:1] for c in x if str(c).startswith("{") and '"session_' in str(c)), "")
        code = re.search(r'"session_(?:code|year)": "?([\w]+)', summary)
        print(f"  {name}: {len(rows)} rows{', session ' + code.group(1) if code else ''}")
    return 0


def main(argv: List[str]) -> int:
    mode, state = (argv[1] if len(argv) > 1 else ""), os.environ.get("STATE", "").strip().upper()
    raw = os.environ.get("GCP_CREDENTIALS")
    if mode not in ("save", "check", "history") or state not in session_gate.RULES or not raw:
        print("::error::needs a mode (save, check or history), STATE and GCP_CREDENTIALS")
        return 1
    from google.oauth2.service_account import Credentials
    import sheets_retry
    creds = Credentials.from_service_account_info(json.loads(raw), scopes=[
        "https://www.googleapis.com/auth/spreadsheets", *(["https://www.googleapis.com/auth/drive.readonly"] if mode == "history" else [])])
    sid, tab, cell, key = _where(state)
    if mode == "history":
        return _history(creds, sid, os.environ.get("REVISION", "").strip())
    sheet = sheets_retry.authorize(creds).open_by_key(sid)
    if mode == "check":
        bad = check(sheet)
        for b in bad:
            print(f"::error::{b}")
        return 1 if bad else 0
    try:
        summary = json.loads(sheet.worksheet(tab).acell(cell).value or "{}")
    except ValueError:
        summary = {}   # then `save` refuses: it can't name the session
    session = str(summary.get(key) or "")
    skip: Sequence[str] = ()
    if state != "NY":   # New York is kept apart until it is proven shared (docs/ny/project_standards.md); it has no settings here
        from states import get_state
        skip = get_state(state).session_copy_skip
    print(f"{state} holds session {session}. Not copied: {', '.join(sorted(LOGS | set(skip)))}")
    for line in save(sheet, state, session, datetime.datetime.now(datetime.timezone.utc), skip):
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
