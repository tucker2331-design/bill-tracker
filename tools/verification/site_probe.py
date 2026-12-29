#!/usr/bin/env python3
"""Site probe — does each live site work for a visitor, and is it running the code on main? (2026-12-19)

WHY. Every other guard reads the sheets. None of them looks at the site a lobbyist opens. A deploy that ships a broken
bundle, a Worker that throws, a sign-in gate left open, a Pennsylvania site built as Virginia, or a deploy that quietly
stopped running would each leave the sheets perfect and every guard green. Owner, 2026-12-19: "we need a way to ensure
health into the future without knowing what exactly will break". This probe asks the site itself, the way a visitor's
browser would, without predicting which part will fail.

TWO ROWS per state (Guard_Status, so the Health page shows them and the ledger opens an incident on either):
  check:site    the site works for a visitor:
                  * the page loads, and carries the build stamp (web/vite.config.ts) for THIS state;
                  * every script and stylesheet the page names loads, with its own content type;
                  * the security headers match worker/headers.js (read from the repo, not copied here);
                  * the bill tab is NOT readable without signing in (anything but 401/403 is a failure);
                  * a deep link (/legislators) answers with the app, not an error;
                  * the census district files load as JSON for this state, when the repo has them.
  check:deploy  the site runs the code on main: the commit in its build stamp must BE on main (a branch build that
                reached production fails: unreviewed code is what visitors see; measured 2026-12-19, the VA site
                served PR #320 before merge), and the files the site is built from (SITE_INPUTS + this state's wrangler
                file) must be the SAME FILES as main's, or main's at some point in the last DEPLOY_GRACE (a build is
                on its way). Files are compared by GitHub's own content id, never by commit dates: a site on an old
                commit whose files are unchanged is up to date, and a change is seen however old its commits are.

The address comes from each state's own wrangler file (`name` + the account's workers.dev subdomain), found by its
BILL_TRACKER_STATE, so a renamed Worker (docs/workflow/va_worker_rename.md) is followed without editing this file.
An unreachable site is `unknown`, never a pass. Run: python3 tools/verification/site_probe.py [VA|PA|CA] (prints only).
"""
from __future__ import annotations

import datetime as _dt
import http.client
import json
import os
import re
import sys
import urllib.error
import urllib.request
from html.parser import HTMLParser
from typing import Any, Callable, Dict, List, Optional, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# The Cloudflare account's workers.dev subdomain: one per account, the same for every state's site. Not derivable from
# the repo; overridable (SITE_WORKERS_SUBDOMAIN, or SITE_ORIGIN_<ST> for a custom domain). If it ever changes, every
# probe goes `unknown` (the address does not resolve) and opens an incident: drift is loud, not silent.
WORKERS_SUBDOMAIN = os.environ.get("SITE_WORKERS_SUBDOMAIN", "tucker2331")
DEPLOY_GRACE = _dt.timedelta(hours=3)     # a Workers build takes minutes; the guard runs every 6 h
# Everything a site is built from, + the state's wrangler file. The last two are read by web/vite.config.ts. If the
# list missed one, a change to it could wait forever unseen, so web-build builds every site from ONLY these files and
# compares it with the real build (site_inputs_check.py), and none may match a rule Cloudflare skips
# (site_build_skips.txt; test_site_probe.py).
SITE_INPUTS = ("web", "worker", "package.json", "cadence_profiles.json", "tools/design_match/approved_port.mjs")
TIMEOUT = 30
UA = "bill-tracker-site-probe"

Fetch = Callable[[str], Tuple[int, Dict[str, str], bytes]]


# ── where each site lives ─────────────────────────────────────────────────────────────────────────────────────────
def wrangler_for(state: str, root: str = ROOT) -> Optional[str]:
    """The wrangler file whose BILL_TRACKER_STATE is `state` (structural: no table of file names)."""
    for fn in sorted(os.listdir(root)):
        if fn.startswith("wrangler") and fn.endswith(".toml"):
            with open(os.path.join(root, fn), encoding="utf-8") as f:
                if re.search(rf'^\s*BILL_TRACKER_STATE\s*=\s*"{re.escape(state)}"', f.read(), re.M):
                    return fn
    return None


