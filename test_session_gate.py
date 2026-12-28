"""A real new session starts on time in every state; one read wrongly never replaces the right one, and one already in is left on
the next good run (session_gate.py, open_anti_patterns #24). Run: python3 test_session_gate.py (no network, no sheet)"""
import datetime
import os
import sys
import types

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
    rows = [{"SessionCode": c, "SessionYear": int(c[:4]), "IsActive": c in flags} for c in ("20251", "20261", "20262", "20271", "20281", "20291")]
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
    ok(got == "20271" and (c["waiting"] or c["too_early"]), f"a session {why}: the right one goes on being read, and it is said")
got, c, _ = follow({"20281"}, "20271", FEB, {})
ok(got is None or got == "20271", f"LIS flags only a wrong session: never followed ({got})")
ok(follow({"20271"}, "20291", FEB, {"20271": 900})[0] == "20271", "a wrong session already on the sheet is left on the next run")
ok(follow({"20251"}, "20261", DEC, {"20251": 900})[1]["held_back_from"] == "20251", "2026-12-09: going back is still refused (#163)")
ok(follow({"20272", "20271"}, "20271", FEB, {})[0] == "20271", "an empty special session does not replace the regular one")

# ── Pennsylvania ─────────────────────────────────────────────────────────────────────────────────────────────────
PAGE = "".join(f"documentType=BillHistoryData&session={s} " for s in ("2023_0", "2025_0", "2025_1", "2027_0", "2029_0"))
ok(pa_adapter.regular_sessions(PAGE, D(2026, 11, 30))[0] == "2025_0", "PA: listed before its time, not followed")
ok(pa_adapter.regular_sessions(PAGE, D(2027, 1, 5))[0] == "2027_0", "PA: followed on the day it convenes, 2029 ignored")

# ── California: one mistyped row must not become the whole list ──────────────────────────────────────────────────
rows = [{"SESSION_YEAR": "20272028"}] * 900 + [{"SESSION_YEAR": "20292030"}]
ok(ca_adapter.current_session(rows, D(2027, 2, 1))[0] == "20272028", "CA: a mistyped later year is not the session")
ok(ca_adapter.current_session(rows, D(2028, 12, 4))[0] == "20292030", "CA: ...until its time comes")
print(f"ok: {N[0]} checks: new sessions on time, wrong ones refused, and recovery without a person")
