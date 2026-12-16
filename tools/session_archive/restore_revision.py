#!/usr/bin/env python3
"""Restore an archive tab from the archive workbook's own Google version history (open_anti_patterns #19).

Why it exists: on 2026-12-15 the rollover replaced the good `Session_20261` (Dec 9: 5 unconfirmed rows) with a
mid-refill copy (5,419). The gate (#295) stops a repeat; this tool puts the good copy back without a person
clicking through Version history. Sheets cannot read old versions; the Drive API can (revision exportLinks).

Modes (env MODE):
  probe    READ-ONLY. Lists the workbook's saved versions and, for each, measures its `Session_<code>` tab:
           rows and unconfirmed rows by the gate's rule. Also measures the current tab. Writes nothing.
  restore  Needs REVISION and CONFIRM=restore. Writes that version's tab as a NEW tab `Session_<code>_rev<id>`,
           re-reads it to confirm every cell landed, then applies the gate's rule against the current tab:
           if the restored copy is as good or better, the current tab is RENAMED to `Session_<code>_<YYYYMMDD>`
           (kept, not deleted) and the restored tab takes the canonical name. Otherwise nothing is renamed.
           NOTHING IS EVER DELETED — the owner deletes the copy they do not want.

Auth: the same service account as archive.py, with drive.readonly added (revisions + export). If the GCP
project has the Drive API off, probe fails loudly with Google's own message naming the switch.
"""
import io
import json
import os
import re
import sys
import zipfile
from datetime import datetime, timezone

import gspread
from google.auth.transport.requests import AuthorizedSession
from google.oauth2.service_account import Credentials

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from structural_router import classify_action  # noqa: E402  (the gate's own rule)
import capacity  # noqa: E402

ARCHIVE_ID = "1AA-dCUDAPvq59Hv01DqteEquBJ1kkqI0QR5ECd10QeA"   # VA · Archive (same as archive.py)
SCOPES = ["https://www.googleapis.com/auth/spreadsheets", "https://www.googleapis.com/auth/drive.readonly"]
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
QUALITY_COLS = ("Outcome", "LegEventRoute", "RefidClass", "ScheduleClass", "Source")
WRITE_CHUNK_ROWS = 5000


# ---------------------------------------------------------------- pure (tested in test_archive_restore.py)
def cell_str(v):
    """An xlsx cell value as the string Sheets shows for it. The worker writes RAW, so nearly every cell is
    already a string; numbers come back as int/float and booleans as bool. A date/time cannot be rendered
    faithfully, so it raises — the caller reports it instead of writing a guessed format."""
    if v is None:
        return ""
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        return str(int(v)) if v.is_integer() else repr(v)
    if isinstance(v, str):
        return v
    raise ValueError(f"cell of type {type(v).__name__} ({v!r}) has no faithful string form")


def grid_from_rows(rows):
    """xlsx rows (tuples) -> a rectangular list of string rows, trailing all-blank rows dropped."""
    out = [[cell_str(v) for v in r] for r in rows]
    while out and not any(out[-1]):
        out.pop()
    width = max((len(r) for r in out), default=0)
    return [r + [""] * (width - len(r)) for r in out]


def measure(grid):
    """(unconfirmed, rows) of a grid whose first row is the header, by calendar_worker's archive gate rule
    (_unconfirmed_from_columns: SYSTEM rows and all-blank rows skipped; classify_action). None if a quality
    column is missing. Parity with the worker is asserted in the test."""
    if not grid:
        return None
    header = grid[0]
    if any(c not in header for c in QUALITY_COLS):
        return None
    idx = [header.index(c) for c in QUALITY_COLS]
    unconfirmed = rows = 0
    for row in grid[1:]:
        o, r, rc, sc, src = (row[i] if i < len(row) else "" for i in idx)
        if str(src).strip().upper() == "SYSTEM" or not any(str(v).strip() for v in (o, r, rc, sc, src)):
            continue
        rows += 1
        if classify_action(o, r, rc, sc) == "unconfirmed":
            unconfirmed += 1
    return unconfirmed, rows


def better_or_equal(new_q, old_q):
    """The gate's rule (calendar_worker._archive_replace_decision): may new replace old?"""
    if old_q is None:
        return True
    if new_q is None:
        return False
    nu, nr = new_q
    ou, orows = old_q
    return nr >= orows and nu * orows <= ou * nr


def free_name(base, taken):
    """base, or base_2, base_3 … — the first name not in `taken`."""
    if base not in taken:
        return base
    n = 2
    while f"{base}_{n}" in taken:
        n += 1
    return f"{base}_{n}"


# ---------------------------------------------------------------- I/O
def _creds():
    raw = os.environ.get("GCP_CREDENTIALS")
    if not raw:
        sys.exit("ERROR: GCP_CREDENTIALS not set.")
    return Credentials.from_service_account_info(json.loads(raw), scopes=SCOPES)


def _revisions(session):
    """Every saved version, following nextPageToken to the end (Codex #296: one page is not the history)."""
    out, token = [], None
    while True:
        params = {"fields": "nextPageToken,revisions(id,modifiedTime,exportLinks)", "pageSize": 200}
        if token:
            params["pageToken"] = token
        r = session.get(f"https://www.googleapis.com/drive/v3/files/{ARCHIVE_ID}/revisions",
                        params=params, timeout=60)
        if r.status_code != 200:
            sys.exit(f"ERROR: Drive revisions list failed: HTTP {r.status_code}: {r.text[:600]}")
        body = r.json()
        out.extend(body.get("revisions", []))
        token = body.get("nextPageToken")
        if not token:
            return out


