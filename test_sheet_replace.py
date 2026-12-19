"""sheet_replace: a tab is replaced in ONE request, so a failed write leaves the last good tab whole (audit #179).

The fake worksheet below is a grid with no clear method at all: a writer that still clears first fails here.
Run: python3 test_sheet_replace.py
"""
import gspread

import sheet_replace as S
from sheet_replace import a1_to_rowcol

_n = 0


def ok(cond, msg):
    global _n
    assert cond, msg
    _n += 1


class WS:
    def __init__(self, values, rows=10, cols=6):
        self.values = [list(r) + [""] * (cols - len(r)) for r in values]
        self.values += [[""] * cols for _ in range(rows - len(self.values))]
        self.row_count, self.col_count, self.calls, self.fail = rows, cols, 0, False

    def resize(self, rows, cols):
        for r in self.values:
            r += [""] * (cols - len(r))
        self.values += [[""] * cols for _ in range(rows - len(self.values))]
        self.row_count, self.col_count = rows, cols

    def batch_update(self, data, value_input_option="RAW"):
        if self.fail:
            raise gspread.exceptions.GSpreadException("500")
        self.calls += 1
        self.vio = value_input_option
        for d in data:
            start = d["range"].split(":")[0]
            r0, c0 = a1_to_rowcol(start)
            if ":" in d["range"]:
                r1, c1 = a1_to_rowcol(d["range"].split(":")[1])
                assert len(d["values"]) == r1 - r0 + 1 and all(len(v) == c1 - c0 + 1 for v in d["values"]), \
                    f"range {d['range']} does not match its values"
            for i, row in enumerate(d["values"]):
                for j, v in enumerate(row):
                    self.values[r0 - 1 + i][c0 - 1 + j] = v

    def live(self, width=None):
        rows = [r[:width] if width else r for r in self.values]
        while rows and not any(c != "" for c in rows[-1]):
            rows.pop()
        return [[c for c in r] for r in rows]


old = [["H1", "H2", "", "", "", "keep"], ["a", "b", "", "", "", "keep"], ["c", "d"], ["e", "f"]]
new = [["H1", "H2"], ["x", "y"]]

# a block replace keeps the columns to its right (what batch_clear("A1:B…") + write did)
ws = WS(old)
S.replace_tab(ws, new, width=2)
ok(ws.calls == 1, "one request")
ok(ws.live(2) == [["H1", "H2"], ["x", "y"]], f"the shorter table clears the stale rows below: {ws.live(2)}")
ok(ws.values[0][5] == "keep" and ws.values[1][5] == "keep", "columns right of the block are untouched")

# a whole-sheet replace clears every column (what ws.clear() + write did), and places stamped cells in the grid
ws = WS(old)
S.replace_tab(ws, new, cells={"F1": "clock", "E3": "{}"})
ok(ws.calls == 1, "one request, cells included")
ok(ws.values[1][5] == "" and ws.values[0][5] == "clock" and ws.values[2][4] == "{}", f"whole sheet replaced: {ws.values[:3]}")

# a cell to the right of a block rides in the same request as its own range
ws = WS(old)
S.replace_tab(ws, new, width=2, cells={"F1": "clock"})
ok(ws.calls == 1 and ws.values[0][5] == "clock" and ws.values[1][5] == "keep", "cell beside the block, same request")

# a failed write changes nothing
ws = WS(old)
before = [list(r) for r in ws.values]
ws.fail = True
try:
    S.replace_tab(ws, new, width=2)
    ok(False, "a failed write must raise")
except gspread.exceptions.GSpreadException:
    ok(ws.values == before, "a failed write leaves the previous tab whole")

# the sheet grows when the table or a cell is past its edge, never shrinks
ws = WS(old, rows=3, cols=2)
S.replace_tab(ws, [["h"]] + [[str(i)] for i in range(7)], width=1, cells={"AA1": "z"})
ok(ws.row_count == 8 and ws.col_count == 27 and ws.values[7][0] == "6" and ws.values[0][26] == "z", "grows to fit")
ws = WS(old, rows=50)
S.replace_tab(ws, new, width=2)
ok(ws.row_count == 50, "never shrinks")

# a row wider than the block is an error, never cut silently
try:
    S.replace_tab(WS(old), [["a", "b", "c"]], width=2)
    ok(False, "a too-wide row must raise")
except ValueError:
    ok(True, "too-wide row refused")

# the value input option passes through (RAW by default, like gspread's own default)
ws = WS(old)
S.replace_tab(ws, new, width=2)
ok(ws.vio == "RAW", "RAW by default")
S.replace_tab(ws, new, width=2, value_input_option="USER_ENTERED")
ok(ws.vio == "USER_ENTERED", "option passed through")


class Sheet:
    def __init__(self):
        self.tabs = {}

    def worksheet(self, name):
        if name not in self.tabs:
            raise gspread.exceptions.WorksheetNotFound(name)
        return self.tabs[name]

    def add_worksheet(self, title, rows, cols):
        self.tabs[title] = WS([], rows=rows, cols=cols)
        return self.tabs[title]


sh = Sheet()
w = S.replace_or_create(sh, "T", new, width=2, cells={"AA1": "c"})
ok(w.live(2) == new and w.values[0][26] == "c" and w.row_count == 22, f"created to fit: {w.row_count} rows")

# the pure A1 helpers agree with gspread's own
from gspread.utils import a1_to_rowcol as g_a1, rowcol_to_a1 as g_rc
ok(S.a1_to_rowcol("aa1") == g_a1("aa1") == (1, 27), "lowercase accepted, as gspread does (Gemini, PR #316)")
for a in ("A1", "Z1", "AA1", "AZ9", "BA10", "ZZ100", "AAA3"):
    ok(S.a1_to_rowcol(a) == g_a1(a) and S.rowcol_to_a1(*g_a1(a)) == g_rc(*g_a1(a)) == a, f"A1 helper {a}")
try:
    S.a1_to_rowcol("A0")
    ok(False, "A0 must be refused")
except ValueError:
    ok(True, "A0 refused")

print(f"sheet_replace: {_n} checks passed")
