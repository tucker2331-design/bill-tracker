---
name: job
description: Start and finish any piece of work in this repo. Invoke it FIRST in every thread, before reading or answering, even for research, a question or a discussion with no code, and again if the thread is reopened later. It turns on the lock that stops a thread ending before its notes are saved.
hooks:
  Stop:
    - hooks:
        - type: command
          command: 'for d in "$CLAUDE_PROJECT_DIR" "$CLAUDE_PROJECT_DIR/bill-tracker" "$HOME/bill-tracker" /home/user/bill-tracker; do [ -f "$d/tools/hooks/filing_gate.py" ] && exec python3 "$d/tools/hooks/filing_gate.py"; done; echo "{\"systemMessage\": \"Filing lock not found, so this thread was NOT checked.\"}"'
          timeout: 60
---

# Start

1. `python3 tools/brain.py start`
2. Search before you research, design or build: `python3 tools/brain.py find "<plain words>"`. Open only the lines it
   gives. If the answer isn't clearly there, run `python3 tools/brain.py map`: every main page with the questions it
   answers (about 3,000 tokens). Pick by meaning. Only after both say "we don't know this". Newer beats older, and a
   standing page beats the log.
3. If you had to hunt for something that was already written down, add the question you asked to that page's header as
   `answers: <question> | <question>`, so the next search finds it.

# While working

The lock asks once per message, so file as you go. A thread's own memory disappears; only `docs/` lasts.

- Something was said, decided, learned or ruled out: save it on its page (the table in `CLAUDE.md`), commit, push, then
  `python3 tools/brain.py filed "<what and where>"`.
- Truly nothing a later thread would want: `python3 tools/brain.py filed "none: <why>"`. The owner sees the reason.

# Finish

Before the last message of a job, read back through the whole thread, not your memory of it, and look for each of these:

| Look for | Goes to |
|---|---|
| Every idea the owner raised, even in passing | `docs/ideas/idea_list.md` |
| Every yes, no, or correction from the owner, with their words | the page for that subject |
| Facts about a source, with how and when checked | `docs/knowledge/` |
| What was tried and failed, and why | the page for that subject, or `docs/failures/` |
| Anything unfinished, or waiting on someone | `open_loop:` on its page, linked from the status page |

Update the page that is already there; don't start a second one on the same subject, and fix any older line that is now
wrong. A new page gets a line in `docs/index.md`. Then add the receipt to `docs/log.md`:

```
## [YYYY-MM-DD] <type> | <title>
What happened, in a few lines.
- **Decided:** what, and [[the/page]] it is on, or none
- **Learned:** what, and [[the/page]], or none
- **Ideas:** what, and [[ideas/idea_list]], or none
- **Left over:** what, and [[the/page]], or none
```

GitHub refuses the merge if an answer is missing or names a page this job didn't change. **Merge it, even when the job was
only talk or research:** notes on an unmerged branch are invisible to every other thread.
