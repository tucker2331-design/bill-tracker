"""A real new session starts on time in every state; one read wrongly never replaces the right one, and one already in is left on
the next good run (session_gate.py, open_anti_patterns #24). Run: python3 test_session_gate.py (no network, no sheet)"""
import datetime
import os
import sys
import types
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
import calendar_worker as cw  # noqa: E402
import session_gate as G  # noqa: E402
from states import ca_adapter, pa_adapter, registered  # noqa: E402

D = datetime.date
N = [0]


def ok(cond, msg):
    N[0] += 1
    assert cond, msg


PAGE_ALL = "".join(f"documentType=BillHistoryData&session={s} " for s in ("1969_0", "1999_0", "2001_0", "2025_0"))
# ── on time: the first real sign of each session, measured in the state's own files (first action or prefiling day) ──
REAL = {"VA": {"20251": D(2024, 7, 15), "20261": D(2025, 11, 17), "20262": D(2026, 3, 20), "20271": D(2026, 7, 20)},   # LIS's session list, 2026-12-28
        "PA": {"2009_0": D(2009, 1, 6), "2011_0": D(2011, 1, 3), "2013_0": D(2013, 1, 1), "2015_0": D(2015, 1, 6), "2017_0": D(2017, 1, 3),
               "2019_0": D(2019, 1, 1), "2021_0": D(2021, 1, 5), "2023_0": D(2023, 1, 3), "2025_0": D(2025, 1, 7)},     # first <date> of each export
        "CA": {"20272028": D(2026, 12, 7)}, "NY": {"2027": D(2027, 1, 6)}}
for state, sessions in REAL.items():
    for code, first in sessions.items():
        ok(G.begun(state, code, first), f"{state} {code}: open by its first real day {first}")
        ok((first - G.opens(state, code)).days >= 5, f"{state} {code}: with days to spare")
        ok(not G.begun(state, code, D(first.year - 2, 6, 1)), f"{state} {code}: not two years early")
for y in range(2026, 2060):                      # California convenes on the first Monday of December of even years
    if y % 2 == 0:
        ok(G.begun("CA", f"{y + 1}{y + 2}", D(y, 12, 1)), f"CA {y + 1}: open by the earliest possible first Monday")
ok(set(registered()) <= set(G.RULES), "every registered state has its own rule")
for state, bad in (("VA", "2027"), ("PA", "2028_0"), ("CA", "20272029"), ("CA", "20282029"), ("NY", "2026"), ("VA", ""), ("VA", None)):
    ok(G.opens(state, bad) is None, f"{state} {bad!r} is not a session of that state")


ok(pa_adapter.regular_sessions(PAGE_ALL, D(2026, 12, 29)) == (["2025_0", "2001_0", "1999_0", "1969_0"], []), "PA lists sessions back to 1969: all have begun, none is a problem")


# ── Virginia: LIS's list + LIS's bill list → the session followed ────────────────────────────────────────────────
class Lis:
    """bills: {session: number of bills, or None = no clear answer}. A session not named answers as LIS does: 400, not found."""
    def __init__(self, bills):
        self.bills, self.asked = bills, []

    def get(self, _url, params, **_kw):
        code = params["sessionCode"]
        self.asked.append(code)
        n = self.bills.get(code, -1)
        if n is None:
            raise cw.requests.exceptions.ConnectionError("down")
        body = {"ResourceNotFound": True} if n < 0 else {"Legislations": [{}] * n}
        return types.SimpleNamespace(status_code=400 if n < 0 else 200, json=lambda: body)


def follow(flags, floor, when, bills):
    lis = Lis(bills)
    rows = [{"SessionCode": c, "SessionYear": int(c[:4]), "IsActive": c in flags} for c in ("20251", "20261", "20262", "20271", "20272", "20281", "20291")]
    c = cw.follow_session(lis, rows, floor, datetime.datetime(*when))
    return (c["session"] or {}).get("SessionCode"), c, lis.asked


