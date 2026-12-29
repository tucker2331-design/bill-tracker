"""Tests for lis_session.choose_session — the VA session the live worker follows (audit #163).

The 2026-12-09/11 incident: the worker took the FIRST flagged session in the LIS list and the list's answer changed,
so it switched 20261 → 20251 → 20261, archiving Sheet1 each time. These checks pin: the choice does not depend on
list order, never moves backwards past the sheet's session, still moves forwards, and says why. Stdlib only.
"""

import datetime
import itertools
import sys

import lis_session
from lis_session import session_code

FAILS = []


NOW = datetime.date(2027, 1, 20)


def choose_session(sessions, today=NOW, **kw):
    return lis_session.choose_session(sessions, today=today, **kw)


def is_backwards(new, sheet, today=NOW):
    return lis_session.is_backwards(new, sheet, today)


def check(name, ok, detail=""):
    print(("PASS  " if ok else "FAIL  ") + name + ("" if ok else f"  — {detail}"))
    if not ok:
        FAILS.append(name)


def row(code, active=False, default=False, year=None):
    return {"SessionCode": code, "IsActive": active, "IsDefault": default,
            "SessionYear": year if year is not None else int(str(code)[:4])}


# 1. Order independence: every ordering of the Dec-2026 shaped list picks the same session.
dec = [row("20251", default=True), row("20261", active=True), row("20262", active=False)]
picks = {session_code(choose_session(list(p))["session"]) for p in itertools.permutations(dec)}
check("every ordering of the list picks the same session", picks == {"20261"}, picks)

# 2. The incident: the list puts a flagged 20251 first. The old rule took 20251; the new one takes the newest.
check("flagged 20251 listed first does not win", session_code(choose_session(dec)["session"]) == "20261")

# 3. Never backwards: only 20251 is flagged, the sheet holds 20261 → stay on 20261 and say so.
only_old = [row("20251", active=True), row("20261"), row("20262")]
c = choose_session(only_old, floor_code="20261")
check("an older flagged session is not followed", session_code(c["session"]) == "20261", c)
check("the hold is reported", c["held_back_from"] == "20251", c)
check("the reason names both sessions", "20251" in c["reason"] and "20261" in c["reason"], c["reason"])

# 4. Backwards and the floor session is not even listed → None (the caller's offline path), reported.
c = choose_session([row("20251", active=True)], floor_code="20261")
check("floor not listed → no session", c["session"] is None and c["held_back_from"] == "20251", c)

# 5. Forwards is allowed: the 2027 session flagged, sheet on 20261 → follow 20271.
jan = [row("20261", default=True), row("20271", active=True)]
c = choose_session(jan, floor_code="20261")
check("a newer flagged session is followed", session_code(c["session"]) == "20271" and c["held_back_from"] is None, c)

# 6. A special session (20262) is newer than the regular one in its year.
c = choose_session([row("20261", active=True), row("20262", active=True)], floor_code="20261")
check("special session 20262 beats 20261", session_code(c["session"]) == "20262", c)

# 7. IsDefault alone counts as a flag (the old rule's behaviour, kept).
c = choose_session([row("20261", default=True), row("20251")])
check("IsDefault alone is followed", session_code(c["session"]) == "20261", c)

# 8. Nothing flagged → newest session in the current year, deterministic regardless of order.
none_flagged = [row("20261"), row("20262"), row("20251")]
picks = {session_code(choose_session(list(p), current_year=2026)["session"])
         for p in itertools.permutations(none_flagged)}
check("unflagged fallback: newest in the current year, any order", picks == {"20262"}, picks)
c = choose_session(none_flagged, current_year=2030)
check("unflagged and no current-year session → None", c["session"] is None, c)

# 9. Empty / malformed input never raises and never invents a session.
check("empty list → None", choose_session([])["session"] is None)
check("None list → None", choose_session(None)["session"] is None)
c = choose_session([{"SessionCode": "abc", "IsActive": True}, "junk", row("20261", active=True)])
check("malformed rows are skipped and counted", session_code(c["session"]) == "20261" and c["skipped"] == 2, c)

# 10. The flagged list is logged newest first.
check("flagged codes newest first", choose_session(dec)["flagged"] == ["20261", "20251"])

# 11. Legacy 3-digit codes widen like lis_authorization does.
c = choose_session([row("261", active=True), row("20251", active=True)], floor_code="251")
check("3-digit codes widen and compare", session_code(c["session"]) == "20261", c)

# 12. is_backwards — the rollover block's backstop.
check("20251 after 20261 is backwards", is_backwards("20251", "20261"))
check("20271 after 20261 is not backwards", not is_backwards("20271", "20261"))
check("same session is not backwards", not is_backwards("20261", "20261"))
check("an empty marker is not backwards", not is_backwards("20261", ""))
check("a legacy 3-digit marker widens before comparing (Gemini #284)", is_backwards("20251", "261"))
check("…both sides widen", not is_backwards("271", "20261") and is_backwards("251", "261"))

print(f"\n{len(FAILS)} failure(s)")
sys.exit(1 if FAILS else 0)
