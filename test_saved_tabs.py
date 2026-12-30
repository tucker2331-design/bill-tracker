#!/usr/bin/env python3
"""tools/session_archive/saved_tabs.py: a saved tab that changes, shrinks or disappears is noticed, and comes back only from a copy that proves itself.
Every fault is planted here."""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "tools", "session_archive"))
import practice as P  # noqa: E402
import saved_tabs as S  # noqa: E402

C, DAY, n = S.C, "2027-01-02", 0


def ok(cond, what):
    global n
    n += 1
    if not cond:
        raise AssertionError(what)


def refuses(f, what, kind=(C.NotSaved, S.Unlisted)):
    try:
        f()
    except kind as e:
        return ok(True, what) or str(e)
    raise AssertionError(what)


def bills(session, many, note="x"):
    return [["Bill", "Title"] + [""] * 24 + [json.dumps({"session_code": session, "note": note})]] + [[f"HB{i}", f"title {i}"] for i in range(many)]


FULL, ROSTER, CAL = bills("20261", 40), [["Chamber", "Committee", "Member"], ["H", "Rules", "A"], ["S", "Rules", "B"]], [["Date", "Bill"], ["2026-01-14", "HB1"], ["2026-01-15", "HB2"]]
BILLS, ROSTERS, SESSION = f"VA 20261 Bill_Tracker 20261230 {C.fingerprint(FULL)}", f"VA 20261 Committee_Roster 20261230 {C.fingerprint(ROSTER)}", "Session_20261"


def world():
    """(archive, ops with its list, Virginia's sheet)"""
    archive, ops = P.Book({BILLS: FULL, ROSTERS: ROSTER, SESSION: CAL}), P.Book({})
    S.write_list(ops, {w.title: (S.exactly(C.read(w)), len(C.read(w)), DAY) for w in archive.worksheets()})
    return archive, ops, P.Book({"Bill_Tracker 20261": FULL, "Bill_Tracker": bills("20271", 5)})


def look(archive, ops, va, pause=lambda _s: None):
    return S.look(archive, ops, {"VA": va}.get, DAY, pause)


# ── the watch ──
a, o, va = world()
ok(look(a, o, va) == ([], {}), "whole tabs are quiet")
for tab in (BILLS, ROSTERS, SESSION):
    a, o, va = world()
    a.drop(tab)
    got = look(a, o, va)[0]
    ok(len(got) == 1 and f"'{tab}' is gone" in got[0], f"a lost tab rings: {got}")
    a, o, va = world()
    a.worksheet(tab).grid.pop()
    got = look(a, o, va)[0]
    ok(len(got) == 1 and "shrank from" in got[0], f"a shorter tab rings: {got}")
    a, o, va = world()
    a.worksheet(tab).grid[1][1] = "edited"
    got = look(a, o, va)[0]
    ok(len(got) == 1 and "changed" in got[0], f"one edited cell rings: {got}")
    a, o, va = world()
    a.worksheet(tab).grid = []
    ok(len(look(a, o, va)[0]) == 1, "an emptied tab rings")
a, o, va = world()
a.worksheet(BILLS).grid[0][26] = json.dumps({"session_code": "20261", "note": "y"})
ok("changed" in look(a, o, va)[0][0], "a change in the job's own summary cell rings too, which the name can't tell")
a, o, va = world()
va.drop("Bill_Tracker 20261")
ok("which its pages read, is gone" in look(a, o, va)[0][0], "a site's own copy that is gone rings")
a, o, va = world()
va.worksheet("Bill_Tracker 20261").grid.pop()
ok("no longer matches" in look(a, o, va)[0][0], "a site's own copy that changed rings")
a, o, va = world()
va.worksheet("Bill_Tracker 20261").grid[0][26] = json.dumps({"session_code": "20271"})
ok("which session" in look(a, o, va)[0][0], "a site's own copy that names another session rings")
a, o, va = world()
a.drop(BILLS)
va.drop("Bill_Tracker 20261")
ok(len(look(a, o, va)[0]) == 2, "both copies of the bills lost: both ring, because the list remembers the archive's")

a, o, va = world()
for t in a.worksheets():
    t.grid = t.grid[:1]
waits: list = []
ok(len(look(a, o, va, waits.append)[0]) == 3 and len(waits) == 1, "every tab damaged: all told, after one wait, or the job runs out of time before it can say so")

