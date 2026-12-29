#!/usr/bin/env python3
"""Has today's forecast run already been done? Two clocks start the job (Cloudflare's on time, GitHub's hours late), and only the first may do the work.
Runs share one concurrency group, so by the time this asks, any earlier run has ended. A person's own `write` run doesn't ask.

Writes go=yes or go=no. No = a real run already succeeded today (Eastern). A failed run gets one more try from the later clock.
ASSUMED: if GitHub's list can't be read, run. A second run in a day would only add bills not yet on record, while a wrongly skipped day can't be had later.
"""
from __future__ import annotations

import datetime
import os
import sys
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import watch  # noqa: E402

DAY = ZoneInfo("America/New_York")


def done_today(runs: list, me: int, now: datetime.datetime) -> bool:
    """A run still shown as in progress is an earlier one that has just ended: the concurrency group lets only one work at a time."""
    return any(r["id"] != me and watch.real(r) and (r["conclusion"] == "success" or r["status"] == "in_progress")
               and watch.when(r["created_at"]).astimezone(DAY).date() == now.astimezone(DAY).date() for r in runs)


def main() -> int:
    try:
        done = done_today(watch.runs(os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_TOKEN"]), int(os.environ["GITHUB_RUN_ID"]), datetime.datetime.now(datetime.timezone.utc))
    except Exception as e:  # noqa: BLE001  said below; the run goes ahead
        print(f"::warning::[WARN/API_FAILURE] [forecast_once] could not read GitHub's run list, so this run goes ahead: {type(e).__name__}: {e}")
        done = False
    print("today's run is already done; nothing to do" if done else "today's run has not been done; going ahead")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
        f.write(f"go={'no' if done else 'yes'}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
