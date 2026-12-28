#!/usr/bin/env python3
"""The lock inside a thread: it may not stop until what it learned is filed.

The merge rule on GitHub only sees threads that push code; a thread that researched, talked or decided never reaches it.
This one runs on two of Claude Code's events:
  UserPromptSubmit  a message arrived: note the time, in a file beside the filing record.
  Stop              the thread wants to end its turn: refuse unless `tools/brain.py filed` ran after that time and nothing
                    is left unsaved on this machine.
The conversation file is read too when there is one, because a message sent while Claude is working may reach only that.
Project threads were seen without one (2026-12-28), so nothing depends on it.

This is the only copy of the lock. Two things can call it:
  `settings`  `.claude/settings.json`, read by a session started on this one repo.
  `plugin`    `tools/filing_lock_plugin/`, turned on for the owner's Claude account, which reaches what settings.json
              can't: project threads and sessions holding several repos (docs/workflow/project_setup.md).
Where both run, the plugin's call sees that settings.json noted the same message and stays silent.

What it can't do: judge whether the notes are complete, or stop a person pressing Stop or closing the thread by hand.
After MAX_BLOCKS refusals it lets go with a warning the owner sees, because a thread stuck in a loop burns the plan.
"""
import contextlib
import datetime
import glob
import json
import os
import re
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import brain  # noqa: E402

MAX_BLOCKS = 3
# The only messages that need no filing, and only when nothing was done after them. A closed list on purpose: the owner's
# decisions are often this short ("yes", "no AI"), so length says nothing (gemini_review_patterns #79).
THANKS = {"thanks", "thank you", "thx", "ty", "ok thanks", "ok thank you", "great thanks", "perfect thanks"}
MACHINE = {"task-notification"}
CALLERS = ("settings", "plugin")
KEEP_NOTES = 30 * 86400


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


def _note_file(session, caller):
    return f"{brain._state_file()}.{re.sub(r'[^A-Za-z0-9-]', '_', session)}.{caller}"


def _write_note(event, caller, **kw):
    with open(_note_file(event.get("session_id", ""), caller), "w", encoding="utf-8") as fh:
        json.dump({"at": time.time(), **kw}, fh)


def note_message(event, caller):
    """Remember when a message arrived. One file per caller, because both callers run at the same moment."""
    if event.get("prompt", "").lstrip().startswith(tuple(f"<{m}" for m in MACHINE)):
        return
    _write_note(event, caller, prompt_id=event.get("prompt_id"))
    for old in glob.glob(glob.escape(brain._state_file()) + ".*"):
        with contextlib.suppress(FileNotFoundError):     # the other caller is tidying at the same moment
            if os.path.getmtime(old) < time.time() - KEEP_NOTES:
                os.remove(old)


def read_note(event, caller):
    try:
        with open(_note_file(event.get("session_id", ""), caller), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}                   # missing or half-written: treated as an unknown time, which asks for a new filing


def settings_has_it(event):
    """True when settings.json's copy of the call saw this same message, so it is live in this session and will check."""
    mine, theirs = read_note(event, "plugin"), read_note(event, "settings")
    return bool(mine.get("prompt_id")) and mine["prompt_id"] == theirs.get("prompt_id")


def problems(event):
    if event.get("background_tasks"):
        return [], 0                # paused, not finished: it will be woken and asked again
    path = event.get("transcript_path") or ""
    msg = last_message(path) if os.path.isfile(path) else None
    if not msg and not any(read_note(event, c) for c in CALLERS + ("unknown",)):
        # A message was sent but nothing recorded when, so an earlier filing proves nothing: ask for a new one.
        _write_note(event, "unknown")
    when = max([read_note(event, c).get("at", 0) for c in CALLERS + ("unknown",)] + [msg[0] if msg else 0])
    bad = brain.unsaved()
    thanks = msg and not msg[2] and re.sub(r"[^a-z ]", "", msg[1].lower()).strip() in THANKS
    if not thanks and brain.read_state().get("at", 0) < when:
        bad.append("nothing was filed since the last message you were sent")
    if not bad and read_note(event, "unknown"):
        os.remove(_note_file(event.get("session_id", ""), "unknown"))     # the next unrecorded message asks again
    return bad, when


def main():
    caller = sys.argv[1] if len(sys.argv) > 1 else CALLERS[0]
    try:
        event = json.load(sys.stdin)
        if event.get("hook_event_name") == "UserPromptSubmit":
            note_message(event, caller)
            return 0
        if caller == "plugin" and settings_has_it(event):
            return 0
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
