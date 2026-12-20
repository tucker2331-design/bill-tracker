#!/usr/bin/env python3
"""Every outside source the pipelines read is registered, with what we assume about it (owner 2026-12-20).

Why: the shared machine runs on 50 different sources. LIS's HISTORY.CSV froze on 2026-07-30 and nothing noticed for
4.5 months, because the code assumed "the history file keeps up" and no check owned that assumption. Our outside
checks compare our copy with the source, so a frozen source passes them (both sides agree on stale data).

The register (`states/source_register.json`) lists each source a state reads, what the shared code assumes about
it (how often it changes, what its flags mean), how that breaks, and the check that would notice, or says plainly
that nothing checks it yet. This tool fails when:
  * pipeline code names a source (a URL on a non-infrastructure host, an LIS blob file, a bulk-file name) that no
    register entry matches: a new source can't ship without its assumptions written down;
  * an entry's `watched_by` names a file that does not exist (a check that was deleted or renamed);
  * an entry has neither a watcher nor an `unwatched` reason (silence is not allowed);
  * an entry matches nothing in the code (a stale entry hides what the code really reads).

Exit 0 clean, 1 on any problem. `--list` prints every entry and whether its freshness is watched.
"""
from __future__ import annotations

import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REGISTER = os.path.join(ROOT, "states", "source_register.json")

# The pipeline code that reads outside sources: every state's adapter and fetchers, every bill/calendar/roster job,
# and the outside checks. A new job file must be added here (test_source_register.py checks the list resolves).
SCANNED = [
    "states/*.py", "*_bill_tracker.py", "bill_tracker.py", "calendar_worker.py", "bill_events_fill.py",
    "va_legislators.py", "pa_legislators.py", "legislators/*.py", "lis_session.py", "lis_authorization.py",
    "tools/verification/*.py",
]
# Hosts that are our own infrastructure or placeholders, not legislative sources.
INFRA_HOSTS = {"www.googleapis.com", "oauth2.googleapis.com", "sheets.googleapis.com", "docs.google.com",
               "github.com", "api.github.com", "hooks.slack.com", "hooks.example", "x", "example.org", "example.com",
               "bill-tracker.tucker2331.workers.dev", "bill-tracker-pa.tucker2331.workers.dev",
               "bill-tracker-ca.tucker2331.workers.dev"}

_URL = re.compile(r"https?://([A-Za-z0-9.{}-]+)(/[A-Za-z0-9_./{}?=&-]*)?")
_FILE = re.compile(r"\b([A-Za-z]+\.(?:CSV|csv)|pubinfo_[A-Za-z{}_]*\.zip|BillHistoryData)\b")


def _is_test(p):
    b = os.path.basename(p)
    return b.startswith("test_") or b.endswith("_test.py")


def _all_py():
    import glob
    return [p for p in glob.glob(os.path.join(ROOT, "**", "*.py"), recursive=True)
            if "node_modules" not in p and "__pycache__" not in p]


UNPARSED: list = []   # scheduled files the scan could not parse; each is a problem, never a silent skip


def _parse(p):
    """The file's syntax tree, or None after recording it in UNPARSED (never a silent skip)."""
    import ast
    import warnings
    try:
        with open(p, encoding="utf-8", errors="replace") as f, warnings.catch_warnings():
            warnings.simplefilter("ignore", SyntaxWarning)   # another file's stray regex escape is not ours to print
            return ast.parse(f.read())
    except SyntaxError as e:
        UNPARSED.append(f"{os.path.relpath(p, ROOT)} does not parse ({e.msg}, line {e.lineno}): its imports "
                        f"were not followed, so sources it reaches are unchecked")
        return None


def scheduled_files(workflow_dir=None):
    """Every non-test .py a SCHEDULED job runs (a workflow with `schedule:` or `workflow_run:`), plus every local module
    it imports, transitively. Derived from the workflows, so a new job is covered without editing a list (Codex P2 on
    #327: the hand list missed tools/roster/roster.py, which va_legislators.py imports)."""
    import ast
    import glob
    workflow_dir = workflow_dir or os.path.join(ROOT, ".github", "workflows")
    by_base = {}
    for p in _all_py():
        if not _is_test(p):
            by_base.setdefault(os.path.splitext(os.path.basename(p))[0], []).append(p)
    todo = []
    for wf in glob.glob(os.path.join(workflow_dir, "*.yml")):
        with open(wf, encoding="utf-8") as f:
            t = f.read()
        if not re.search(r"^\s*(schedule|workflow_run)\s*:", t, re.M):
            continue
        for m in re.finditer(r"python3?\s+(?:-[A-Za-z]+\s+)*([\w./-]+\.py)", t):
            todo.append(os.path.join(ROOT, m.group(1)))
        for m in re.finditer(r"python3?\s+(?:-[A-Za-z]+\s+)*-m\s+([\w.]+)", t):
            todo.append(os.path.join(ROOT, *m.group(1).split(".")) + ".py")

    def resolve(name, frm):
        parts = name.split(".")
        for base in (ROOT, os.path.dirname(frm)):
            for c in (os.path.join(base, *parts) + ".py", os.path.join(base, *parts, "__init__.py")):
                if os.path.isfile(c):
                    return [c]
        cands = by_base.get(parts[-1], [])
        return cands if len(cands) == 1 else []

    seen = set()
    while todo:
        p = todo.pop()
        if p in seen or not os.path.isfile(p) or _is_test(p):
            continue
        seen.add(p)
        tree = _parse(p)
        if tree is None:
            continue        # recorded in UNPARSED by _parse, reported as a problem by main()
        for n in ast.walk(tree):
            names = []
            if isinstance(n, ast.Import):
                names = [a.name for a in n.names]
            elif isinstance(n, ast.ImportFrom) and n.module and n.level == 0:
                names = [n.module] + [n.module + "." + a.name for a in n.names]
            for nm in names:
                todo.extend(resolve(nm, p))
    return seen


