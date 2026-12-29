"""The bug labels, the list of parts tuned per state, and the typed-in session check. Run: python3 test_bug_checks.py"""
import datetime
import glob
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.join(ROOT, "tools", "reconciliation"))
import bug_trends as B  # noqa: E402
import chamber_conflict as C  # noqa: E402
import shared_and_tuned as S  # noqa: E402
import typed_sessions as T  # noqa: E402

KNOWN = B.states()
assert {"VA", "PA", "CA", "NY", "ALL"} <= KNOWN
good = "## 1. A bug\nLabels: VA · health · alarm · owner\n\ntext\n\n## 2. Another\n\nLabels: ALL · site · slip · review\n"
bugs, bad = B.read(good, "x", KNOWN)
assert bad == [] and [(b["name"], b["state"], b["kind"]) for b in bugs] == [("#1", "VA", "alarm"), ("#2", "ALL", "slip")], bugs
assert B.read("## 3. No labels\ntext\n", "x", KNOWN)[1], "a bug with no labels is refused"
assert B.read(good.replace("alarm", "alarms"), "x", KNOWN)[1], "a made-up word is refused"
assert B.read(good.replace("VA ·", "TX ·"), "x", KNOWN)[1], "a state we do not have is refused"
assert B.read("nothing here", "x", KNOWN)[1], "a list that reads as empty is a fault, not zero bugs"
one = "docs/failures/bugs/2026-12-29-a-bug.md"
bugs, bad = B.read("## [2026-12-29] A bug\nLabels: VA · health · alarm · owner\n", one, KNOWN)
assert bad == [] and (bugs[0]["name"], bugs[0]["list"]) == ("2026-12-29-a-bug", B.LISTS[0]), "a bug in its own file joins the main list"
assert B.read("## [2026-12-29] A bug\ntext\n", one, KNOWN)[1], "a bug's own file needs labels too"
assert B.read("A bug\nLabels: VA · health · alarm · owner\n", one, KNOWN)[1], "a file with no title is refused, not skipped"
assert bugs[0]["n"] > B.read("## 999. Old\nLabels: VA · health · alarm · owner\n", B.LISTS[0], KNOWN)[0][0]["n"], "files are newer than numbers"
rows = [{"n": (0, n, ""), "name": f"#{n}", "title": "t", "list": B.LISTS[0], "state": "VA", "part": "site", "kind": "slip", "found": "owner"} for n in range(1, 51)]
text = B.counts(rows + [{**rows[0], "n": (0, 51, ""), "kind": "finding"}])
assert "50 bugs in 2 lists (1 more" in text and "(`slip`) | 40 | 10 |" in text, "findings are not counted as bugs"
assert B.main(["--check"]) == 0, "every bug in the repo has labels"

assert S.main(["--check"]) == 0, "the list in the repo is current"
got = S.settings_in(os.path.join(S.SRC, "views", "Calendar.tsx"), set())
assert {"timezone", "crossoverBySession"} <= got, "a setting read by the page's own data code is found too"
kept = S.WORDS.pop("timezone")
assert S.build()[1] == ["the setting 'timezone' has no plain words in WORDS"], "a new setting must be described"
S.WORDS["timezone"] = kept

for typed in ("20261", "2025_0", "20252026", "2025"):
    assert T.in_python(f"x = '{typed}'") == [1], f"{typed} is a session typed into code"
assert T.in_python("x = 2027") == [1] and T.in_python('"""In 2026 it broke."""\ny = 3645  # 2026') == [], "notes are not code"
job = "on:\n  schedule:\n    - cron: '1 1 * * *'\nenv:\n  YEAR: ${{ inputs.y || '2025' }}   # was '2023'\n"
assert T.in_workflow(job) == [5] and T.in_workflow(job.replace("  schedule:", "  push:")) == [], "only jobs that start by themselves"
for form in ("YEAR: 2027", "YEAR: '2027'", "run: python3 job.py --year 2027", "run: YEAR=2027 python3 job.py", "years: [2027]"):
    assert T.in_workflow("on:\n  schedule:\n    - cron: '1 1 * * *'\n" + form + "\n") == [4], f"{form}: a year counts with or without quotes"
assert T.in_workflow("on:\n  schedule:\n    - cron: '1 1 * * *'\n# since 2026\nname: x   # 2026\n") == [], "a comment is not code"
with tempfile.TemporaryDirectory() as d:
    path = os.path.join(d, "job.py")
    for body, n in (("S = '20261'\n", 1), ("# typed-in session: why, and what notices\nS = '20261'\n", 0)):
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(body)
        assert len(T.scan(d)[0]) == n, body
found, read = T.scan()
assert found == [] and read > 60, (found, read)
# A row that contradicts itself is settled only by the state's other record (SB102's real values), never by a missing or older one
D, L = datetime.date, C.Last
own = L(D(2026, 11, 17), "S0594", "S05")
row = ("S", D(2026, 11, 17), "S0594")
assert C.settles(*row, {"H": L(), "S": own}) == "exact"
assert C.settles("S", D(2026, 7, 21), "S0544", {"H": L(), "S": own}) == "never", "covers a later day, nothing in the House"
for why, record in (("missing", None), ("empty", {"H": L(), "S": L()}), ("older", {"H": L(), "S": L(D(2026, 7, 21), "S0544", "S05")}),
                    ("really in the House", {"H": L(D(2026, 11, 17), "H1094", "H10"), "S": L(D(2026, 7, 21), "S0544", "S05")}),
                    ("both that day", {"H": L(D(2026, 11, 17), "H1094", "H10"), "S": own}), ("same day, other action", {"H": L(), "S": own._replace(code="S0501")}),
                    ("no committee", {"H": L(), "S": own._replace(committee="")})):
    assert C.settles(*row, record) == "", f"{why}: must alarm"
assert C.replay("231")["real error MISSED"] == 0 < C.replay("231")["slip settled that night"], "a real past session"
# A test no job runs goes stale unseen: nine did, one of them failing (assumptions_audit #221). A comment that names one doesn't count.
NOT_TESTS = {"test_auto_calender.py",   # an old Streamlit page, like those in pages/
             "web/src/components/__tests__/bands.regression.mjs"}   # the file it tests (components/bands.ts) is gone; it can't run


def unrun(tests, jobs):
    code = re.sub(r"(^|\s)#.*", "", jobs, flags=re.M)
    folders = [f for line in code.splitlines() if "pytest" in line for f in re.findall(r"(?<!\S)[\w./-]+/(?!\S)", line)]
    return sorted(t for t in tests if not re.search(rf"(?<![\w/]){re.escape(t)}(?!\w)", code) and not any(t.startswith(f) for f in folders))


jobs = "\n".join(open(p, encoding="utf-8").read() for p in glob.glob(os.path.join(ROOT, ".github", "workflows", "*.yml")))
ours = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.splitlines()
tests = {p for p in ours if re.search(r"(^|/)(test_\w+|\w+_test)\.py$|\.regression\.mjs$|(^|/)test_\w+\.mjs$", p) and not p.startswith("pages/")}
assert len(tests) > 60 and unrun(tests - NOT_TESTS, jobs) == [], f"no job runs: {unrun(tests - NOT_TESTS, jobs)}"
assert unrun({"a/test_x.py", "b/test_y.py", "test_z.py", "c/test_w.py"}, "run: a/test_x.py\n# b/test_y.py\n  python3 -m pytest -q c/ -v\n") == ["b/test_y.py", "test_z.py"]
print("ok: contradicting rows, bug labels, tuned parts, typed-in sessions")
