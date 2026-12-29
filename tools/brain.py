#!/usr/bin/env python3
"""The brain's front door: find what we already know, and prove a job was filed before it ends.

  python3 tools/brain.py find <plain words>   best-matching SECTIONS, with the exact lines to read
  python3 tools/brain.py map [folder]         every main page and the questions it answers, for when find misses
  python3 tools/brain.py check                every page listed, every link alive, every header present
  python3 tools/brain.py start                first step of a job: notes other threads saved but never merged
  python3 tools/brain.py filed "<what>"       this turn's notes are saved and pushed (or "none: <why>")
  python3 tools/brain.py receipt [--base R | --cached | --range A..B]   the job's filing receipt (its docs/log/ entry)

WHY: docs/ holds about 3 MB. Reading it is what made sessions expensive, and guessing which page to open is how a
settled answer gets re-researched. `find` returns about twenty lines and says which lines to open. `check` and
`receipt` run inside tools/prepush_audit.py, so GitHub refuses a merge when they fail. Many threads never push code, so
`filed` answers to a second lock, tools/hooks/filing_gate.py, which refuses to let a thread stop until it has run.

LIMITS, stated so nobody trusts this further than it goes: `receipt` proves the four questions were answered and that
the pages it names were changed in this job. It cannot know that something was left out; the close-out skill is the
sweep for that. `find` matches words, not meaning: no result means "try other words", never "we don't know this".
Stdlib only.
"""
import argparse
import collections
import json
import math
import os
import re
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = os.path.join(ROOT, "docs")
INDEXES = ("index", "ny/index")          # catalogs; ny/ keeps its own
RULES = ("CLAUDE.md", ".claude/skills/")  # searched too: the hard limits and how-to steps live there
HISTORY = ("log", "ny/log")              # what happened, not what is true now; ranked below standing pages
# One file per entry, because everyone adding to the same spot of one list collided on nearly every merge
# (docs/workflow/persistent_memory.md). The lists on the right keep their older entries, and an entry added there still
# counts, so a branch started before the change isn't refused.
SHELVES = {"log/": "log", "failures/bugs/": "failures/assumptions_audit", "failures/lessons/": "failures/gemini_review_patterns"}
ENTRIES = tuple(SHELVES)
ENTRY_NAME = re.compile(r"(?:log|failures/bugs|failures/lessons)/(\d{4}-\d\d-\d\d)-[a-z0-9]+(?:-[a-z0-9]+)*")
ENTRY_HEAD = re.compile(r"^## \[(\d{4}-\d\d-\d\d)\] ", re.M)
MAX_SECTION_LINES, MAX_SECTION_CHARS = 40, 3000   # longer sections are cut so a hit points at something readable
RECEIPT_FIELDS = ("Decided", "Learned", "Ideas", "Left over")
RECEIPT_FROM = "2026-12-24"              # the rule's first day; older log entries are not rewritten
LINK = re.compile(r"\[\[([^\]|#\n]+)")
WORD = re.compile(r"[a-z0-9]+")
STOP = set("a an and are as at be but by can did do does for from had has have how i if in is it its of on or our so "
           "that the their them then there they this to was we were what when where which who why will with you".split())


def stem(w):
    for s in ("ing", "ies", "es", "ed", "s"):
        if w.endswith(s) and len(w) - len(s) >= 3:
            return w[: -len(s)] + ("y" if s == "ies" else "")
    return w


def words(text):
    return [stem(w) for w in WORD.findall(text.lower()) if w not in STOP]


def load():
    pages = {}
    for d, dirs, files in os.walk(DOCS):
        dirs[:] = [x for x in dirs if not x.startswith(".")]
        for f in files:
            if f.endswith(".md"):
                full = os.path.join(d, f)
                with open(full, encoding="utf-8") as fh:
                    pages[os.path.relpath(full, DOCS).replace(os.sep, "/")[:-3]] = fh.read()
    return pages


def field(text, name):
    m = re.match(r"---\n(.*?)\n---", text, re.S)
    m = m and re.search(rf"^{name}:\s*([^#\n]*)", m.group(1), re.M)
    return m.group(1).strip() if m else ""


