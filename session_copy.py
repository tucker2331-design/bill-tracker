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
THE PAGES' COPY. The sites read only their own state's sheet, so the bill list is also kept there, whole, as "Bill_Tracker <session>":
that is where an old star or link finds its bill. Same proof, same refusal. It is never replaced by a list that lacks one of its bills.
ASSUMES the session on the bill tab's own summary is the session of every other tab. BREAKS IF another job moves its tab to the new
session first; the copy made ahead of time by hand still holds the old one. Noticed by: the archive has two copies of that tab.

  python3 session_copy.py save        copy now (STATE=PA; needs GCP_CREDENTIALS and the state's sheet id)
  python3 session_copy.py check       read every copy back and compare it with its name; writes nothing
  python3 session_copy.py history     Google's saved versions of the state's sheet; with REVISION=<id>, what that one holds
  python3 session_copy.py recover     save the finished session that version REVISION=<id> of the state's sheet holds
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
SITE_TAB = "Bill_Tracker"   # the bill list the sites read. New York's has another name: it has no site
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


def _put(book, there: Dict[str, Any], name: str, grid: List[List[Any]]) -> None:
    """`grid` on the tab `name` of `book`, made and locked if it is not there yet, then read back and compared."""
    if name not in there:
        cap = _capacity()
        used = cap.workbook_cells((w.row_count, w.col_count) for w in book.worksheets())
        size = cap.cells(max(1, len(grid)), max([1] + [len(r) for r in grid]))
        if not cap.fits(used, size):
            raise NotSaved(f"no room for '{name}': {cap.describe(used, size)}")
        _new_locked_tab(book, name, grid)
    copy = book.worksheet(name)
    sheet_replace.replace_tab(copy, grid)
    problem = difference(grid, read(copy))
    if problem:
        raise NotSaved(f"'{name}' does not match the original ({problem})")


def _bills(grid: List[List[Any]]) -> set:
    return {str(r[0]).strip() for r in grid[1:] if r and str(r[0]).strip()}


def _pages_copy(sheet, session: str, grid: List[List[Any]], proved: set) -> str:
    """Keep the bill list where the state's site can read it. `proved`: the fingerprints the archive holds for this list. A pages' copy
    with one of those is whole, so it is not given up for a list that lacks one of its bills; any other is written again."""
    name = f"{SITE_TAB} {session}"
    there = {w.title: w for w in sheet.worksheets()}
    if name in there:
        have = read(there[name])
        if fingerprint(have) == fingerprint(grid):
            return f"'{name}' for the pages: already there"
        gone = _bills(have) - _bills(grid)
        if gone and fingerprint(have) in proved:
            return f"'{name}' for the pages: kept as it is, it has {len(gone)} bill(s) this list lacks"
    _put(sheet, there, name, grid)
    return f"'{name}' for the pages: {len(grid)} rows, every cell matches"


def _is_pages_copy(state: str, title: str) -> bool:
    return title.startswith(SITE_TAB + " ") and session_gate.opens(state, title[len(SITE_TAB) + 1:]) is not None


def save(sheet, state: str, session: str, now: datetime.datetime, skip: Sequence[str] = (),
         grids: Optional[Dict[str, List[List[Any]]]] = None) -> List[str]:
    """Copy and prove every tab of `sheet` that holds `session` (or `grids`, tabs read from an older version of it). Returns a line for
    each copy; raises NotSaved (or Google's own error) when any tab is not safely saved. Safe to run any number of times."""
    if session != UNKNOWN and session_gate.opens(state, session) is None:
        raise NotSaved(f"{session!r} is not a session of {state}")
    live = {} if grids is not None else {w.title: w for w in sheet.worksheets()}
    tabs = [t for t in (live if grids is None else grids) if t not in LOGS and t not in skip and not _is_pages_copy(state, t)]
    if not tabs:
        raise NotSaved(f"{state}'s sheet has no tab to save")
    archive = book_of(sheet, ARCHIVE_ID)
    there = {w.title: w for w in archive.worksheets()}
    out = []
    for title in tabs:
        grid = read(live[title]) if grids is None else tidy(grids[title])
        base, want = f"{state} {session} {title} ", fingerprint(grid)
        old = [t for t in there if t.startswith(base) and re.fullmatch(r"\d{8} [0-9a-f]{%d}" % PRINT_LEN, t[len(base):])]
        name = next((t for t in old if t.endswith(want)), "")
        if name and fingerprint(read(there[name])) == want:
            out.append(f"{title}: already saved as '{name}'")
        else:
            changed = bool(old) and not name
            name = name or f"{base}{now:%Y%m%d} {want}"
            _put(archive, there, name, grid)
            out.append(f"{title}: saved as '{name}', {len(grid)} rows, every cell matches"
                       + (" (changed since an earlier copy, which is kept)" if changed else "")
                       + ("; IT HOLDS NO ROWS under its header" if len(grid) <= 1 else ""))
        if title == SITE_TAB and session != UNKNOWN:
            out.append(_pages_copy(sheet, session, grid, {t[-PRINT_LEN:] for t in old} | {want}))
    return out


def _committees(grid: Sequence[Sequence[Any]]) -> set:
    """(chamber, committee) of every row of a committee list."""
    if not grid or "Committee" not in grid[0] or "Chamber" not in grid[0]:
        return set()
    ch, co = list(grid[0]).index("Chamber"), list(grid[0]).index("Committee")
    return {(str(r[ch]), str(r[co])) for r in grid[1:] if len(r) > max(ch, co) and str(r[co]).strip()}


def keep_members(sheet, state: str, tab: str, new: Sequence[Sequence[Any]], session: Any) -> str:
    """Called just before the committee list `tab` is replaced by `new`: when a committee on it would be left with nobody, the list is
    saved first, so a wrong answer can be undone (Pennsylvania's feed emptied it on 2026-12-02 and no copy was left, assumptions_audit
    #178). `session`: whose members the saved list holds. It decides nothing about the list itself (shape_watch judges that): the caller
    goes on either way. Returns "" or why it could not be saved, which the caller must make fail the run."""
    import gspread
    try:
        old = read(sheet.worksheet(tab))
        gone = _committees(old) - _committees(new)
        if not gone:
            return ""
        code = str(session or "")
        for line in save(sheet, state, code if session_gate.opens(state, code) else UNKNOWN, datetime.datetime.now(datetime.timezone.utc), (), {tab: old}):
            print(f"::warning::{state} {tab}: {len(gone)} committee(s) are not on the new list, so the old one was saved first. {line}")
        return ""
    except gspread.exceptions.WorksheetNotFound:   # the first list this state ever had
        return ""
    except (NotSaved, ValueError, *_google_errors()) as e:
        print(f"::error::DATA_ANOMALY {state} {tab}: the old list was replaced without a copy ({type(e).__name__}: {e})")
        return f"{type(e).__name__}: {e}"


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


def _versions(web, sid: str) -> List[Dict[str, Any]]:
    """Google's own saved versions of a sheet (read-only)."""
    revs, token = [], None
    while True:
        r = web.get(f"https://www.googleapis.com/drive/v3/files/{sid}/revisions", timeout=60, params={
            "fields": "nextPageToken,revisions(id,modifiedTime,exportLinks)", "pageSize": 200, **({"pageToken": token} if token else {})})
        if r.status_code != 200:
            raise SystemExit(f"::error::Google would not list the versions: HTTP {r.status_code}: {r.text[:300]}")
        body = r.json()
        revs, token = revs + body.get("revisions", []), body.get("nextPageToken")
        if not token:
            return revs


def _version(web, sid: str, revision: str) -> Dict[str, List[List[Any]]]:
    """Every tab one saved version holds."""
    # Asked for by its id: Google groups versions afresh on every listing, so one seen a minute ago may be missing from the next.
    r = web.get(f"https://www.googleapis.com/drive/v3/files/{sid}/revisions/{revision}", timeout=60, params={"fields": "id,modifiedTime,exportLinks"})
    link = (r.json().get("exportLinks") or {}).get(XLSX) if r.status_code == 200 else None
    if link:
        r = web.get(link, timeout=300)
    if not link or r.status_code != 200:
        raise SystemExit(f"::error::version {revision} can't be opened (HTTP {r.status_code}: {r.text[:300]})")
    import io
    import openpyxl
    book = openpyxl.load_workbook(io.BytesIO(r.content), read_only=True, data_only=True)
    return {name: tidy(book[name].iter_rows(values_only=True)) for name in book.sheetnames}


XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
XLSX_CELL = 32767   # the longest text an xlsx cell can hold; Google's own cells hold 50,000


def exact(grid: List[List[Any]]) -> List[List[Any]]:
    """The tab as the job wrote it, or a refusal: a date or a text cut at the file's limit can't be given back faithfully."""
    for i, row in enumerate(grid, 1):
        for c in row:
            if not (c is None or isinstance(c, (str, int, float))) or isinstance(c, str) and len(c) >= XLSX_CELL:
                raise NotSaved(f"row {i} holds a cell the old version can't give back exactly ({type(c).__name__}, {len(str(c))} long)")
    return [["" if c is None else int(c) if isinstance(c, float) and c.is_integer() else c for c in row] for row in grid]


def session_in(grid: List[List[Any]], key: str) -> str:
    """The session a bill tab's own summary names, "" when it names none or can't be read. "" is no session: every caller refuses it."""
    note = next((c for c in (grid[0] if grid else []) if _own_note(c)), "{}")
    try:
        return str(json.loads(note).get(key) or "")
    except ValueError as e:
        print(f"::warning::the bill tab's summary can't be read ({e})")
        return ""


def _history(web, sid: str, revision: str, key: str) -> None:
    if not revision:
        revs = _versions(web, sid)
        print("\n".join([f"version {v['id']}  {v['modifiedTime']}" for v in revs] + [f"{len(revs)} saved version(s)"]))
        return
    for name, grid in _version(web, sid, revision).items():
        code = session_in(grid, key)
        print(f"  {name}: {len(grid)} rows{', session ' + code if code else ''}")


def main(argv: List[str]) -> int:
    mode, state = (argv[1] if len(argv) > 1 else ""), os.environ.get("STATE", "").strip().upper()
    raw = os.environ.get("GCP_CREDENTIALS")
    revision = os.environ.get("REVISION", "").strip()
    if mode not in ("save", "check", "history", "recover") or state not in session_gate.RULES or not raw or (mode == "recover" and not revision):
        print("::error::needs a mode (save, check, history, or recover with a REVISION), STATE and GCP_CREDENTIALS")
        return 1
    from google.oauth2.service_account import Credentials
    import sheets_retry
    creds = Credentials.from_service_account_info(json.loads(raw), scopes=[
        "https://www.googleapis.com/auth/spreadsheets", *(["https://www.googleapis.com/auth/drive.readonly"] if mode in ("history", "recover") else [])])
    sid, tab, cell, key = _where(state)
    web = None
    if mode in ("history", "recover"):
        from google.auth.transport.requests import AuthorizedSession
        web = AuthorizedSession(creds)
    if mode == "history":
        _history(web, sid, revision, key)
        return 0
    sheet = sheets_retry.authorize(creds).open_by_key(sid)
    if mode == "check":
        bad = check(sheet)
        for b in bad:
            print(f"::error::{b}")
        return 1 if bad else 0
    grids = None
    if mode == "recover":
        grids = _version(web, sid, revision)
        session = session_in(grids.get(tab, []), key)
        today = datetime.datetime.now(datetime.timezone.utc).date()
        if session == session_in(read(sheet.worksheet(tab)), key) or not session_gate.begun(state, session, today):
            print(f"::error::version {revision} holds {session or 'no session'}: only a finished session is recovered")
            return 1
    else:
        session = session_in([[sheet.worksheet(tab).acell(cell).value or ""]], key)   # none named: `save` refuses
    skip: Sequence[str] = ()
    if state != "NY":   # New York is kept apart until it is proven shared (docs/ny/project_standards.md); it has no settings here
        from states import get_state
        skip = get_state(state).session_copy_skip
    if grids is not None:
        grids = {t: exact(g) for t, g in grids.items() if t not in LOGS and t not in skip}
    print(f"{state} {'version ' + revision if grids is not None else 'now'} holds session {session}. Not copied: {', '.join(sorted(LOGS | set(skip)))}")
    for line in save(sheet, state, session, datetime.datetime.now(datetime.timezone.utc), skip, grids):
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
