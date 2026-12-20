#!/usr/bin/env python3
"""Every GitHub workflow is named by the standard schema (pre-push audit point 20, owner 2026-12-17 / 2026-12-20).

WHY: the owner could not tell what "Section 9", "Accuracy Sentinel" or "Mastermind Ghost Worker 2" meant, and asked
for names that say what a thing is "so I can look and understand, and I always know how to find certain projects,
especially as we add more states and the master site" (docs/ideas/naming_standardization.md). Phase 1 renamed every
title; this check keeps the next workflow from drifting back, so state 5 and the master site get standard names by
default, not by memory.

Rules (line-based, no YAML library: CI's structural job installs nothing):
  1. the top-level title reads `<Where> · <What> · <Kind>`, optionally followed by ` — <a few plain words>`;
     Where = a postal code of one of the 56 jurisdictions, US (federal), ALL (every jurisdiction) or MASTER;
     What and Kind come from the fixed lists below (one meaning per word). No emoji, no list of states in a name.
  2. titles are unique (GitHub's run list and email subjects show the title only);
  3. a `workflow_run` trigger names workflows by TITLE, so every name it lists must be an existing title. A rename that
     missed it would silently stop the job it starts (the Codex finding on PR #306).

Usage: python3 tools/workflow_names.py [workflows_dir]    exit 0 = all standard; 1 = a problem (lines start with ✗).
"""
import os
import re
import sys

# 50 states, DC, and the 5 inhabited territories (USPS codes): 56, all different
JURISDICTIONS = set("""AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC
ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC PR GU VI AS MP""".split())
WHERE = JURISDICTIONS | {"US", "ALL", "MASTER"}
WHAT = ["Bills", "Calendar", "Votes", "Team", "Health", "Archive", "Search", "War Room", "Legislators", "Code",
        "Source", "Storage", "Alerts"]
KIND = ["Update", "Check", "Report", "Test", "Cleanup", "Watch", "Incident record", "Probe", "Restore"]
_TITLE = re.compile(r"^(?P<where>[A-Z]+) · (?P<what>%s) · (?P<kind>%s)(?: — (?P<desc>[^·—]+))?$" % (
    "|".join(map(re.escape, WHAT)), "|".join(map(re.escape, KIND))))


def title_of(text):
    """The workflow's top-level `name:` value, unquoted; None when it has none."""
    for line in text.splitlines():
        m = re.match(r"^name\s*:\s*(.*)$", line)
        if not m:
            continue
        v = m.group(1).strip()
        # in steps, not one regex (gemini_review_patterns #64): a quoted value ends at its closing quote, so a `#`
        # inside the quotes is part of the title; an unquoted value ends at a ` #` comment
        if v[:1] in ("'", '"'):
            end = v.find(v[0], 1)
            return v[1:end] if end != -1 else v
        return re.split(r"\s+#", v, 1)[0].strip()
    return None


def run_triggers(text):
    """Titles listed under `workflow_run: workflows: [...]` (inline list or one `- item` per line)."""
    out, lines = [], text.splitlines()
    for i, line in enumerate(lines):
        m = re.match(r"^(\s*)workflows\s*:\s*(.*)$", line)
        if not m:
            continue
        rest = m.group(2).strip()
        if rest.startswith("["):
            out += [x.strip().strip("\"'") for x in rest.strip("[]").split(",") if x.strip()]
        else:
            for nxt in lines[i + 1:]:
                n = re.match(r"^\s*-\s*(.+?)\s*$", nxt)
                if not n:
                    break
                out.append(n.group(1).strip("\"'"))
    return out


def problems(files):
    """files: {file name: text}. Returns a list of human-readable problems."""
    bad, titles = [], {}
    for f, text in sorted(files.items()):
        t = title_of(text)
        if t is None:
            bad.append(f"{f}: no top-level name")
            continue
        m = _TITLE.match(t)
        if not m:
            bad.append(f"{f}: '{t}' is not '<Where> · <What> · <Kind>' (What: {', '.join(WHAT)}; Kind: {', '.join(KIND)})")
        elif m.group("where") not in WHERE:
            bad.append(f"{f}: '{m.group('where')}' is not a jurisdiction code, US, ALL or MASTER")
        if t in titles:
            bad.append(f"{f}: title '{t}' is also used by {titles[t]}")
        titles.setdefault(t, f)
    for f, text in sorted(files.items()):
        for name in run_triggers(text):
            if name not in titles:
                bad.append(f"{f}: workflow_run names '{name}', which is no workflow's title (that trigger would never fire)")
    return bad


def main(argv):
    d = argv[1] if len(argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".github", "workflows")
    files = {}
    for f in sorted(os.listdir(d)):
        if f.endswith((".yml", ".yaml")):
            with open(os.path.join(d, f), encoding="utf-8") as fh:
                files[f] = fh.read()
    bad = problems(files)
    for b in bad:
        print("✗ " + b)
    print(f"workflow_names: {len(files)} workflows, {len(bad)} problem(s)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