def sections(text):
    """(first line, last line, heading, body) for each section, long ones cut into readable pieces."""
    lines, start, head, fence, out = text.splitlines(), 0, "", False, []

    def add(a, b, h):
        i = a
        while i < b:
            j, size = i, 0
            while j < b and j - i < MAX_SECTION_LINES and (j == i or size + len(lines[j]) <= MAX_SECTION_CHARS):
                size += len(lines[j])
                j += 1
            if any(x.strip() for x in lines[i:j]):
                out.append((i + 1, j, h, "\n".join(lines[i:j])))
            i = j
    for n, line in enumerate(lines):
        if line.startswith("```"):
            fence = not fence
        m = None if fence else re.match(r"#{1,4}\s+(.*)", line)
        if m:
            add(start, n, head)
            start, head = n, m.group(1).strip()
    add(start, len(lines), head)
    return out


def shelf(page):
    """The page a search treats this one as part of: an entry ranks as if it were still inside its list."""
    return next((old for folder, old in SHELVES.items() if page.startswith(folder)), page)


def entry_date(page):
    m = ENTRY_NAME.fullmatch(page)
    return m.group(1) if m else ""


def find(query, top=8):
    q = list(dict.fromkeys(words(query)))
    docs, df, spots, pages = [], collections.Counter(), set(), load()
    resolve, about = resolver(pages), collections.defaultdict(str)
    for i in INDEXES:                     # the catalog's one-line description helps a page be found
        for line in pages.get(i, "").splitlines():
            m = re.match(r"\s*[-*|]\s*(?:\d+\.\s*)?\[\[([^\]|#\n]+)", line)
            if m and resolve(m.group(1), i):
                about[resolve(m.group(1), i)] += " " + line
    skills = os.path.join(ROOT, RULES[1])
    how_to = [f"{RULES[1]}{d}/SKILL.md" for d in sorted(os.listdir(skills))]
    for path in [RULES[0]] + [x for x in how_to if os.path.isfile(os.path.join(ROOT, x))]:
        with open(os.path.join(ROOT, path), encoding="utf-8") as fh:
            pages[path] = fh.read()
    for page, text in pages.items():
        if page in INDEXES:
            continue
        text = re.sub(r"<!-- INDEX:START.*?INDEX:END -->", lambda m: "\n" * m.group(0).count("\n"), text, flags=re.S)
        old = field(text, "status").startswith(("archived", "superseded"))
        header = re.match(r"---\n.*?\n---\n", text, re.S)     # its `answers:` would otherwise match itself
        parts = sections("\n" * header.group(0).count("\n") + text[header.end():] if header else text)
        spots.update((page, a, b, head) for a, b, head, _ in parts)
        if about[page]:
            parts.append((1, min(len(text.splitlines()), MAX_SECTION_LINES), "(whole page)", about[page]))
        # `answers:` in a page's header lists questions it settles, in the words people really use. It is how a search
        # that missed gets fixed for good: add the question to the right page, and to tests/test_brain.py.
        for one in filter(None, (x.strip() for x in field(text, "answers").split("|"))):
            parts.append((1, min(len(text.splitlines()), MAX_SECTION_LINES), one, one))
        for a, b, head, body in parts:
            tf = collections.Counter(words(body))
            title = set(words(head)) | set(words(shelf(page)))
            docs.append((page, a, b, head, tf, sum(tf.values()), title, old, field(text, "updated") or entry_date(page)))
            df.update(set(tf) | title)
    if not docs or not q:
        return []
    avg, n, hits = sum(d[5] for d in docs) / len(docs), len(docs), []
    for page, a, b, head, tf, size, title, old, upd in docs:
        score = matched = 0
        for w in q:
            if not (tf[w] or w in title):
                continue
            matched += 1
            idf = math.log(1 + (n - df[w] + .5) / (df[w] + .5))
            score += idf * (tf[w] * 2.2 / (tf[w] + 1.2 * (.25 + .75 * size / avg)) + (1.2 if w in title else 0))
        if matched:
            hits.append((score * (matched / len(q)) * (.6 if old else .75 if shelf(page) in HISTORY else 1), page, a, b, head, upd, old))
    hits.sort(key=lambda h: (-h[0], h[1], h[2]))
    # A hit on a page's catalog line or `answers:` proves the page, not the place: point at its best real section.
    # Those pointers are recognised by their heading, which is no real heading on the page.
    real = {}
    for h in hits:
        if (h[1], h[2], h[3], h[4]) in spots:
            real.setdefault(h[1], h)
    hits = [h if (h[1], h[2], h[3], h[4]) in spots or h[1] not in real
            else (h[0], h[1], real[h[1]][2], real[h[1]][3], f"{h[4]} > {real[h[1]][4]}", h[5], h[6]) for h in hits]
    out, per, seen = [], collections.Counter(), set()
    for h in hits:                        # at most two sections of one page, so one long page can't fill the list
        if per[shelf(h[1])] < 2 and h[1:4] not in seen:
            seen.add(h[1:4])
            per[shelf(h[1])] += 1
            out.append(h)
        if len(out) == top:
            break
    return out


