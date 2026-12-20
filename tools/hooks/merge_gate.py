#!/usr/bin/env python3
"""Merge gate (Claude Code PreToolUse hook on Bash and the GitHub merge tool).

Owner, 2026-12-19: the live legislator page shipped without matching the approved demo, under a standing "merge when
green" — green meant the tests passed, and no test compared the page with the design. Now one does
(.github/workflows/design_match.yml, job `design-match`), and this hook makes it a precondition of every merge:
a merge command is refused unless the pull request's head commit has a `design-match` check that SUCCEEDED.

Fails closed: if the PR, its head commit or its checks cannot be read, the merge is refused with the reason. A check
still running is a refusal too ("wait for it"), never a pass.

Reads the hook event (JSON) on stdin. Exit 0 = allow; exit 2 = block, reason on stderr (shown to Claude).
"""
import json
import re
import subprocess
import sys

REQUIRED = "design-match"
# `gh api ... repos/<owner>/<repo>/pulls/<n>/merge` (the REST merge), and `gh pr merge <n>` for completeness
REST = re.compile(r"repos/([\w.-]+)/([\w.-]+)/pulls/(\d+)/merge\b")
PORCELAIN = re.compile(r"\bgh\s+pr\s+merge\b")


def gh(path: str) -> dict:
    out = subprocess.run(["gh", "api", path], capture_output=True, text=True, timeout=30)
    if out.returncode != 0:
        raise RuntimeError(f"gh api {path} failed: {out.stderr.strip()[:200]}")
    return json.loads(out.stdout)


def verdict(owner: str, repo: str, number: str) -> str | None:
    """None = allowed; otherwise the reason the merge is refused."""
    try:
        pr = gh(f"repos/{owner}/{repo}/pulls/{number}")
        sha = pr["head"]["sha"]
        runs = gh(f"repos/{owner}/{repo}/commits/{sha}/check-runs?per_page=100").get("check_runs", [])
    except Exception as e:  # fail closed: an unreadable PR is not a green PR
        return f"could not read PR #{number} or its checks ({e}); merge refused until they can be read"
    mine = [r for r in runs if r.get("name") == REQUIRED]
    if not mine:
        return (f"PR #{number} head {sha[:7]} has no `{REQUIRED}` check. Every merge needs the design-match check "
                f"(.github/workflows/design_match.yml) to have run and passed on the head commit.")
    latest = max(mine, key=lambda r: r.get("started_at") or "")
    if latest.get("status") != "completed":
        return f"`{REQUIRED}` is still {latest.get('status')} on {sha[:7]}; wait for it to finish, then merge."
    if latest.get("conclusion") != "success":
        return (f"`{REQUIRED}` concluded {latest.get('conclusion')} on {sha[:7]}: the site does not match an approved "
                f"design pixel for pixel. Fix the page (never the approved file) until it passes. {latest.get('html_url', '')}")
    return None


def main() -> int:
    try:
        event = json.load(sys.stdin)
    except Exception as e:
        # not a hook event we understand: nothing to gate, but say so (no silent pass)
        print(f"merge gate: unreadable hook input ({e}); not a merge command, allowed", file=sys.stderr)
        return 0
    tool = event.get("tool_name", "")
    inp = event.get("tool_input", {}) or {}
    if tool == "Bash":
        cmd = inp.get("command", "")
        m = REST.search(cmd)
        if m and re.search(r"(-X\s*PUT|--method\s+PUT|-XPUT)", cmd):
            reason = verdict(*m.groups())
        elif PORCELAIN.search(cmd):
            reason = "use the REST merge (`gh api -X PUT repos/<owner>/<repo>/pulls/<n>/merge`) so the design-match gate can check it"
        else:
            return 0
    elif tool.endswith("merge_pull_request"):
        reason = verdict(str(inp.get("owner", "")), str(inp.get("repo", "")), str(inp.get("pullNumber", inp.get("pull_number", ""))))
    else:
        return 0
    if reason:
        print(f"MERGE BLOCKED (design-match gate): {reason}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
