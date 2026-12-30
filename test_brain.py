#!/usr/bin/env python3
"""Goldens for the brain: finding what we know (tools/brain.py) and the lock that makes a thread file it
(tools/hooks/filing_gate.py).

FINDABLE is the regression test for the notes themselves. When someone hunts for a thing that was already written down,
add the question they asked to that page's `answers:` line and to this list; it can't get lost the same way twice.

    python3 test_brain.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.join(ROOT, "tools", "hooks"))
import brain  # noqa: E402
import filing_gate  # noqa: E402

FINDABLE = {
    "can we fetch virginia votes from before 2025": "knowledge/lis_api_authorization",
    "may we use legiscan": "knowledge/legiscan_terms",
    "why did we turn down AI matching in the drafting room": "ideas/drafting_war_room",
    "who can approve someone joining a team": "ideas/state_admin_role",
    "how much can helper agents spend": "workflow/ai_usage_budget",
    "where do election results come from": "knowledge/election_results_sources",
    "what happens when a new session begins": "knowledge/session_rollover_2026_27",
    "which designs did the owner approve": "workflow/approved_designs",
    "what stops a job from publishing half the bills": "architecture/publish_breaker",
    "how do we name jobs": "ideas/naming_standardization",
    # What a newcomer asks first (2026-12-30: 30 asked, about half landed on the wrong page)
    "how do I run the tests": "workflow/how_do_i",
    "how do I look at the live sheet": "workflow/how_do_i",
    "where are the passwords and keys kept": "workflow/how_do_i",
    "how do I write a log entry": "workflow/how_do_i",
    "how do I add a database change": "workflow/how_do_i",
    "which review bots work and how do I ask for a review": "workflow/how_do_i",
    "how do I start a job": "workflow/job_brief",
    "how does a site change go live": "workflow/deploy_cloudflare_pages",
    "how does sign in work": "architecture/verification_durability",
    "when does Virginia start": "knowledge/session_rollover_2026_27",
    "where are last session's bills": "architecture/session_archive",
    "how do I fix a red job": "architecture/scheduled_jobs",
    "why is a bill on the wrong committee": "state/open_anti_patterns",
    "what may I send to Slack": "architecture/alerting",
}
fails = []


def ok(name, cond, got=""):
    print(("PASS  " if cond else "FAIL  ") + name + ("" if cond else f"   got: {got}"))
    if not cond:
        fails.append(name)


# --- finding
for q, page in FINDABLE.items():
    top = [h[1] for h in brain.find(q)[:3]]
    ok(f"find: {q}", page in top, top)
hit = next(h for h in brain.find("why did we turn down AI matching in the drafting room") if h[1] == "ideas/drafting_war_room")
ok("a hit on a page's questions points at a real section, not its header", hit[2] > 5, hit)
ok("nothing matching is an empty list, not a crash", brain.find("zzxqv") == [] and brain.find("the of") == [])

# --- check
H = "---\ntags: [x]\nupdated: 2026-01-01\nstatus: active\n---\n"
good = {"index": H + "- [[a/one]]\n", "a/one": H + "see [[one]] and `[[not/a link]]`\n"}
ok("check: clean notes pass", brain.check(good) == [], brain.check(good))
for name, extra, want in (("an unlisted page", {"a/two": H}, "not listed"),
                          ("a dead link", {"a/one": H + "[[gone]]"}, "doesn't exist"),
                          ("a missing header", {"a/one": "text"}, "header is missing")):
    got = brain.check({**good, **extra})
    ok(f"check: {name} fails", any(want in x for x in got), got)

# --- receipt
P = {**good, "log": H, "ideas/idea_list": H}
ENTRY = ("+## [2026-12-24] job | T\n+- **Decided:** none\n+- **Learned:** x, [[a/one]]\n"
         "+- **Ideas:** none\n+- **Left over:** none\n")
ok("receipt: complete passes", brain.receipt(ENTRY, {"docs/a/one.md", "x.py"}, P) == [])
ok("receipt: nothing changed needs none", brain.receipt("", set(), P) == [])
ok("receipt: work with no log entry fails", len(brain.receipt("", {"x.py"}, P)) == 1)
ok("receipt: a missing answer fails", "Ideas" in str(brain.receipt(ENTRY.replace("+- **Ideas:** none\n", ""), {"docs/a/one.md"}, P)))
ok("receipt: an empty answer fails", "Ideas" in str(brain.receipt(ENTRY.replace("**Ideas:** none", "**Ideas:**"), {"docs/a/one.md"}, P)))
ok("receipt: a page this job didn't change fails", "didn't change it" in str(brain.receipt(ENTRY, {"x.py"}, P)))
ok("receipt: an answer with no page fails", "names no page" in str(brain.receipt(ENTRY.replace(", [[a/one]]", ""), {"x.py"}, P)))
ok("a new page must say what it answers", len(brain.unanswered({"a/one"}, P)) == 1
   and brain.unanswered({"a/one"}, {"a/one": H.replace("status", "answers: q\nstatus")}) == [])

# --- one log file per job (docs/log/), beside the older log.md
FILE = "\n".join(x[1:] for x in ENTRY.splitlines()) + "\n"
NEW = "log/2026-12-24-a-subject"
ok("log file: complete, with no header and no index line, passes", brain.check({**good, NEW: FILE}) == [], brain.check({**good, NEW: FILE}))
for name, page, text, want in (
        ("a half-written one fails", NEW, FILE.replace("- **Ideas:** none\n", ""), "Ideas"),
        ("an empty answer fails", NEW, FILE.replace("**Ideas:** none", "**Ideas:**"), "Ideas"),
        ("one with no heading fails", NEW, FILE.replace("## ", ""), "exactly one"),
        ("two entries in one file fail", NEW, FILE + FILE, "exactly one"),
        ("a date that isn't the name's fails", "log/2026-12-25-a-subject", FILE, "exactly one"),
        ("a name with no date fails", "log/a-subject", FILE, "name it"),
        ("a folder inside docs/log fails", "log/2026/2026-12-24-a-subject", FILE, "name it"),
        ("a dead link fails", NEW, FILE + "[[gone]]", "doesn't exist")):
    got = brain.check({**good, page: text})
    ok(f"log file: {name}", any(want in x for x in got), got)
for folder in ("failures/bugs", "failures/lessons"):
    bug = f"{folder}/2026-12-24-a-subject"
    ok(f"{folder}: a titled file passes with no header or index line", brain.check({**good, bug: "## [2026-12-24] T\ntext\n"}) == [])
    ok(f"{folder}: no title fails", brain.check({**good, bug: "text\n"}) != [])
    ok(f"{folder}: a numbered name fails", brain.check({**good, f"{folder}/228": "## [2026-12-24] T\n"}) != [])
D = "diff --git a/x b/x\n+++ b/x\n"
half = ENTRY.replace("+- **Ideas:** none\n", "")
ok("receipt: a half-written entry can't borrow answers from another file",
   "Ideas" in str(brain.receipt(D + ENTRY + D + half, {"docs/a/one.md"}, P)))
R = {**P, NEW: FILE.replace("[[a/one]]", "[[../a/one]]")}
ok("receipt: a link written relative to the log file is read from there", brain.check(R | {"index": H + "[[a/one]] [[log]] [[ideas/idea_list]]"}) == [] and brain.receipt(
    f"diff --git a/docs/{NEW}.md b/docs/{NEW}.md\n" + ENTRY.replace("[[a/one]]", "[[../a/one]]"), {"docs/a/one.md"}, R) == [])
ok("receipt: a log file needs no `answers:` line", brain.unanswered({NEW}, {NEW: FILE}) == [])


def on_branch(write):
    """What the merge check says about a real branch of a small repo, after `write` puts files in it."""
    keep = brain.ROOT, brain.DOCS
    with tempfile.TemporaryDirectory() as top:
        def git(*a):
            subprocess.run(["git", "-C", top, "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *a],
                           check=True, capture_output=True)

        def put(files):
            for path, text in files.items():
                os.makedirs(os.path.dirname(os.path.join(top, path)) or top, exist_ok=True)
                with open(os.path.join(top, path), "w", encoding="utf-8") as fh:
                    fh.write(text)
            git("add", "-A")
        git("init", "-q")
        put({"docs/index.md": H + "- [[a/one]] [[log]]\n", "docs/a/one.md": H, "docs/log.md": H + "\nold entries\n"})
        git("commit", "-qm", "x")
        git("update-ref", "refs/remotes/origin/main", "HEAD")
        put(write)
        brain.ROOT, brain.DOCS = top, os.path.join(top, "docs")
        try:
            staged = brain.check() + brain.receipt_for(cached=True)
            git("commit", "-qm", "y")
            pushed = brain.check() + brain.receipt_for()
        finally:
            brain.ROOT, brain.DOCS = keep
    return staged, pushed


page = {"docs/a/one.md": H + "learned x\n", "x.py": "1\n"}
for name, files, want in (
        ("the new way passes", {f"docs/{NEW}.md": FILE}, None),
        ("the old way still passes, for a branch started before", {"docs/log.md": H + "\n" + FILE + "\nold entries\n"}, None),
        ("no notes is refused", {}, "no log entry"),
        ("a half-written file is refused", {f"docs/{NEW}.md": FILE.replace("- **Ideas:** none\n", "")}, "Ideas"),
        ("a file that isn't .md is refused, search would never see it", {f"docs/{NEW}.txt": FILE}, "no log entry"),
        ("a misnamed file is refused", {"docs/log/Notes.md": FILE}, "name it"),
        ("a bug file that isn't .md is refused", {f"docs/{NEW}.md": FILE, "docs/failures/bugs/2026-12-24-x.txt": "x"}, "end in .md")):
    for when, got in zip(("before a commit", "on GitHub"), on_branch({**page, **files})):
        ok(f"merge check, {when}: {name}", got == [] if want is None else any(want in x for x in got), got)

# The thread lock, on a real repo with a real place to push to: a docs/log/ page satisfies it, and nothing less does.
with tempfile.TemporaryDirectory() as top:
    work, keep = os.path.join(top, "w"), (brain.ROOT, brain.DOCS)

    def git(*a):
        subprocess.run(["git", "-C", work, "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *a],
                       check=True, capture_output=True)
    subprocess.run(["git", "init", "-q", "--bare", os.path.join(top, "o")], check=True)
    os.makedirs(os.path.join(work, "docs", "log"))
    git("init", "-q", "-b", "main")
    git("remote", "add", "origin", os.path.join(top, "o"))
    with open(os.path.join(work, "docs", "log.md"), "w", encoding="utf-8") as fh:
        fh.write(H)
    git("add", "-A")
    git("commit", "-qm", "x")
    git("push", "-q", "origin", "main")
    brain.ROOT, brain.DOCS = work, os.path.join(work, "docs")
    try:
        brain.start()
        note = "talked about budgets, docs/log"
        ok("lock: a thread that saved nothing can't say it filed", brain.filed(note) == 1 and brain.read_state()["at"] == 0)
        with open(os.path.join(work, "docs", f"{NEW}.md"), "w", encoding="utf-8") as fh:
            fh.write(FILE)
        ok("lock: a log page not committed is refused", brain.unsaved() != [] and brain.filed(note) == 1)
        git("add", "-A")
        git("commit", "-qm", "y")
        ok("lock: a log page not pushed is refused", brain.unsaved() != [] and brain.filed(note) == 1)
        git("push", "-q", "origin", "main")
        ok("lock: a log page saved and pushed is enough", brain.unsaved() == [] and brain.filed(note) == 0 and brain.read_state()["at"] > 0)
        ok("lock: the same page can't be filed twice", brain.filed(note) == 1)
    finally:
        brain.ROOT, brain.DOCS = keep

# Moving an entry out of log.md must not change what a search finds: same places, same order, same score.
older = {"index": H, "a/one": H + "## Budget rules\nhow much can be spent\n",
         "log": H + "\n".join(f"## [2026-12-{d}] job | Budget talk {d}\nWhat was spent on helpers, part {d}.\n" for d in range(10, 16))}
split = {**{k: v for k, v in older.items() if k != "log"}, "log": H}
for d in range(10, 16):
    split[f"log/2026-12-{d}-budget"] = f"## [2026-12-{d}] job | Budget talk {d}\nWhat was spent on helpers, part {d}.\n"
keep, seen = brain.load, []
for pages in (older, split):
    brain.load = lambda pages=pages: dict(pages)
    seen.append([(round(h[0], 6), brain.shelf(h[1]), h[4]) for h in brain.find("budget spent on helpers")])
    dates = [h[5] for h in brain.find("budget spent on helpers") if h[1].startswith("log/")]
brain.load = keep
ok("find: an entry ranks the same in its own file as inside log.md", seen[0] == seen[1] and [h[1] for h in seen[0]].count("log") == 2, seen)
ok("find: a log file shows the date in its name", dates and all(x.startswith("2026-12-1") for x in dates), dates)


# --- the lock inside a thread
def stamp(t):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t)) + ".000Z"


def gate(rows, at, unsaved=(), tasks=()):
    with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False, encoding="utf-8") as f:
        f.write("\n".join(json.dumps(r) for r in rows) + '\n{"half')
    keep = brain.unsaved, brain.read_state
    brain.unsaved, brain.read_state = (lambda: list(unsaved)), (lambda: {"at": at} if at else {})
    try:
        return filing_gate.problems({"transcript_path": f.name, "background_tasks": list(tasks)})[0]
    finally:
        brain.unsaved, brain.read_state = keep
        os.unlink(f.name)


now = time.time() // 1
ask = {"type": "user", "timestamp": stamp(now), "origin": {"kind": "human"}, "message": {"content": "please look into the thing we talked about yesterday"}}
tool = {"type": "assistant", "timestamp": stamp(now), "message": {"content": [{"type": "tool_use"}]}}
result = {"type": "user", "timestamp": stamp(now + 50), "message": {"content": [{"type": "tool_result"}]}}
wake = {"type": "user", "timestamp": stamp(now + 50), "origin": {"kind": "task-notification"}, "message": {"content": "x" * 99}}
mid = {"type": "attachment", "timestamp": stamp(now + 20), "attachment": {
    "type": "queued_command", "prompt": "and another idea: " + "y" * 40, "origin": {"kind": "human"}, "timestamp": stamp(now + 20)}}
ok("lock: never filed is refused", gate([ask, tool, result], 0) != [])
ok("lock: filed before the message is refused", gate([ask], now - 5) != [])
ok("lock: filed after the message may stop", gate([ask, tool, result, wake], now + 5) == [])
ok("lock: a message sent mid-work needs filing too", gate([ask, mid], now + 5) != [])
ok("lock: 'ok thanks' with nothing done may stop", gate([{**ask, "message": {"content": "ok thanks"}}], 0) == [])
for short in ("No, don't implement AI matching.", "yes", "ok"):
    ok(f"lock: a short decision is refused ({short})", gate([{**ask, "message": {"content": short}}], 0) != [])
ok("lock: 'ok do it' that led to work is refused", gate([{**ask, "message": {"content": "ok do it"}}, tool], 0) != [])
ok("lock: unpushed notes are refused even if filed", gate([ask], now + 5, unsaved=["not pushed"]) == ["not pushed"])
ok("lock: waiting on background work may pause", gate([ask, tool], 0, tasks=[{"id": 1}]) == [])
with tempfile.NamedTemporaryFile("w", suffix=".jsonl", encoding="utf-8") as bad:
    bad.write('{"broken\n' + json.dumps(ask) + "\n")
    bad.flush()
    try:
        filing_gate.last_message(bad.name)
        ok("lock: an unreadable line in the middle is never skipped quietly", False)
    except ValueError:
        ok("lock: an unreadable line in the middle is never skipped quietly", True)


# The same lock with no conversation file, called the way Claude Code calls it, on a copy of the repo's tools.
def copy_of_repo(folder, origin="https://github.com/tucker2331-design/bill-tracker"):
    for part in ("tools/hooks", "docs"):
        os.makedirs(os.path.join(folder, part))
    for part in ("tools/brain.py", "tools/hooks/filing_gate.py"):
        shutil.copy(os.path.join(ROOT, part), os.path.join(folder, part))
    for cmd in (["init", "-q"], ["remote", "add", "origin", origin],
                ["-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", "commit", "-q",
                 "--allow-empty", "-m", "x"]):
        subprocess.run(["git", "-C", folder, *cmd], check=True)


def call(caller, name, cwd, prompt_id="p1", session="s1", prompt="hello", remote="true"):
    script = ([os.path.join(ROOT, "tools/filing_lock_plugin/scripts/call_the_lock.py")] if caller == "plugin"
              else [os.path.join(cwd, "tools/hooks/filing_gate.py"), "settings"])
    env = {**os.environ, "CLAUDE_CODE_REMOTE": remote}
    env.pop("CLAUDE_PROJECT_DIR", None)
    r = subprocess.run([sys.executable, *script], cwd=cwd, env=env, capture_output=True, text=True, input=json.dumps(
        {"hook_event_name": name, "session_id": session, "prompt_id": prompt_id, "cwd": cwd, "prompt": prompt,
         "transcript_path": "/no/such/file.jsonl"}))
    assert r.returncode == 0, r.stderr
    return r.stdout


def file_it(repo, at):
    with open(os.path.join(repo, ".git", "brain_filed.json"), "w", encoding="utf-8") as fh:
        json.dump({"at": at}, fh)


with tempfile.TemporaryDirectory() as top:
    repo, other = os.path.join(top, "work", "bill-tracker"), os.path.join(top, "elsewhere", "bill-tracker")
    copy_of_repo(repo)
    copy_of_repo(other, origin="https://github.com/someone/bill-tracker")
    above = os.path.dirname(repo)         # where a project thread starts
    refused = lambda out: '"decision": "block"' in out  # noqa: E731
    file_it(repo, time.time() - 5)        # another thread's
    ok("lock: no trace of a message, and an old filing is refused", refused(call("plugin", "Stop", above, session="s0")))
    file_it(repo, time.time() + 1)
    ok("lock: no trace of a message, filed since, may stop", call("plugin", "Stop", above, session="s0") == "")
    file_it(repo, time.time() - 1)
    ok("lock: the next message with no trace needs its own filing", refused(call("plugin", "Stop", above, session="s0")))
    call("plugin", "UserPromptSubmit", above)
    file_it(repo, time.time() - 60)
    ok("plugin: filed before the message is refused", refused(call("plugin", "Stop", above)))
    file_it(repo, time.time() + 1)
    ok("plugin: filed after the message may stop", call("plugin", "Stop", above) == "")
    call("plugin", "UserPromptSubmit", above, prompt="<task-notification>done")
    ok("plugin: a finished background task is not a message", call("plugin", "Stop", above) == "")
    open(os.path.join(repo, ".git", "brain_filed.json.s1.plugin"), "w").close()
    file_it(repo, time.time() - 5)
    ok("lock: a half-written note is refused, not waved through", refused(call("plugin", "Stop", above)))
    file_it(repo, 0)
    out = [call("plugin", "Stop", above, session="s2") for _ in range(4)]
    ok("plugin: lets go after three refusals, and says so",
       [refused(x) for x in out] == [True] * 3 + [False] and "NOT FILED" in out[3])
    for who in ("settings", "plugin"):
        call(who, "UserPromptSubmit", repo, session="s3")
    ok("both on: settings.json's call checks", refused(call("settings", "Stop", repo, session="s3")))
    ok("both on: the plugin's call stays silent", call("plugin", "Stop", repo, session="s3") == "")
    call("plugin", "UserPromptSubmit", repo, session="s3", prompt_id="p2")
    ok("both on, then settings.json stops running: the plugin takes over",
       refused(call("plugin", "Stop", repo, session="s3", prompt_id="p2")))
    ok("plugin: silent in someone else's repo", call("plugin", "Stop", os.path.dirname(other)) == "")
    ok("plugin: silent on a computer outside the repo", call("plugin", "Stop", above, remote="") == "")
with open(os.path.join(ROOT, "tools/filing_lock_plugin/hooks/hooks.json"), encoding="utf-8") as fh:
    ok("the plugin listens for messages and stops", set(json.load(fh)["hooks"]) == {"UserPromptSubmit", "Stop"})
with open(os.path.join(ROOT, ".claude", "skills", "job", "SKILL.md"), encoding="utf-8") as fh:
    skill = fh.read()
with open(os.path.join(ROOT, ".claude", "settings.json"), encoding="utf-8") as fh:
    ok("the lock is wired in settings.json", all(
        "filing_gate.py" in json.dumps(wired.get(e, "")) for wired in [json.load(fh)["hooks"]] for e in ("UserPromptSubmit", "Stop")))
# `job` was the one repo skill with a hook and the one project threads could not find (project_setup.md)
ok("the job skill carries no hook", "\nhooks:" not in skill.split("\n---", 1)[0])

# --- only the owner makes a standing rule
import prepush_audit  # noqa: E402

half: list = []
prepush_audit.check_half_merged(half)
ok("no file in the repo is half merged", half == [])
half = []
with tempfile.TemporaryDirectory() as _d:      # one planted in a small repo of its own
    _here = os.getcwd()
    os.chdir(_d)
    try:
        subprocess.run(["git", "init", "-q"], check=True)
        with open("note.md", "w", encoding="utf-8") as _f:
            _f.write("a\n" + "<" * 7 + " HEAD\nb\n" + "=" * 7 + "\nc\n" + ">" * 7 + " origin/main\n")
        subprocess.run(["git", "add", "."], check=True)
        prepush_audit.check_half_merged(half)
    finally:
        os.chdir(_here)
ok("a half-merged file is refused, both marks named", len(half) == 2)


def rules(**changes):
    files, out = {}, []
    for path, (added, removed) in changes.items():
        d = prepush_audit.FileDiff(path)
        d.added, d.removed = added, removed
        files[path] = d
    prepush_audit.check_owner_rules(files, out)
    return out


REG = "docs/workflow/rules_register.md"
ok("rules: an agent's own rule is refused", rules(**{"CLAUDE.md": (["- Always do X."], [])}) != [])
ok("rules: one tucked into an existing line is refused", rules(**{"CLAUDE.md": (["- Do Y. Always do X."], ["- Do Y."])}) != [])
ok("rules: the same goes for a skill", rules(**{".claude/skills/job/SKILL.md": (["new step"], [])}) != [])
ok("rules: a register row with no quote is not enough", rules(**{"CLAUDE.md": (["a b"], []), REG: (["| X | tidy | 2026-12-25 |"], [])}) != [])
ok("rules: the owner's words and date pass", rules(**{"CLAUDE.md": (["a b"], []), REG: (['| X | "yes" (2026-12-25) |'], [])}) == [])
ok("rules: rewording or trimming passes", rules(**{"CLAUDE.md": (["- Do Y now."], ["- Please do Y."])}) == [])

print(f"\n{'FAILED ' + str(len(fails)) if fails else 'all passed'}")
sys.exit(1 if fails else 0)
