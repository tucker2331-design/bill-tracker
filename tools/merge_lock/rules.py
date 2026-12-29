"""The merge lock's rules: facts about one pull request in, the reasons it may not merge out. No network, no git, no clock.

Every rule refuses when its fact is missing: an unreadable review, a check that never ran and a skipped bot are all "no".
What it cannot see is written down in docs/workflow/merge_lock.md."""
from __future__ import annotations

import re

ON = False          # True once GitHub requires `merge-lock` on main. watch.py then sounds if that requirement ever disappears
MACHINE = "github-actions"
REQUIRED = ("design-match", "prepush-audit", "structural-tests", "web-build")     # always run
OURS = ("merge-lock", "owner-yes", "judge", "ask")                                 # written by the lock itself, or the jobs that write them
RESERVED = {"design-match": "design_match.yml", "prepush-audit": "structural_tests.yml", "structural-tests": "structural_tests.yml",
            "web-build": "structural_tests.yml", "golden-tests": "golden_tests.yml", "proof": "merge_evidence.yml", "words": "merge_evidence.yml", "read-words": "merge_evidence.yml",
            "judge": "merge_lock.yml", "ask": "merge_lock.yml", "merge-lock": "", "owner-yes": ""}      # "" = no job may use the name
# What judges a change. Loosening one needs the owner's own yes; only adding a test to a list does not (see `loosened`).
JUDGES = re.compile(r"""^(\.github/workflows/(structural_tests|golden_tests|design_match|code_scan|merge_evidence|merge_lock)\.yml
    |tools/(merge_lock|design_match)/.*|tools/(prepush_audit|typed_sessions|open_loops|future_dates|unread_counts|workflow_names|secret_scan)\.py
    |\.semgrep/.*|mypy\.ini)$""", re.X)
TEST = re.compile(r"(^|/)(test_[\w.]+\.(py|mjs)|\w+_test\.py|[\w.]+\.regression\.mjs)$|^goldens/")
RESEARCH = re.compile(r"^(tools/calibration/|attic/|historical_cache/)")
CODE = re.compile(r"\.(py|ts|tsx|js|mjs|mts)$")      # settings, saved data and database files are reviewed, but no test can prove them
LOOK = re.compile(r"^web/(approved_designs/|.*\.(css|html|svg|png)$)")
# a path to watch, a test in a run list, or a website test with the line that prepares it
LIST_LINE = re.compile(r"^\s+(- '[\w./*-]+'|[\w./-]+\.py( \\|; do)|node [\w./-]+\.regression\.mjs(\s+# .*)?"
                       r"|npm exec --prefix web -- vite build web --ssr [\w ./-]+|echo \"export \* from '[\w$./-]+'\" > /tmp/\w+\.mjs(\s+# .*)?"
                       r"|node web/tools/ts2mjs\.mjs web/src/[\w./-]+\.ts /tmp/\w+\.mjs)$")


def is_notes(path: str) -> bool:
    """Decided from the file alone. The rules files are not notes: they change how every job behaves."""
    if path in ("CLAUDE.md", "REVIEW.md") or path.startswith((".claude/", ".github/")):
        return False
    return path.endswith(".md") or (path.startswith("docs/") and path.endswith((".png", ".jpg", ".svg")))


def is_live(path: str) -> bool:
    """Code that feeds an alarm, saved data or a page. Unknown kinds of code count as live."""
    return bool(CODE.search(path)) and not (TEST.search(path) or RESEARCH.search(path) or JUDGES.search(path)
                                            or path.startswith((".claude/", "docs/")))


