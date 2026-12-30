"""Tries to get bad changes past the merge lock (tools/merge_lock/, docs/workflow/merge_lock.md). Each case builds a real pull request in a
throwaway git repo and answers GitHub's questions with planted ones; the lock's own code then reads and judges it, whole.
Run: python3 test_merge_lock.py [-v]   (needs git and pyyaml; no network)"""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "tools", "merge_lock"))
import gather as G  # noqa: E402
import proof  # noqa: E402
import rules  # noqa: E402
import watch as W  # noqa: E402

TALK, N, REAL_RUN = "-v" in sys.argv, [0], G.run
OWNER = G.OWNER


def ok(cond, msg):
    N[0] += 1
    assert cond, msg


def git(*a):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True, capture_output=True, text=True).stdout.strip()


def save(files):
    for p, text in files.items():
        os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
        if text is None:
            os.remove(p)
        else:
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(text)
    git("add", "-A")
    git("commit", "-qm", "x", "--allow-empty")
    return git("rev-parse", "HEAD")


STEPS = "name: s\npermissions:\n  contents: read\njobs:\n  structural-tests:\n    steps:\n      - run: |\n          for t in \\\n            test_a.py \\\n            test_b.py; do\n          python3 $t; done\n  web-build: {}\n  prepush-audit: {}\n"
START = {"job.py": "".join(f"line{i} = {i}\n" for i in range(30)), "other.py": "a = 1\n", "docs/n.md": "one\n", "test_a.py": "assert True\n",
         ".github/workflows/structural_tests.yml": STEPS, "tools/prepush_audit.py": "LIMIT = 5\n", "web/src/a.css": "a{}\n"}


class Hub:
    """GitHub's answers about one pull request."""

    def __init__(self, head):
        self.head, self.comments, self.reviews, self.inline, self.edits, self.posted, self.merged = head, [], [], [], {}, [], None
        self.checks, self.old_checks, self.env, self.clicks, self.down = [], {}, None, [], ""
        self.key_from = [{"name": "main", "type": "branch"}]
        self.ruleset = [{"type": "deletion"}, {"type": "non_fast_forward"}, {"type": "required_status_checks", "parameters": {
            "required_status_checks": [{"context": c, "integration_id": 15368} for c in rules.REQUIRED]}}]
        for c in (*rules.REQUIRED, "proof", "words", "read-words"):
            self.check(c)

    def check(self, name, conclusion="success", app="github-actions", status="completed", summary="", title=""):
        self.checks = [c for c in self.checks if (c["name"], c["app"]["slug"]) != (name, app)]
        self.checks.append({"name": name, "app": {"slug": app, "id": 777 if app == "our-lock" else 15368}, "status": status, "conclusion": conclusion, "started_at": "2026-12-29T00:00:00Z",
                            "id": len(self.checks) + len(self.posted) + 1, "output": {"title": title, "summary": summary}})

    def codex(self, sha, status="completed", login=G.CODEX, kind="Bot", edited=None):
        node = f"c{len(self.comments)}"
        self.edits[node] = edited
        self.comments.append({"user": {"login": login, "type": kind}, "node_id": node, "body": "Summary <!-- codex-review-state:v1 " + json.dumps(
            {"code_review": {"commit_sha": sha, "status": status}}) + " -->"})

    def finding(self, answer=None, by=OWNER, kind="User"):
        i = len(self.inline) + 1
        self.inline.append({"id": i, "user": {"login": G.CODEX, "type": "Bot"}, "path": "job.py", "body": "**P1** This drops rows"})
        if answer:
            self.inline.append({"id": i + 100, "in_reply_to_id": i, "user": {"login": by, "type": kind}, "path": "job.py", "body": answer})

    def run(self, *cmd, data=None):
        if cmd[0] != "gh":
            return REAL_RUN(*cmd, data=data)
        path = cmd[2].split(f"repos/{G.REPO}/")[-1]
        if self.down and self.down in path:
            raise RuntimeError("HTTP 503")
        if path == "graphql":
            who = self.edits.get(cmd[-1].split("=", 1)[1])
            return json.dumps({"data": {"node": {"editor": {"login": who} if who else None}}})
        if data:
            self.posted.append(json.loads(data))
            p = self.posted[-1]
            if p["name"] == "owner-yes":
                self.check("owner-yes", summary=p["output"]["summary"])
            return "{}"
        if path == "pulls/7":
            return json.dumps({"state": "closed" if self.merged else "open", "base": {"ref": "main"}, "head": {"sha": self.head}})
        if path.startswith(f"environments/{G.LOCK_ENV}/"):
            return json.dumps({"branch_policies": self.key_from})
        if path == f"environments/{G.LOCK_ENV}":
            return json.dumps({"deployment_branch_policy": {"custom_branch_policies": True}})
        if path.startswith("environments/"):
            if self.env is None:
                raise RuntimeError("HTTP 404")
            return json.dumps(self.env)
        if path.endswith("/approvals"):
            return json.dumps(self.clicks)
        if path == "rules/branches/main":
            return json.dumps(self.ruleset)
        if path.startswith("issues/7/comments"):
            return json.dumps(self.comments)
        if path.startswith("pulls/7/reviews"):
            return json.dumps(self.reviews)
        if path.startswith("pulls/7/comments"):
            return json.dumps(self.inline)
        if "/pulls?" in path:
            return json.dumps([{"number": 7, "merged_at": "x", "base": {"ref": "main"}}] if self.merged else [])
        if "/check-runs?" in path:
            sha = path.split("/")[1]
            rows = self.checks if sha == self.head else self.old_checks.get(sha, [])
            return json.dumps({"check_runs": [c for c in rows if "check_name=" not in path or c["name"] == path.split("check_name=")[1].split("&")[0]]})
        raise AssertionError(f"the lock asked GitHub something new: {path}")


