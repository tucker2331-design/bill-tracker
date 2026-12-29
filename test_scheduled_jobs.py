#!/usr/bin/env python3
"""tools/scheduled_jobs.py: every job that starts by itself is explained on docs/architecture/scheduled_jobs.md."""
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from scheduled_jobs import jobs, problems  # noqa: E402

n = 0


def ok(cond, msg):
    global n
    n += 1
    if not cond:
        raise AssertionError(msg)


with tempfile.TemporaryDirectory() as d:
    for fn, text in {
        "a.yml": 'name: "VA · Bills · Update"\non:\n  schedule:\n    - cron: "5 4 * * *"   # daily\n    - cron: \'6 4 * * 1\'\n',
        "b.yml": 'name: "VA · Bills · Check"\non:\n  workflow_run:\n    workflows: ["VA · Bills · Update"]\n    types: [completed]\n',
        "c.yml": 'name: "VA · Bills · Report"\non:\n  workflow_dispatch:\n  # schedule:\n  #   - cron: "1 1 * * *"\n',
    }.items():
        with open(os.path.join(d, fn), "w", encoding="utf-8") as f:
            f.write(text)
    found = jobs(d)
ok(found == {"a.yml": ("VA · Bills · Update", ["5 4 * * *", "6 4 * * 1"], []),
             "b.yml": ("VA · Bills · Check", [], ["VA · Bills · Update"])}, f"a commented-out schedule is not one: {found}")
A = "| **VA · Bills · Update** `a.yml` | reads | the list is old | run it again |\n"
B = "| **VA · Bills · Check** `b.yml` | checks | a bill is missing | see the run |\n"
ok(problems(found, A + B) == [], "both explained")
for page, word in ((A, "doesn't explain"), (A + B + A, "2 times"), (A.replace("Update", "Report") + B, "its title is"),
                   (A.replace("run it again", " ") + B, "three filled"), (A.replace("reads | ", "") + B, "three filled"),
                   (A + B + B.replace("b.yml", "gone.yml"), "no job of that name"),
                   (A + B.replace("**", ""), "can't be read")):
    ok(any(word in p for p in problems(found, page)), f"{word}: {problems(found, page)}")
for text in ("on: {schedule: [{cron: '1 2 * * *'}]}\n", "on:\n  schedule:\n    - {cron: '1 2 * * *'}\n", "on:\n  schedule: *times\n",
             "on: {workflow_run: {workflows: [x], types: [completed]}}\n"):
    with tempfile.TemporaryDirectory() as d:
        with open(os.path.join(d, "a.yml"), "w", encoding="utf-8") as f:
            f.write('name: "VA · Bills · Update"\n' + text)
        ok(any("can't read" in p for p in problems(jobs(d), A)), f"a trigger written another way is reported, not missed: {text}")
r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "scheduled_jobs.py"), "--check"], capture_output=True, text=True)
ok(r.returncode == 0, f"the real page explains every real job:\n{r.stdout}{r.stderr}")
ok("cron" in subprocess.run([sys.executable, os.path.join(ROOT, "tools", "scheduled_jobs.py")], capture_output=True, text=True).stdout,
   "without --check it prints when each job starts")
print(f"scheduled_jobs: {n} checks passed")