def _tab_grid_at(session, rev, tab):
    """The grid of `tab` in revision `rev`, or (None, reason)."""
    link = (rev.get("exportLinks") or {}).get(XLSX)
    if not link:
        return None, "no xlsx export link for this version"
    r = session.get(link, timeout=300)
    if r.status_code != 200:
        return None, f"export HTTP {r.status_code}: {r.text[:200]}"
    import openpyxl   # lazy: only the workflow installs it
    try:
        wb = openpyxl.load_workbook(io.BytesIO(r.content), read_only=True, data_only=True)
        if tab not in wb.sheetnames:
            return None, f"no '{tab}' tab (tabs: {', '.join(wb.sheetnames)})"
        return grid_from_rows(wb[tab].iter_rows(values_only=True)), f"{len(r.content):,} bytes"
    except (zipfile.BadZipFile, KeyError, ValueError, OSError) as exc:
        # cell_str's "no faithful string form" is a ValueError too; either way this version is reported, not used
        return None, f"unreadable or not renderable ({type(exc).__name__}): {exc}"


def _fmt(q):
    if q is None:
        return "not measurable"
    u, n = q
    return f"{n:,} rows, {u:,} unconfirmed ({(100.0 * u / n) if n else 0:.2f}%)"


def probe(session, book, tab):
    try:
        cur = book.worksheet(tab).get_all_values()
        print(f"CURRENT '{tab}': {_fmt(measure(cur))}")
    except gspread.exceptions.WorksheetNotFound:
        print(f"CURRENT '{tab}': (no such tab)")
    for rev in _revisions(session):
        grid, note = _tab_grid_at(session, rev, tab)
        q = measure(grid) if grid is not None else None
        print(f"version {rev['id']:>4}  saved {rev['modifiedTime']}  → "
              f"{_fmt(q) if grid is not None else 'n/a'}  [{note}]")


def restore(session, book, tab, rev_id):
    rev = next((r for r in _revisions(session) if str(r["id"]) == str(rev_id)), None)
    if rev is None:
        sys.exit(f"ERROR: no version {rev_id} in the archive's history.")
    grid, note = _tab_grid_at(session, rev, tab)
    if grid is None:
        sys.exit(f"ERROR: version {rev_id}: {note}")
    new_q = measure(grid)
    print(f"version {rev_id} ({rev['modifiedTime']}): {_fmt(new_q)}")
    if new_q is None:
        sys.exit("ERROR: that version's tab cannot be measured; refusing to restore it.")
    sheets = book.worksheets()
    taken = {w.title for w in sheets}
    target = free_name(f"{tab}_rev{rev_id}", taken)
    rows, cols = len(grid), len(grid[0])
    used = capacity.workbook_cells((w.row_count, w.col_count) for w in sheets)
    incoming = capacity.cells(rows, cols)
    print(f"📏 {capacity.describe(used, incoming)}")
    if not capacity.fits(used, incoming):
        sys.exit("ERROR: the restored tab does not fit in the archive workbook; wrote nothing.")
    ws = book.add_worksheet(title=target, rows=rows, cols=cols)
    for start in range(0, rows, WRITE_CHUNK_ROWS):
        chunk = grid[start:start + WRITE_CHUNK_ROWS]
        ws.update(values=chunk, range_name=f"A{start + 1}", value_input_option="RAW")
    back = ws.get_all_values()
    back = [r + [""] * (cols - len(r)) for r in back] + [[""] * cols] * (rows - len(back))
    if back != grid:
        diff = sum(1 for a, b in zip(back, grid) if a != b)
        sys.exit(f"ERROR: '{target}' re-read differs from the version on {diff} row(s); left it beside, "
                 f"renamed nothing.")
    print(f"✅ wrote and confirmed '{target}' ({rows:,} x {cols}).")
    try:
        cur_ws = book.worksheet(tab)
        cur_q = measure(cur_ws.get_all_values())
    except gspread.exceptions.WorksheetNotFound:
        cur_ws, cur_q = None, None
    print(f"current '{tab}': {_fmt(cur_q)}")
    if not better_or_equal(new_q, cur_q):
        print(f"KEPT the current '{tab}': the restored copy is not as good. Both are in the workbook.")
        return
    requests = []
    if cur_ws is not None:
        kept = free_name(f"{tab}_{datetime.now(timezone.utc):%Y%m%d}", taken | {target})
        requests.append({"updateSheetProperties": {"properties": {"sheetId": int(cur_ws.id), "title": kept},
                                                   "fields": "title"}})
        print(f"current '{tab}' → '{kept}' (kept, not deleted)")
    requests.append({"updateSheetProperties": {"properties": {"sheetId": int(ws.id), "title": tab},
                                               "fields": "title"}})
    book.batch_update({"requests": requests})
    print(f"✅ '{target}' is now '{tab}'. Delete the kept copy by hand once you have looked at it.")


def main():
    mode = os.environ.get("MODE", "probe").strip()
    code = os.environ.get("SESSION_CODE", "").strip()
    if not re.fullmatch(r"\d{5}", code):
        sys.exit(f"ERROR: SESSION_CODE must be a 5-digit session code, got {code!r}.")
    tab = f"Session_{code}"
    creds = _creds()
    session = AuthorizedSession(creds)
    book = gspread.authorize(creds).open_by_key(ARCHIVE_ID)
    if mode == "probe":
        probe(session, book, tab)
    elif mode == "restore":
        if os.environ.get("CONFIRM", "").strip() != "restore":
            sys.exit("ERROR: restore needs CONFIRM=restore.")
        rev_id = os.environ.get("REVISION", "").strip()
        if not rev_id:
            sys.exit("ERROR: restore needs REVISION (a version id from probe).")
        restore(session, book, tab, rev_id)
    else:
        sys.exit(f"ERROR: unknown MODE {mode!r} (probe | restore).")


if __name__ == "__main__":
    main()
