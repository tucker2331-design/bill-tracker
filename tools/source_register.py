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
    "va_legislators.py", "lis_session.py", "lis_authorization.py", "tools/verification/*.py",
]
# Hosts that are our own infrastructure or placeholders, not legislative sources.
INFRA_HOSTS = {"www.googleapis.com", "oauth2.googleapis.com", "sheets.googleapis.com", "docs.google.com",
               "github.com", "api.github.com", "hooks.slack.com", "hooks.example", "x", "example.org", "example.com",
               "bill-tracker.tucker2331.workers.dev", "bill-tracker-pa.tucker2331.workers.dev",
               "bill-tracker-ca.tucker2331.workers.dev"}

_URL = re.compile(r"https?://([A-Za-z0-9.{}-]+)(/[A-Za-z0-9_./{}?=&-]*)?")
_FILE = re.compile(r"\b([A-Za-z]+\.(?:CSV|csv)|pubinfo_[A-Za-z{}_]*\.zip|BillHistoryData)\b")


def _files():
    import glob
    out = []
    for pat in SCANNED:
        for p in sorted(glob.glob(os.path.join(ROOT, pat))):
            base = os.path.basename(p)
            if base.startswith("test_") or base.endswith("_test.py"):
                continue
            out.append(p)
    return out


def tokens(text):
    """The source names a file mentions: a URL's host+path on a non-infrastructure host, or a source file name."""
    found = set()
    for m in _URL.finditer(text):
        host = m.group(1).lower()
        if host in INFRA_HOSTS or "{" in host or "." not in host:
            continue
        found.add(host + (m.group(2) or ""))
    for m in _FILE.finditer(text):
        found.add(m.group(1))
    return found


def load(path=REGISTER):
    with open(path, encoding="utf-8") as f:
        return json.load(f)["sources"]


def problems(entries, code_tokens, exists=os.path.exists):
    """code_tokens: {token: [file, ...]}. Returns a list of problem strings."""
    out = []
    used = set()
    for tok, files in sorted(code_tokens.items()):
        hits = [e["id"] for e in entries if any(m in tok for m in e["match"])]
        if not hits:
            out.append(f"unregistered source {tok!r} (in {', '.join(sorted(set(files)))}): add it to "
                       f"states/source_register.json with what the code assumes about it")
        used.update(hits)
    for e in entries:
        for k in ("id", "state", "source", "match", "assumes", "breaks_when", "kind"):
            if not e.get(k):
                out.append(f"{e.get('id', '?')}: missing {k}")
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
    probs = problems(entries, code_tokens())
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