a, o, va = world()
va.drop("Bill_Tracker 20261")
ok(not look(a, o, va, lambda _s: setattr(va.add_worksheet("Bill_Tracker 20261", 5, 5), "grid", FULL))[0], "a site's copy written a moment after the archive's is fine")

# a new copy is added by itself; a half-made one is looked at again, and rings only if it stays that way
a, o, va = world()
late = f"PA 2025_0 Members 20270105 {C.fingerprint(ROSTER)}"
a.add_worksheet(late, 5, 5).grid = ROSTER
wrong, new = look(a, o, va)
ok(not wrong and list(new) == [late], "a copy made since yesterday is new, not wrong")
a.worksheet(late).grid = ROSTER[:2]
ok(look(a, o, va)[0] and not look(a, o, va)[1], "a half-made copy rings and is not put on the list")
ok(not look(a, o, va, lambda _s: setattr(a.worksheet(late), "grid", ROSTER))[0], "a copy finished between the two looks is fine")

# the list itself
a, o, va = world()
o.drop(S.LIST)
ok("gone" in refuses(lambda: look(a, o, va), "no list: never a quiet day"), "says so")
for row, bad in ((0, ["Tab"]), (2, [SESSION, "not a print", 3, DAY]), (2, [SESSION])):
    a, o, va = world()
    o.worksheet(S.LIST).grid[row] = bad
    refuses(lambda: look(a, o, va), f"a damaged list is refused: {bad}")

# ── the way back ──
OLD = ("Google's version of 2026-12-30", {SESSION: [[None if c == "" else c for c in r] for r in CAL], ROSTERS[:31]: ROSTER, BILLS[:31]: FULL[:20]})      # as Google's Excel file cuts the names


def versions():
    yield "Google's version of 2026-12-31", {SESSION: CAL[:2]}      # the newest one already holds the damage
    yield OLD


for tab, where in ((BILLS, "own sheet"), (ROSTERS, "2026-12-30"), (SESSION, "2026-12-30")):
    for harm in ("gone", "short"):
        a, o, va = world()
        want = C.read(a.worksheet(tab))
        if harm == "gone":
            a.drop(tab)
        else:
            a.worksheet(tab).grid.pop()
        said = S.mend(a, o, {"VA": va}.get, versions, tab, DAY)
        ok(where in said and C.read(a.worksheet(tab)) == want and look(a, o, va) == ([], {}), f"{tab} {harm}: back, and quiet again: {said}")
a, o, va = world()
ok("nothing to do" in S.mend(a, o, {"VA": va}.get, versions, BILLS, DAY), "a whole tab is left alone")
a.drop(ROSTERS)
refuses(lambda: S.mend(a, o, {"VA": va}.get, lambda: iter([("damaged", {ROSTERS: ROSTER[:2]})]), ROSTERS, DAY), "a copy that doesn't prove itself is refused")
ok(ROSTERS not in [w.title for w in a.worksheets()], "and nothing was written")
refuses(lambda: S.mend(a, o, {"VA": va}.get, versions, "Session_20251", DAY), "a tab nobody listed has nothing to be proved by")
a, o, va = world()
a.drop(BILLS)
va.worksheet("Bill_Tracker 20261").grid = bills("20261", 40, note="stamped later")
said = S.mend(a, o, {"VA": va}.get, lambda: iter(()), BILLS, DAY)
ok("own summary" in said and look(a, o, va) == ([], {}), "the same bills under another summary are taken, said, and the list follows")
a, o, va = world()
va.drop("Bill_Tracker 20261")
S.mend_page(va, a, "VA", "20261")
ok(C.read(va.worksheet("Bill_Tracker 20261")) == C.tidy(FULL) and look(a, o, va) == ([], {}), "a site's copy comes back from the archive")
a.worksheet(BILLS).grid.pop()
refuses(lambda: S.mend_page(va, a, "VA", "20261"), "never from a damaged one")

# a place that doesn't answer never stops a restore another place can do
def down(*_a):
    raise SystemExit("::error::Google would not list the versions: HTTP 500")


class NoWeb:
    def get(self, *_a, **_k):
        raise ConnectionError("no answer")


