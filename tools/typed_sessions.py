#!/usr/bin/env python3
"""Finds a session or year typed into the code of a job that runs by itself: right today, wrong the day the session turns.

  python3 tools/typed_sessions.py      exit 1 if one is found without its reason (the pre-push audit runs this)

A new session broke Virginia's checks (#191, #205), California's job (#164) and would have broken New York's in January 2027.
Read: every Python file a scheduled job can reach (the root, states/, legislators/ and the job folders under tools/) and
every scheduled workflow. A session that truly has to be typed in carries `typed-in session:` in a comment within the ten
lines above it, saying why and what will notice when it is out of date. Tests, comments and docstrings are not read."""
from __future__ import annotations

import ast
import glob
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JOB_FOLDERS = ("", "states", "legislators", "tools/incident_log", "tools/metrics_history", "tools/reconciliation",
               "tools/session_archive", "tools/verification", "tools/witness_retention")
# Virginia 20261 · Pennsylvania 2025_0 · California 20252026 · New York 2025 (2024 on: older years are history, not "now")
SESSION = re.compile(r"(20(2[4-9]|[3-9]\d)[1-9]|20(2[4-9]|[3-9]\d)_\d|20(2[4-9]|[3-9]\d)20\d\d|20(2[4-9]|[3-9]\d))")
UNUSED = {"app.py", "xray.py", "shadow_v2.py", "backend_worker.py", "backend_worker_3col_backup.py"}      # CLAUDE.md: old, run by nothing
REASON = "typed-in session:"


def excused(lines: list[str], n: int) -> bool:
    return any(REASON in x for x in lines[max(0, n - 11):n])


def in_python(text: str) -> list[int]:
    return sorted({n.lineno for n in ast.walk(ast.parse(text)) if isinstance(n, ast.Constant)
                   and type(n.value) in (str, int) and SESSION.fullmatch(str(n.value))})


def in_workflow(text: str) -> list[int]:
    """Only a workflow with a live schedule: a job a person starts by hand is told its session by that person."""
    code = [ln.split(" #")[0] if not ln.lstrip().startswith("#") else "" for ln in text.splitlines()]
    if not any(re.match(r"\s*schedule:\s*$", ln) for ln in code):
        return []
    # Quotes are optional in YAML and in shell, so every value on the line is read, quoted or not (PR 388 review).
    return [i for i, ln in enumerate(code, 1) if any(SESSION.fullmatch(w) for w in re.split(r"[\s\"'=,:|()\[\]{}]+", ln))]


def scan(root: str = ROOT) -> tuple[list[str], int]:
    found, read = [], 0
    files = [f for d in JOB_FOLDERS for f in sorted(glob.glob(os.path.join(root, d, "*.py")))]
    for path in files + sorted(glob.glob(os.path.join(root, ".github", "workflows", "*.yml"))):
        name = os.path.basename(path)
        if name in UNUSED or re.match(r"[Tt]est_", name) or name.endswith("_test.py"):
            continue
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        read += 1
        lines = text.splitlines()
        for n in (in_python if name.endswith(".py") else in_workflow)(text):
            if not excused(lines, n):
                found.append(f"{os.path.relpath(path, root)}:{n}: {lines[n - 1].strip()[:120]}")
    return found, read


def main() -> int:
    found, read = scan()
    if not read:
        found = ["no files were read"]
    for f in found:
        print(f"  • {f}")
    print(f"typed_sessions: {'FAILED: take it from the source while running, or say why not' if found else 'OK'} — {read} files read")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
