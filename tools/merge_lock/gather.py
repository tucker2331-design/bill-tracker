#!/usr/bin/env python3
"""Reads one pull request from GitHub, applies rules.py, and says the result as the check `merge-lock` on its final commit.

  python3 tools/merge_lock/gather.py <number>            print the verdict, write nothing
  python3 tools/merge_lock/gather.py <number> --post     also write the check (only the workflow does this)
  python3 tools/merge_lock/gather.py <number> --tell     write to $SAY the Slack line that says Approve was pressed (only the workflow, before --yes)
  python3 tools/merge_lock/gather.py <number> --yes      record the owner's click on this run, then judge again (only the workflow)

Runs from main's copy, never the pull request's: the pull request is fetched as data and none of it is executed."""
from __future__ import annotations

import base64
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.request

import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rules  # noqa: E402

REPO = os.environ.get("GITHUB_REPOSITORY", "tucker2331-design/bill-tracker")
OWNER = REPO.split("/")[0]
OWNER_ENV = "tucker-yes"        # a GitHub environment that only the owner may approve
LOCK_ENV = "merge-lock"         # the one that holds the key of our own GitHub app; only jobs running main's code may open it
APP = os.environ.get("MERGE_LOCK_APP", "").strip()          # that app's number. GitHub takes the pass from it alone, and no pull request job can write as it
CODEX, GEMINI = "chatgpt-codex-connector[bot]", "gemini-code-assist[bot]"
STATE = re.compile(r"<!-- codex-review-state:v1 (\{.*?\}) *-->", re.S)


def run(*cmd: str, data: str | None = None) -> str:
    for wait in (3, 10, 0):         # a read that GitHub drops is asked again; a write is sent once
        r = subprocess.run(cmd, capture_output=True, text=True, input=data, timeout=120)
        if not r.returncode or data is not None or not re.search(r"HTTP 5\d\d|timed? ?out|connection|EOF", r.stderr, re.I):
            break
        time.sleep(wait)
    if r.returncode:
        raise RuntimeError(f"{' '.join(cmd)[:120]}: {r.stderr.strip()[:300]}")
    return r.stdout


def api(path: str, key: str = "") -> list:
    """Every page of a list. A failed page raises: half a list must never look like a whole one."""
    out: list = []
    for page in range(1, 40):
        got = json.loads(run("gh", "api", f"repos/{REPO}/{path}{'&' if '?' in path else '?'}per_page=100&page={page}"))
        got = got[key] if key else got
        out += got
        if len(got) < 100:
            return out
    raise RuntimeError(f"{path}: more than 3,900 rows")


def commit(ref: str) -> str:
    return run("git", "rev-parse", "--verify", f"{ref}^{{commit}}").strip()


def patch(sha: str, main: str) -> str:
    """The identity of what `sha` would add to main, leaving notes out. Merging main in, or a line moving down, doesn't change it;
    any other character does, spaces included."""
    base = run("git", "merge-base", main, sha).strip()
    return patch_of(base, sha)


def patch_of(a: str, b: str) -> str:
    names = [n for n in run("git", "diff", "--name-only", "--no-renames", "-z", a, b).split("\0") if n and not rules.is_notes(n)]
    if not names:
        return "notes only"
    diff = run("git", "diff", "--no-renames", "--full-index", "--binary", a, b, "--", *[f":(literal){n}" for n in names])
    ids = run("git", "patch-id", "--verbatim", data=diff).split()
    return ids[0] if ids else ""


def only_main_moved(seen: str, head: str, main: str) -> bool:
    """True when `head` is what git itself makes by merging main into the reviewed commit `seen`, notes aside. A hand-settled
    clash, or one more changed character, makes a different result, so it needs a new review."""
    base = run("git", "merge-base", main, head).strip()
    r = subprocess.run(["git", "merge-tree", "--write-tree", "--no-messages", "--name-only", "-z", seen, base], capture_output=True, text=True, timeout=120)
    if r.returncode not in (0, 1):
        return False
    tree = r.stdout.split("\0")[0]
    return all(rules.is_notes(x) for x in run("git", "diff", "--name-only", "--no-renames", "-z", tree, head).split("\0") if x)


