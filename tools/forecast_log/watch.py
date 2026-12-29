#!/usr/bin/env python3
"""Tell Slack when the daily forecast record has not run (docs/testing/forecast_log.md). A job that never starts can't report itself.
Started by Virginia's calendar job finishing, which Cloudflare's clock starts, so it does not depend on the scheduler it watches. Reads GitHub's own run list; no state source.

  python3 tools/forecast_log/watch.py                        check now, post if a run is missing
  python3 tools/forecast_log/watch.py --now 2027-01-09T12:00:00Z    pretend it is that time (how a missed day is rehearsed)

Exit 0 = checked (and told Slack if needed); 1 = something needed saying and Slack didn't take it.

ASSUMED, how it breaks, what notices:
  * LATE_H: GitHub starts daily jobs hours late. In 457 gaps between daily runs of 8 jobs (to 2026-12-29) the longest was 32.9 h, so 36 h is a missed day and not
    a slow one. If GitHub gets slower this rings too early, and the message shows the hours.
  * a real run is one the schedule started, or one whose title ends "live write" (forecast_log.yml's run-name; test_forecast_log.py holds the two together).
  * a run that failed has told Slack itself, so it counts as having run. A cancelled or timed-out one has not, so it doesn't.
"""
from __future__ import annotations

import datetime
import json
import os
import sys
import time
import urllib.request
from zoneinfo import ZoneInfo

JOB, NAME = "forecast_log.yml", "PA · Votes · Update"
LATE_H = 36
SPOKE = ("success", "failure")


def when(s: str) -> datetime.datetime:
    return datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))


def real(r: dict) -> bool:
    return r["head_branch"] == "main" and (r["event"] == "schedule" or r["display_title"].endswith("live write"))


def last_real(runs: list) -> datetime.datetime | None:
    """When the newest real run that finished was started."""
    return max((when(r["created_at"]) for r in runs if r["conclusion"] in SPOKE and real(r)), default=None)


def message(last, now, page: str) -> str:
    """"" when all is well."""
    if last and now - last <= datetime.timedelta(hours=LATE_H):
        return ""
    seen = f"last ran {last.astimezone(ZoneInfo('America/New_York')):%b %-d, %-I:%M %p} Eastern, {(now - last).total_seconds() / 3600:.0f} hours ago" if last else "has no finished run on GitHub's list"
    return (f"WARN [FORECAST_LOG/TIMING_LAG] {NAME} {seen}, and it should run daily. No site is affected, but a bill that moves before the next run gets no forecast on record. "
            f"To start it, choose Run workflow, then write: {page}")


def runs(repo: str, token: str) -> list:
    req = urllib.request.Request(f"https://api.github.com/repos/{repo}/actions/workflows/{JOB}/runs?branch=main&per_page=100",
                                 headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json", "User-Agent": "forecast-watch"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())["workflow_runs"]


def post(hook: str, text: str) -> None:
    req = urllib.request.Request(hook, data=json.dumps({"text": text}).encode(), headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=10).close()


def check(now, page: str, read, say, pause=time.sleep) -> tuple:
    """(exit code, whether something was posted)."""
    why = None
    for wait in (0, 20, 60):
        pause(wait)
        try:
            text = message(last_real(read()), now, page)
            break
        except Exception as e:  # noqa: BLE001  any failure to read is reported below, by name
            why = e
            print(f"::warning::[API_FAILURE] [forecast_watch] could not read GitHub's run list: {type(e).__name__}: {e}")
    else:
        text = f"WARN [FORECAST_LOG/API_FAILURE] could not check whether {NAME} ran today ({type(why).__name__}). No site is affected. {page}"
    if not text:
        print("the forecast record ran on time")
        return 0, False
    print(text)
    try:
        say(text)
    except Exception as e:  # noqa: BLE001  the hook's address is a secret, so only the kind of error is printed
        print(f"::error::[CRITICAL/API_FAILURE] [forecast_watch] Slack did not take the message: {type(e).__name__}")
        return 1, False
    return 0, True


def main(argv: list) -> int:
    now = when(argv[argv.index("--now") + 1]) if "--now" in argv else datetime.datetime.now(datetime.timezone.utc)
    repo = os.environ["GITHUB_REPOSITORY"]
    code, told = check(now, f"https://github.com/{repo}/actions/workflows/{JOB}", lambda: runs(repo, os.environ["GITHUB_TOKEN"]), lambda t: post(os.environ["SLACK_WEBHOOK_URL"], t))
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
            f.write(f"told={'yes' if told else 'no'}\n")
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