FEB, DEC, AUG = (2027, 2, 1), (2026, 12, 15), (2027, 8, 1)
ok(follow({"20262", "20271"}, "20261", DEC, {"20271": 501})[0] == "20271", "2026-12-15 as it happened: followed on the first run")
ok(follow({"20271", "20281"}, "20271", AUG, {"20281": 1})[0] == "20281", "a real next session, early, at its first bill")
got, c, asked = follow({"20271"}, "20271", FEB, {})
ok(got == "20271" and asked == [], "a quiet day asks LIS nothing extra")
for flags, bills, why in (({"20281"}, {"20281": 0}, "empty"), ({"20281"}, {}, "unknown to LIS"), ({"20281"}, {"20281": None}, "unreadable"),
                          ({"20291"}, {"20291": 9}, "whose time has not come")):
    got, c, _ = follow(flags | {"20271"}, "20271", FEB, bills)
    ok(got == "20271" and (c["waiting"] or cw.session_problems(c)), f"a session {why}: the right one goes on being read, and it is said")
got, c, _ = follow({"20281"}, "20271", FEB, {})
ok(got is None or got == "20271", f"LIS flags only a wrong session: never followed ({got})")
ok(follow({"20271"}, "20291", FEB, {"20271": 900})[0] == "20271", "a wrong session already on the sheet is left on the next run")
ok(follow({"20251"}, "20261", DEC, {"20251": 900})[1]["held_back_from"] == "20251", "2026-12-09: going back is still refused (#163)")
ok(follow({"20272", "20271"}, "20271", FEB, {})[0] == "20271", "an empty special session does not replace the regular one")

# ── Pennsylvania ─────────────────────────────────────────────────────────────────────────────────────────────────
PAGE = "".join(f"documentType=BillHistoryData&session={s} " for s in ("2023_0", "2025_0", "2025_1", "2027_0", "2029_0"))
ok(pa_adapter.regular_sessions(PAGE, D(2026, 11, 30))[0][0] == "2025_0", "PA: listed before its time, not followed")
ok(pa_adapter.regular_sessions(PAGE, D(2027, 1, 5))[0][0] == "2027_0", "PA: followed on the day it convenes, 2029 ignored")



def pa(files, today):
    """The PA job's choice over planted files: {session: (bills, declared)}; returns (session followed, guard verdict that day)."""
    def read(code):
        n, declared = files[code]
        return ET.fromstring(f'<x {"" if declared is None else f"""totalDocuments="{declared}" """}exportDate="1/5/2027 9:00:00 PM">' + "<bill/>" * n + "</x>")
    page = "".join(f"documentType=BillHistoryData&session={c} " for c in files)
    listed, early = pa_adapter.regular_sessions(page, today)
    code, _x, waiting, problems = pa_adapter.newest_with_bills(listed, read)
    return code, G.verdict("PA", {"session_code": code, "session_waiting": waiting, "session_problems": problems + early}, today)[0]


OLD = (5290, 5290)
ok(pa({"2025_0": OLD}, D(2027, 1, 4)) == ("2025_0", "ok"), "PA: the day before it convenes, all quiet")
ok(pa({"2025_0": OLD, "2027_0": (0, 0)}, D(2027, 1, 4)) == ("2025_0", "not_yet_due"), "PA: listed early, and its own file says 0 bills: the old list stays, shown as waiting")
ok(pa({"2025_0": OLD, "2027_0": (0, 40)}, D(2027, 1, 4)) == ("2025_0", "failing"), "PLANTED PA: the file says 40 bills and none can be read: rings at once")
ok(pa({"2025_0": OLD, "2027_0": (0, None)}, D(2027, 1, 4))[1] == "failing", "PLANTED PA: an empty file that declares nothing: rings at once")
ok(pa({"2025_0": OLD, "2027_0": (0, 0)}, D(2027, 1, 6)) == ("2025_0", "failing"), "PLANTED PA: still 'empty' the day after it convened: rings, and the site is not empty")
ok(pa({"2025_0": OLD}, D(2027, 1, 6)) == ("2025_0", "failing"), "PLANTED PA: the state never lists the new session: rings the day after it convened")
ok(pa({"2025_0": OLD, "2027_0": (1, 1)}, D(2027, 1, 5)) == ("2027_0", "ok"), "PA: the first bill: moved on that run, all quiet")
ok(pa({"2027_0": OLD, "2029_0": (3, 3)}, D(2027, 2, 1)) == ("2027_0", "failing"), "PLANTED PA: a session two years early: not followed, and it rings")