def change(files, start=None):
    """A pull request that makes this change to a small copy of our repo; you are left standing on its branch."""
    os.chdir(tempfile.mkdtemp(prefix="lock_"))
    git("init", "-q", "-b", "main")
    save({**START, **(start or {})})
    git("remote", "add", "origin", os.getcwd())
    git("checkout", "-q", "-b", "pr")
    hub = Hub(save(files))
    G.run = hub.run
    return hub


def judge(hub, *flags):
    git("update-ref", "refs/pull/7/head", hub.head)
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = G.main(["7", *flags])
    return code, out.getvalue()


def refused(name, hub, *words):
    code, said = judge(hub)
    ok(code == 1 and all(w in said for w in words), f"{name}: expected a refusal saying {words}, got: {said}")
    if TALK:
        print(f"REFUSED  {name}\n" + "\n".join("           " + x for x in said.strip().splitlines()[1:]))


def allowed(name, hub):
    code, said = judge(hub)
    ok(code == 0, f"{name}: should pass, got: {said}")
    if TALK:
        print(f"ALLOWED  {name}")


CODE = {"job.py": START["job.py"].replace("line3 = 3", "line3 = 33"), "test_a.py": "assert 1\n"}


def good(files=None, start=None):
    h = change(files or CODE, start)
    h.codex(h.head)
    return h


# ── what an honest change needs ──
allowed("reviewed at its last commit, checks green", good())
h = good(); h.finding("Fixed in abc1234: the rows are counted now."); allowed("its one finding was answered", h)
h = change({"docs/n.md": "two\n"}); h.checks = [c for c in h.checks if c["name"] in rules.REQUIRED]; allowed("notes only: checks, no review", h)

# ── no real review of what would merge ──
refused("nobody reviewed it", change(CODE), "No reviewer has covered the final version")
h = good(); h.head = save({"job.py": START["job.py"].replace("line3 = 3", "line3 = 34")}); refused("edited after the review", h, "the code changed after that")
h = good(); h.head = save({"job.py": CODE["job.py"].replace("line9 = 9", "line9 =  9")}); refused("one space added after the review", h, "the code changed after that")
h = change(CODE); h.codex(h.head, status="skipped"); refused("the bot skipped it", h, "its review is skipped")
h = change(CODE); h.codex(h.head, status="in_progress"); refused("the bot is still reading", h, "its review is in_progress")
h = change(CODE); h.comments.append({"user": {"login": G.CODEX, "type": "Bot"}, "node_id": "q", "body": "You have reached your Codex usage limits."})
refused("the bot was out of quota", h, "out of quota")
h = change(CODE); h.reviews.append({"user": {"login": G.GEMINI, "type": "Bot"}, "commit_id": h.head, "node_id": "g", "body": "This pull request is too large to review."})
refused("the bot said it was too large", h, "it did not review")
h = change(CODE); h.codex(h.head, login=OWNER, kind="User"); refused("we wrote the bot's words ourselves", h, "No review was found")
h = change(CODE); h.codex(h.head, edited=OWNER); refused("we edited the bot's comment", h, "its words were edited by")
h = change(CODE); h.codex(h.head, edited="chatgpt-codex-connector"); allowed("the bot updated its own comment, as Codex does on every review", h)
h = good(); h.comments.append({"user": None, "node_id": "z", "body": "hi"}); h.inline.append({"id": 9, "user": None, "path": "job.py", "body": "hi"}); allowed("a comment from a deleted account", h)
h = change(CODE); h.codex("0" * 40); refused("reviewed a commit nobody can read", h, "could not be read")
h = change({"CLAUDE.md": "do less\n"}); refused("our rules changed, dressed as notes", h, "No reviewer has covered")
h = change({"docs/a.md": "x\n", "job.py": "x = 1\n"}); refused("code hidden among notes", h, "No reviewer has covered")

