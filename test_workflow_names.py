#!/usr/bin/env python3
"""tools/workflow_names.py: every workflow follows the naming schema (pre-push audit point 20)."""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from workflow_names import problems, run_triggers, title_of  # noqa: E402

fails = 0


def check(name, cond):
    global fails
    print(("PASS " if cond else "FAIL ") + name)
    fails += 0 if cond else 1


def wf(title, trigger=None):
    body = f'name: "{title}"\non:\n'
    body += f'  workflow_run:\n    workflows: ["{trigger}"]\n' if trigger else "  workflow_dispatch:\n"
    return body + "jobs: {}\n"


check("standard title passes", problems({"a.yml": wf("VA · Calendar · Update")}) == [])
check("descriptor after an em dash passes", problems({"a.yml": wf("VA · Calendar · Check — every meeting action has a time")}) == [])
check("multi-word What and Kind pass", problems({"a.yml": wf("VA · War Room · Incident record")}) == [])
check("US, ALL and MASTER pass", problems({"a.yml": wf("US · Bills · Update"), "b.yml": wf("ALL · Code · Test"),
                                            "c.yml": wf("MASTER · Health · Watch")}) == [])
check("territory code passes", problems({"a.yml": wf("PR · Bills · Update")}) == [])
check("an invented name fails", len(problems({"a.yml": wf("🤖 Mastermind Ghost Worker 2")})) == 1)
check("a Kind outside the list fails", len(problems({"a.yml": wf("VA · Calendar · Sentinel")})) == 1)
check("a What outside the list fails", len(problems({"a.yml": wf("VA · Section 9 · Check")})) == 1)
check("an unknown jurisdiction fails", len(problems({"a.yml": wf("ZZ · Bills · Update")})) == 1)
check("a list of states fails", len(problems({"a.yml": wf("PA CA NY · Health · Watch")})) == 1)
check("emoji in front fails", len(problems({"a.yml": wf("🛡️ VA · Calendar · Check")})) == 1)
check("duplicate titles fail", any("also used" in p for p in problems({"a.yml": wf("VA · Bills · Update"),
                                                                     "b.yml": wf("VA · Bills · Update")})))
check("workflow_run naming a real title passes", problems({"a.yml": wf("VA · Calendar · Update"),
                                                           "b.yml": wf("VA · Calendar · Check", "VA · Calendar · Update")}) == [])
check("workflow_run naming a renamed-away title fails",
      any("never fire" in p for p in problems({"a.yml": wf("VA · Calendar · Update"),
                                              "b.yml": wf("VA · Calendar · Check", "🤖 Mastermind Ghost Worker 2")})))
check("block-list workflow_run is read", run_triggers("on:\n  workflow_run:\n    workflows:\n      - \"X · Y\"\n      - Z\n") == ["X · Y", "Z"])
check("title unquoted", title_of("name: VA · Bills · Update\n") == "VA · Bills · Update")
check("title double-quoted", title_of('name: "VA · Bills · Update"\n') == "VA · Bills · Update")
check("title single-quoted with trailing comment", title_of("name: 'VA · Bills · Update'  # note\n") == "VA · Bills · Update")
check("a # inside quotes stays in the title", title_of('name: "VA · Bills · Update — run #1"\n') == "VA · Bills · Update — run #1")
check("unquoted title loses its trailing comment", title_of("name: VA · Bills · Update # note\n") == "VA · Bills · Update")
check("missing name fails", problems({"a.yml": "on: push\n"}) == ["a.yml: no top-level name"])
r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "workflow_names.py")], capture_output=True, text=True)
check("the repo's own workflows pass", r.returncode == 0)
print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
