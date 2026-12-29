#!/usr/bin/env python3
"""Counts the bugs of every state by kind, so the ones that keep coming back get a check instead of another fix.

  python3 tools/bug_trends.py            print the counts
  python3 tools/bug_trends.py --check    the pre-push audit: exit 1 if a bug has no labels

Each bug has its own file in docs/failures/bugs/; older ones are in docs/failures/assumptions_audit.md, and New York keeps its
own register. Under each entry's header sits one line:   Labels: <state> · <part> · <kind> · <found by>   with the words
below and no others. The counts are printed, never saved: a saved copy changed with every bug, so any two fixes collided."""
from __future__ import annotations

import collections
import glob
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
LISTS = ("docs/failures/assumptions_audit.md", "docs/ny/failures/assumptions_register.md")
FOLDER = "docs/failures/bugs"      # newer than everything in LISTS[0]
NEWEST = 40     # "lately" = the newest entries of the main list; older entries give the comparison

PARTS = {"calendar": "Calendar data", "bills": "Bill data", "health": "Health and its checks", "site": "Site screens",
         "people": "Legislator pages", "team": "Sign-in, team and alerts", "research": "Research", "process": "How we work"}
KINDS = {"assumed": "We assumed something about a source or a setting that was not true",
         "slip": "Plain coding or process mistake",
         "alarm": "The check or alarm itself was wrong, or could not clear",
         "words": "We read the wording of a text instead of a code",
         "silent": "Something failed and nobody was told",
         "lost": "Saving cut off, overwrote or lost data",
         "source": "The source was down, late or wrong",
         "stale": "A screen or copy kept showing something old",
         "state": "One state's way of working was used for another",
         "season": "A new session or the off season broke it",
         "look": "The right data, shown in a confusing or faulty way",
         "finding": "Not a bug: a research finding or a lesson"}
FOUND = {"alarm": "An alarm or automatic check", "review": "A reviewer, before or after merging", "looking": "Us, by checking on purpose",
         "owner": "The owner", "unknown": "Not written down"}


def states() -> set[str]:
    from states import registered
    return set(registered()) | {"NY", "ALL"}       # New York has no site settings yet; ALL = shared by every state


def read(text: str, where: str, known: set[str]) -> tuple[list[dict], list[str]]:
    out, bad = [], []
    lines = text.splitlines()
    for i, ln in enumerate(lines):
        m = re.match(r"#{2,3} (\d+)\. (.+)", ln) or (where.startswith(FOLDER) and re.match(r"## \[([\d-]+)\] (.+)", ln))
        if not m:
            continue
        name = f"#{m[1]}" if not where.startswith(FOLDER) else os.path.basename(where)[:-3]
        order = (0, int(m[1]), "") if name[0] == "#" else (1, 0, name)
        near = next((x for x in lines[i + 1:i + 3] if x.strip()), "")
        got = [x.strip() for x in near[len("Labels:"):].split("·")] if near.startswith("Labels:") else []
        if len(got) != 4:
            bad.append(f"{where} {name} has no line `Labels: state · part · kind · found by` under its header")
            continue
        for value, words, what in zip(got, (known, PARTS, KINDS, FOUND), ("state", "part", "kind", "found by")):
            if value not in words:
                bad.append(f"{where} {name}: {what} is '{value}', not one of {', '.join(sorted(words))}")
        out.append({"n": order, "name": name, "title": m[2], "list": LISTS[0] if where.startswith(FOLDER) else where, **dict(zip(("state", "part", "kind", "found"), got))})
    if not out and not bad:
        bad.append(f"{where}: no entries found, so nothing was counted")
    return out, bad


def table(head: str, words: dict, key: str, old: list[dict], new: list[dict]) -> list[str]:
    a, b = (collections.Counter(x[key] for x in rows) for rows in (old, new))
    rows = [f"| {head} | Newest {len(new)} | The {len(old)} before |", "|---|---|---|"]
    for k in sorted(set(a) | set(b), key=lambda k: (-b[k], -a[k], k)):
        rows.append(f"| {words.get(k, k)} (`{k}`) | {b[k]} | {a[k]} |")
    return rows + [""]


def counts(bugs: list[dict]) -> str:
    """The main list is in order of finding, so its newest entries are 'lately'. New York's register carries no such order."""
    real = [x for x in bugs if x["kind"] != "finding"]
    main = sorted((x for x in real if x["list"] == LISTS[0]), key=lambda x: x["n"])
    side = [x for x in real if x["list"] != LISTS[0]]
    old, new = main[:-NEWEST], main[-NEWEST:]
    out = [f"{len(real)} bugs in {len(LISTS)} lists ({len(bugs) - len(real)} more entries are findings, not bugs). "
           f"The tables cover the main list; New York's own register adds {len(side)}.", ""]
    out += table("Kind", KINDS, "kind", old, new) + table("Part of the system", PARTS, "part", old, new)
    out += table("State", {"ALL": "Shared by every state"}, "state", old, new) + table("Found by", FOUND, "found", old, new)
    out += ["**The newest of each kind that came up more than once lately:**", ""]
    for k, n in collections.Counter(x["kind"] for x in new).most_common():
        if n > 1:
            out.append(f"- `{k}`: " + ", ".join(x["name"] for x in reversed(new) if x["kind"] == k))
    return "\n".join(out)


def main(argv: list[str]) -> int:
    known, bugs, bad = states(), [], []
    for path in LISTS + tuple(sorted(glob.glob(FOLDER + "/*.md", root_dir=ROOT))):
        with open(os.path.join(ROOT, path), encoding="utf-8") as fh:
            got, wrong = read(fh.read(), path, known)
        bugs, bad = bugs + got, bad + wrong
    if not bad and "--check" not in argv:
        print(counts(bugs) + "\n")
    for b in bad:
        print(f"  • {b}")
    print(f"bug_trends: {'FAILED' if bad else 'OK'} — {len(bugs)} entries read")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