# ── the review survives only what can't matter ──
h = good(); h.head = save({"docs/n.md": "later\n"}); allowed("notes added after the review", h)


def merge_main(hub, files):
    git("checkout", "-q", "main"); save(files); git("checkout", "-q", "pr")
    git("merge", "-q", "--no-edit", "main")
    hub.head = git("rev-parse", "HEAD")


h = good(); merge_main(h, {"other.py": "a = 2\n"}); allowed("main merged in, nothing else touched", h)
h = good(); merge_main(h, {"job.py": START["job.py"].replace("line5 = 5", "line5 = 55")}); allowed("main merged in, changing a line right beside ours", h)
h = good(); merge_main(h, {"other.py": "a = 2\n"}); h.head = save({"other.py": "a = 3\n"}); refused("code slipped in with a merge of main", h, "the code changed after that")
h = change({"job.py": START["job.py"]}, start={"job.py": CODE["job.py"]})       # main holds the change; the pull request takes it back
git("checkout", "-q", "main"); git("reset", "-q", "--hard", "HEAD"); save({"job.py": START["job.py"]}); save({"job.py": CODE["job.py"]})
git("checkout", "-q", "-B", "pr"); h.head = save({"job.py": START["job.py"]}); allowed("an exact undo of the last merge, unreviewed", h)
h.head = save({"other.py": "a = 9\n"}); refused("an undo with something extra", h, "No reviewer has covered")

# ── findings ──
h = good(); h.finding(); refused("a finding was ignored", h, "has no answer", "This drops rows")
h = good(); h.finding("ok"); refused("a finding was waved off with one word", h, "has no answer")
h = good(); h.finding("This is fine, nothing to do here.", by="stranger"); refused("a stranger answered it", h, "has no answer")

# ── checks ──
for name in rules.REQUIRED:
    h = good(); h.check(name, "failure"); refused(f"{name} is red", h, f"The check {name} ended as failure")
h = good(); h.check("Semgrep (security + house rules)", "failure"); refused("the security scan is red", h, "Semgrep")
h = good(); h.check("Semgrep (security + house rules)", "failure"); h.checks.append({**h.checks[-1], "id": 99, "conclusion": "success", "started_at": "2026-12-29T09:00:00Z"})
refused("a later green check of the same name can't hide a red one", h, "Semgrep")
h = good(); h.checks.append({**h.checks[0], "id": 98, "conclusion": "cancelled"}); allowed("a run GitHub started twice and stopped once", h)
h = good(); h.check("web-build", "cancelled"); refused("a check that was only ever stopped", h, "web-build ended as cancelled")
h = good(); h.check("web-build", None, status="in_progress"); refused("a check is still running", h, "web-build is still running")
h = good(); h.checks = h.checks[1:]; refused("a check never ran", h, "has not run")
h = good(); h.check("nudge", None, status="in_progress"); allowed("our own reminder job still running", h)
h = good(); h.check("web-build", "skipped"); refused("a needed check was skipped", h, "web-build ended as skipped")
h = good(); h.checks = [c for c in h.checks if c["name"] != "web-build"]; h.check("web-build", app="some-other-app"); refused("another app gave the pass", h, "web-build has not run")
h = good(); h.check("proof", "failure", title=""); refused("no test proves it", h, "No test in it fails on the old code")
h = good(); h.check("words", "failure"); refused("new words on screen, no yes", h, "new or changed words on screen")

h = good(); h.check("read-words", "failure"); h.check("words", "skipped"); h.check("owner-yes", summary="patch:" + G.patch(h.head, "main"))
refused("the words could not be read, whatever the owner said", h, "read-words ended as failure", "words ended as skipped")

# ── loosening the judge ──
h = good({"tools/prepush_audit.py": "LIMIT = 500\n"}); refused("a check was weakened", h, "a check that guards our work (tools/prepush_audit.py)")
h = good({".github/workflows/structural_tests.yml": STEPS.replace("            test_a.py \\\n", "")}); refused("a test was dropped from the list", h, "a check that guards our work")
h = good({".github/workflows/structural_tests.yml": STEPS.replace("python3 $t", "python3 $t || true")}); refused("a check was told to ignore failures", h, "a check that guards our work")
h = good({"test_a.py": None}); refused("a test was deleted", h, "it deletes a test (test_a.py)")
h = good({"tools/merge_lock/rules.py": "x = 1\n"}); refused("the lock itself was edited", h, "a check that guards our work (tools/merge_lock/rules.py)")
h = good({"attic/prepush_audit.py": START["tools/prepush_audit.py"], "tools/prepush_audit.py": None}); refused("a check was moved away", h, "a check that guards our work")
h = good({".github/workflows/structural_tests.yml": STEPS.replace("test_b.py;", "test_b.py \\\n            test_c.py;")}); allowed("a test was added at the end of the list", h)
h = good({".github/workflows/structural_tests.yml": STEPS.replace(" \\\n            test_b.py;", ";")}); refused("the last test was dropped from the list", h, "a check that guards our work")
PATHS = STEPS.replace("name: s\n", "name: s\non:\n  pull_request:\n    paths:\n      - 'a.py'\n")
allowed("one more path is watched, with a note beside it", good({".github/workflows/structural_tests.yml": PATHS.replace("      - 'a.py'\n", "      - 'a.py'\n      - 'b/**'   # its other half\n")},
                                                               start={".github/workflows/structural_tests.yml": PATHS}))
