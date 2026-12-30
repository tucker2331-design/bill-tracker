"""The merge lock's rules: facts about one pull request in, the reasons it may not merge out. No network, no git, no clock.

Every rule refuses when its fact is missing: an unreadable review, a check that never ran and a skipped bot are all "no".
What it cannot see is written down in docs/workflow/merge_lock.md."""
from __future__ import annotations

import re

ON = False          # True once GitHub requires `merge-lock` on main. watch.py then sounds if that requirement ever disappears
MACHINE = "github-actions"
REQUIRED = ("design-match", "prepush-audit", "structural-tests", "web-build")     # always run
OURS = ("merge-lock", "owner-yes", "judge", "ask", "nudge")                                 # written by the lock itself, or the jobs that write them
RESERVED = {"design-match": "design_match.yml", "prepush-audit": "structural_tests.yml", "structural-tests": "structural_tests.yml",
            "web-build": "structural_tests.yml", "golden-tests": "golden_tests.yml", "proof": "merge_evidence.yml", "words": "merge_evidence.yml", "read-words": "merge_evidence.yml",
            "judge": "merge_lock.yml", "ask": "merge_lock.yml", "nudge": "merge_lock_nudge.yml", "lock-tests": "merge_evidence.yml", "merge-lock": "", "owner-yes": ""}      # "" = no job may use the name
# What judges a change. Loosening one needs the owner's own yes; only adding a test to a list does not (see `loosened`).
JUDGES = re.compile(r"""^(\.github/workflows/(structural_tests|golden_tests|design_match|code_scan|merge_evidence|merge_lock)\.yml
    |tools/(merge_lock|design_match)/.*|tools/(prepush_audit|typed_sessions|open_loops|future_dates|unread_counts|workflow_names|secret_scan)\.py
    |\.semgrep/.*|mypy\.ini)$""", re.X)
TEST = re.compile(r"(^|/)(test_[\w.]+\.(py|mjs)|\w+_test\.py|[\w.]+\.regression\.mjs)$|^goldens/")
RESEARCH = re.compile(r"^(tools/calibration/|attic/|historical_cache/)")
CODE = re.compile(r"\.(py|ts|tsx|js|mjs|mts)$")      # settings, saved data and database files are reviewed, but no test can prove them
LOOK = re.compile(r"^web/(approved_designs/|.*\.(css|html|svg|png)$)")
TEST_IN_LIST = re.compile(r"[\w./-]+\.py( \\|; do)")                                   # one test in our `for t in` lists; the last ends in `; do`
LINE_OF_ITS_OWN = re.compile(r"node [\w./-]+\.regression\.mjs(\s+# .*)?|node web/tools/ts2mjs\.mjs web/src/[\w./-]+\.ts (?P<made>/tmp/\w+\.mjs)")


def is_notes(path: str) -> bool:
    """Decided from the file alone. The rules files are not notes: they change how every job behaves."""
    if path in ("CLAUDE.md", "REVIEW.md") or path.startswith((".claude/", ".github/")):
        return False
    return path.endswith(".md") or (path.startswith("docs/") and path.endswith((".png", ".jpg", ".svg")))


def is_live(path: str) -> bool:
    """Code that feeds an alarm, saved data or a page. Unknown kinds of code count as live."""
    return bool(CODE.search(path)) and not (TEST.search(path) or RESEARCH.search(path) or JUDGES.search(path)
                                            or path.startswith((".claude/", "docs/")))


def same_run(old: str, new: str) -> bool:
    """Every command of the old step still runs, to the letter and in the same order; what is new is only tests we can recognise."""
    if old == new:
        return True
    if "<<" in old:            # another language may be written inside it, where a new line can mean anything
        return False

    def bare(x: str) -> str:           # a test in a list, without what follows it: it need not stay last
        return re.sub(r"( \\|; do)$", "", x) if TEST_IN_LIST.fullmatch(x.lstrip()) else x
    was, now = old.splitlines(), new.splitlines()
    if sum(x.endswith("; do") for x in was) != sum(x.endswith("; do") for x in now):
        return False
    i = 0
    for n, line in enumerate(now):
        before, short = now[n - 1].lstrip() if n else "", line.lstrip()
        if i < len(was) and bare(line) == bare(was[i]):
            i += 1
        elif i < len(was) and " && " in was[i] and \
                [x for x in line.split(" && ") if x in was[i].split(" && ") or not re.fullmatch(r"node worker/test_\w+\.mjs", x)] == was[i].split(" && "):
            i += 1
        elif TEST_IN_LIST.fullmatch(short):
            if not (before == "for t in \\" or (TEST_IN_LIST.fullmatch(before) and before.endswith("\\"))):
                return False
        else:
            own = LINE_OF_ITS_OWN.fullmatch(short)
            if not own or before.endswith("\\") or (own["made"] and own["made"] in old):
                return False
    return i == len(was)


