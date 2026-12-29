#!/usr/bin/env python3
"""Tells Slack what the daily page check found, and notices when the check itself didn't happen (docs/testing/page_check.md).

  python3 tools/page_check/report.py tell <folder>    one message for each problem in the states' result files; exit 1 if Slack didn't take one
  python3 tools/page_check/report.py look             writes `key` (empty = all well) for page_watch.yml, and the message to the file $SAY
  python3 tools/page_check/report.py say              posts the file $SAY

`tell` never takes a missing file, a missing kind of page or a short count for a clean day: each is a problem of its own. Every state with a site
(a wrangler file) must answer, so a state left out of the job is noticed too. Reads our own files and GitHub's run list; no state source.

ASSUMED, how it breaks, what notices:
  * LATE_H: GitHub starts daily jobs late, but 457 gaps between runs of 8 jobs were at most 32.9 h (forecast_log/watch.py), so 36 h is a missed day.
  * two faults are one problem when their words match with the numbers and page names taken out. If that is too narrow it sends more messages, never fewer.
"""
from __future__ import annotations

import collections
import datetime
import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..")
sys.path.insert(0, os.path.join(HERE, "..", "forecast_log"))
import watch  # noqa: E402  how this repo asks GitHub and posts to Slack

JOB, TELLS = "page_check.yml", "Tell Slack about each problem"
KINDS = {"bills": "bill pages", "war-room": "War Room bill pages", "legislators": "member pages"}
LATE_H = 36
AT_MOST = 6          # messages in one go; the last one then says how many problems are left and where they are listed


def states(root: str = ROOT) -> list:
    """Every state with a site: the ones the site's own settings files name."""
    out = set()
    for f in glob.glob(os.path.join(root, "wrangler*.toml")):
        with open(f, encoding="utf-8") as fh:
            out.update(re.findall(r'^\s*BILL_TRACKER_STATE\s*=\s*"([A-Z]+)"', fh.read(), re.M))
    if not out:
        raise SystemExit("no wrangler file names a state")
    return sorted(out)


def alike(what: str) -> str:
    return re.sub(r"/[\w%./-]+|\d+", "…", what)


def problems(st: str, got: dict | None) -> list:
    """[(what happened in words, [pages])] for one state. Empty only when every page the sheets list was opened and was fine."""
    if got is None:
        return [("the check stopped partway or never started, so nothing is known about its pages today", [])]
    out: list = []
    counts, found = got.get("steps") or {}, got["problems"]
    if not counts:      # the opener itself gave up: one problem, with its own reason
        why = "; ".join(p["what"] for p in found if p["where"] == "steps") or "no reason was given"
        out.append((f"none of its bill or member pages were opened: {why}", []))
        found = [p for p in found if p["where"] != "steps"]
    for kind, name in KINDS.items() if counts else ():
        want, did = (counts.get("expected") or {}).get(kind), (counts.get("opened") or {}).get(kind)
        if not want or did is None:
            out.append((f"no {name} were opened", []))
        elif did < want:
            out.append((f"only {did:,} of {want:,} {name} were opened", []))
    groups: dict = collections.defaultdict(list)
    for p in found:
        groups[alike(p["what"])].append(p)
    for ps in groups.values():
        pages = list(dict.fromkeys(re.sub(r"^(?:phone|desktop) ", "", p["where"]) for p in ps))      # "phone /calendar" and "desktop /calendar" are one page
        out.append((f"{len(pages):,} page{'s' if len(pages) != 1 else ''}: {ps[0]['what']}", pages))
    return out


def lines(results: dict, url: str) -> list:
    """The messages to send, one per problem; the same problem in several states is one."""
    same: dict = collections.OrderedDict()
    for st, got in results.items():
        for words, pages in problems(st, got):
            same.setdefault(alike(words), []).append((st, words, pages))
    out = []
    for hits in same.values():
        kind = "API_FAILURE" if not any(p for *_, p in hits) else "DATA_ANOMALY"
        said = "; ".join(f"{st}, {words}" + (f" (such as {', '.join(pages[:3])})" if pages else "") for st, words, pages in hits)
        out.append(f"WARN [PAGE_CHECK/{kind}] {said}. {url}")
    if len(out) > AT_MOST:
        out = out[:AT_MOST - 1] + [f"WARN [PAGE_CHECK/DATA_ANOMALY] {len(out) - AT_MOST + 1} more problems on the sites' pages; the run lists them all: {url}"]
    return out