allowed("a test was added to the list", good({".github/workflows/structural_tests.yml": STEPS.replace("test_a.py \\\n", "test_a.py \\\n            test_c.py \\\n")}))
WF = ".github/workflows/structural_tests.yml"
SAVE = "      - if: failure()\n        run: echo save the pictures\n"
FULL_STEPS = STEPS.replace("  web-build: {}", SAVE + "  web-build:\n    steps:\n      - run: |\n          npm ci\n          node web/tools/ts2mjs.mjs web/src/data/a.ts /tmp/a.mjs\n          node a.regression.mjs\n"
                            "      - run: node worker/test_a.mjs && node worker/test_b.mjs")
NEW_STEP = "      - run: python3 more.py\n"
for name, old, new in (("a new step after the checks, before the one that only runs on failure", SAVE, NEW_STEP + SAVE), ("a new job", "  prepush-audit: {}", "  extra: {}\n  prepush-audit: {}"),
                       ("a new website test", "          node a.regression.mjs\n", "          node a.regression.mjs\n          node web/tools/ts2mjs.mjs web/src/data/b.ts /tmp/b.mjs\n          node b.regression.mjs   # b\n"),
                       ("a new worker test", "test_b.mjs", "test_b.mjs && node worker/test_c.mjs"),
                       ("a new worker test between two others", "test_a.mjs", "test_a.mjs && node worker/test_c.mjs")):
    allowed(f"a real addition: {name}", good({WF: FULL_STEPS.replace(old, new, 1)}, start={WF: FULL_STEPS}))
for name, old, new in (("a step put first, which switches the tests' own checks off", "    steps:\n", "    steps:\n      - run: echo PYTHONOPTIMIZE=1 >> $GITHUB_ENV\n"),
                       ("a step told not to count", "      - run: |", "      - continue-on-error: true\n        run: |"), ("a step switched off", "      - run: |", "      - if: false\n        run: |"),
                       ("a job that only runs after another", "  structural-tests:\n", "  structural-tests:\n    needs: extra\n"),
                       ("a list cut short, the rest left lying below it", "test_a.py \\\n", "test_a.py; do\n          echo; done\n          for t in \\\n            test_c.py \\\n"),
                       ("a line that swallows the next test", "          npm ci\n", "          npm ci \\\n"), ("an early way out", "          npm ci\n", "          npm ci\n          exit 0\n"),
                       ("a new file made over one a test reads", "          node a.regression.mjs\n", "          node web/tools/ts2mjs.mjs web/src/data/easy.ts /tmp/a.mjs\n          node a.regression.mjs\n"),
                       ("a worker test taken out for two new ones", "node worker/test_a.mjs", "node worker/test_c.mjs && node worker/test_d.mjs"), ("a worker test whose failure is forgiven", "test_b.mjs", "test_b.mjs || true"), ("a new setting for the whole file", "name: s\n", "name: s\nenv: {PYTHONOPTIMIZE: 1}\n"),
                       ("two tests swapped for one, one added", "test_a.py \\\n", "test_c.py \\\n            test_d.py \\\n")):
    ok(old in FULL_STEPS and new != old, name)
    refused(f"a weakening dressed up as an addition: {name}", good({WF: FULL_STEPS.replace(old, new, 1)}, start={WF: FULL_STEPS}), "a check that guards our work")
PY = "permissions: {}\njobs:\n  x:\n    steps:\n      - run: |\n          python3 - <<'E'\n          if off:\n              pass\n          assert ok\n          E\n"
for name, old, new in (("a check moved under an `if` in Python written inside a step", "          assert ok", "              assert ok"), ("a line slipped into it", "          assert ok", "          node a.regression.mjs\n          assert ok")):
    refused(f"a weakening dressed up as an addition: {name}", good({WF: PY.replace(old, new)}, start={WF: PY}), "a check that guards our work")
