#!/usr/bin/env python3
"""The lock inside a thread: it may not stop until what it learned is filed.

Runs on Claude Code's Stop event. The merge rule on GitHub only sees threads that push code; a thread that researched,
talked or decided never reaches it. This one runs whenever a thread tries to end its turn and refuses unless
`tools/brain.py filed` ran after the last message it was sent, and nothing is left unsaved on this machine.

It is wired in `.claude/settings.json`, which a session started on this one repo reads. Project cloud threads, and sessions
holding several repos, don't run that file's hooks, so nothing checks them here (docs/workflow/project_setup.md).

What it can't do: judge whether the notes are complete, or stop a person pressing Stop or closing the thread by hand.
After MAX_BLOCKS refusals it lets go with a warning the owner sees, because a thread stuck in a loop burns the plan.
"""
import datetime
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import brain  # noqa: E402

MAX_BLOCKS = 3
# The only messages that need no filing, and only when nothing was done after them. A closed list on purpose: the owner's
# decisions are often this short ("yes", "no AI"), so length says nothing (gemini_review_patterns #79).
THANKS = {"thanks", "thank you", "thx", "ty", "ok thanks", "ok thank you", "great thanks", "perfect thanks"}
MACHINE = {"task-notification"}


def _epoch(stamp):
    return datetime.datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()


def _text(content):
    if isinstance(content, str):
        return content
    return " ".join(x.get("text", "") for x in content or [] if isinstance(x, dict) and x.get("type") == "text")


def last_message(path):
    """(time, text, whether any tool ran after it) for the newest message sent to this thread, or None."""
    found = None
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if not line.endswith("\n"):
                break               # still being written: only the last line can lack its newline
            d = json.loads(line)    # any other unreadable line could hide a message, so it raises and main() says so
            if d.get("isSidechain"):
                continue
            att = d.get("attachment") or {}
            if att.get("type") == "queued_command" and (att.get("origin") or {}).get("kind") not in MACHINE:
                found = [_epoch(att.get("timestamp") or d["timestamp"]), _text(att.get("prompt")), False]
                continue
            content = (d.get("message") or {}).get("content")
            blocks = content if isinstance(content, list) else []
            if d.get("type") == "assistant" and found:
                found[2] = found[2] or any(b.get("type") == "tool_use" for b in blocks if isinstance(b, dict))
            if d.get("type") != "user" or d.get("isMeta") or d.get("isCompactSummary"):
                continue
            if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in blocks):
                continue
            if (d.get("origin") or {}).get("kind") in MACHINE:
                continue
            found = [_epoch(d["timestamp"]), _text(content), False]
    return found


def problems(event):
    if event.get("background_tasks"):
        return [], 0                # paused, not finished: it will be woken and asked again
    msg = last_message(event["transcript_path"])
    bad = brain.unsaved()
    if msg:
        thanks = not msg[2] and re.sub(r"[^a-z ]", "", msg[1].lower()).strip() in THANKS
        if not thanks and brain.read_state().get("at", 0) < msg[0]:
            bad.append("nothing was filed since the last message you were sent")
    return bad, msg[0] if msg else 0


def main():
    try:
        event = json.load(sys.stdin)
        bad, when = problems(event)
        if not bad:
            return 0
        path = brain._state_file() + ".blocks"
        try:
            with open(path, encoding="utf-8") as fh:
                seen = json.load(fh)
        except (OSError, ValueError):
            seen = {}
        count = seen.get("count", 0) + 1 if seen.get("when") == when else 1
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"when": when, "count": count}, fh)
    # Broad on purpose, and it reports: a crashed hook lets the thread stop with nothing on the owner's screen. SystemExit
    # is how tools/brain.py says git failed.
    except (Exception, SystemExit) as e:
        print(json.dumps({"systemMessage": f"Filing lock could not run, so this thread was NOT checked: {e!r}"}))
        return 0
    why = "; ".join(bad)
    if count > MAX_BLOCKS:
        print(json.dumps({"systemMessage": f"NOT FILED: this thread stopped anyway ({why}). Ask it to file before you "
                                           "close it."}))
        return 0
    print(json.dumps({"decision": "block", "reason":
                      f"Not filed yet: {why}. Look back over everything since your last filing: decisions, corrections, "
                      "ideas, facts learned, dead ends, unfinished work. Save each on its page (CLAUDE.md, 'Saving what "
                      "we learn'), commit and push, then run: python3 tools/brain.py filed \"<what and where>\". If "
                      "there is truly nothing a later thread would want: python3 tools/brain.py filed \"none: <why>\". "
                      "Then finish; don't repeat your last answer."}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