def question_map(folder=""):
    """page: questions. Built from the pages' own headers each time, so there is no second list to go stale."""
    return [f"{p}: {field(t, 'answers')}" for p, t in sorted(load().items())
            if field(t, "answers") and p.startswith(folder)]


def resolver(pages):
    base = collections.defaultdict(list)
    for p in pages:
        base[p.rsplit("/", 1)[-1]].append(p)

    def resolve(link, source):
        link = link.strip().rstrip("\\")
        link = link[:-3] if link.endswith(".md") else link
        near = os.path.normpath(os.path.join(os.path.dirname(source), link)).replace(os.sep, "/")
        for c in (link, near):
            if c in pages:
                return c
        same = base.get(link, [])
        return same[0] if len(same) == 1 else None
    return resolve


def links(text):
    return set(LINK.findall(re.sub(r"```.*?```|`(?:[^`\n]|\n(?!\n))*`", "", text, flags=re.S)))


def check(pages=None):
    bad = [] if pages else [f"docs/{folder}{f}: entries end in .md, or search never sees them." for folder in ENTRIES
                            if os.path.isdir(os.path.join(DOCS, folder))
                            for f in sorted(os.listdir(os.path.join(DOCS, folder))) if not f.endswith(".md")]
    pages = pages or load()
    resolve, listed = resolver(pages), set()
    for i in INDEXES:
        listed |= {resolve(x, i) for x in links(pages.get(i, ""))}
    for p, text in sorted(pages.items()):
        if p.startswith(ENTRIES):         # found by search and by date, so it needs no index line and no header
            bad += [f"docs/{p}.md: {b}" for b in entry_problems(p, text)]
        elif p not in INDEXES and p not in listed:
            bad.append(f"{p}: not listed in docs/index.md, so nobody will know it exists. Add one line.")
        for x in sorted(links(text)):
            if resolve(x, p) is None:
                bad.append(f"{p}: links to [[{x}]], which doesn't exist (moved, renamed or mistyped).")
        missing = [f for f in ("tags", "updated", "status") if not re.match(r"---\n", text) or
                   not re.search(rf"^{f}:", text.split("\n---", 1)[0], re.M)]
        if missing and not p.startswith(ENTRIES):
            bad.append(f"{p}: header is missing {', '.join(missing)}.")
    return bad


def answer(text, name):
    m = re.search(rf"^- \*\*{name}:\*\*[ \t]*(.*(?:\n[ \t]+\S.*)*)", text, re.M)
    return m.group(1).strip() if m else ""


def entry_problems(page, text):
    """What is wrong with one entry's file. A misnamed or half-written one would be notes quietly lost."""
    if not entry_date(page):
        return ["name it by date and subject, like 2026-12-29-short-subject.md (small letters, numbers, dashes), straight in its folder."]
    if ENTRY_HEAD.findall(text) != [entry_date(page)]:
        return [f"needs exactly one '## [{entry_date(page)}] <title>' heading, with the date in its name."]
    if not page.startswith("log/"):       # a bug's labels are checked by tools/bug_trends.py
        return []
    return [f"doesn't answer '- **{f}:**'." for f in RECEIPT_FIELDS if not answer(text, f)]