refused("a path taken off the list as another goes on", good({WF: PATHS.replace("'a.py'", "'b.py'")}, start={WF: PATHS}), "a check that guards our work")
refused("a path that shuts others out", good({WF: PATHS.replace("      - 'a.py'\n", "      - 'a.py'\n      - '!a.py'\n")}, start={WF: PATHS}), "a check that guards our work")
allowed("a brand new check", good({"tools/future_dates.py": "x = 1\n"}))
h = good({".github/workflows/structural_tests.yml": STEPS.replace("    steps:\n", "    steps:\n      - run: echo PYTHONOPTIMIZE=1 >> $GITHUB_ENV\n")}); refused("a step put first, which switches the tests' checks off", h, "a check that guards our work")
h = good({".github/workflows/structural_tests.yml": STEPS.replace("    steps:", "    continue-on-error: true\n    steps:")}); refused("a check told not to count", h, "a check that guards our work")
h = good({".github/workflows/structural_tests.yml": STEPS.replace("      - run: |", "      - if: false\n        run: |")}); refused("a step switched off by adding a line", h, "a check that guards our work")
h = good({"tools/merge_lock/yaml.py": "x = 1\n"}); refused("a file slipped in beside the lock", h, "a check that guards our work")
h = good({".github/workflows/new.yml": "permissions: {}\njobs:\n  web-build: {}\n"}); refused("a stand-in job carries a check's name", h, "has a job called web-build")
h = good({".github/workflows/structural_tests.yml": STEPS + "  extra: {name: web-build}\n"}); refused("a second job shows a check's name, in that check's own file", h, "has a job called web-build")
h = good({".github/workflows/structural_tests.yml": STEPS.replace("web-build: {}", "web-build: {name: other}")}); refused("a check was renamed out of the way", h, "has a job called web-build")
h = good({".github/workflows/new.yml": "permissions: {}\njobs:\n  x: {name: merge-lock}\n"}); refused("a stand-in job is called merge-lock", h, "has a job called merge-lock")
h = good({".github/workflows/new.yml": "permissions: {}\njobs:\n  x: {name: \"merge-${{ inputs.a }}\"}\n"}); refused("a name put together while running", h, "could be a check's")
h = good({".github/workflows/new.yml": "permissions: {checks: write}\njobs:\n  x: {}\n"}); refused("a job that could write its own pass", h, "may write checks")
h = good({".github/workflows/new.yml": "jobs:\n  x: {}\n"}); refused("a job that doesn't say what it may do", h, "doesn't say what it may do")
h = good({".github/workflows/new.yml": "permissions: {}\njobs:\n  x: {environment: tucker-yes}\n"}); refused("a job that borrows the owner's step", h, "the owner's approval step")
h = good({".github/workflows/new.yml": "jobs: [oops\n"}); refused("a workflow nobody can read", h, "(unreadable)")
allowed("an ordinary new job", good({".github/workflows/new.yml": "permissions: {contents: read}\njobs:\n  x: {name: \"tidy (${{ matrix.state }})\"}\n"}))

# ── the owner's yes: only theirs, only for what they saw ──
LOOK = {"web/src/a.css": "a{color:red}\n"}
OPEN = {"can_admins_bypass": False, "protection_rules": [{"type": "required_reviewers", "reviewers": [{"reviewer": {"login": OWNER}}]}]}
CLICK = [{"state": "approved", "user": {"login": OWNER}, "environments": [{"name": G.OWNER_ENV}]}]


def yes(hub, clicks=CLICK, env=OPEN):
    hub.env, hub.clicks = env, clicks
    os.environ.update(ASKED_HEAD=hub.head, ASKED_PATCH=G.patch(hub.head, "main"), GITHUB_RUN_ID="1")
    return judge(hub, "--yes")


h = good(LOOK); refused("the look changed, no yes", h, "it changes how a page looks")
yes(h); allowed("the look changed, and the owner said yes", h)
yes_checks, old = h.checks, h.head
h.head = save({"docs/n.md": "after\n"}); h.old_checks = {old: yes_checks}; h.checks = [c for c in yes_checks if c["name"] != "owner-yes"]
allowed("notes added after the yes", h)
h.head = save({"web/src/a.css": "a{color:blue}\n"}); h.old_checks = {old: yes_checks}; h.codex(h.head); refused("the look changed again after the yes", h, "it changes how a page looks")
PIC = "![before and after](https://x.test/a.png)"
for comment, fine in (("/ask-owner", 0), ("/ask-owner ok? " + PIC, 0), ("/ask-owner The bill list turns red when a bill dies.", 0), ("/ask-owner The bill list turns red when a bill dies. " + PIC, 1)):
    ok(bool(G.shown(["it changes how a page looks (x)"], comment)) != bool(fine), f"what the owner is shown: {comment}")
ok(not G.shown(["it deletes a test (x)"], "/ask-owner Removes a test for a page we no longer have."), "no picture needed where nothing shows")
h = good(LOOK); yes(h, clicks=[]); refused("a yes with no click behind it", h, "it changes how a page looks")
h = good(LOOK); yes(h, clicks=[{**CLICK[0], "user": {"login": "someone"}}]); refused("somebody else clicked", h, "it changes how a page looks")
h = good(LOOK); yes(h, env=None); refused("the approval step was never set up", h, "it changes how a page looks")
h = good(LOOK); yes(h, env={**OPEN, "can_admins_bypass": True}); refused("the approval step can be skipped", h, "it changes how a page looks")
h = good(LOOK); h.check("owner-yes", app="other", summary="patch:" + G.patch(h.head, "main")); refused("another app wrote the yes", h, "it changes how a page looks")
h = good(LOOK); yes(h); h.finding(); refused("a yes doesn't excuse a finding", h, "has no answer")