def files(main: str, head: str) -> list[dict]:
    base = run("git", "merge-base", main, head).strip()
    raw = run("git", "diff", "--name-status", "-M", "-z", base, head).split("\0")
    out, i = [], 0
    while i < len(raw) - 1:
        kind, was, path = raw[i][:1], raw[i + 1], raw[i + 1]
        if kind in "RC":
            path = raw[i + 2]
        i += 3 if kind in "RC" else 2
        f: dict = {"path": path, "was": was, "status": {"A": "added", "D": "removed", "R": "renamed", "M": "modified"}.get(kind, "changed")}
        if path.startswith(".github/workflows/") and kind != "D":
            text = run("git", "show", f"{head}:{path}")
            f["jobs"], f["powers"] = workflow(text)
            f["only_adds"] = kind == "M" and only_adds(run("git", "show", f"{base}:{path}"), text)
        out.append(f)
    return out


def workflow(text: str) -> tuple[list[tuple[str, str]], list[str]]:
    """([(a job's key, the name it shows as)], the powers it has that could forge a check)"""
    try:
        doc = yaml.safe_load(text)
        jobs = doc["jobs"]
        names = [(str(k), str(j.get("name", k))) for k, j in jobs.items()]
        powers = []
        for who in (doc, *jobs.values()):
            may = who.get("permissions", None if who is doc else {})
            if may is None:
                powers.append("doesn't say what it may do (add a `permissions:` block)")
            elif may == "write-all" or (isinstance(may, dict) and "write" in (may.get("checks"), may.get("statuses"))):
                powers.append("may write checks")
            if (where := str(who.get("environment", ""))) and (LOCK_ENV in where or "${{" in where):       # a name worked out while running could be either
                powers.append("could reach the lock's own key")
            if OWNER_ENV in where:
                powers.append("uses the owner's approval step")
        for _, x in names:       # a name filled in while running is fine only when what is fixed in it rules out a check's name
            shape = "".join(".*" if part.startswith("${{") else re.escape(part) for part in re.split(r"(\$\{\{.*?\}\})", x))
            if "${{" in x and any(re.fullmatch(shape, r) for r in rules.RESERVED):
                powers.append("has a job whose name, worked out while running, could be a check's")
        return names, sorted(set(powers))
    except (yaml.YAMLError, KeyError, TypeError, AttributeError):
        return [("(unreadable)", "")], []


def only_adds(old: str, new: str) -> bool:
    try:
        return rules.only_adds(yaml.safe_load(old), yaml.safe_load(new))
    except (yaml.YAMLError, KeyError, TypeError, AttributeError):       # can't be read, so can't be proven
        return False


def shown(asks: list[str], comment: str) -> str:
    """"" when `/ask-owner` tells the owner what the yes covers: a sentence, and a picture when it is something they would see."""
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)|<img[^>]*>|/ask-owner", "", comment).strip()
    if len(text) < 25:
        return "write one plain sentence after `/ask-owner` saying what the yes covers"
    if any("on screen" in a or "looks" in a for a in asks) and not re.search(r"!\[[^\]]*\]\(https://|<img[^>]*src=\"https://", comment):
        return "add a picture to the `/ask-owner` comment"
    return ""


def who(x: dict) -> tuple[str, str]:
    """(login, type) of whoever wrote it. GitHub gives nobody at all for a deleted account, which is never a reviewer or us."""
    u = x.get("user") or {}
    return u.get("login") or "", u.get("type") or ""


def edited_by(node: str) -> str | None:
    """Who last edited a comment, or None. The owner's account can edit a bot's words, so a bot's record counts only untouched."""
    q = "query($id:ID!){node(id:$id){... on Comment{editor{login}} ... on PullRequestReview{editor{login}}}}"
    got = json.loads(run("gh", "api", "graphql", "-f", f"query={q}", "-f", f"id={node}"))["data"]["node"]
    if got is None:
        raise RuntimeError("GitHub could not say whether it was edited")
    return (got.get("editor") or {}).get("login")


