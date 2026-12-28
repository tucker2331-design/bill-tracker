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
old session stays up. CANNOT CATCH a session whose time has come, that really holds bills, and that the source names by mistake."""
from __future__ import annotations

import datetime
import re
from typing import Optional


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