# ── the session the law says must be live, every state ──
for state, day, want in (("PA", D(2027, 1, 4), "2025_0"), ("PA", D(2027, 1, 5), "2027_0"), ("PA", D(2028, 6, 1), "2027_0"), ("VA", D(2027, 1, 12), "20261"),
                         ("VA", D(2027, 1, 13), "20271"), ("VA", D(2028, 1, 12), "20281"), ("CA", D(2026, 12, 6), "20252026"), ("CA", D(2026, 12, 7), "20272028"),
                         ("CA", D(2028, 1, 1), "20272028"), ("NY", D(2027, 1, 5), "2025"), ("NY", D(2027, 1, 6), "2027"), ("NY", D(2028, 7, 1), "2027")):
    ok(G.due(state, day)[0] == want, f"{state} {day}: {G.due(state, day)}")
ok(set(registered()) <= set(G.DUE), "every registered state has a due rule")
for first in REAL["PA"].values():
    ok(first <= G.due("PA", D(first.year, 6, 1))[1], f"PA {first.year}: a bill moved by convening day, so an empty session the day after is never normal")
for state, old in (("VA", "20261"), ("CA", "20252026"), ("NY", "2025"), ("PA", "2025_0")):
    late = G.due(state, D(2027, 6, 1))[1] + datetime.timedelta(days=1)
    ok(G.verdict(state, {"session_code": old}, late)[0] == "failing", f"PLANTED {state}: left behind the day after {late}")
    ok(G.verdict(state, {"session_code": G.due(state, late)[0]}, late)[0] == "ok", f"{state}: quiet on the right one")
ok(G.verdict("NY", {"session_year": 2025}, D(2026, 12, 29))[0] == "ok", "NY names it as a year")
ok(G.verdict("PA", {}, D(2027, 2, 1))[0] == "unknown", "PLANTED: a summary that names no session is unknown, never a pass")

# ── Virginia: a session that has begun and really holds bills, named while the regular one is unfinished ──
for flags in ({"20271", "20272"}, {"20272"}, {"20281"}, {"20271", "20281"}):
    got, c, _ = follow(flags, "20271", (2027, 3, 20), {f: 300 for f in flags})
    ok(got == "20271", f"PLANTED: LIS names {flags} mid-session, with bills: the regular session stays ({got})")
    ok(G.verdict("VA", {"session_code": got, "session_problems": [w for _, w in cw.session_problems(c)]}, D(2027, 3, 20))[0] == "failing", "...and it rings")
ok(follow({"20272"}, "20271", (2027, 7, 1), {"20272": 30})[0] == "20272", "a special session once the regular one is finished is followed")
ok(follow({"20271"}, "20262", (2027, 1, 14), {"20271": 900})[0] == "20271", "a special session never holds up the next regular one")
got, c, _ = follow({"20281"}, "20271", (2027, 8, 1), {"20281": None})
ok(got == "20271" and cw.session_problems(c)[0][0] == "API_FAILURE", "an answer we could not read is an API failure, not 'no bills yet'")

# ── California: one mistyped row must not become the whole list ──────────────────────────────────────────────────
rows = [{"SESSION_YEAR": "20272028"}] * 900 + [{"SESSION_YEAR": "20292030"}]
ok(ca_adapter.current_session(rows, D(2027, 2, 1))[0] == "20272028", "CA: a mistyped later year is not the session")
ok(ca_adapter.current_session(rows, D(2028, 12, 4))[0] == "20292030", "CA: ...until its time comes")
print(f"ok: {N[0]} checks: new sessions on time, wrong ones refused, and recovery without a person")
