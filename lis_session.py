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

import datetime as _dt
from typing import Iterable, List, Optional, Tuple

import session_gate


def _widen(raw) -> str:
    """A 5-digit session code, or "" when `raw` is not one. Legacy 3-digit codes ("261") are widened the same way
    lis_authorization does. The ONE normalizer every comparison here goes through (Gemini #284)."""
    code = "" if raw is None else str(raw).strip()
    if len(code) == 3 and code.isdigit():
        code = "20" + code
    return code if (len(code) == 5 and code.isdigit()) else ""


def session_code(s) -> str:
    """The 5-digit session code of a Session API row, or "" when it has no usable code."""
    if not isinstance(s, dict):
        return ""
    return _widen(s.get("SessionCode"))


def _newest(rows: Iterable[dict]) -> Optional[dict]:
    best, best_code = None, -1
    for r in rows:
        c = int(session_code(r))
        if c > best_code:            # strict: the first row wins a tie, so a duplicated code is stable
            best, best_code = r, c
    return best


def regular_ends(row: dict) -> Optional[_dt.date]:
    """The last day a REGULAR session's bills can still move, or None for a special one. LIS's own dated events give the reconvened
    ("veto") session; with fewer than three of them the law's longest calendar stands in: 60 days from convening, then the sixth
    Wednesday after (Va. Const. art. IV, 6). The governor then has 30 more days to act (art. V, 6)."""
    code = session_code(row)
    if not code.endswith("1"):
        return None
    year = int(code[:4])
    days = []
    for e in row.get("SessionEvents") or []:
        try:
            days.append(_dt.date.fromisoformat(str(e.get("ActualDate") or e.get("ProjectedDate") or "")[:10]))
        except ValueError:
            print(f"⚠️ [DATA_ANOMALY] session {code}: LIS's event {e.get('EventName')!r} has no readable date; the longest lawful calendar is used")
    last = sitting_window(year, "regular", days)[1]
    return (last or second_wednesday_of_january(year) + _dt.timedelta(days=60 + 42)) + _dt.timedelta(days=30)


def choose_session(sessions, floor_code="", current_year=None, *, today: _dt.date, without=()) -> dict:
    """Pick the session to follow. Returns a dict:
      session         the chosen Session API row, or None (caller treats None as "no session derivable")
      reason          one line saying which rule decided, for the cycle log
      flagged         codes LIS flagged IsActive/IsDefault, newest first (logged every cycle)
      held_back_from  the code LIS pointed at when it was OLDER than the floor (so we did not follow it); else None
      skipped         rows dropped for having no usable 5-digit SessionCode (counted, not silent)
      also_open       flagged sessions left out because the sheet's regular session is not finished (the caller alerts): a special
                      session must not take a regular one's bills off the site while the governor is still acting on them
      too_early       flagged codes ignored because they cannot have begun by `today` (session_gate; the caller alerts)
    `without` = codes the caller has just found empty at the source. A floor that cannot have begun is a wrong reading, not a floor.
    """
    rows = [s for s in (sessions or []) if isinstance(s, dict)]
    coded = [s for s in rows if session_code(s)]
    early = {session_code(s) for s in coded if not session_gate.begun("VA", session_code(s), today)}
    usable = [s for s in coded if session_code(s) not in early and session_code(s) not in without]
    skipped = len(rows) - len(coded) + sum(1 for s in (sessions or []) if not isinstance(s, dict))
    floor = _widen(floor_code)
    if floor and not session_gate.begun("VA", floor, today):
        floor = ""
    ends = next((regular_ends(s) for s in usable if session_code(s) == floor), None) if floor else None
    also_open: List[str] = []
    if ends is not None and second_wednesday_of_january(int(floor[:4])) <= today <= ends:
        later = [s for s in usable if int(session_code(s)) > int(floor)]
        also_open = sorted({session_code(s) for s in later if s.get("IsActive") or s.get("IsDefault")})
        usable = [s for s in usable if int(session_code(s)) <= int(floor)]
    flagged_rows = [s for s in usable if s.get("IsActive") or s.get("IsDefault")]
    flagged = sorted({session_code(s) for s in flagged_rows}, key=int, reverse=True)

    too_early = sorted(session_code(s) for s in coded if session_code(s) in early and (s.get("IsActive") or s.get("IsDefault")))
    out = {"session": None, "reason": "", "flagged": flagged, "held_back_from": None, "skipped": skipped, "too_early": too_early,
           "also_open": also_open, "regular_ends": ends}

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


def is_backwards(new_code, sheet_code, today: _dt.date) -> bool:
    """True iff switching the live sheet from `sheet_code` to `new_code` would move to an OLDER session.
    A sheet session that cannot have begun yet was a wrong reading, so leaving it is not backwards.
    Unparseable codes are never 'backwards' (the caller's other guards handle a malformed marker)."""
    a, b = _widen(new_code), _widen(sheet_code)
    if not (a and b) or not session_gate.begun("VA", b, today):
        return False
    return int(a) < int(b)


# ── is the General Assembly sitting? ────────────────────────────────────────────────────────────────────────────
# LIS flags a session active from prefiling (mid-November) until long after it ends, so the flag alone says nothing
# about whether new actions are due. The calendar's "newest action is too old" check needs exactly that. Measured on
# LIS's own HISTORY files (2025: 54,136 rows; 2026: 65,414): from convening to the reconvened session no gap between
# action dates passes 3 business days, while before convening and after the reconvened session gaps run 4 to 22.
def second_wednesday_of_january(year: int) -> _dt.date:
    """Virginia's regular session convenes the second Wednesday in January (Va. Const. art. IV, sec. 6)."""
    first = _dt.date(year, 1, 1)
    return first + _dt.timedelta(days=(2 - first.weekday()) % 7 + 7)


def sitting_window(session_year, session_type, event_dates: Iterable[_dt.date]) -> Tuple[Optional[_dt.date], Optional[_dt.date]]:
    """(convenes, last sitting day) from the Session API's dated events; None = not known, so the caller stays strict.
      convenes   the earliest event in the session's own year (prefiling is the year before), never later than the
                 constitutional day: LIS sometimes returns a PARTIAL event list (audit #75), and one that starts at
                 adjournment would otherwise read as "not convened" all winter. Regular sessions only.
      last day   the latest event, only when the list is whole (start, adjournment, reconvened session = 3 events)."""
    try:
        year = int(session_year)
    except (TypeError, ValueError):
        return None, None
    days: List[_dt.date] = sorted({d for d in event_dates if d.year == year})
    if not days or str(session_type or "").strip().lower() != "regular":
        return None, None
    return min(days[0], second_wednesday_of_january(year)), (days[-1] if len(days) >= 3 else None)


def session_phase(today: _dt.date, is_active: bool, window_end: Optional[_dt.date],
                  convenes: Optional[_dt.date], last_day: Optional[_dt.date]) -> str:
    """The word written to Sheet1!S1. ACTIVE = sitting, so new actions are due. PREFILING = the session exists but has
    not convened. ADJOURNED = over. From the SCHEDULE only, never from how fresh our data is (audit #90): a flag made
    from the data could never catch the data being frozen. Anything unknown reads ACTIVE, the strict answer."""
    if not is_active or window_end is None or today > window_end:
        return "ADJOURNED"
    if convenes is not None and today < convenes:
        return "PREFILING"
    if last_day is not None and today > last_day:
        return "ADJOURNED"
    return "ACTIVE"