def reviews(n: int, main: str, head: str) -> list[dict]:
    out = []

    def add(login, sha, why="", node=""):
        by = "Codex" if login == CODEX else "Gemini"
        r = {"by": by, "sha": sha or "", "patch": "", "real": False, "why": why}
        if not why:
            try:
                editor = edited_by(node)
                if editor and editor.replace("[bot]", "") != login.replace("[bot]", ""):
                    r["why"] = f"its words were edited by {editor}"
                else:
                    sha = commit(sha)
                    r["patch"], r["real"] = patch(head if only_main_moved(sha, head, main) else sha, main), True
            except RuntimeError as e:
                r["why"] = f"the commit it reviewed could not be read ({str(e)[:80]})"
        out.append(r)
    for c in api(f"issues/{n}/comments"):
        if who(c) == (CODEX, "Bot"):
            m = STATE.search(c["body"])
            if not m:
                if "usage limit" in c["body"].lower():
                    add(CODEX, "", "out of quota")
                continue
            s = json.loads(m[1]).get("code_review") or {}
            add(CODEX, s.get("commit_sha"), "" if s.get("status") == "completed" and s.get("commit_sha") else f"its review is {s.get('status')}", c["node_id"])
        elif who(c) == (GEMINI, "Bot") and "quota" in c["body"].lower():
            add(GEMINI, "", "out of quota")
    for r in api(f"pulls/{n}/reviews"):
        login, kind = who(r)
        if kind != "Bot" or login not in (CODEX, GEMINI):
            continue
        ok = r["body"].lstrip().startswith("## Code Review") if login == GEMINI else "**Reviewed commit:**" in r["body"]
        add(login, r["commit_id"], "" if ok else "it did not review (too large, skipped or failed)", r["node_id"])
    return out


def findings(n: int) -> list[dict]:
    rows = api(f"pulls/{n}/comments")
    out = []
    for c in rows:
        if who(c)[1] != "Bot" or c.get("in_reply_to_id"):
            continue
        answers = [r["body"].split("\n---")[0].strip() for r in rows if r.get("in_reply_to_id") == c["id"] and who(r)[0] == OWNER]
        title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>|!\[[^\]]*\]\([^)]*\)|\*\*", "", c["body"])).strip()
        out.append({"by": who(c)[0].split("-")[0], "path": c["path"], "title": title, "answered": any(len(a) >= 15 for a in answers)})
    return out


def undoes(main: str, head: str) -> bool:
    """True when this exactly takes back one of the last 50 merges to main."""
    now = patch(head, main)
    if not now or now == "notes only":
        return False
    merges = run("git", "rev-list", "--first-parent", "-50", main).split()
    return any(patch_of(m, f"{m}^1") == now for m in merges[:-1])


def ours(app: dict) -> bool:
    """Written by the lock itself? Once it has its own app, nothing GitHub's shared runner account wrote counts: any job could be behind that."""
    return str(app.get("id")) == APP if APP else app["slug"] == rules.MACHINE


def owner_yes(head: str, main: str, now: str) -> str:
    """The change the owner said yes to, from the record the lock wrote after the owner's click (merge_lock.yml, job `record`). Looked for on every
    commit of the pull request, so a later notes-only commit or a merge of main doesn't lose it."""
    for sha in run("git", "rev-list", "--first-parent", "-40", head, f"^{main}").split():
        for c in api(f"commits/{sha}/check-runs?check_name=owner-yes&filter=all", "check_runs"):
            m = re.search(r"patch:([0-9a-f]{40})", c["output"].get("summary") or "")
            if c["name"] == "owner-yes" and ours(c["app"]) and c["conclusion"] == "success" and m and \
                    (m[1] == now or only_main_moved(sha, head, main) and patch(sha, main) == m[1]):
                return now
    return ""


def owner_step_ready() -> str:
    """"" when only the owner can approve the `ask` step. Naming a step GitHub doesn't know would quietly make an open one, so look first."""
    try:
        e = json.loads(run("gh", "api", f"repos/{REPO}/environments/{OWNER_ENV}"))
    except RuntimeError as err:
        return f"the approval step `{OWNER_ENV}` could not be read ({str(err)[-80:]})"
    who = [r["reviewer"].get("login") for p in e.get("protection_rules", []) if p["type"] == "required_reviewers" for r in p["reviewers"]]
    if who != [OWNER] or e.get("can_admins_bypass", True):
        return f"the approval step `{OWNER_ENV}` is not limited to the owner"
    return ""