def read(folder: str) -> dict:
    """{state: its result, or None when there is no whole result}"""
    out: dict = {}
    for st in states():
        try:
            with open(os.path.join(folder, f"{st}.json"), encoding="utf-8") as f:
                got = json.load(f)
            out[st] = got if got.get("state") == st and isinstance(got.get("problems"), list) else None
        except (OSError, ValueError, AttributeError) as e:      # told below as "stopped partway"
            print(f"::warning::[WARN/API_FAILURE] [page_check] {st}: no result to read ({type(e).__name__})")
            out[st] = None
    return out


def tell(folder: str, url: str, hook: str | None) -> int:
    """hook: Slack's address, or None for a test run. An EMPTY one is a real run whose address is gone: never a quiet pass."""
    results = read(folder)
    for st, got in results.items():
        for words, pages in problems(st, got):
            print(f"{st}: {words}" + "".join(f"\n    {p}" for p in pages))
    todo, failed = lines(results, url), 0
    for text in todo:
        print(text)
        if hook and watch.patiently(lambda t=text: watch.post(hook, t), "posting to Slack")[1]:
            failed += 1
    print(f"{len(todo)} problem(s)" + ("; not sent, this is a test run" if hook is None else "") if todo else f"every page of {', '.join(results)} opened and was fine")
    if hook == "":
        print("::error::[CRITICAL/API_FAILURE] [page_check] SLACK_WEBHOOK_URL is empty in GitHub's settings, so nobody can be told what the pages say")
        return 1
    if failed:
        print(f"::error::[CRITICAL/API_FAILURE] [page_check] Slack did not take {failed} of {len(todo)} messages; page_watch.yml says so at its next look")
    return 1 if failed else 0


def told(jobs: list) -> bool:
    return any(s["name"] == TELLS and s["conclusion"] == "success" for j in jobs for s in j["steps"])


def look(repo: str, token: str, now, get=watch._get) -> dict:
    """{key: message}; empty when a real run told what it found in the last LATE_H hours and the newest one did too."""
    page = f"https://github.com/{repo}/actions/workflows/{JOB}"
    ended = sorted((r for r in get(f"{repo}/actions/workflows/{JOB}/runs?branch=main&per_page=50", token)["workflow_runs"] if watch.real(r) and r["status"] == "completed"),
                   key=lambda r: r["created_at"], reverse=True)
    last = None
    for i, r in enumerate(ended[:5]):
        if told(get(f"{repo}/actions/runs/{r['id']}/jobs", token)["jobs"]):
            last = watch.when(r["created_at"])
            break
        if i == 0:
            first = r
    if last and now - last <= datetime.timedelta(hours=LATE_H):
        return {} if last == watch.when(ended[0]["created_at"]) else {f"untold-{first['id']}": f"WARN [PAGE_CHECK/API_FAILURE] the daily page check ran but could not say what it found. {first['html_url']}"}
    seen = f"last finished {(now - last).total_seconds() / 3600:.0f} hours ago" if last else "has not finished in its last runs"
    return {f"missed-{last:%Y%m%d%H%M}" if last else "missed-never": f"WARN [PAGE_CHECK/TIMING_LAG] the daily page check {seen}, so nobody has opened every page of the sites since. To start it, choose Run workflow, then write: {page}"}


def main(argv: list) -> int:
    if argv[:1] == ["tell"]:
        return tell(argv[1], os.environ.get("RUN_URL", ""), os.environ.get("SLACK_WEBHOOK_URL", "").strip() if os.environ.get("REAL") == "true" else None)
    if argv[:1] == ["say"]:
        with open(os.environ["SAY"], encoding="utf-8") as f:
            text = f.read()
        if watch.patiently(lambda: watch.post(os.environ["SLACK_WEBHOOK_URL"], text), "posting to Slack")[1]:
            print(f"::error::[CRITICAL/API_FAILURE] [page_watch] Slack did not take the message; it will be sent again at the next look: {text}")
            return 1
        return 0
    now, repo = datetime.datetime.now(datetime.timezone.utc), os.environ["GITHUB_REPOSITORY"]
    found, err = watch.patiently(lambda: look(repo, os.environ["GITHUB_TOKEN"], now), "reading GitHub")
    if err:
        found = {"unreadable": f"WARN [PAGE_CHECK/API_FAILURE] could not check whether the daily page check ran ({type(err).__name__}). https://github.com/{repo}/actions"}
    print("\n".join(found.values()) if found else "the page check ran and said what it found")
    with open(os.environ["SAY"], "w", encoding="utf-8") as f:
        f.write("\n".join(found.values()))
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
        f.write(f"key={'_'.join(sorted(found))}\nday={now:%Y-%m-%d}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
