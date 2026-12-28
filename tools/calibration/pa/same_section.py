#!/usr/bin/env python3
"""How often do two Pennsylvania bills change the same named section of law? (redlines stage 1, 2026-12-28)

Internal count only: it reads bill TITLES ("further providing for <heading>"), which is wording, so nothing here may
reach a visitor. Source: the 2025-26 Bill History file already in tools/historical_cache/pa/2025_0 (no download).
What could make it wrong: headings are matched as text, so one heading worded two ways is missed, and the same heading
in two chapters of one act counts as a match. Bills with word-for-word equal titles are treated as twins and not counted.
Run: python3 tools/calibration/pa/same_section.py
"""
import collections
import glob
import os
import re
import xml.etree.ElementTree as ET
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "..", "..", "historical_cache", "pa", "2025_0", "*.zip")
ACT = re.compile(r"(Title \d+) \(|P\.\s?L\.\s?(\d+), No\.\s?(\d+)")
CHANGE = re.compile(
    r"(?:further providing for|repealing provisions relating to)\s+(.*?)"
    r"(?=;|$|, (?:providing|establishing|imposing|repealing|abrogating|making|in [a-z])"
    r"|[,;]? and (?:providing|imposing|making|repealing|establishing)| further providing)")
# Headings nearly every act has: sharing one says little.
GENERIC = {"definitions", "penalties", "penalty", "title of act", "short title", "purpose", "scope",
           "applicability", "effective date"}


def sections(title):
    """(laws named, sections changed). A title can amend several laws in turn, so it is cut at each "amending" first."""
    laws, found = set(), set()
    if "amending" not in title[:60]:
        return laws, found
    for piece in re.split(r"(?=\b[Aa]mending (?:Title \d|(?:the )+act))", title)[1:]:
        act = ACT.search(piece)
        if not act:
            continue
        law = act.group(1) or f"PL{act.group(2)}-{act.group(3)}"
        laws.add(law)
        for m in CHANGE.finditer(piece):
            for part in re.split(r",? and for |, for ", m.group(1)):
                head = re.sub(r"^(?:and |the )+", "", re.sub(r",? and$", "", part).lower().strip(" .,;"))
                if len(head) > 3:
                    found.add((law, head))
    return laws, found


def main():
    paths = glob.glob(CACHE)
    if len(paths) != 1:
        raise SystemExit(f"expected one Bill History file, found {len(paths)}")
    with zipfile.ZipFile(paths[0]) as z:
        xml = [n for n in z.namelist() if n.endswith(".xml")]
        if len(xml) != 1:
            raise SystemExit(f"expected one XML file in {paths[0]}, found {len(xml)}")
        root = ET.fromstring(z.read(xml[0]))
    bills = []
    for b in root.iter("bill"):
        if b.findtext("type") != "B":
            continue
        title = re.sub(r"\s+", " ", b.findtext("shortTitle") or "")
        moved = any("Third consideration and final passage" in (a.findtext("fullAction") or "")
                    for a in b.iter("action"))
        laws, secs = sections(title)
        bills.append((b.get("id"), title, laws, secs, moved))
    index = collections.defaultdict(list)
    for r in bills:
        for s in r[3]:
            index[s].append(r)

    def others(r):
        return {q[0] for s in r[3] if s[1] not in GENERIC for q in index[s] if q[1] != r[1]}

    change = [r for r in bills if r[3]]
    # "amending Titles 18 (...) and 42 (...)" doesn't say which section is in which title: left out, and counted here.
    unclear = sum(1 for r in bills if "amending Titles" in r[1][:60])
    print(f"left out, several titles named at once: {unclear}")
    print(f"bills {len(bills)}, amend a named act {sum(1 for r in bills if r[2])}, "
          f"change an existing named section {len(change)}")
    moved_ids = {r[0] for r in bills if r[4]}
    for name, pool in (("all", change), ("passed a chamber", [r for r in change if r[4]])):
        n = [len(others(r)) for r in pool]
        m = [len(others(r) & moved_ids) for r in pool]
        print(f"{name}: {len(pool)}; share a section with another bill {sum(x > 0 for x in n)}; "
              f"with 5 or more {sum(x >= 5 for x in n)}; with one that passed a chamber {sum(x > 0 for x in m)}")


if __name__ == "__main__":
    main()