def receipt(log_diff, changed, pages=None):
    """Problems with this job's filing. `changed` is every path the job touched."""
    if not changed:
        return []
    # [text before any file header, path, its lines, path, its lines, ...]
    parts = ["docs/log.md"] + re.split(r"^diff --git .* b/(.*)$", log_diff, flags=re.M)
    texts = [(path[5:-3], "\n".join(x[1:] for x in part.splitlines() if x.startswith("+") and not x.startswith("+++")))
             for path, part in zip(parts[::2], parts[1::2])]
    texts = [(page, t) for page, t in texts if ENTRY_HEAD.search(t)]
    if not texts:
        return ["this job has no log entry. Follow the close-out skill, then add docs/log/<date>-<subject>.md."]
    pages = pages or load()
    # One file at a time, so a half-written entry can't borrow its missing answers from another.
    return [b for page, t in texts for b in _receipt(page, t, changed, pages)]


def _receipt(page, text, changed, pages):
    resolve, bad = resolver(pages), []
    for f in RECEIPT_FIELDS:
        value = answer(text, f)
        if not value:
            bad.append(f"the log entry doesn't answer '- **{f}:**'. Say where it was filed, or 'none'.")
            continue
        if re.match(r"none\b", value, re.I):
            continue
        targets = {resolve(x, page) for x in links(value)} - {None}
        if not targets:
            bad.append(f"'{f}' names no page. Link the page it was saved on, like [[ideas/idea_list]].")
        elif not any(f"docs/{t}.md" in changed for t in targets):
            bad.append(f"'{f}' points at {', '.join(sorted(targets))}, but this job didn't change it. "
                       "Save it there first.")
    return bad


def _git(*a):
    r = subprocess.run(["git", "-C", ROOT, *a], capture_output=True, text=True)
    if r.returncode:                      # an unreadable diff must never look like a filed job
        raise SystemExit(f"brain: git {' '.join(a)} failed: {r.stderr.strip()}")
    return r.stdout


def unanswered(new_pages, pages=None):
    """New pages with no `answers:` line. A page nobody can find by asking is a page nobody will read."""
    pages = pages or load()
    return [f"docs/{p}.md is new and has no `answers:` line in its header. Write the questions it settles, in plain "
            "words, separated by |." for p in sorted(new_pages) if p in pages and not p.startswith(ENTRIES) and not field(pages[p], "answers")]


def receipt_for(base=None, cached=False, rng=None):
    # The whole job so far, not one commit of it: a second commit on the same branch needs no second log entry.
    scope = ["--cached", _git("merge-base", "origin/main", "HEAD").strip()] if cached else [rng] if rng else [f"{base or 'origin/main'}...HEAD"]
    changed = set(_git("diff", "--name-only", *scope).split("\n")) - {""}
    new = {x[5:-3] for x in _git("diff", "--name-only", "--diff-filter=A", *scope, "--", "docs").split("\n")
           if x.endswith(".md")}
    # --no-renames: an entry that resembles a deleted one must still show as added.
    return receipt(_git("diff", "-U0", "--no-renames", *scope, "--", "docs/log.md", "docs/log/*.md"), changed) + unanswered(new)


def _state_file():
    return os.path.join(ROOT, _git("rev-parse", "--git-path", "brain_filed.json").strip())


def read_state():
    try:
        with open(_state_file(), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}                         # no record counts as "not filed", never as filed


def _write_state(**kw):
    with open(_state_file(), "w", encoding="utf-8") as fh:
        json.dump(kw, fh)


def _last_docs_commit():
    return _git("log", "-1", "--format=%H", "--", "docs", "CLAUDE.md", ".claude/skills").strip()


def unsaved():
    """Notes that exist only in this thread's machine, which is thrown away."""
    paths = ("docs", "CLAUDE.md", ".claude/skills")
    bad = []
    if _git("status", "--porcelain", "--", *paths).strip():
        bad.append("notes are written but not committed")
    if _git("rev-list", "HEAD", "--not", "--remotes", "--", *paths).strip():
        bad.append("notes are committed but not pushed")
    return bad