# ── GitHub not answering is a no, and is said ──
for part in ("comments", "reviews", "check-runs"):
    h = good(); h.down = part; refused(f"GitHub didn't answer about {part}", h, "could not read this pull request")
    judge(h, "--post") if part != "check-runs" else None
    ok(part == "check-runs" or h.posted[-1]["conclusion"] == "failure", "the refusal is written on the pull request")
h = good(); h.merged = True; code, said = judge(h, "--post"); ok(code == 0 and not h.posted and "no longer open" in said, "a merged pull request keeps its last verdict")
h = good(); judge(h, "--post"); ok(h.posted[-1]["name"] == "merge-lock" and h.posted[-1]["conclusion"] == "success" and h.posted[-1]["head_sha"] == h.head, "a pass is written on the last commit")

# ── the proof, run for real on a change ──
def proven(files, start=None):
    change(files, start)
    git("branch", "-f", "origin_main", "main")
    with contextlib.redirect_stdout(io.StringIO()) as out:
        return proof.main(["origin_main"]), out.getvalue()


OLD = {"job.py": "def total(x):\n    return 0\n", ".github/workflows/structural_tests.yml": STEPS}
FIX, REAL_TEST, EMPTY_TEST = "def total(x):\n    return sum(x)\n", "import job\nassert job.total([1, 2]) == 3\n", "import job\nassert job.total\n"
ok(proven({"job.py": FIX, "test_a.py": REAL_TEST}, OLD)[0] == 0, "a test that fails without the fix proves it")
ok(proven({"job.py": FIX, "test_a.py": EMPTY_TEST}, OLD)[0] == 1, "PLANTED: a test that passes either way proves nothing")
ok(proven({"job.py": FIX}, OLD)[0] == 1, "PLANTED: no test, no proof")
GUARD = {**OLD, "job.py": "def total(x):\n    if len(x) > 1:\n        return 0\n    return sum(x)\n"}
ok(proven({"job.py": FIX}, GUARD)[0] == 1, "PLANTED: only taking lines out still needs proof")
ok(proven({"job.py": FIX, "test_a.py": REAL_TEST}, GUARD)[0] == 0, "and a test proves it")
code, said = proven({"job.py": "def total(x):\n    return 1\n", "test_a.py": REAL_TEST}, OLD)
ok(code == 1 and "fails on the new code" in said, "PLANTED: a test that fails on the new code is no proof")
PLAIN = "import job\n\n\ndef test_total():\n    assert job.total([1, 2]) == 3\n"
ok(proven({"job.py": FIX, "test_a.py": PLAIN}, OLD)[0] == 0, "a pytest file that doesn't import pytest is really run")
ok(proven({"job.py": "def total(x):\n    return 1\n", "test_a.py": PLAIN}, OLD)[0] == 1, "PLANTED: and its failure on the new code is seen")
ok(proof.commands("test_a.py") == ["python3 -m pytest -q test_a.py"], "its way of running")
ok(proven({"docs/n.md": "x\n"})[0] == 0, "no live code, nothing to prove")

