#!/usr/bin/env python3
"""Tell Slack when a day of the forecast record is missing, or when a failed run's own message never arrived (docs/testing/forecast_log.md).
Started by Virginia's calendar job finishing, which Cloudflare's clock starts, so it does not depend on the job it watches. It does not trust that job's word either: it looks
for the day's seal on GitHub, which exists only once the day was saved, read back and sealed. Reads GitHub only; no state source.

  python3 tools/forecast_log/watch.py look [--now 2027-01-09T12:00:00Z]    writes `key` (empty = all well) for the workflow, and the message to the file $SAY
  python3 tools/forecast_log/watch.py say                                  posts the file $SAY; exit 1 if Slack didn't take it, which leaves it to be sent again next time

ASSUMED, how it breaks, what notices:
  * LATE_H: with GitHub's late clock alone, 457 gaps between daily runs of 8 jobs (to 2026-12-29) were at most 32.9 h, so 36 h is a missed day and not a slow one.
  * a run that failed tells Slack in its step TELLS; if that step didn't succeed, this does. test_forecast_log.py holds the two files' names together.
  * if Slack itself is down, this run fails, GitHub emails about the failed run, and the message is sent at the first later run that gets through.
"""
from __future__ import annotations

import datetime
import http.client
import json
import os
import sys
import time
import urllib.request
from zoneinfo import ZoneInfo

JOB, SELF, NAME = "forecast_log.yml", "forecast_watch.yml", "PA · Votes · Update"
TELLS = "Tell Slack the job failed"
LATE_H = 36
NET = (OSError, http.client.HTTPException, ValueError, KeyError)       # no connection, a refusal, a broken answer, a missing setting or field; a mistake in the code still stops the run


def day_stream(name: str) -> str:
    """The stream every finished run adds one entry to."""
    return f"{name[:2].upper()} · day"


def when(s: str) -> datetime.datetime:
    return datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))


def real(r: dict) -> bool:
    return r["head_branch"] == "main" and (r["event"] == "schedule" or r["display_title"].endswith("live write"))


def _get(path: str, token: str):
    req = urllib.request.Request(f"https://api.github.com/repos/{path}", headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json", "User-Agent": "forecast-watch"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def runs(repo: str, token: str, job: str = JOB) -> list:
    return _get(f"{repo}/actions/workflows/{job}/runs?branch=main&per_page=50", token)["workflow_runs"]


def last_day(commits: list, stream: str) -> datetime.datetime | None:
    """When GitHub received the newest seal of a finished day."""
    got = [when(c["commit"]["committer"]["date"]) for c in commits for ln in c["commit"]["message"].splitlines() if ln.startswith("{") and json.loads(ln)["stream"] == stream]
    return max(got, default=None)


def messages(last, now, newest_failed, told_by_itself, page: str) -> dict:
    """{key: message}; empty when all is well. newest_failed: the newest finished real run if it failed, else None."""
    out = {}
    if not last or now - last > datetime.timedelta(hours=LATE_H):
        seen = f"last saved a day {last.astimezone(ZoneInfo('America/New_York')):%b %-d, %-I:%M %p} Eastern, {(now - last).total_seconds() / 3600:.0f} hours ago" if last else "has not saved a day yet"
        out[f"missed-{last:%Y%m%d%H%M}" if last else "missed-never"] = (f"WARN [FORECAST_LOG/TIMING_LAG] {NAME} {seen}, and it should every day. No site is affected, but bills that move and co-sponsors "
                                                                      f"who sign before the next save go unrecorded. To start it, choose Run workflow, then write: {page}")
    if newest_failed and not told_by_itself:
        out[f"failed-{newest_failed['id']}"] = f"WARN [FORECAST_LOG/API_FAILURE] {NAME} failed, and its own message did not reach Slack. No site is affected. {newest_failed['html_url']}"
    return out


def look(repo: str, token: str, now, get=_get) -> dict:
    page = f"https://github.com/{repo}/actions/workflows/{JOB}"
    refs = get(f"{repo}/git/matching-refs/seals/pa", token)
    head = next((r["object"]["sha"] for r in refs if r["ref"] == "refs/seals/pa"), None)
    last = last_day(get(f"{repo}/commits?sha={head}&per_page=100", token), day_stream("pa")) if head else None
    ended = [r for r in get(f"{repo}/actions/workflows/{JOB}/runs?branch=main&per_page=50", token)["workflow_runs"] if real(r) and r["conclusion"] in ("success", "failure")]
    newest = max(ended, key=lambda r: r["created_at"], default=None)
    failed, told = (newest if newest and newest["conclusion"] == "failure" else None), True
    if failed:
        steps = [s for j in get(f"{repo}/actions/runs/{failed['id']}/jobs", token)["jobs"] for s in j["steps"]]
        told = any(s["name"] == TELLS and s["conclusion"] == "success" for s in steps)
    return messages(last, now, failed, told, page)


def post(hook: str, text: str) -> None:
    req = urllib.request.Request(hook, data=json.dumps({"text": text}).encode(), headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=10).close()


def patiently(do, what: str, pause=time.sleep):
    """(result, None) or (None, the last error), after three tries. Only the kind of error is printed: an address can be a secret."""
    err = None
    for wait in (0, 15, 45):
        pause(wait)
        try:
            return do(), None
        except NET as e:       # reported by both callers
            err = e
            print(f"::warning::[WARN/API_FAILURE] [forecast_watch] {what} failed: {type(e).__name__}")
    return None, err


def main(argv: list) -> int:
    if argv[:1] == ["say"]:
        with open(os.environ["SAY"], encoding="utf-8") as f:
            text = f.read()
        _done, err = patiently(lambda: post(os.environ["SLACK_WEBHOOK_URL"], text), "posting to Slack")
        if err:
            print(f"::error::[CRITICAL/API_FAILURE] [forecast_watch] Slack did not take the message; it will be sent again at the next check: {text}")
        return 1 if err else 0
    now = when(argv[argv.index("--now") + 1]) if "--now" in argv else datetime.datetime.now(datetime.timezone.utc)
    repo = os.environ["GITHUB_REPOSITORY"]
    found, err = patiently(lambda: look(repo, os.environ["GITHUB_TOKEN"], now), "reading GitHub")
    if err:
        found = {"unreadable": f"WARN [FORECAST_LOG/API_FAILURE] could not check whether {NAME} saved its day ({type(err).__name__}). No site is affected. https://github.com/{repo}/actions"}
    print("\n".join(found.values()) if found else "the forecast record is up to date")
    with open(os.environ["SAY"], "w", encoding="utf-8") as f:
        f.write("\n".join(found.values()))
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
        f.write(f"key={'_'.join(sorted(found))}\nday={now.astimezone(ZoneInfo('America/New_York')).date()}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
