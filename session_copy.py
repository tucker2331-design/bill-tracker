#!/usr/bin/env python3
"""A finished session is saved, and proved saved, before the next one replaces it. Every state. (2026-12-29)

WHY. Each state's sheet holds ONE session. When the state starts a new one the bill job replaces every tab, and the finished
session is gone from our side. California's went that way on 2026-12-14. Virginia's calendar already saved itself
(calendar_worker._archive_completed_session); nothing saved a bill list, in any state.

WHAT. `save` writes every tab of a state's sheet that holds the session into the archive workbook, reads each copy back and compares it
with the original cell for cell. `gate` is called by each bill job in the moment before a new session replaces the old: if the old one
can't be saved and proved, nothing is replaced, the finished session stays on the site and the job reports it the way it reports any
refused publish (Health turns red, `publish_held_runs`).

A COPY IS NAMED BY WHAT IT HOLDS: "PA 2025_0 Bill_Tracker 20270105 3f9a...", the last part being a fingerprint of the data. So
  * a good copy proves itself: its cells give the fingerprint in its name. There is no separate list to keep right.
  * a copy left half made by an outage does not match its name; the next run finds it by that name and writes it again, in place.
    Any number of failed runs leaves one tab, never a pile (three review rounds on an earlier design were all about that pile).
  * a tab that changed has another fingerprint, so it gets another copy. No good copy is ever replaced or deleted: a tab emptied
    before the rollover can't take the place of the full one (open_anti_patterns #19: that has happened).
A tab nobody has listed IS copied. Only LOGS and a state's `session_copy_skip` are left out, and those are printed on every run.
ASSUMES the session on the bill tab's own summary is the session of every other tab. BREAKS IF another job moves its tab to the new
session first; the copy made ahead of time by hand still holds the old one. Noticed by: the archive has two copies of that tab.

  python3 session_copy.py save        copy now (STATE=PA; needs GCP_CREDENTIALS and the state's sheet id)
  python3 session_copy.py check       read every copy back and compare it with its name; writes nothing
  python3 session_copy.py history     Google's saved versions of the state's sheet; with REVISION=<id>, what that one holds
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import sys
import zlib
from typing import Any, Dict, List, Optional, Sequence, Tuple

import session_gate
import sheet_replace

_ROOT = os.path.dirname(os.path.abspath(__file__))
ARCHIVE_ID = "1AA-dCUDAPvq59Hv01DqteEquBJ1kkqI0QR5ECd10QeA"   # "VA · Archive": the archive workbook, its own 10M cells
# Tabs that are logs of our own jobs, kept across sessions by the jobs that write them; they hold no session's bills.
LOGS = frozenset({"Metrics_History", "Guard_Status", "Incident_Log", "Shape_History", "Check_Results", "Tick_Gate", "Bug_Logs",
                  "Forecast_Log", "Forecast_Log_Trial", "Forecast_Score", "Forecast_Score_Trial"})
HELD = "session_not_saved"
UNKNOWN = "unknown"   # the label when the bill tab holds bills and its own summary no longer says which session they are
PRINT_LEN = 12
_COPY_NAME = re.compile(r"^[A-Z]{2} \S+ .+ \d{8} (?P<print>[0-9a-f]{%d})$" % PRINT_LEN)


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
    """A short fingerprint of the session's data, to tell whether a tab is already saved. The summary cells in the first row are left
    out: a refused run stamps itself there, and counting that as a change would copy the whole tab again on every retry until the archive is full. (The copy itself
    has the summary, and `difference` proves every cell of it.)"""
    rows = tidy(grid)
    if rows:
        rows = tidy([["" if _own_note(c) else c for c in rows[0]]] + rows[1:])
    return hashlib.sha256(json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()[:PRINT_LEN]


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


def _capacity():
    d = os.path.join(_ROOT, "tools", "session_archive")
    if d not in sys.path:
        sys.path.insert(0, d)
    import capacity
    return capacity


def _google_errors() -> tuple:
    """What Google Sheets or the network can raise (requests' errors are OSErrors). Anything else is a fault of ours: it stops the job."""
    import gspread
    return (gspread.exceptions.GSpreadException, OSError)


def _new_locked_tab(archive, name: str, grid: List[List[Any]]) -> None:
    """An empty tab with its lock, in ONE request (Google does all of a batch or none), so no copy is ever without its lock."""
    ident = zlib.crc32(name.encode("utf-8")) & 0x7FFFFFFF
    archive.batch_update({"requests": [
        {"addSheet": {"properties": {"sheetId": ident, "title": name, "gridProperties": {
            "rowCount": max(1, len(grid)), "columnCount": max([1] + [len(r) for r in grid])}}}},
        {"addProtectedRange": {"protectedRange": {"range": {"sheetId": ident}, "warningOnly": False,
                                                  "description": "A finished session, saved by session_copy.py. Do not edit."}}}]})


def save(sheet, state: str, session: str, now: datetime.datetime, skip: Sequence[str] = ()) -> List[str]:
    """Copy and prove every tab of `sheet` that holds `session`. Returns one line per tab; raises NotSaved (or Google's own error)
    when any tab is not safely saved. Safe to run any number of times."""
    if session != UNKNOWN and session_gate.opens(state, session) is None:
        raise NotSaved(f"{session!r} is not a session of {state}")
    tabs = [w for w in sheet.worksheets() if w.title not in LOGS and w.title not in skip]
    if not tabs:
        raise NotSaved(f"{state}'s sheet has no tab to save")
    archive, cap = book_of(sheet, ARCHIVE_ID), _capacity()
    there = {w.title: w for w in archive.worksheets()}
    used = cap.workbook_cells((w.row_count, w.col_count) for w in there.values())
    out = []
    for ws in tabs:
        grid = read(ws)
        base, want = f"{state} {session} {ws.title} ", fingerprint(grid)
        old = [t for t in there if t.startswith(base) and re.fullmatch(r"\d{8} [0-9a-f]{%d}" % PRINT_LEN, t[len(base):])]
        name = next((t for t in old if t.endswith(want)), "")
        if name and fingerprint(read(there[name])) == want:
            out.append(f"{ws.title}: already saved as '{name}'")
            continue
        if not name:
            name, size = f"{base}{now:%Y%m%d} {want}", cap.cells(max(1, len(grid)), max([1] + [len(r) for r in grid]))
            if not cap.fits(used, size):
                raise NotSaved(f"no room in the archive workbook for {ws.title}: {cap.describe(used, size)}")
            used += size
            _new_locked_tab(archive, name, grid)
        copy = archive.worksheet(name)
        sheet_replace.replace_tab(copy, grid)
        problem = difference(grid, read(copy))
        if problem:
            raise NotSaved(f"the copy of {ws.title} does not match the original ({problem})")
        out.append(f"{ws.title}: saved as '{name}', {len(grid)} rows, every cell matches"
                   + (" (changed since an earlier copy, which is kept)" if len(old) > (name in old) else "")
                   + ("; IT HOLDS NO ROWS under its header" if len(grid) <= 1 else ""))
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
    """Every copy in the archive whose cells don't give the fingerprint in its name."""
    copies = [(w, m["print"]) for w in book_of(sheet, ARCHIVE_ID).worksheets() for m in [_COPY_NAME.match(w.title)] if m]
    bad = [f"'{w.title}' does not hold what its name says" for w, want in copies if fingerprint(read(w)) != want]
    print(f"{len(copies)} saved tab(s), {len(bad)} that don't match their name")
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
