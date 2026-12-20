"""Is each outside source still MOVING? (source register open loop, 2026-12-20; audit #181)

WHY THIS EXISTS. Every outside check compares our published copy with the source. A source that stops changing
matches our copy perfectly, so it passes. That is how LIS's HISTORY.CSV sat frozen from 2026-07-30 to 2026-12-19
with Health green: the other LIS files kept regenerating every night and nothing compared them.

THE REFEREES (both are data the source itself publishes; no table a person keeps up, Standard #8):
  1. SIBLINGS. Files one publisher regenerates in the same run must keep moving together. Measured 2026-12-20 on
     lis.blob.core.windows.net/lisfiles/20271/: BILLS.CSV, Sponsors.csv, Summaries.csv, VOTE.CSV, Members.csv and
     CommitteeMembers.csv were all last modified within 1 second of 00:00 UTC that night (VOTE.CSV is 14 bytes, a bare
     header, and was still rewritten), while HISTORY.CSV read 2026-07-30 01:00. A file more than STALE_AFTER behind its
     newest sibling has missed its publisher's runs.
  2. THE CLOCK. The newest file of a publisher must itself be younger than STALE_AFTER. Measured cadences: LIS nightly
     (above); PA's Bill History export hourly (it says "hourly, Monday through Friday" and was also stamped Sunday
     2026-12-20 9:30 ET); CA's pubinfo_daily_<Day>.zip every day of the week (all seven present, newest Sun 04:20).
     Every measured cadence is at most a day, so STALE_AFTER = 2 days is at least one whole missed cycle for each.

HOW IT BREAKS, AND WHAT NOTICES:
  - A publisher that moves to a slower cadence (weekly) would read stale. That is news, not noise: the code's
    "how fresh can this data be" assumption changed, and a person should know.
  - The siblings rule assumes the moving files regenerate TOGETHER. `together` reports whether the newest file still
    has a sibling stamped within TOGETHER of it; when it stands alone, the verdict says the assumption broke (shown,
    never silently passed).
  - A file we could not read this run has no stamp. It is listed as `absent` (LIS's DOCKET.CSV does not exist for a
    session before its first docket), never counted as fresh.
  - CONTENT that freezes while its stamp keeps moving is NOT caught here. VA's HISTORY.CSV content is checked against
    BILLS.CSV by date (`history_behind_lis`, bill_events_fill.py); an in-session content referee per state (meetings
    held vs actions recorded) is the open residual (docs/architecture/state_source_register.md).

Pure: no I/O. Callers pass the stamps they already hold (zero extra requests to any source).
"""
from __future__ import annotations

import datetime as _dt
from email.utils import parsedate_to_datetime
from typing import Dict, List, Optional

STALE_AFTER = _dt.timedelta(days=2)
TOGETHER = _dt.timedelta(hours=1)


def parse_http_date(value: Optional[str]) -> Optional[_dt.datetime]:
    """An HTTP Last-Modified ("Sun, 20 Dec 2026 00:00:01 GMT") as an aware UTC datetime; None when absent or
    unreadable (never a made-up time: an unreadable stamp is `absent`, not fresh)."""
    if not value:
        return None
    try:
        d = parsedate_to_datetime(value)
    except (TypeError, ValueError, IndexError):
        return None
    if d is None:
        return None
    return d.replace(tzinfo=_dt.timezone.utc) if d.tzinfo is None else d.astimezone(_dt.timezone.utc)


def _days(td: _dt.timedelta) -> float:
    return round(td.total_seconds() / 86400, 1)


def judge(stamps: Dict[str, Optional[_dt.datetime]], now: _dt.datetime) -> dict:
    """{name: last-modified or None} -> the verdict. `stale` names every file that stopped moving: behind its newest
    sibling by more than STALE_AFTER, or ALL of them when the newest is itself older than STALE_AFTER."""
    known = {k: v for k, v in stamps.items() if v is not None}
    absent = sorted(k for k, v in stamps.items() if v is None)
    if not known:
        return {"verdict": "unknown", "files": 0, "absent": absent, "stale": {}, "newest_utc": None,
                "together": None, "why": "no file carried a readable stamp this run"}
    newest = max(known.values())
    behind = {k: _days(newest - v) for k, v in known.items() if newest - v > STALE_AFTER}
    stale = dict(behind)
    publisher_stale = now - newest > STALE_AFTER
    if publisher_stale:
        stale.update({k: _days(now - v) for k, v in known.items()})
    fresh = [v for k, v in known.items() if k not in behind]
    # The newest file must have at least one sibling from the same run. One file a night late is still judged by the
    # STALE_AFTER rule above; the newest standing ALONE means the files no longer regenerate together at all.
    near = sum(1 for v in fresh if newest - v <= TOGETHER)
    together = near >= 2 if len(fresh) > 1 else None
    why: List[str] = []
    if publisher_stale:
        why.append(f"the newest file is {_days(now - newest)} days old")
    if behind:
        why.append("; ".join(f"{k} is {d} days behind the newest file" for k, d in sorted(behind.items())))
    if together is False:
        why.append(f"the newest file has no sibling within {int(TOGETHER.total_seconds() // 60)} min of it, so the "
                   f"files no longer regenerate together: the siblings rule needs review")
    verdict = "fail" if stale else ("unknown" if together is False else "pass")
    return {"verdict": verdict, "files": len(known), "absent": absent, "stale": stale,
            "newest_utc": newest.astimezone(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "together": together, "why": "; ".join(why)}


def payload(j: dict) -> dict:
    """The verdict as completeness-payload keys (the Health page reads these). feeds_stale is None (UNKNOWN, no
    reading) when nothing could be judged, never 0."""
    return {"feeds_stale": None if j["verdict"] == "unknown" and not j["files"] else len(j["stale"]),
            "feeds_stale_of": j["files"], "feeds_stale_days": j["stale"], "feeds_absent": j["absent"],
            "feeds_newest_utc": j["newest_utc"], "feeds_together": j["together"], "feeds_why": j["why"]}


def vote_stamp(last_modified: Optional[str], now: _dt.datetime) -> dict:
    """VA's nightly-rewritten VOTE.CSV stamp only; a fresh stamp does not prove fresh vote content.

    Even an empty new-session header is restamped nightly (measured 2026-12-20), so no minimum vote count.
    Missing or future stamps are unknown, never false-fresh. Uses no extra request.
    """
    stamp = parse_http_date(last_modified)
    if stamp is None:
        return {"verdict": "unknown", "age_min": -1, "why": "no readable VOTE.CSV Last-Modified this run"}
    age = now - stamp
    if age.total_seconds() < 0:
        return {"verdict": "unknown", "age_min": -1, "why": "VOTE.CSV Last-Modified is in the future"}
    minutes = round(age.total_seconds() / 60, 1)
    stale = age > STALE_AFTER
    return {"verdict": "fail" if stale else "pass", "age_min": minutes,
            "why": f"VOTE.CSV was last modified {minutes:.0f} min ago"}