def _files():
    """What the scheduled jobs run, plus the SCANNED globs (states loaded by name from config, e.g. states/va.py,
    are not reached by following imports)."""
    import glob
    out = set(scheduled_files())
    for pat in SCANNED:
        out.update(p for p in glob.glob(os.path.join(ROOT, pat)) if not _is_test(p))
    return sorted(out)


def tokens(text):
    """The source names a file mentions: a URL's host+path on a non-infrastructure host, or a source file name."""
    found = set()
    for m in _URL.finditer(text):
        host = m.group(1).lower()
        if host in INFRA_HOSTS or "{" in host or "." not in host:
            continue
        tok = host + (m.group(2) or "")
        while tok.endswith("}") and tok.count("}") > tok.count("{"):
            tok = tok[:-1]
        found.add(tok)
    for m in _FILE.finditer(text):
        found.add(m.group(1))
    return found


def load(path=REGISTER):
    with open(path, encoding="utf-8") as f:
        return json.load(f)["sources"]


def matches(entry, tok):
    """Does this register entry name this source token? (Codex P2 on #327: plain substring matching let a new feed
    under a registered path, or a reused file name on another host, pass as registered.)
      * a URL token matches one of the entry's `urls` exactly, or with a query string after it (`<url>?…`);
      * a bare file token matches one of its `files` exactly;
      * a URL token ending in `/<file>` matches when the file is one of its `files` AND the host is one of its `hosts`."""
    for u in entry.get("urls", []):
        if tok == u or tok.startswith(u + "?"):
            return True
    files = entry.get("files", [])
    if "/" not in tok:          # file tokens never contain a slash; URL tokens always do
        return tok in files
    host, _, rest = tok.partition("/")
    last = rest.rsplit("/", 1)[-1]
    return last in files and host in entry.get("hosts", [])


def problems(entries, code_tokens, exists=os.path.exists):
    """code_tokens: {token: [file, ...]}. Returns a list of problem strings."""
    out = []
    used = set()
    for tok, files in sorted(code_tokens.items()):
        hits = [e["id"] for e in entries if matches(e, tok)]
        if not hits:
            out.append(f"unregistered source {tok!r} (in {', '.join(sorted(set(files)))}): add it to "
                       f"states/source_register.json with what the code assumes about it")
        used.update(hits)
    for e in entries:
        for k in ("id", "state", "source", "assumes", "breaks_when", "kind"):
            if not e.get(k):
                out.append(f"{e.get('id', '?')}: missing {k}")
        if not (e.get("urls") or e.get("files")):
            out.append(f"{e.get('id', '?')}: names no `urls` or `files`")
        if e.get("kind") not in ("feed", "reference", "link", "parse"):
            out.append(f"{e.get('id', '?')}: kind must be feed, reference, link or parse")
        if e.get("kind") == "feed" and "freshness_watched" not in e:
            out.append(f"{e['id']}: a feed must say freshness_watched true or false")
        watched = e.get("watched_by") or []
        if not watched and not e.get("unwatched"):
            out.append(f"{e['id']}: no watcher and no `unwatched` reason (say plainly that nothing checks it)")
        for w in watched:
            if not exists(os.path.join(ROOT, w["by"])):
                out.append(f"{e['id']}: watcher {w['by']!r} does not exist")
        if e["id"] not in used:
            out.append(f"{e['id']}: matches nothing in the pipeline code (stale entry?)")
    return out


def code_tokens():
    out = {}
    for p in _files():
        with open(p, encoding="utf-8", errors="replace") as f:
            for t in tokens(f.read()):
                out.setdefault(t, []).append(os.path.relpath(p, ROOT))
    return out


def main(argv):
    entries = load()
    probs = problems(entries, code_tokens()) + UNPARSED
    feeds = [e for e in entries if e.get("kind") == "feed"]
    if "--list" in argv:
        for e in entries:
            fresh = ("freshness watched" if e.get("freshness_watched") else "freshness NOT WATCHED") if e in feeds else e.get("kind", "?")
            print(f"  {e['state']:3} {e['source'][:58]:<58} {fresh}")
    unwatched = sum(1 for e in feeds if not e.get("freshness_watched"))
    for p in probs:
        print(f"  ✗ {p}")
    print(f"source_register: {len(entries)} sources ({len(feeds)} feeds, {unwatched} whose freshness nothing checks yet), "
          f"{len(probs)} problem(s)")
    return 1 if probs else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
