#!/usr/bin/env python3
"""Does a test in this change fail on the old code and pass on the new? That is the proof that the change does something and that a
test would notice it breaking. Runs the pull request's code, so its job may read the repo and nothing else.

  python3 tools/merge_lock/proof.py origin/main      exit 0 proven or not needed, 1 not proven"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rules  # noqa: E402

STEPS = ".github/workflows/structural_tests.yml"


def git(*a: str, cwd: str = ".") -> str:
    return subprocess.run(["git", *a], check=True, capture_output=True, text=True, cwd=cwd).stdout


def commands(test: str) -> list[str]:
    """How our jobs run this test. A website test needs its source turned into plain JavaScript first, by the lines above it."""
    if test.endswith(".py"):
        with open(test, encoding="utf-8") as fh:
            text = fh.read()
        named = re.findall(r"^(?:async )?def (test_\w+)", text, re.M)
        by_pytest = "__main__" not in text and (re.search(r"^(import pytest|from pytest|class Test)", text, re.M)
                                                or any(len(re.findall(rf"\b{n}\b", text)) == 1 for n in named))      # a test nothing in the file calls
        return [f"python3 -m pytest -q {test}" if by_pytest else f"python3 -u {test}"]    # run the wrong way, it passes without testing anything
    if test.startswith("worker/"):
        return [f"node {test}"]
    with open(STEPS, encoding="utf-8") as fh:
        return [f"node {test}"] if re.search(rf"\bnode {re.escape(test)}(\s|$)", fh.read()) else []


def make_ready(cwd: str) -> None:
    """The site's files our website tests read, made from this copy's own source. Old leftovers go first, so old code can't be tested with a
    new file; one that can't be made is left missing, and only a test that needs it notices."""
    with open(STEPS, encoding="utf-8") as fh:
        lines = [ln.split("   #")[0].strip() for ln in fh]
    ready = [x for x in lines if re.search(r"ts2mjs\.mjs |vite build web --ssr|^echo .*> /tmp/", x)]
    for f in set(re.findall(r"/tmp/\w+\.mjs", "\n".join(ready))):
        if os.path.exists(f):
            os.remove(f)
    subprocess.run(["bash", "-c", "\n".join(ready)], cwd=cwd, capture_output=True, timeout=600, env={**os.environ, "PWD": os.path.abspath(cwd)})


def passes(test: str, cwd: str) -> bool:
    r = subprocess.run(["bash", "-ec", "\n".join(commands(test))], cwd=cwd, capture_output=True, text=True, timeout=600,
                       env={**os.environ, "PWD": os.path.abspath(cwd)})
    print(f"  {'passes' if r.returncode == 0 else 'FAILS '}  {test}" + ("" if r.returncode == 0 else "\n      " + "\n      ".join((r.stdout + r.stderr).strip().splitlines()[-4:])))
    return r.returncode == 0


def verdict(changed: list[tuple[str, str, int]], fails_on_old: list[str], fails_on_new: list[str], tests: list[str]) -> tuple[bool, str]:
    live = [p for s, p, plus in changed if rules.is_live(p) and s != "D" and plus]
    if not live:
        return True, "No live code is added, so there is nothing to prove"
    if fails_on_new:
        return False, "A changed test fails on the new code: " + ", ".join(fails_on_new)
    if fails_on_old:
        return True, "Fails on the old code, passes on the new: " + ", ".join(fails_on_old)
    return False, (f"{len(tests)} changed test(s) pass on the old code too" if tests else "No test changed") + f", for {len(live)} live file(s)"


def main(argv: list[str]) -> int:
    base = git("merge-base", argv[0], "HEAD").strip()
    changed = []
    for ln in git("diff", "--name-status", "--no-renames", base, "HEAD").splitlines():
        s, p = ln.split("\t", 1)
        plus = git("diff", "--numstat", "--no-renames", base, "HEAD", "--", p).split("\t")[0]
        changed.append((s, p, 0 if plus == "0" else 1))
    tests = [p for s, p, _ in changed if s != "D" and rules.TEST.search(p) and not p.startswith("goldens/") and commands(p)]
    old_bad, new_bad = [], []
    if any(rules.is_live(p) for _, p, _ in changed) and tests:
        old = os.path.join(tempfile.mkdtemp(prefix="old_"), "repo")
        git("worktree", "add", "--detach", old, base)
        try:
            for s, p, _ in changed:                  # the new tests and saved answers, on the old code
                if s != "D" and rules.TEST.search(p):
                    os.makedirs(os.path.dirname(os.path.join(old, p)) or old, exist_ok=True)
                    shutil.copy2(p, os.path.join(old, p))
            if os.path.isdir("web/node_modules"):
                os.symlink(os.path.abspath("web/node_modules"), os.path.join(old, "web", "node_modules"))
            site = any(t.endswith(".mjs") and not t.startswith("worker/") for t in tests)
            if site:
                make_ready(".")
            print("On the new code:")
            new_bad = [t for t in tests if not passes(t, ".")]
            if site:
                make_ready(old)
            print("The same tests on the old code:")
            old_bad = [t for t in tests if not passes(t, old)]
        finally:
            subprocess.run(["git", "worktree", "remove", "--force", old], capture_output=True)      # may never have been made; the first error is the one to show
            shutil.rmtree(os.path.dirname(old), ignore_errors=True)
    ok, why = verdict(changed, old_bad, new_bad, tests)
    print(f"{'PROVEN' if ok else 'NOT PROVEN'}: {why}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