def site_origin(state: str, root: str = ROOT) -> Optional[str]:
    override = os.environ.get(f"SITE_ORIGIN_{state}")
    if override:
        return override.rstrip("/")
    fn = wrangler_for(state, root)
    if not fn:
        return None
    with open(os.path.join(root, fn), encoding="utf-8") as f:
        m = re.search(r'^\s*name\s*=\s*"([a-z0-9-]+)"', f.read(), re.M)
    return f"https://{m.group(1)}.{WORKERS_SUBDOMAIN}.workers.dev" if m else None


def security_headers(root: str = ROOT) -> Dict[str, str]:
    """SECURITY_HEADERS from worker/headers.js, the one list the Worker and public/_headers already share."""
    with open(os.path.join(root, "worker", "headers.js"), encoding="utf-8") as f:
        block = re.search(r"SECURITY_HEADERS\s*=\s*\{(.*?)\};", f.read(), re.S)
    if not block:
        raise ValueError("SECURITY_HEADERS not found in worker/headers.js")
    return dict(re.findall(r'"([A-Za-z-]+)"\s*:\s*"([^"]*)"', block.group(1)))


# ── reading the page ──────────────────────────────────────────────────────────────────────────────────────────────
class _Page(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.stamp: Optional[str] = None
        self.assets: List[Tuple[str, str]] = []      # (path, "script" | "style")

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        a = {k: v or "" for k, v in attrs}
        if tag == "meta" and a.get("name") == "bt-build":
            self.stamp = a.get("content")
        elif tag == "script" and a.get("src", "").startswith("/"):
            self.assets.append((a["src"], "script"))
        elif tag == "link" and a.get("rel") == "stylesheet" and a.get("href", "").startswith("/"):
            self.assets.append((a["href"], "style"))


def read_page(html: str) -> Tuple[Optional[dict], List[Tuple[str, str]]]:
    """(build stamp or None, [(asset path, kind)]). A stamp that is not a JSON object reads as None."""
    p = _Page()
    p.feed(html)
    stamp = None
    if p.stamp:
        try:
            v = json.loads(p.stamp)
            stamp = v if isinstance(v, dict) else None
        except ValueError:
            stamp = None
    return stamp, p.assets


CONTENT = {"script": "javascript", "style": "css"}


# ── the verdicts (pure) ───────────────────────────────────────────────────────────────────────────────────────────
def judge_site(state: str, fetch: Fetch, origin: str, headers_expected: Dict[str, str], bill_tab: str,
               district_files: List[str]) -> Tuple[str, List[str], List[str], Optional[dict]]:
    """(state, failures, passes, build stamp). `fetch(url)` returns (status, lower-cased headers, body) and raises
    OSError when the site cannot be reached, which makes the whole row `unknown`."""
    fails: List[str] = []
    ok: List[str] = []
    try:
        st, hd, body = fetch(origin + "/")
    except OSError as e:
        return "unknown", [f"the site could not be reached: {type(e).__name__}: {e}"[:200]], [], None
    if st != 200 or "html" not in hd.get("content-type", ""):
        return "failing", [f"the page answered {st} {hd.get('content-type', '')}".strip()], [], None
    stamp, assets = read_page(body.decode("utf-8", "replace"))
    if stamp is None:
        fails.append("the page carries no build stamp (built before the stamp existed, or by another path)")
    elif str(stamp.get("state", "")).upper() != state:
        fails.append(f"the site is built for {stamp.get('state')!r}, not {state}")
    else:
        ok.append(f"built for {state}")
    if not any(kind == "script" for _, kind in assets):
        fails.append("the page names no script (an empty or broken build: the app cannot start)")
    for path, kind in assets:
        try:
            a_st, a_hd, _ = fetch(origin + path)
        except OSError as e:
            fails.append(f"{path} could not be fetched ({type(e).__name__})")
            continue
        if a_st != 200 or CONTENT[kind] not in a_hd.get("content-type", ""):
            fails.append(f"{path} answered {a_st} {a_hd.get('content-type', '')}".strip())
    if assets and not any(f.startswith("/") for f in fails):
        ok.append(f"{len(assets)} files load")
    missing = [k for k, v in headers_expected.items() if hd.get(k.lower()) != v]
    if missing:
        fails.append("security headers missing or changed: " + ", ".join(missing))
    else:
        ok.append("security headers")
    try:
        g_st, _, _ = fetch(f"{origin}/api/sheet?tab={bill_tab}")
        if g_st in (401, 403):
            ok.append(f"sign-in gate shut ({g_st})")
        else:
            fails.append(f"CRITICAL: the bill tab answered {g_st} WITHOUT signing in (expected 401)")
    except OSError as e:
        fails.append(f"the sign-in gate could not be checked ({type(e).__name__})")
    try:
        d_st, d_hd, _ = fetch(origin + "/legislators")
        if d_st == 200 and "html" in d_hd.get("content-type", ""):
            ok.append("deep links")
        else:
            fails.append(f"a deep link (/legislators) answered {d_st}")
    except OSError as e:
        fails.append(f"a deep link could not be checked ({type(e).__name__})")
    for name in district_files:
        try:
            f_st, f_hd, f_body = fetch(f"{origin}/districts/{name}")
        except OSError as e:
            fails.append(f"/districts/{name} could not be fetched ({type(e).__name__})")
            continue
        try:
            data = json.loads(f_body) if f_st == 200 and "json" in f_hd.get("content-type", "") else None
        except ValueError:
            data = None
        if not isinstance(data, dict) or data.get("state") != state or not data.get("districts"):
            fails.append(f"/districts/{name} is not this state's district file (answered {f_st} {f_hd.get('content-type', '')})")
    if district_files and not any("/districts/" in f for f in fails):
        ok.append("district files")
    return ("failing" if fails else "ok"), fails, ok, stamp


def _parse(s: str) -> _dt.datetime:
    return _dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


def judge_deploy(stamp: Optional[dict], relation: str, site_commit_date: Optional[str],
                 waiting: List[Tuple[str, str]], now: _dt.datetime) -> Tuple[str, str]:
    """(state, detail). `relation` is where the live build's commit sits against main (GitHub's compare, base = the
    live commit, head = main): "on_main" (ahead / identical), "not_on_main" (behind / diverged: a branch build reached
    production), "missing" (GitHub does not know it). `waiting` = waiting_changes(): main's states whose
    site files are not the live ones; one older than DEPLOY_GRACE fails."""
    commit = str((stamp or {}).get("commit", ""))
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        return "failing", "the live build has no readable commit in its stamp"
    if relation == "missing" or site_commit_date is None:
        return "failing", f"the live build's commit {commit[:7]} is not on GitHub (a local or unpushed build)"
    if relation != "on_main":
        return "failing", (f"the live site runs {commit[:7]} ({site_commit_date[:16]}Z), which is NOT on main: a branch "
                           f"build reached production, so unreviewed code is what visitors see")
    if not waiting:
        return "ok", f"runs {commit[:7]} ({site_commit_date[:10]}); the site's files are the same on main"
    oldest = min(waiting, key=lambda x: x[1])
    age = now - _parse(oldest[1])
    n = len(waiting)
    if age > DEPLOY_GRACE:
        return "failing", (f"runs {commit[:7]} ({site_commit_date[:16]}Z); {n} site change{'s' if n != 1 else ''} on main "
                           f"since, the oldest ({oldest[0][:7]}, {oldest[1][:16]}Z) waiting at least {age.total_seconds() / 3600:.0f} h: "
                           f"the deploy has not run, or failed")
    return "ok", (f"runs {commit[:7]}; {n} newer site change{'s' if n != 1 else ''} deploying "
                  f"(under {int(DEPLOY_GRACE.total_seconds() // 3600)} h)")


RELATION = {"ahead": "on_main", "identical": "on_main", "behind": "not_on_main", "diverged": "not_on_main"}


# ── I/O ───────────────────────────────────────────────────────────────────────────────────────────────────────────
def http_fetch(url: str) -> Tuple[int, Dict[str, str], bytes]:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return r.status, {k.lower(): v for k, v in r.headers.items()}, r.read()
    except urllib.error.HTTPError as e:          # an HTTP answer (401, 404, 500) is a verdict, not an outage
        return e.code, {k.lower(): v for k, v in (e.headers or {}).items()}, e.read() if e.fp else b""
    except http.client.HTTPException as e:       # IncompleteRead, BadStatusLine: not OSErrors, so translate
        raise OSError(f"{type(e).__name__}: {e}") from e


def github_get(path: str) -> Any:
    """GitHub REST GET (GH_TOKEN / GITHUB_TOKEN when set). 404 -> None (a commit GitHub does not know is a verdict);
    any other failure raises OSError, which check_site turns into an `unknown` row."""
    req = urllib.request.Request(f"https://api.github.com/{path}",
                                 headers={"Accept": "application/vnd.github+json", "User-Agent": UA})
    tok = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if tok:
        req.add_header("Authorization", f"Bearer {tok}")
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise
    except http.client.HTTPException as e:
        raise OSError(f"{type(e).__name__}: {e}") from e


def site_files(gh: Callable[[str], Any], repo: str, root_tree: str, paths: List[str],
               trees: Dict[str, Dict[str, str]]) -> Dict[str, Optional[str]]:
    """{path: content id} for `paths` in one commit's tree. A git id is a hash of the content (a folder's covers every
    file in it), so equal ids = identical files. `trees` caches folders by id, which never change."""
    def entries(tree: str) -> Dict[str, str]:
        if tree not in trees:
            t = gh(f"repos/{repo}/git/trees/{tree}")
            if not t or t.get("truncated"):
                raise ValueError(f"tree {tree[:7]} is missing or cut short")
            trees[tree] = {e["path"]: e["sha"] for e in t["tree"]}
        return trees[tree]

    out: Dict[str, Optional[str]] = {}
    for p in paths:
        node: Optional[str] = root_tree
        for part in p.split("/"):
            node = entries(node).get(part) if node else None
        out[p] = node
    return out


def waiting_changes(gh: Callable[[str], Any], repo: str, state: str, live: dict, now: _dt.datetime,
                    root: str = ROOT) -> List[Tuple[str, str]]:
    """main's states, newest first, whose site files differ from the live commit's: [(sha, ISO date it reached main)],
    unchanged neighbours counted once. Walks main's own history (first parents, so a merge's date and not its branch
    commits') back from its head until the files match the live site, or one is past the grace, which settles it."""
    paths = list(SITE_INPUTS) + [p for p in [wrangler_for(state, root)] if p]
    trees: Dict[str, Dict[str, str]] = {}
    have = site_files(gh, repo, live["commit"]["tree"]["sha"], paths, trees)
    out: List[Tuple[str, str]] = []
    newer: Optional[Dict[str, Optional[str]]] = None
    ref = "main"
    while True:
        c = gh(f"repos/{repo}/commits/{ref}")
        if not c:
            raise ValueError(f"main's commit {ref[:7]} could not be read")
        files = site_files(gh, repo, c["commit"]["tree"]["sha"], paths, trees)
        if newer is None:                        # main's head
            gone = [p for p, v in files.items() if v is None]
            if gone:                             # missing on both sides would read as "the same"
                raise ValueError(f"not on main any more, so SITE_INPUTS is out of date: {', '.join(gone)}")
        if files == have:
            return out
        entry = (c["sha"], c["commit"]["committer"]["date"])
        if files == newer:
            out[-1] = entry                      # the same change, there since this earlier commit
        else:
            out.append(entry)
        if now - _parse(entry[1]) > DEPLOY_GRACE or not c["parents"]:
            return out
        newer, ref = files, c["parents"][0]["sha"]


ROW_BASE = {"every": "every guard run", "last_success": None, "fails": 0, "url": "", "last_run": None, "recent": "",
            "since": None}


def check_site(state: str, now: _dt.datetime, gh: Optional[Callable[[str], Any]], repo: str, bill_tab: str,
               fetch: Fetch = http_fetch, root: str = ROOT) -> List[dict]:
    """The two Guard_Status rows for one state's live site."""
    site_lbl = f"Live site works for a visitor — loads, built for {state}, sign-in gate shut, its files load"
    dep_lbl = "Live site runs the code on main — no site change waits more than 3 h to deploy"
    origin = site_origin(state, root)
    if not origin:
        why = f"no wrangler file sets BILL_TRACKER_STATE = \"{state}\""
        return [{**ROW_BASE, "check": "check:site", "label": site_lbl, "state": "unknown", "detail": why},
                {**ROW_BASE, "check": "check:deploy", "label": dep_lbl, "state": "unknown", "detail": why}]
    ddir = os.path.join(root, "web", "districts", state.lower())
    files = sorted(f for f in os.listdir(ddir) if f.endswith(".json")) if os.path.isdir(ddir) else []
    verdict, fails, oks, stamp = judge_site(state, fetch, origin, security_headers(root), bill_tab, files)
    site = {**ROW_BASE, "check": "check:site", "label": site_lbl, "state": verdict, "url": origin,
            "detail": ("; ".join(fails) if fails else ", ".join(oks))[:300]}
    if verdict == "unknown" or stamp is None:
        dep = {**ROW_BASE, "check": "check:deploy", "label": dep_lbl, "url": origin,
               "state": "unknown" if verdict == "unknown" else "failing",
               "detail": "the site could not be read" if verdict == "unknown" else "the live build has no stamp to compare"}
        return [site, dep]
    if gh is None:
        return [site, {**ROW_BASE, "check": "check:deploy", "label": dep_lbl, "state": "unknown", "url": origin,
                       "detail": "no GitHub token: main's commits could not be read"}]
    sha = str(stamp.get("commit", ""))
    date: Optional[str] = None
    relation = "missing"
    waiting: List[Tuple[str, str]] = []
    try:
        if re.fullmatch(r"[0-9a-f]{40}", sha):
            c = gh(f"repos/{repo}/commits/{sha}")              # None = 404: GitHub does not know this commit
            if c:
                date = c["commit"]["committer"]["date"]
                cmp = gh(f"repos/{repo}/compare/{sha}...main")
                relation = RELATION.get((cmp or {}).get("status", ""), "missing")
                if relation == "on_main":
                    waiting = waiting_changes(gh, repo, state, c, now, root)
    except (OSError, KeyError, ValueError, TypeError) as e:   # GitHub unreadable: unknown (opens an incident), never a pass
        return [site, {**ROW_BASE, "check": "check:deploy", "label": dep_lbl, "state": "unknown", "url": origin,
                       "detail": f"main's commits could not be read: {type(e).__name__}: {e}"[:300]}]
    st, detail = judge_deploy(stamp, relation, date, waiting, now)
    return [site, {**ROW_BASE, "check": "check:deploy", "label": dep_lbl, "state": st, "detail": detail[:300], "url": origin}]


def main(argv: List[str]) -> int:
    now = _dt.datetime.now(_dt.timezone.utc)
    repo = os.environ.get("GITHUB_REPOSITORY", "tucker2331-design/bill-tracker")
    for state in (argv or ["VA", "PA", "CA"]):
        for r in check_site(state.upper(), now, github_get, repo, "Bill_Tracker"):
            print(f"  {state} [{r['state']:>8}] {r['check']:13s} {r['detail']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