def stranded(days=30):
    """Recent branches whose notes never reached main: another job's memory that nobody can see.

    Compares the note TEXT, not commits: a squash-merged branch keeps commits main never had. A line reworded on the way
    in counts as missing, so a branch is named when at least half of its long added lines are absent."""
    out, cutoff = [], time.time() - days * 86400
    here, have = _git("rev-parse", "HEAD").strip(), None
    for line in _git("for-each-ref", "refs/remotes/origin", "--format=%(refname:short) %(committerdate:unix) "
                     "%(objectname)").splitlines():
        name, when, sha = line.split()
        if int(when) < cutoff or name in ("origin", "origin/main", "origin/HEAD") or sha == here:
            continue
        added = [x[1:].strip() for x in _git("diff", f"origin/main...{sha}", "--", "docs").splitlines()
                 if x.startswith("+") and not x.startswith("+++") and len(x) > 40]
        if not added:
            continue
        if have is None:
            have = {x.strip() for text in load().values() for x in text.splitlines()}
        gone = sum(x not in have for x in added)
        if gone * 2 >= len(added):
            out.append(f"{name}  ({gone} of {len(added)} lines not in main)")
    return out


def start():
    try:
        _git("fetch", "-q", "origin", "+refs/heads/*:refs/remotes/origin/*")
        lost = stranded()
    except SystemExit as e:               # say so and carry on: the lock must be set either way
        print(f"Could not check other jobs' unmerged notes ({e}).")
        lost = []
    _write_state(at=0, docs_commit=_last_docs_commit(), note="job started")
    if lost:
        print("Notes saved by other jobs but never merged. Look before assuming something isn't known:")
        print("\n".join(f"  {x}" for x in lost))
    print('Started. Search first: python3 tools/brain.py find "<plain words>"')
    return 0


def filed(note):
    note, bad = note.strip(), unsaved()
    last, commit = read_state(), _last_docs_commit()
    none = re.match(r"none\b\W*(.*)", note, re.I | re.S)
    if none and len(none.group(1).split()) < 3:
        bad.append("'none' needs a reason in a few words, so the owner can see why nothing was kept")
    if not none and commit == last.get("docs_commit"):
        bad.append("no page has changed since the last filing. Save it first, or say 'none: <why>'")
    if bad:
        print("\n".join(f"  ✗ {b}" for b in bad))
        return 1
    _write_state(at=time.time(), docs_commit=commit, note=note)
    print(f"Filed: {note}")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("find")
    f.add_argument("query", nargs="+")
    f.add_argument("--top", type=int, default=8)
    sub.add_parser("check")
    sub.add_parser("map").add_argument("folder", nargs="?", default="")
    sub.add_parser("start")
    sub.add_parser("filed").add_argument("note")
    r = sub.add_parser("receipt")
    r.add_argument("--base")
    r.add_argument("--cached", action="store_true")
    r.add_argument("--range")
    ns = ap.parse_args()
    if ns.cmd == "find":
        hits = find(" ".join(ns.query), ns.top)
        if not hits:
            print("No match. That means try other words, not that we don't know it.")
        for _, page, a, b, head, upd, old in hits:
            print(f"{page if page.startswith(RULES) else 'docs/' + page + '.md'}:{a}-{b}  {head[:110]}  ({upd or 'no date'}{', OLD' if old else ''})")
        print("Not clearly there? `python3 tools/brain.py map` lists every main page by the questions it answers.")
        return 0
    if ns.cmd == "map":
        print("\n".join(question_map(ns.folder)))
        return 0
    if ns.cmd == "start":
        return start()
    if ns.cmd == "filed":
        return filed(ns.note)
    bad = check() if ns.cmd == "check" else receipt_for(ns.base, ns.cached, ns.range)
    for b in bad:
        print(f"  ✗ {b}")
    print(f"brain {ns.cmd}: {'FAIL, ' + str(len(bad)) + ' to fix' if bad else 'OK'}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
