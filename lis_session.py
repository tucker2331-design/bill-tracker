"""Which Virginia LIS session the live calendar worker should follow — a pure, order-independent choice.

Why this module exists (2026-12-14, [[failures/assumptions_audit]] #163): `get_active_session_info` used to return
the FIRST session in the LIS Session API list flagged `IsActive` or `IsDefault`. That answer depends on the order
LIS happens to list sessions in, and several sessions can carry a flag at once. On 2026-12-09 the worker switched
20261 → 20251, and on 2026-12-11 back 20251 → 20261. Each switch archived the live Sheet1 and emptied the LegEvent
cache; §9 went from 0 to 1 and UNCONFIRMED from ~150 to 11,118.

The choice is now:
  1. Among the sessions LIS flags (IsActive or IsDefault), take the NEWEST by session code. VA codes compare as
     numbers: 20251 < 20261 < 20262 < 20271 (year, then session number within the year).
  2. Never move backwards. `floor_code` is the session the live sheet already holds (Sheet1!V1). If the newest
     flagged session is older than the floor, stay on the floor session and report `held_back_from`, so the caller
     raises a visible alert instead of archiving the live sheet under an older session's name.
  3. If nothing is flagged, fall back to the newest session whose SessionYear is the current year (the old rule,
     made deterministic), under the same floor rule.

Pure: no network, no sheet, no pandas, so the rule is testable on its own (`test_lis_session.py`).
"""

from __future__ import annotations

from typing import Iterable, Optional


def session_code(s) -> str:
    """The 5-digit session code of a Session API row, or "" when it has no usable code.
    Legacy 3-digit codes ("261") are widened the same way lis_authorization does."""
    if not isinstance(s, dict):
        return ""
    raw = s.get("SessionCode")
    code = "" if raw is None else str(raw).strip()
    if len(code) == 3 and code.isdigit():
        code = "20" + code
    return code if (len(code) == 5 and code.isdigit()) else ""


def _newest(rows: Iterable[dict]) -> Optional[dict]:
    best, best_code = None, -1
    for r in rows:
        c = int(session_code(r))
        if c > best_code:            # strict: the first row wins a tie, so a duplicated code is stable
            best, best_code = r, c
    return best


def choose_session(sessions, floor_code="", current_year=None) -> dict:
    """Pick the session to follow. Returns a dict:
      session         the chosen Session API row, or None (caller treats None as "no session derivable")
      reason          one line saying which rule decided, for the cycle log
      flagged         codes LIS flagged IsActive/IsDefault, newest first (logged every cycle)
      held_back_from  the code LIS pointed at when it was OLDER than the floor (so we did not follow it); else None
      skipped         rows dropped for having no usable 5-digit SessionCode (counted, not silent)
    """
    rows = [s for s in (sessions or []) if isinstance(s, dict)]
    usable = [s for s in rows if session_code(s)]
    skipped = len(rows) - len(usable) + sum(1 for s in (sessions or []) if not isinstance(s, dict))
    flagged_rows = [s for s in usable if s.get("IsActive") or s.get("IsDefault")]
    flagged = sorted({session_code(s) for s in flagged_rows}, key=int, reverse=True)

    floor = str(floor_code or "").strip()
    if len(floor) == 3 and floor.isdigit():
        floor = "20" + floor
    if not (len(floor) == 5 and floor.isdigit()):
        floor = ""

    out = {"session": None, "reason": "", "flagged": flagged, "held_back_from": None, "skipped": skipped}

    if flagged_rows:
        pick, rule = _newest(flagged_rows), "newest session LIS flags active/default"
    else:
        same_year = [s for s in usable if current_year is not None
                     and str(s.get("SessionYear")).strip() == str(current_year)]
        pick, rule = _newest(same_year), f"no session flagged; newest with SessionYear {current_year}"
    if pick is None:
        out["reason"] = "no session flagged active/default and none in the current year"
        return out

    code = session_code(pick)
    if floor and int(code) < int(floor):
        at_floor = [s for s in usable if session_code(s) == floor]
        out["held_back_from"] = code
        if not at_floor:
            out["reason"] = (f"{rule} is {code}, older than the sheet's session {floor}, and {floor} is not in "
                             f"the Session API list — refusing to move backwards")
            return out
        out["session"] = at_floor[0]
        out["reason"] = (f"{rule} is {code}, older than the sheet's session {floor} — holding on {floor} "
                         f"(never move backwards)")
        return out

    out["session"] = pick
    out["reason"] = f"{rule}: {code}"
    return out


def is_backwards(new_code, sheet_code) -> bool:
    """True iff switching the live sheet from `sheet_code` to `new_code` would move to an OLDER session.
    Unparseable codes are never 'backwards' (the caller's other guards handle a malformed marker)."""
    a, b = str(new_code or "").strip(), str(sheet_code or "").strip()
    if not (a.isdigit() and b.isdigit()):
        return False
    return int(a) < int(b)