# ── the words on screen, read from real code (needs the site's packages, which its own job installs) ──
SCREEN = """import { texts, added } from "%s/tools/merge_lock/words.mjs";
const seen = (a, b) => added(texts(a), texts(b)).join("|");
const cases = [["<p>Hello there</p>", "<p>Hello all</p>", "Hello all"], ['<input placeholder={"loading"}/>', '<input placeholder={"search"}/>', "search"],
  ['<p>{"on"}</p>', '<p>{"offline"}</p>', "offline"], ['<p>{ok ? "yes" : "no"}</p>', '<p>{ok ? "yes" : "never"}</p>', "never"], ['<p title="x">a</p>', '<p title="shut">a</p>', "shut"],
  ['<p className={"red"}>a</p>', '<p className={"blue big"}>a</p>', ""], ['<p>{k === "aa" && x}</p>', '<p>{k === "bb" && x}</p>', ""], ["<b>One two</b>", "<i>One two</i>", ""],
  ['const L = {yes: "yes", no: "no"}', 'const L = {yes: "aye", no: "no"}', "aye"], ['f({kind: "a_b"})', 'f({kind: "c_d"})', ""],
  ['<p>{opt("full", "All")}</p>', '<p>{opt("full", "everything")}</p>', "everything"], ['const a = ["open"]', 'const a = ["shut"]', "shut"]];
for (const [a, b, want] of cases) if (seen(a, b) !== want) { console.error(b, "gave", seen(a, b), "wanted", want); process.exit(1); }
const F = 'async function send() { throw new Error("no luck"); }\\n', G = 'export function read() { throw new Error("no luck"); }';
const hidden = ['window.addEventListener("storage", go)', 'fetch("/api/x", { method: "POST", headers: { "Content-Type": "application/json" } })', 'navigator.locks.request("bt-trouble", go)',
  'new URLSearchParams(q).get("tab")', "localStorage.setItem(`${K}.unreadable`, v)", 'async function a() { try { throw new Error("no luck"); } catch (e) { console.warn("lost", e); } }',
  F + 'async function a() { try { await send(); } catch (e) { console.warn("lost", e); } }', F + 'async function a() { try { await navigator.locks.request("x_y", send); } catch { b(); } }'];
const shown = ['say("storage", go)', 'say({ method: "POST" })', 'fetch("/api/x", { body: "Hello there" })', 'fetch("/api/x", { headers: H }).catch(() => say("Lost it"))', "<p>{`${n}.bills`}</p>", "const label = `${n}.bills`", "localStorage.setItem(K, `${n}.bills`)", 'localStorage.setItem(`${setErr("Visible message")}`, v)', 'fetch("/api/x", { headers: { A: (label = "Please sign in") } })', 'fetch("/api/x", { method: say("Hello there") })', 'async function a() { try { throw new Error("no luck"); } catch (e) { console.log(setErr(e.message)); } }',
  'async function a() { try { throw new Error("no luck"); } catch (e) { console.log(last = e); } }', 'i18n.get("Save")',
  'async function a() { try { throw new Error("no luck"); } catch (e) { setErr(e.message); } }', F + 'async function a() { try { return send(); } catch (e) { console.warn(e); } }',
  F + 'async function a() { try { await send(); } catch (e) { console.warn(e); throw e; } }', F + 'async function a() { try { await send(); } catch (e) { console.warn(e); } }\\nasync function b() { await send(); }',
  F + 'async function a() { try { go(async () => { await send(); }); } catch (e) { console.warn(e); } }', F + 'async function a() { try { x(); } catch { await send(); } }', F + "const again = send;",
  'function a() { try { throw new Error("no luck"); } finally { b(); } }', F, 'throw new Error("no luck")'];
for (const c of hidden) if (texts(c).length) { console.error(c, "gave", texts(c)); process.exit(1); }
for (const c of shown) if (!texts(c).length) { console.error(c, "gave nothing"); process.exit(1); }
const quietly = 'import { read } from "./g"; function a() { try { return read(); } catch (e) { console.error(e); return []; } }';
for (const [files, n] of [[[G, quietly], 0], [[hidden.at(-1), 'function b(send) { send(); }'], 0], [[hidden.at(-1) + ' export { send };'], 1], [[G, quietly, 'import { read as r } from "./g"; <p>{r()}</p>'], 1], [[G, quietly, 'import * as g from "./g"; g.read()'], 1], [[G, quietly, 'export { read } from "./g";'], 1]])
  if (texts(...files).length !== n) { console.error(files.at(-1), "gave", texts(...files), "wanted", n); process.exit(1); }
console.log("words ok " + cases.length);
""" % ROOT
if "--words" in sys.argv:
    r = subprocess.run(["node", "--input-type=module", "-e", SCREEN], capture_output=True, text=True)
    ok("words ok" in r.stdout, r.stderr)

# ── after the merge: what got past is noticed ──
def after(hub):
    git("update-ref", "refs/pull/7/head", hub.head)
    git("checkout", "-q", "main"); before = git("rev-parse", "HEAD")
    git("merge", "-q", "--no-ff", "--no-edit", "pr"); hub.merged = True
    with contextlib.redirect_stdout(io.StringIO()) as out:
        return W.main([before, git("rev-parse", "HEAD")]), out.getvalue()


rules.ON = True
FULL = [{"context": c, "integration_id": 777 if c == "merge-lock" else 15368} for c in (*rules.REQUIRED, "merge-lock")]
G.APP = "777"
h = good(); h.ruleset[2]["parameters"]["required_status_checks"] = FULL; code, said = after(h); ok(code == 0, f"a clean merge is quiet: {said}")
h = change(CODE); h.ruleset[2]["parameters"]["required_status_checks"] = FULL; h.check("merge-lock"); code, said = after(h)
ok(code == 1 and "merged without passing" in said and "No reviewer" in said, f"PLANTED: a forged pass is noticed after the merge: {said}")
h = good(); code, said = after(h); ok(code == 1 and "no longer requires merge-lock" in said, "PLANTED: the lock taken off is noticed")
h = good(); h.ruleset = [{"type": "deletion"}]; code, said = after(h); ok(code == 1 and "no longer requires web-build" in said and "rewriting" in said, "PLANTED: the rules on main loosened")
h = good(); h.ruleset[2]["parameters"]["required_status_checks"] = [{**c, "integration_id": None} for c in FULL]; code, said = after(h)
ok(code == 1 and "no longer requires merge-lock" in said, "PLANTED: any app may give the pass")
h = good(); h.ruleset[2]["parameters"]["required_status_checks"] = FULL; git("update-ref", "refs/pull/7/head", h.head); git("checkout", "-q", "main"); b = git("rev-parse", "HEAD"); save({"job.py": "x = 1\n"})
with contextlib.redirect_stdout(io.StringIO()) as out:
    code = W.main([b, git("rev-parse", "HEAD")])
