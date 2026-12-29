#!/usr/bin/env python3
"""Lists which parts of the site are tuned per state, and on which screens. Read from the code, so the list can't go stale.

  python3 tools/shared_and_tuned.py            rewrite the list in docs/architecture/shared_and_tuned.md
  python3 tools/shared_and_tuned.py --check    report only (the pre-push audit): exit 1 if it is out of date

A part is tuned when a screen, or a piece drawn on it, reads one of the state's settings (web/src/states/types.ts).
Everything a screen does not read from there is the same in every state."""
from __future__ import annotations

import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "web", "src")
PAGE = os.path.join(ROOT, "docs", "architecture", "shared_and_tuned.md")
START, END = "<!-- LIST:START (written by tools/shared_and_tuned.py) -->", "<!-- LIST:END -->"
SCREENS = {"Landing": "Today", "Timeline": "Today: the pipeline map", "Calendar": "Calendar", "Search": "Search", "WarRoom": "War Room list",
           "WarRoomBill": "War Room bill page", "Legislator": "Legislator list and the older member page", "LegislatorV6": "Legislator page",
           "LegislatorDistrict": "Legislator page: the district", "Health": "Health", "Team": "Team"}
WORDS = {"appName": "the site's name", "billUrl": "the link to the official bill page", "sessionYears": "how long a session lasts",
         "sourceMinIntervalHours": "how often the source publishes", "calendarNote": "a note on what the calendar can't show",
         "name": "the state's name", "code": "which state's records are read and saved", "chambers": "which bill prefixes belong to which chamber",
         "chamberLabel": "what each chamber is called", "originChamber": "which chamber a bill started in", "billLabel": "how a bill number is written",
         "billIdPattern": "what counts as a bill number", "stages": "the stages a bill goes through", "timezone": "the state's clock",
         "crossoverBySession": "the crossover day", "billNumbering": "which sessions share bill numbers", "oldStarsFrom": "which session the oldest saved stars belong to", "patronFullNames": "whether sponsors come with full names", "pipelineMap": "how the chamber map is drawn",
         "actionCodePrefix": "a code the source puts in front of its action text", "sourceName": "the source's short name",
         "sourceLongName": "the source's full name", "rosterSourceName": "who publishes committee members", "legislatorPage": "the legislator page's wording",
         "outsideChecks": "which outside checks exist", "intakeChecks": "which counts the state's own job checks",
         "jobDaysUTC": "which days the data job runs", "features.calendar": "whether there is a calendar", "features.timeline": "whether there is a pipeline map",
         "features.warroom": "whether there is a War Room", "features.predictions": "whether vote forecasts are shown",
         "features.committeeRoster": "whether committee members are listed", "features.summaries": "whether bill summaries are shown",
         "features.health": "how many Health checks the state has", "features.calendarWorker": "whether Virginia's calendar checks apply"}


def settings_in(path: str, seen: set[str]) -> set[str]:
    """Settings read by a screen, by every piece drawn on it, and by the code that loads its data."""
    if path in seen:
        return set()
    seen.add(path)
    with open(path, encoding="utf-8") as fh:
        text = re.sub(r"/\*.*?\*/|(?<!:)//[^\n]*", "", fh.read(), flags=re.S)
    got = set(re.findall(r"\bSTATE\.(features\.[a-zA-Z]+|[a-zA-Z]+)", text)) | set(re.findall(r"\b(chamberLabel|originChamber|billLabel)\(", text))
    for rel in re.findall(r"""from ["'](\.[^"']+)["']""", text):
        base = os.path.normpath(os.path.join(os.path.dirname(path), rel))
        child = next((base + x for x in (".tsx", ".ts") if os.path.exists(base + x)), None)
        if child:                       # the settings files themselves are web/src/states/index.ts, a folder: not followed
            got |= settings_in(child, seen)
    return got


def build() -> tuple[str, list[str]]:
    views = sorted(f[:-4] for f in os.listdir(os.path.join(SRC, "views")) if f.endswith(".tsx"))
    bad = [f"web/src/views/{v}.tsx is a new screen: give it a plain name in SCREENS" for v in views if v not in SCREENS]
    bad += [f"SCREENS names {v}, which no longer exists" for v in SCREENS if v not in views]
    got = {v: settings_in(os.path.join(SRC, "views", v + ".tsx"), set()) for v in SCREENS if v in views}
    bad += [f"the setting '{s}' has no plain words in WORDS" for s in sorted(set().union(*got.values()) - set(WORDS))]
    rows = []
    for s, words in WORDS.items():
        on = [SCREENS[v] for v in got if s in got[v]]
        if not on:
            bad.append(f"the setting '{s}' is in WORDS but no screen uses it")
        rows.append((words[0].upper() + words[1:], "every screen" if len(on) == len(got) else "; ".join(on)))
    return "\n".join(["| Tuned per state | Screens it changes |", "|---|---|"] + [f"| {a} | {b} |" for a, b in rows]), bad


def main(argv: list[str]) -> int:
    body, bad = build()
    with open(PAGE, encoding="utf-8") as fh:
        text = fh.read()
    if text.count(START) != 1 or text.count(END) != 1:
        bad.append("docs/architecture/shared_and_tuned.md lost its two LIST markers")
    if not bad:
        new = text[:text.index(START)] + START + "\n" + body + "\n" + text[text.index(END):]
        if new != text and "--check" in argv:
            bad.append("docs/architecture/shared_and_tuned.md is out of date: run `python3 tools/shared_and_tuned.py` and commit it")
        elif new != text:
            with open(PAGE, "w", encoding="utf-8") as fh:
                fh.write(new)
    for b in bad:
        print(f"  • {b}")
    print(f"shared_and_tuned: {'FAILED' if bad else 'OK'}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