def owner_clicked(run_id: str) -> bool:
    got = json.loads(run("gh", "api", f"repos/{REPO}/actions/runs/{run_id}/approvals"))
    return any(a["state"] == "approved" and who(a)[0] == OWNER and OWNER_ENV in [e["name"] for e in a["environments"]] for a in got)


def gather(n: int, before: str = "") -> dict:
    """The facts about one pull request. `before` is main as it stood before the merge, for looking at one already merged."""
    pr = json.loads(run("gh", "api", f"repos/{REPO}/pulls/{n}"))
    run("git", "fetch", "-q", "origin", "+refs/heads/main:refs/lock/main", f"+refs/pull/{n}/head:refs/lock/head")
    main, head = commit(before or "refs/lock/main"), commit("refs/lock/head")
    if pr["base"]["ref"] != "main" or pr["head"]["sha"] != head:
        raise RuntimeError(f"PR {n} moved while it was being read, or is not for main")
    # a review's commit may no longer be on the branch (rebased away): it is then unreadable, and counts as no review
    facts: dict = {"number": n, "head": head, "files": files(main, head), "patch": patch(head, main), "reviews": reviews(n, main, head),
             "findings": findings(n), "undoes": undoes(main, head), "owner_yes": "",
             "checks": [{"name": c["name"], "app": c["app"]["slug"], "status": c["status"], "conclusion": c["conclusion"],
                         "id": c["id"], "summary": (c["output"].get("title") or "")[:200]}
                        for c in api(f"commits/{head}/check-runs?filter=latest", "check_runs")]}
    if rules.decide(facts)["ask"]:
        facts["owner_yes"] = owner_yes(head, main, facts["patch"])
    return facts


def say(v: dict) -> tuple[str, str, str]:
    """(conclusion, title, text)"""
    lines = [f"- {x}" for x in v["no"]] + [f"- Needs the owner's own yes: {x}." for x in v["ask"]] + [f"- Waiting: {x}." for x in v["wait"]]
    if not lines:
        return "success", "Notes only: checks passed" if v["notes"] else "Reviewed, answered and proven", "Every rule passed."
    title = "Refused" if v["no"] else "Needs the owner's yes" if v["ask"] else "Waiting for checks"
    return "failure", f"{title}: {len(lines)} thing(s) to settle", "\n".join(lines) + ("" if v["no"] or v["wait"] else "\n\nTo ask, comment `/ask-owner`, one plain sentence saying what the yes covers, and a picture if it shows on a page.")


def signed(app: str, key: str, now: int) -> str:
    """The short note, signed with our app's key, that GitHub swaps for a pass to write (RS256, good for five minutes)."""
    def b64(x: bytes) -> str:
        return base64.urlsafe_b64encode(x).rstrip(b"=").decode()
    body = b64(b'{"alg":"RS256","typ":"JWT"}') + "." + b64(json.dumps({"iat": now - 60, "exp": now + 300, "iss": app}).encode())
    with tempfile.NamedTemporaryFile("w", suffix=".pem") as fh:        # readable by this user only, gone afterwards
        fh.write(key.strip() + "\n")
        fh.flush()
        r = subprocess.run(["openssl", "dgst", "-sha256", "-sign", fh.name], input=body.encode(), capture_output=True, timeout=30)
    if r.returncode:
        raise RuntimeError("the key of the lock's app can't be used (is the whole file pasted, first and last line included?)")
    return body + "." + b64(r.stdout)


def as_app(path: str, token: str, data: dict | None = None) -> dict:
    """One call to GitHub as our app. Not through `gh`, whose error messages could print the token."""
    ask = urllib.request.Request(f"https://api.github.com/{path}", data=json.dumps(data).encode() if data is not None else None, headers={
        "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json", "Content-Type": "application/json", "User-Agent": "merge-lock"})
    with urllib.request.urlopen(ask, timeout=60) as r:
        return json.loads(r.read())


