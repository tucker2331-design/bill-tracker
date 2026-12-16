"""Pure checks for tools/session_archive/restore_revision.py (open_anti_patterns #19 restore).

The restore tool must measure an archive copy EXACTLY as the worker's gate does, or a restore could put
back a copy the gate would refuse. Parity is asserted against calendar_worker on the same fixtures."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools", "session_archive"))
import restore_revision as rr  # noqa: E402
import calendar_worker as cw  # noqa: E402

_fails = 0


def ok(cond, label):
    global _fails
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        _fails += 1


# cell_str: the string Sheets shows
ok(rr.cell_str(None) == "", "None -> blank")
ok(rr.cell_str(True) == "TRUE" and rr.cell_str(False) == "FALSE", "bools as Sheets shows them")
ok(rr.cell_str(3) == "3" and rr.cell_str(3.0) == "3", "whole numbers lose the .0")
ok(rr.cell_str(1.5) == "1.5", "fractions kept")
ok(rr.cell_str("HB1 ") == "HB1 ", "strings untouched (no strip)")
try:
    import datetime as _dt
    rr.cell_str(_dt.datetime(2026, 2, 10))
    ok(False, "a date must raise, not be guessed")
except ValueError:
    ok(True, "a date raises (no guessed format)")

# grid_from_rows: rectangular, trailing blank rows dropped
g = rr.grid_from_rows([("a", "b", None), ("1", None), (None, None, None)])
ok(g == [["a", "b", ""], ["1", "", ""]], "grid is rectangular, trailing blank row dropped")

# measure == the worker's gate rule, on the same fixture
H = ["Date", "Outcome", "LegEventRoute", "RefidClass", "ScheduleClass", "Source"]
U = ["d", "Reported", "", "", "", "API"]            # no structural signal -> unconfirmed
M = ["d", "Reported", "meeting", "", "", "API"]     # routed meeting
S = ["d", "x", "", "", "", "SYSTEM"]                # skipped
B = ["d", "", "", "", "", ""]                       # all five blank -> padding
grid = [H, U, M, M, S, B, U]
want = cw._unconfirmed_from_columns([[r[H.index(c)] for r in grid[1:]] for c in rr.QUALITY_COLS])
ok(rr.measure(grid) == want, f"measure matches the worker's gate rule ({rr.measure(grid)} == {want})")
ok(rr.measure([["Date", "Outcome"]]) is None, "a missing quality column is not measurable")
ok(rr.measure([]) is None, "an empty grid is not measurable")
ok(rr.measure([H, ["d", "Reported"]]) == cw._unconfirmed_from_columns(
    [["Reported"], [], [], [], []]), "a short row is padded the same way the worker pads")

# better_or_equal == the worker's decision
for new_q, old_q in [((5, 38123), (5419, 38123)), ((5419, 38123), (5, 38123)), ((5, 37000), (5, 38123)),
                     ((12, 50000), (10, 37000)), ((12, 40000), (10, 37000)), (None, (5, 10)), ((5, 10), None)]:
    ok(rr.better_or_equal(new_q, old_q) == cw._archive_replace_decision(new_q, old_q)[0],
       f"better_or_equal{new_q, old_q} matches the worker")

# free_name never collides
ok(rr.free_name("S", set()) == "S", "free name when free")
ok(rr.free_name("S", {"S", "S_2"}) == "S_3", "free name skips taken suffixes")

# _revisions follows nextPageToken to the end (Codex #296)
class _Resp:
    status_code = 200

    def __init__(self, body):
        self._b = body

    def json(self):
        return self._b


class _Sess:
    def __init__(self):
        self.tokens = []

    def get(self, url, params=None, timeout=None):
        self.tokens.append(params.get("pageToken"))
        ok("nextPageToken" in params["fields"], "the field mask asks for nextPageToken")
        if not params.get("pageToken"):
            return _Resp({"revisions": [{"id": "1"}], "nextPageToken": "t2"})
        return _Resp({"revisions": [{"id": "2"}]})


_s = _Sess()
ok([r["id"] for r in rr._revisions(_s)] == ["1", "2"] and _s.tokens == [None, "t2"],
   "every page of the version history is read")

if _fails:
    print(f"{_fails} archive-restore check(s) FAILED")
    sys.exit(1)
print("ALL archive-restore checks passed")