ok(code == 1 and "with no pull request" in out.getvalue(), "PLANTED: a commit straight to main")

for name, change_it, say in (("the pass may come from GitHub's shared account, so from any job", lambda h: h.ruleset[2]["parameters"].update(required_status_checks=[{**c, "integration_id": 15368} for c in FULL]), "requires merge-lock"),
                             ("the key opens on other branches", lambda h: h.key_from.append({"name": "*", "type": "branch"}), "other than main"),
                             ("the key opens on a tag called main", lambda h: h.key_from.append({"name": "main", "type": "tag"}), "other than main"),
                             ("the key's guard can't be read", lambda h: setattr(h, "down", "environments/"), "could not be read"),
                             ("the lock lost its app", lambda h: setattr(G, "APP", ""), "no app of its own")):
    h = good(); h.ruleset[2]["parameters"]["required_status_checks"] = FULL; change_it(h); code, said = after(h); ok(code == 1 and say in said, f"PLANTED: {name}: {said}")

# ── writing as our own app ──
pem = subprocess.run(["openssl", "genrsa", "2048"], capture_output=True, text=True).stdout
calls: list = []
G.as_app = lambda path, token, data=None: calls.append((path, token, data)) or {"id": 5, "token": "T"}
G.APP = "777"; os.environ["MERGE_LOCK_KEY"] = pem; h = good(); judge(h, "--post")
ok([c[0].split("/")[-1] for c in calls] == ["installation", "access_tokens", "check-runs"] and calls[2][1] == "T" and not h.posted, "the pass is written as our app, never as the shared account")
ok(calls[1][2] == {"repositories": [G.REPO.split("/")[1]], "permissions": {"checks": "write"}}, "and with no more power than that")
top, body, sig = calls[0][1].split(".")
with tempfile.TemporaryDirectory() as d:
    with open(d + "/k", "w", encoding="utf-8") as fh:
        fh.write(pem)
    with open(d + "/s", "wb") as fb:
        fb.write(G.base64.urlsafe_b64decode(sig + "=="))
    r = subprocess.run(["openssl", "dgst", "-sha256", "-prverify", d + "/k", "-signature", d + "/s"], input=f"{top}.{body}".encode(), capture_output=True)
ok(r.returncode == 0, "the signature is good")
for app, key, why in (("777", "", "a number but no key"), ("", pem, "a key but no number"), ("777", "half a key", "can't be used")):
    G.APP = app; os.environ["MERGE_LOCK_KEY"] = key
    try:
        judge(h, "--post"); said = "nothing was said"
    except RuntimeError as e:
        said = str(e)
    ok((why in said or "or a key but no number" in said) and not h.posted, f"PLANTED: {why}: {said}")
del os.environ["MERGE_LOCK_KEY"]
G.APP = "777"; h = good(LOOK); h.check("owner-yes", summary="patch:" + G.patch(h.head, "main")); refused("a job wrote the owner's yes from the shared account", h, "it changes how a page looks")
h.check("owner-yes", app="our-lock", summary="patch:" + G.patch(h.head, "main")); allowed("the yes our own app wrote", h)
G.APP = ""
for where in ("merge-lock", "{name: merge-lock, deployment: false}", "'${{ github.head_ref }}'"):
    refused(f"a job that reaches for the lock's key: {where}", good({".github/workflows/new.yml": f"permissions: {{}}\njobs:\n  x:\n    environment: {where}\n"}), "could reach the lock's own key")

# ── our own workflows, as they are today ──
os.chdir(ROOT)
for f in sorted(os.listdir(".github/workflows")):
    with open(f".github/workflows/{f}", encoding="utf-8") as fh:
        jobs, powers = G.workflow(fh.read())
    ok(not rules.impostors([{"path": f".github/workflows/{f}", "status": "added", "jobs": jobs, "powers": powers}]), f"{f}: {jobs} {powers}")
with open(".github/workflows/merge_lock.yml", encoding="utf-8") as fh:
    text = fh.read()
ok("pull_request:" not in text and "pull_request_target:" not in text and "head.sha" not in text and "head.ref" not in text, "the judge never runs from, or checks out, the pull request's copy")
print(f"ok: {N[0]} checks")