def write_check(name: str, head: str, conclusion: str, title: str, text: str) -> None:
    data = {"name": name, "head_sha": head, "status": "completed", "conclusion": conclusion, "output": {"title": title, "summary": text}}
    key = os.environ.get("MERGE_LOCK_KEY", "")
    if bool(key) != bool(APP):
        raise RuntimeError("the lock's app has a number but no key, or a key but no number")          # never fall back: a pass from the shared account would look real
    if not key:
        run("gh", "api", f"repos/{REPO}/check-runs", "--input", "-", data=json.dumps(data))
        return
    note = signed(APP, key, int(time.time()))
    place = as_app(f"repos/{REPO}/installation", note)
    token = as_app(f"app/installations/{place['id']}/access_tokens", note, {"repositories": [REPO.split("/")[1]], "permissions": {"checks": "write"}})["token"]
    as_app(f"repos/{REPO}/check-runs", token, data)


def pressed(n: int, title: str, comment: str) -> str:
    """What Slack says each time Approve is pressed, so that a press the owner didn't make stands out. The lock itself can't tell who was at their browser."""
    def plain(x: str, most: int) -> str:            # no links, pings or line breaks from a title or a comment
        x = " ".join(re.sub(r"!\[[^\]]*\]\([^)]*\)|<[^>]*>|/ask-owner|[<>&*_`~]", " ", x.split("\n---")[0]).split())
        return x if len(x) <= most else x[:most].rstrip() + " (cut short)"
    return (f"Approve was pressed for pull request {n}, \"{plain(title, 120)}\". It covers: {plain(comment, 300) or 'nothing was written'}. "
            f"If that wasn't you, say so in the project now. https://github.com/{REPO}/pull/{n}")


def main(argv: list[str]) -> int:
    n = int(argv[0])
    if "--tell" in argv:
        with open(os.environ["SAY"], "w", encoding="utf-8") as fh:
            fh.write(pressed(n, json.loads(run("gh", "api", f"repos/{REPO}/pulls/{n}"))["title"], os.environ.get("COMMENT", "")))
        return 0
    try:
        if json.loads(run("gh", "api", f"repos/{REPO}/pulls/{n}"))["state"] != "open":
            print(f"PR {n} is no longer open: nothing left to judge, and its last verdict stays as it was")       # watch.py looks at what merged
            return 0
        if "--yes" in argv:         # for the change the owner was shown, and no other
            head, asked = os.environ["ASKED_HEAD"], os.environ["ASKED_PATCH"]
            if owner_step_ready() or not owner_clicked(os.environ["GITHUB_RUN_ID"]) or not all(re.fullmatch(r"[0-9a-f]{40}", x) for x in (head, asked)):
                raise RuntimeError("no click by the owner is on record for this run " + owner_step_ready())
            write_check("owner-yes", head, "success", "The owner said yes to this exact change", f"patch:{asked}")
        facts = gather(n)
        v = rules.decide(facts)
        head, (conclusion, title, text) = facts["head"], say(v)
    except Exception as e:  # noqa: BLE001  anything unreadable is a refusal, said out loud
        v, facts = {"ask": [], "no": ["unreadable"], "wait": []}, {"patch": ""}
        head = json.loads(run("gh", "api", f"repos/{REPO}/pulls/{n}"))["head"]["sha"]
        conclusion, title, text = "failure", "Refused: the lock could not read this pull request", f"- {type(e).__name__}: {str(e)[:500]}"
    if not rules.ON:
        title = "Only reporting, blocks nothing yet. " + title
    print(f"PR {n} at {head[:7]}: {conclusion.upper()}. {title}\n{text}")
    if "--post" in argv or "--yes" in argv:
        write_check("merge-lock", head, conclusion, title, text)
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as fh:
            only_yes = v["ask"] and not v["no"] and not v["wait"]
            if only_yes and (why := shown(v["ask"], os.environ.get("COMMENT", "")) or owner_step_ready()):
                print(f"The owner is not asked yet: {why}")
                only_yes = False
            fh.write(f"head={head}\npatch={facts['patch']}\nask={'yes' if only_yes else 'no'}\n")
    return 0 if conclusion == "success" or "--post" in argv or "--yes" in argv else 1      # once the check is written, a "no" is not this job failing


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
