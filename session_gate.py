"""When can a session have begun? The one rule that stops a session read wrongly from ever replacing the right one.

WHY (open_anti_patterns #24, 2026-12-28). Every job follows the newest session its source names, and never goes back (#163).
So one wrong reading of a LATER session would have been published at once, and the right session then refused for ever. Two proofs are
now asked of a session that is not the published one, both from the source or the calendar, neither costing a run:
  1. ITS TIME HAS COME: `opens(code, today)`. Each state's rule is deliberately early, so a real session is never late:
       Virginia     January 1 of the year before. Measured: LIS opened prefiling for 2027 on 2026-07-20 and for 2025 on 2024-07-15.
       Pennsylvania December 1 before the odd first year. Measured: the first action of all nine sessions 2009-2025 is in January.
       California   December 1 before the odd first year. Its new session convenes on the first Monday of December (Const. IV 3(a)).
       New York     January 1 of the odd first year (ny_bill_tracker.current_session_year already picks by the calendar).
  2. IT HOLDS A BILL. An empty list never replaces a full one; the finished session stays until the first bill of the new one.
And a published session whose time has NOT come is no floor: the right one replaces it on the next good run, with nobody's help.
BREAKS IF a legislature moves its session start earlier than its rule: the job then says "not open yet" on every run (WARN), the
old session stays up. WRONGLY NAMED, BEGUN AND HOLDING BILLS: by law PA, CA and NY have one regular session at a time, so a begun one IS the current one.
Virginia can have several: while its regular session is still being finished, no other replaces it (lis_session.regular_ends).
`due` and `verdict` are the other half: which session the law says must be live, so a site left behind is never quiet."""
from __future__ import annotations

import datetime
import re
from typing import Optional, Tuple


def _odd(first: int) -> Optional[int]:
    return first if first % 2 else None


def _virginia(code: str) -> Optional[datetime.date]:
    m = re.fullmatch(r"(20\d\d)[1-9]", code)
    return datetime.date(int(m[1]) - 1, 1, 1) if m else None


def _pennsylvania(code: str) -> Optional[datetime.date]:
    m = re.fullmatch(r"(20\d\d)_\d", code)
    return datetime.date(int(m[1]) - 1, 12, 1) if m and _odd(int(m[1])) else None


def _california(code: str) -> Optional[datetime.date]:
    m = re.fullmatch(r"(20\d\d)(20\d\d)", code)
    return datetime.date(int(m[1]) - 1, 12, 1) if m and _odd(int(m[1])) and int(m[2]) == int(m[1]) + 1 else None


def _new_york(code: str) -> Optional[datetime.date]:
    m = re.fullmatch(r"20\d\d", code)
    return datetime.date(int(code), 1, 1) if m and _odd(int(code)) else None


RULES = {"VA": _virginia, "PA": _pennsylvania, "CA": _california, "NY": _new_york}


def opens(state: str, code) -> Optional[datetime.date]:
    """The first day `code` could be the live session, or None when it is not a session code of that state. A state with no
    rule raises: a new state must write its own, never borrow another's."""
    return RULES[state]("" if code is None else str(code).strip())


def begun(state: str, code, today: datetime.date) -> bool:
    day = opens(state, code)
    return day is not None and day <= today


def _weekday_on_or_after(day: datetime.date, weekday: int) -> datetime.date:
    return day + datetime.timedelta(days=(weekday - day.weekday()) % 7)


def _odd_year(today: datetime.date) -> int:
    return today.year if today.year % 2 else today.year - 1


def _due_virginia(today: datetime.date) -> Tuple[str, datetime.date]:
    y = today.year if today >= _virginia_convenes(today.year) else today.year - 1
    return f"{y}1", _virginia_convenes(y)


def _virginia_convenes(y: int) -> datetime.date:
    return _weekday_on_or_after(datetime.date(y, 1, 8), 2)          # second Wednesday of January (Va. Const. art. IV, 6)


def _due_pennsylvania(today: datetime.date) -> Tuple[str, datetime.date]:
    y = _odd_year(today)
    day = _weekday_on_or_after(datetime.date(y, 1, 1), 1)           # first Tuesday of January (Pa. Const. art. II, 4)
    return (f"{y}_0", day) if today >= day else (f"{y - 2}_0", _weekday_on_or_after(datetime.date(y - 2, 1, 1), 1))


def _due_california(today: datetime.date) -> Tuple[str, datetime.date]:
    y = _odd_year(today) + 2                                        # the next odd year: its session convenes the December before
    day = _weekday_on_or_after(datetime.date(y - 1, 12, 1), 0)      # first Monday of December (Cal. Const. art. IV, 3(a))
    if today < day:
        y, day = y - 2, _weekday_on_or_after(datetime.date(y - 3, 12, 1), 0)
    return f"{y}{y + 1}", day


def _due_new_york(today: datetime.date) -> Tuple[str, datetime.date]:
    def day(y: int) -> datetime.date:                               # the Wednesday after January's first Monday (N.Y. Const. art. XIII, 4)
        return _weekday_on_or_after(datetime.date(y, 1, 1), 0) + datetime.timedelta(days=2)
    y = _odd_year(today)
    return (str(y), day(y)) if today >= day(y) else (str(y - 2), day(y - 2))


DUE = {"VA": _due_virginia, "PA": _due_pennsylvania, "CA": _due_california, "NY": _due_new_york}


def due(state: str, today: datetime.date) -> Tuple[str, datetime.date]:
    """(session, the day it convened): the regular session that by law has begun by `today`. A site holding an older one the day
    after is stuck, whatever the source says or fails to say. A state with no rule raises."""
    return DUE[state](today)


def verdict(state: str, payload: dict, today: datetime.date) -> Tuple[str, str]:
    """(guard state, words) for the session the site holds. This is what makes every quiet choice above visible: the job may keep
    the finished session while a new one has no bills, but from the day after the new one convenes that is a failure even when the
    source itself says "no bills". Measured: the first action of all nine Pennsylvania sessions 2009-2025 is on or before that day, and Virginia
    and California hold bills by then. What the job was told and did not follow (`session_problems`) fails at once."""
    raw = payload.get("session_code") or payload.get("session_year")
    code = "" if raw is None else str(raw).strip()
    if opens(state, code) is None:
        return "unknown", f"the bill job's summary names no session of this state ({code!r})"
    if not begun(state, code, today):
        return "failing", f"the site holds session {code}, which cannot have begun yet"
    want, day = due(state, today)
    problems = [str(p) for p in payload.get("session_problems") or []]
    waiting = str(payload.get("session_waiting") or "")
    if code < want and today > day:
        why = "; ".join(problems + [waiting]).strip("; ") or "the source did not name it to the bill job"
        return "failing", f"session {want} convened on {day}, and the site still holds {code}: {why}"
    if problems:
        return "failing", f"the site holds {code}; {'; '.join(problems)}"
    if waiting or code < want:
        return "not_yet_due", f"the site holds {code}; {waiting or f'session {want} convenes today ({day})'}"
    return "ok", f"the site holds {code}"