def only_adds(old: dict, new: dict) -> bool:
    """Two versions of a workflow, read as data. True only when every old check provably still runs, unchanged, on at least the same things.
    What this can't prove is a no, and then the owner is asked."""
    def rest(d: dict, *skip) -> dict:
        return {k: v for k, v in d.items() if k not in skip}
    if rest(old, "on", True, "jobs") != rest(new, "on", True, "jobs"):
        return False
    a, b = old.get("on", old.get(True)), new.get("on", new.get(True))
    if a != b:
        if not isinstance(a, dict) or not isinstance(b, dict) or list(a) != list(b):
            return False
        for k in a:
            x, y = a[k] or {}, b[k] or {}
            if x == y:
                continue
            if "paths" not in x or "paths" not in y or rest(x, "paths") != rest(y, "paths") or any(p.startswith("!") for p in x["paths"] + y["paths"]) \
                    or not set(x["paths"]) <= set(y["paths"]):
                return False
    for name, was in old["jobs"].items():
        now = new["jobs"].get(name)
        if now is None or rest(was, "steps") != rest(now, "steps"):
            return False
        steps, later = list(was.get("steps", [])), list(now.get("steps", []))
        for step in later:
            if steps and rest(step, "run") == rest(steps[0], "run") and same_run(steps[0].get("run", ""), step.get("run", "")):
                steps.pop(0)
            elif any(s.get("if") != "failure()" for s in steps):       # a new step may change what the ones after it do, so none of those may be a check
                return False
        if steps:
            return False
    return True


def loosened(files: list[dict]) -> list[str]:
    """Changes to what judges us that could let more through. A workflow that provably only adds, and a new check in its own file, can't."""
    out = []
    for f in files:
        if TEST.search(f["path"]) and f["status"] == "removed":
            out.append(f"it deletes a test ({f['path']})")
        for p in {f["path"], f.get("was") or f["path"]}:
            adds = f["status"] == "modified" and bool(f.get("only_adds"))
            brand_new = f["status"] == "added" and not p.startswith("tools/merge_lock/")       # a new check can't loosen an old one
            if JUDGES.search(p) and not adds and not brand_new:
                out.append(f"it changes a check that guards our work ({p})")
    return sorted(set(out))


def impostors(files: list[dict]) -> list[str]:
    """Ways a workflow in the change could pass in place of a check, or write a pass itself."""
    out = []
    for f in files:
        home = f["path"].rsplit("/", 1)[-1]
        if f["path"].startswith(".github/workflows/") and f["status"] != "removed":
            for key, name in f.get("jobs") or [("(unreadable)", "")]:      # a check's name belongs to one job: the one with that key, in its own file
                bad = key == "(unreadable)" or RESERVED.get(key, home) != home or (name in RESERVED and name != key) or (key in RESERVED and name != key)
                out += [f"{f['path']} has a job called {name if name in RESERVED else key}"] if bad else []
            if home != "merge_lock.yml":
                out += [f"{f['path']} {p}" for p in f.get("powers", [])]
    return out


def reviewed(facts: dict) -> str:
    """"" when an independent reviewer covered exactly what would merge, else why not."""
    now, seen = facts["patch"], []
    for r in facts["reviews"]:
        if r["real"] and now and r["patch"] == now:
            return ""
        seen.append(f"{r['by']}: " + (r["why"] if not r["real"] else f"reviewed {r['sha'][:7]}, and the code changed after that"))
    if facts.get("undoes"):
        return ""           # exactly takes back one merged change, so what returns was already live
    return "No reviewer has covered the final version. " + ("; ".join(seen) or "No review was found") + ". Comment `@codex review`."


def decide(facts: dict) -> dict:
    """{"no": [reasons], "ask": [what the owner must say yes to], "wait": [checks still running]}"""
    files, no, ask, wait = facts["files"], [], [], []
    # every one counts, never only the newest of a name: a green one can't hide a red one. Running a red job again replaces its result on GitHub
    checks = sorted((c for c in facts["checks"] if c["app"] == MACHINE and c["name"] not in OURS), key=lambda c: (c["name"], c["id"]))
    if not files:
        no.append("The list of changed files could not be read, or is empty.")
    notes = bool(files) and all(is_notes(f["path"]) and is_notes(f.get("was") or f["path"]) for f in files)
    need = set(REQUIRED) | (set() if notes else {"proof", "words", "read-words"})
    for name in sorted(need - {c["name"] for c in checks}):
        wait.append(f"{name} has not run on the final version")
    passed = {c["name"] for c in checks if c["conclusion"] == "success"}
    for c in checks:
        name = c["name"]
        if c["conclusion"] == "cancelled" and name in passed:       # GitHub stops a run it starts twice on one commit; the other one gave the answer
            continue
        if c["status"] != "completed":
            wait.append(f"{name} is still running")
        elif c["conclusion"] not in ("success", "skipped", "neutral") or (name in need and c["conclusion"] != "success"):
            if name == "words" and c["conclusion"] == "failure":
                if not notes:
                    ask.append("it puts new or changed words on screen (the `read-words` check lists them)")
            elif name == "proof":
                if not notes:
                    no.append("No test in it fails on the old code and passes on the new, so nothing shows the change works. Add one.")
            else:
                no.append(f"The check {name} ended as {c['conclusion']}.")
    if notes:
        return {"no": no, "ask": [], "wait": wait, "notes": True}
    why = reviewed(facts)
    if why:
        no.append(why)
    for t in facts["findings"]:
        if not t["answered"]:
            no.append(f"A finding by {t['by']} on {t['path']} has no answer: {t['title'][:90]}")
    no += [f"{x}, so it could pass in place of a real check." for x in dict.fromkeys(impostors(files))]
    ask += loosened(files)
    looks = sorted({f["path"] for f in files if LOOK.search(f["path"])})
    if looks:
        ask.append("it changes how a page looks (" + ", ".join(looks[:4]) + ")")
    if ask and facts.get("owner_yes") == facts["patch"] and facts["patch"]:
        ask = []
    return {"no": list(dict.fromkeys(no)), "ask": list(dict.fromkeys(ask)), "wait": wait, "notes": False}