a, o, va = world()
a.drop(BILLS)
va.worksheet("Bill_Tracker 20261").grid = bills("20261", 40, note="stamped later")
S.mend(a, o, {"VA": va}.get, lambda: S.google_versions(NoWeb()), BILLS, DAY)
ok(look(a, o, va) == ([], {}), "Google's versions can't be listed: the state's copy is used")
keep, C._versions = C._versions, down
ok(list(S.google_versions(None)) == [], "a refusal to list them is passed over too")
C._versions = keep
a, o, va = world()
a.drop(ROSTERS)
S.mend(a, o, down, versions, ROSTERS, DAY)
ok(C.read(a.worksheet(ROSTERS)) == ROSTER, "the state's sheet can't be opened: Google's version is used")
a, o, va = world()
o.drop(S.LIST)
a.drop(BILLS)
S.mend(a, o, {"VA": va}.get, versions, BILLS, DAY)
ok(C.read(a.worksheet(BILLS)) == C.tidy(FULL), "the list is gone too: the copy's own name proves it")
a.drop(BILLS)
S.mend(a, None, {"VA": va}.get, versions, BILLS, DAY)
ok(C.read(a.worksheet(BILLS)) == C.tidy(FULL), "even when the list's workbook can't be opened")
refuses(lambda: S.mend(a, o, {"VA": va}.get, versions, SESSION, DAY), "a tab only the list can prove is refused without it")

# Google's Excel file turns "\r\n" into "\n" (found by the first real drill, 2026-12-30: a Pennsylvania title)
for other, texts, what in ((None, ["a\r\nb", "c\r\nd"], "every line end the same"), (["a\r\nb", "c\nd"], ["a\r\nb", "c\nd", "e"], "mixed, known from another copy")):
    grid = [["Chamber", "Committee"]] + [["H", t] for t in texts]
    tab = f"VA 20261 Action_Where 20261230 {C.fingerprint(grid)}"
    a, o, va = world()
    S.write_list(o, {**S.read_list(o), tab: (S.exactly(grid), len(grid), DAY)})
    if other:
        a.add_worksheet("VA 20261 Action_Where 20261229 0123456789ab", 5, 5).grid = [["H", t] for t in other]
    S.mend(a, o, {"VA": va}.get, lambda: iter([("old", {tab[:31]: [[c.replace("\r\n", "\n") for c in r] for r in grid]})]), tab, DAY)
    ok(C.read(a.worksheet(tab)) == grid, what)

# the drill counts what can't be brought back, and fails when the watch is deaf
a, o, va = world()
ok(P.drill(a, {"VA": va}.get, lambda: iter([OLD]), DAY) == 0, "the drill passes")
ok(P.drill(a, {"VA": va}.get, lambda: iter(()), DAY) == 1, "a tab nothing can bring back fails the drill")
real, S.look = S.look, lambda *_a: ([], {})
ok(P.drill(a, {"VA": va}.get, lambda: iter([OLD]), DAY) == 1, "a watch that says nothing fails the drill")
S.look = real

# ── what Slack is told ──
ok("6 saved tab(s)" in S.message(list("abcdef"), "u") and "and 1 more" in S.message(list("abcdef"), "u"), "nothing is left out of the count")


def run_watch(connect, mode="watch"):
    keep, S._connect = S._connect, connect
    with tempfile.TemporaryDirectory() as d:
        os.environ.update(GCP_CREDENTIALS="{}", SAY=os.path.join(d, "say"), RUN_URL="u")
        try:
            code = S.main(["x", mode])
            if mode != "watch":
                return code, ""
            with open(os.environ["SAY"], encoding="utf-8") as f:
                return code, f.read()
        finally:
            S._connect = keep


class Client:
    def __init__(self, archive, ops, va):
        self.of = {C.ARCHIVE_ID: archive, S.OPS_ID: ops}
        self.va = va

    def open_by_key(self, key):
        return self.of.get(key, self.va)


a, o, va = world()
ok(run_watch(lambda *_: (Client(a, o, va), None)) == (0, ""), "a clean day says nothing")
a.drop(SESSION)
ok("CRITICAL" in run_watch(lambda *_: (Client(a, o, va), None))[1], "a lost tab is told")
os.environ["TAB"] = SESSION
ok(run_watch(lambda *_: (Client(a, o, va), None), "accept")[0] == 0 and run_watch(lambda *_: (Client(a, o, va), None)) == (0, ""), "deleted on purpose: a person takes it off the list")
o.drop(S.LIST)
ok("list of saved tabs" in run_watch(lambda *_: (Client(a, o, va), None))[1], "a lost list is told")


class Down:
    def open_by_key(self, _k):
        raise ConnectionError("no answer")


ok("could not be done" in run_watch(lambda *_: (Down(), None))[1], "Google not answering is told, never a clean day")

print(f"test_saved_tabs: {n} checks passed")