def only_adds_tests(f: dict) -> bool:
    """A workflow edit that only adds tests or watched paths. A long `a && b` line may gain a worker test and lose nothing."""
    def bare(x):                # the last test in a list ends in `; do`, the others in a backslash
        return re.sub(r"(\.py)( \\|; do)$", r"\1", x)
    plus, ends = list(f["plus"]), sum(x.endswith(".py; do") for x in f["plus"]) == sum(x.endswith(".py; do") for x in f["minus"])
    for old in f["minus"]:
        same = next((new for new in plus if bare(new) == bare(old) and bare(old) != old and ends), None)
        if same is not None:
            plus.remove(same)
            continue
        grown = next((new for new in plus if set(old.split(" && ")) <= set(new.split(" && "))
                      and [x for x in new.split(" && ") if x in old.split(" && ")] == old.split(" && ")
                      and all(re.fullmatch(r"node worker/test_\w+\.mjs", x) for x in set(new.split(" && ")) - set(old.split(" && ")))), None)
        if grown is None:
            return False
        plus.remove(grown)
    return bool(f["plus"]) and all(LIST_LINE.match(x) for x in plus) and not f.get("ignores")


def only_adds_checks(old: dict, new: dict) -> bool:
    """A workflow edit that leaves every job, step and setting there was as it was, and only adds. `on` may only watch more paths."""
    def rest(d, *skip):
        return {k: v for k, v in d.items() if k not in skip}
    if rest(old, "on", True, "jobs") != rest(new, "on", True, "jobs"):
        return False
    a, b = (d.get("on", d.get(True)) for d in (old, new))
    if a != b:
        if not (isinstance(a, dict) and isinstance(b, dict) and list(a) == list(b)):
            return False
        for k in a:
            x, y = a[k] or {}, b[k] or {}
            if x != y and not (rest(x, "paths") == rest(y, "paths") and set(x.get("paths", [])) <= set(y.get("paths", ())) and "paths" in x
                               and not any(p.startswith("!") for p in set(y["paths"]) - set(x["paths"]))):
                return False
    for name, was in old["jobs"].items():
        now = new["jobs"].get(name)
        if now is None or rest(was, "steps") != rest(now, "steps"):
            return False
        before = was.get("steps", [])
        if now.get("steps", [])[:len(before)] != before:        # a new step goes last: one put earlier can change what the old ones do
            return False
    return True


def loosened(files: list[dict]) -> list[str]:
    """Changes to what judges us that could let more through. Adding a test or a watched path to a list is the one kind that can't."""
    out = []
    for f in files:
        if TEST.search(f["path"]) and f["status"] == "removed":
            out.append(f"it deletes a test ({f['path']})")
        for p in {f["path"], f.get("was") or f["path"]}:
            a_list = f["status"] == "modified" and p.startswith(".github/") and (only_adds_tests(f) or f.get("only_adds"))
            brand_new = f["status"] == "added" and not p.startswith("tools/merge_lock/")       # a new check can't loosen an old one
            if JUDGES.search(p) and not a_list and not brand_new:
                out.append(f"it changes a check that guards our work ({p})")
    return sorted(set(out))


def impostors(files: list[dict]) -> list[str]:
    """Ways a workflow in the change could pass in place of a check, or write a pass itself."""
    out = []
    for f in files:
        home = f["path"].rsplit("/", 1)[-1]
        if f["path"].startswith(".github/workflows/") and f["status"] != "removed":
            out += [f"{f['path']} has a job called {j}" for j in f.get("jobs") or ["(unreadable)"] if j == "(unreadable)" or RESERVED.get(j, home) != home]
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
    checks = {}
    for c in sorted((c for c in facts["checks"] if c["app"] == MACHINE and c["name"] not in OURS), key=lambda c: (c["at"] or "", c["id"])):
        checks[c["name"]] = c
    if not files:
        no.append("The list of changed files could not be read, or is empty.")
    notes = bool(files) and all(is_notes(f["path"]) and is_notes(f.get("was") or f["path"]) for f in files)
    need = set(REQUIRED) | (set() if notes else {"proof", "words", "read-words"})
    for name in sorted(need - set(checks)):
        wait.append(f"{name} has not run on the final version")
    for name, c in sorted(checks.items()):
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
    return {"no": no, "ask": ask, "wait": wait, "notes": False}
