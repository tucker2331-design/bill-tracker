"""Replace a published tab in ONE values write, so a failed write changes nothing.

Why this exists (2026-12-19, assumptions_audit #179): every bill job replaced its tab by clearing it and then writing
it — two calls. When the second call failed (a 429 that outlasted the retries, a 500, a dropped connection), the tab
sat EMPTY until the next good run, and the site showed no bills. Virginia's bill tab did this every 15 minutes; PA and
CA did it for their bill, calendar and roster tabs. The summaries tab had already been fixed for the same reason
(Codex #240), and Codex found it again on the Legislators tab (PR #314): the lesson lived in one writer, not in the
code every writer shares. This is that shared code, and `.semgrep/house-rules.yml` (`clear-then-write`) fails CI on the
old shape.

How: the new rows are padded with blanks out to the tab's current last row (and, for a whole-sheet replace, out to its
last column), so stale rows below are cleared by the same write. Single cells the caller stamps beside the table (a
completeness payload, a freshness clock) ride in the same batch request. One request lands whole or not at all.
"""
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

# No gspread import at module load: the calendar worker imports this, and its unit tests replace `gspread` with a stub
# module. The two A1 helpers are pure; gspread is imported only where a missing tab must be recognised.
_A1 = re.compile(r"^([A-Z]+)([1-9][0-9]*)$")


def a1_to_rowcol(a1: str) -> Tuple[int, int]:
    """'AA1' (or 'aa1', as Sheets and gspread accept) -> (1, 27). Anything else is an error, never a guess."""
    m = _A1.match(a1.upper())
    if not m:
        raise ValueError(f"not an A1 cell reference: {a1!r}")
    col = 0
    for ch in m.group(1):
        col = col * 26 + ord(ch) - 64
    return int(m.group(2)), col


def rowcol_to_a1(row: int, col: int) -> str:
    """(1, 27) -> 'AA1'."""
    letters = ""
    while col:
        col, rem = divmod(col - 1, 26)
        letters = chr(65 + rem) + letters
    return f"{letters}{row}"


def _grid(rows: Sequence[Sequence[Any]], nrows: int, width: int) -> List[List[Any]]:
    out = [list(r)[:width] + [""] * max(0, width - len(r)) for r in rows]
    out += [[""] * width for _ in range(max(0, nrows - len(out)))]
    return out


def replace_tab(ws, rows: Sequence[Sequence[Any]], width: Optional[int] = None,
                cells: Optional[Dict[str, Any]] = None, value_input_option: str = "RAW") -> int:
    """Replace columns A..`width` of every row of `ws` with `rows`, plus any `cells` ({"AA1": value}), in one request.

    width=None replaces EVERY column (what `ws.clear()` + write did); a number keeps the columns to its right (what a
    `batch_clear(["A1:W…"])` + write did). A row longer than `width` is an error, never silently cut. Grows the sheet
    when it is too small, never shrinks it. Returns the number of rows written (padding included)."""
    cells = dict(cells or {})
    longest = max((len(r) for r in rows), default=0)
    if width is not None and longest > width:
        raise ValueError(f"replace_tab: a row has {longest} cells but the block is {width} wide")
    spots = {a1: a1_to_rowcol(a1) for a1 in cells}
    need_rows = max([len(rows)] + [r for r, _ in spots.values()])
    need_cols = max([width or longest or 1] + [c for _, c in spots.values()])
    if ws.row_count < need_rows or ws.col_count < need_cols:
        ws.resize(rows=max(ws.row_count, need_rows), cols=max(ws.col_count, need_cols))
    w = ws.col_count if width is None else width
    grid = _grid(rows, ws.row_count, w)
    data = [{"range": f"A1:{rowcol_to_a1(len(grid), w)}", "values": grid}]
    for a1, (r, c) in spots.items():
        if c <= w:
            grid[r - 1][c - 1] = cells[a1]          # inside the block: part of the same rectangle
        else:
            data.append({"range": a1, "values": [[cells[a1]]]})
    ws.batch_update(data, value_input_option=value_input_option)
    return len(grid)


def replace_or_create(sheet, title: str, rows: Sequence[Sequence[Any]], width: Optional[int] = None,
                      cells: Optional[Dict[str, Any]] = None, value_input_option: str = "RAW", spare_rows: int = 20):
    """`replace_tab` on the named tab, creating it (sized to fit, with `spare_rows`) when it does not exist yet."""
    import gspread
    try:
        ws = sheet.worksheet(title)
    except gspread.exceptions.WorksheetNotFound:
        cols = max([width or 0] + [len(r) for r in rows] + [a1_to_rowcol(a)[1] for a in (cells or {})] + [1])
        ws = sheet.add_worksheet(title=title, rows=len(rows) + spare_rows, cols=cols)
    replace_tab(ws, rows, width, cells, value_input_option)
    return ws
