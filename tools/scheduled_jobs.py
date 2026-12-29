#!/usr/bin/env python3
"""Every job that starts by itself, and when, read from the workflow files. (2026-12-29)

  python3 tools/scheduled_jobs.py           print each job and when it starts (nothing to keep up to date by hand)
  python3 tools/scheduled_jobs.py --check   docs/architecture/scheduled_jobs.md must explain exactly these jobs: one row
                                            each, by its real title and file, with what it does, what red means, what to do

WHY. A job nobody has explained is an alarm nobody can act on. The page holds no times, because typed-in times go stale.
"By itself" = a `schedule:` cron, or `workflow_run:` (started by another job finishing).
"""
from __future__ import annotations

import os
import re
import sys
from typing import Dict, List, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from workflow_names import run_triggers, title_of  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = os.path.join(ROOT, "docs", "architecture", "scheduled_jobs.md")
UNREADABLE = "written in a way this tool can't read"
ROW = re.compile(r"^\| \*\*(?P<title>[^*]+)\*\* `(?P<file>[\w.-]+\.ya?ml)` \|(?P<cells>.*)\|\s*$")


def jobs(folder: str = "") -> Dict[str, Tuple[str, List[str], List[str]]]:
    """{file: (title, [cron], [title of the job that starts it])} for every job that starts by itself."""
    folder = folder or os.path.join(ROOT, ".github", "workflows")
    out = {}
    for fn in sorted(os.listdir(folder)):
        if not fn.endswith((".yml", ".yaml")):
            continue
        with open(os.path.join(folder, fn), encoding="utf-8") as f:
            text = "\n".join(ln for ln in f.read().splitlines() if not ln.lstrip().startswith("#"))
        crons = re.findall(r"^\s*-\s*cron\s*:\s*['\"]?([^'\"#\n]+?)['\"]?\s*(?:#.*)?$", text, re.M)
        after = list(run_triggers(text)) if re.search(r"\bworkflow_run\b", text) else []
        # A trigger that is there but can't be read still counts as a job, marked, so it is never quietly missed.
        if re.search(r"^\s*[\"']?schedule[\"']?\s*:|\bcron[\"']?\s*:", text, re.M) and not crons:
            crons = [UNREADABLE]
        if re.search(r"\bworkflow_run[\"']?\s*:", text) and not after:
            after = [UNREADABLE]
        if crons or after:
            out[fn] = (title_of(text) or fn, crons, after)
    return out


def problems(found: Dict[str, Tuple[str, List[str], List[str]]], page: str) -> List[str]:
    out, seen = [], []
    out += [f"{fn}: its schedule is {UNREADABLE}" for fn, (_, crons, after) in found.items() if UNREADABLE in crons + after]
    for line in page.splitlines():
        m = ROW.match(line)
        if not m:
            if re.match(r"^\| .*`[\w.-]+\.ya?ml` \|", line):
                out.append(f"a row that can't be read: {line[:80]}")
            continue
        fn, cells = m["file"], [c.strip() for c in m["cells"].split("|")]
        seen.append(fn)
        if fn not in found:
            out.append(f"{fn}: on the page, but no job of that name starts by itself any more")
        elif found[fn][0] != m["title"]:
            out.append(f"{fn}: the page calls it \"{m['title']}\", its title is \"{found[fn][0]}\"")
        if len(cells) != 3 or not all(cells):
            out.append(f"{fn}: needs three filled cells (what it does, what red means, what to do)")
    out += [f"{fn}: \"{found[fn][0]}\" starts by itself and the page doesn't explain it" for fn in found if fn not in seen]
    out += [f"{fn}: on the page {seen.count(fn)} times" for fn in sorted(set(seen)) if seen.count(fn) > 1]
    return out


def main(argv: List[str]) -> int:
    found = jobs()
    if "--check" not in argv:
        for fn, (title, crons, after) in sorted(found.items(), key=lambda x: x[1][0]):
            when = [f"cron {c} (UTC)" for c in crons] + [f"after \"{a}\"" for a in after]
            print(f"{title}\n    {fn}: {'; '.join(when)}")
        print("\nGitHub starts these late, often by hours. Which ones Cloudflare's clock starts on time, and how often a "
              "state's jobs really work: docs/knowledge/lis_api_safety.md")
        return 0
    with open(PAGE, encoding="utf-8") as f:
        bad = problems(found, f.read())
    for b in bad:
        print(f"✗ {b}")
    print(f"scheduled jobs: {len(found)} start by themselves, {len(bad)} problem(s) on {os.path.relpath(PAGE, ROOT)}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
