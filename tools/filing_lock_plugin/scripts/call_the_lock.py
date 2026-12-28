#!/usr/bin/env python3
"""Find the bill-tracker repo in this session and hand the event to its lock, tools/hooks/filing_gate.py.

No rule lives here, so there is one copy of the lock and a change to it needs no new plugin. The plugin is on for the owner's
whole Claude account, so it is silent in any session that doesn't hold this repo.
"""
import glob
import json
import os
import subprocess
import sys

REPO = "tucker2331-design/bill-tracker"
LOCK = os.path.join("tools", "hooks", "filing_gate.py")


def is_repo(folder):
    """The address is checked, not only the file, so a stranger's repo can't get its own script run."""
    if not os.path.isfile(os.path.join(folder, LOCK)):
        return False
    r = subprocess.run(["git", "-C", folder, "config", "--get", "remote.origin.url"], capture_output=True, text=True)
    url = r.stdout.strip().removesuffix("/").removesuffix(".git").replace(":", "/")
    return url.endswith("/" + REPO)


def find_repo(starts):
    tried = []
    for start in filter(None, starts):
        folder = os.path.abspath(start)
        while folder not in tried:
            tried.append(folder)
            folder = os.path.dirname(folder)
    if os.environ.get("CLAUDE_CODE_REMOTE") == "true":      # a cloud thread starts in the folder above its repos
        for folder in list(tried):
            if folder != os.sep:
                tried += sorted(glob.glob(os.path.join(glob.escape(folder), "*", "")))
    return next((f for f in tried if is_repo(f)), None)


def main():
    raw = sys.stdin.read()
    repo = find_repo([json.loads(raw).get("cwd"), os.environ.get("CLAUDE_PROJECT_DIR"), os.getcwd()])
    if not repo:
        return 0
    lock = os.path.join(repo, LOCK)
    with open(lock, encoding="utf-8") as fh:
        if "note_message" not in fh.read():                  # an old branch, whose lock can't be called this way
            if json.loads(raw).get("hook_event_name") == "Stop":
                print(json.dumps({"systemMessage": "Filing lock: this branch is too old for it, so this thread was NOT "
                                                   "checked."}))
            return 0
    return subprocess.run([sys.executable, lock, "plugin"], input=raw, text=True).returncode


if __name__ == "__main__":
    sys.exit(main())
