#!/usr/bin/env python3
"""The saved sessions stay whole: a daily look at every saved tab, and the way back when one is damaged. (2026-12-30)

WHY. session_copy.py proves each copy on the day it is made. Nothing looked again afterwards. A copy that changes gives itself away, because
its name holds its fingerprint, but only if somebody reads it; a copy that DISAPPEARS leaves nothing behind to notice.

THE LIST. `Saved_Tabs`, in another workbook (VA · Ops), has a line for every tab the archive has ever held: its name, the fingerprint of every
cell, its rows, and the day it was first seen. `watch` adds a new tab by itself and never takes one off. The bill list each site
reads ("Bill_Tracker <session>") needs no line: the archive's copies say which must be there and what they must hold.

  python3 tools/session_archive/saved_tabs.py watch           compare every saved tab with the list; the message, if any, goes to the file $SAY
  python3 tools/session_archive/saved_tabs.py accept          TAB=<name>: a person looked, and the tab is right as it is now ("start" makes the list)
  python3 tools/session_archive/saved_tabs.py mend            TAB=<name>: put it back from another copy that proves itself
  python3 tools/session_archive/saved_tabs.py drill           practise: each tab in turn is lost on a copy in memory, and brought back. Google is asked
                                                              for reading rights only, so a drill can't write to a sheet even by mistake

ASSUMED, how it breaks, what notices:
  * A tab lost together with its line on the list goes unseen. They are in two workbooks, so one accident can't take both; two can.
  * A tab made and lost between two looks was never on the list. The job that made it had proved it, and its log names it.
  * Google keeps old versions of the archive for a while and drops them when it likes. `drill` says what could be brought back today.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, _ROOT)
import session_copy as C  # noqa: E402
import sheet_replace  # noqa: E402

OPS_ID = "1X7wa4brFROP9Bn81Esf4z3zjlxTZvpKeUdPWpyBkD3c"   # VA · Ops, as in archive.py
LIST, HEADER = "Saved_Tabs", ["Tab", "Fingerprint of every cell", "Rows", "First seen"]
COPY = re.compile(r"^(?P<state>[A-Z]{2}) (?P<session>\S+) (?P<tab>.+) \d{8} (?P<print>[0-9a-f]{%d})$" % C.PRINT_LEN)
Grid = List[List[Any]]


class Unlisted(RuntimeError):
    """The list is missing or can't be read, so nobody can say what should be there."""


def exactly(grid: Grid) -> str:
    """A fingerprint of every cell, the job's own summary included (session_copy.fingerprint leaves that out)."""
    return hashlib.sha256(json.dumps(C.tidy(grid), ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()[:C.PRINT_LEN]


def read_list(ops) -> Dict[str, Tuple[str, int, str]]:
    """{tab: (fingerprint, rows, first seen)}. A later line for the same tab takes the place of an earlier one."""
    tab = next((w for w in ops.worksheets() if w.title == LIST), None)
    rows = C.read(tab) if tab else []
    if not rows or rows[0] != HEADER or len(rows) < 2:
        raise Unlisted(f"the list of saved tabs ('{LIST}' in VA · Ops) is {'gone' if tab is None else 'empty or damaged'}")
    out = {}
    for i, r in enumerate(rows[1:], 2):
        if len(r) != 4 or not re.fullmatch(r"[0-9a-f]{%d}" % C.PRINT_LEN, str(r[1])) or not str(r[2]).isdigit():
            raise Unlisted(f"line {i} of the list of saved tabs ('{LIST}' in VA · Ops) can't be read")
        out[str(r[0])] = (str(r[1]), int(r[2]), str(r[3]))
    return out


def write_list(ops, known: Dict[str, Tuple[str, int, str]]) -> None:
    rows = [HEADER] + [[t, p, n, seen] for t, (p, n, seen) in sorted(known.items())]
    sheet_replace.replace_or_create(ops, LIST, rows)
    if read_list(ops) != known:
        raise Unlisted("the list of saved tabs was written and does not read back the same")


def sound(name: str, grid: Grid) -> str:
    """'' when a copy holds what its own name says; tabs saved before names held a fingerprint can't say."""
    m = COPY.match(name)
    return "" if not m or C.fingerprint(grid) == m["print"] else "does not hold what its name says"


def bill_copies(names) -> Dict[Tuple[str, str], Dict[str, str]]:
    """{(state, session): {fingerprint: archive tab}} of the bill lists whose session a site can open."""
    out: Dict[Tuple[str, str], Dict[str, str]] = {}
    for n in names:
        m = COPY.match(n)
        if m and m["tab"] == C.SITE_TAB and m["session"] != C.UNKNOWN:
            out.setdefault((m["state"], m["session"]), {})[m["print"]] = n
    return out


def judge_page(state: str, session: str, grid: Optional[Grid], prints) -> str:
    name = f"{state}'s '{C.SITE_TAB} {session}', which its pages read,"
    if grid is None:
        return f"{name} is gone"
    if C.fingerprint(grid) not in prints:
        return f"{name} no longer matches any saved copy ({len(grid)} rows)"
    if C.session_in(grid, "session_code") != session:
        return f"{name} no longer says which session it holds"
    return ""


def look(archive, ops, state_sheet, today: str, pause=time.sleep) -> Tuple[List[str], Dict[str, Tuple[str, int, str]]]:
    """(what is wrong, tabs that are new). Writes nothing."""
    known, wrong, new = read_list(ops), [], {}
    there = {w.title: w for w in archive.worksheets()}
    for name in sorted(set(known) - set(there)):
        wrong.append(f"'{name}' is gone (it had {known[name][1]:,} rows)")

    def read(names):         # what the look needs of each tab, not its cells: every tab at once would be a million of them
        return {t: (sound(t, g), exactly(g), len(g)) for t in names for g in [C.read(there[t])]}
    seen = read(sorted(there))
    odd = [t for t, (why, now, _n) in seen.items() if why or t in known and now != known[t][0]]
    if odd:                  # a bill job may be writing a copy: it is done, or it has failed, by the second look. ONE wait, however many are odd
        pause(90)
        seen.update(read(odd))
    for name, (why, now, rows) in seen.items():
        if name in known and now != known[name][0]:
            had = known[name][1]
            why = f"shrank from {had:,} to {rows:,} rows" if rows < had else f"changed (it had {had:,} rows, now {rows:,})"
        if why:
            wrong.append(f"'{name}' {why}")
        elif name not in known:
            new[name] = (now, rows, today)
    pages = bill_copies(set(known) | set(there))

    def judge(keys):
        out = {}
        for state, session in keys:
            page = next((w for w in state_sheet(state).worksheets() if w.title == f"{C.SITE_TAB} {session}"), None)
            out[state, session] = judge_page(state, session, C.read(page) if page else None, pages[state, session])
        return {k: why for k, why in out.items() if why}
    bad = judge(sorted(pages))
    if bad:                  # the pages' copy is written after the archive's: a new session's first minutes look like this
        pause(90)
        bad = judge(bad)
    return wrong + list(bad.values()), new


def message(wrong: List[str], url: str, broke: str = "") -> str:
    if broke:
        return f"WARN [SAVED_SESSIONS/API_FAILURE] today's look at the saved sessions could not be done ({broke}), so nobody knows if they are whole. {url}"
    return (f"CRITICAL [SAVED_SESSIONS/DATA_ANOMALY] {len(wrong)} saved tab(s) are not as they were: {'; '.join(wrong[:5])}"
            + (f"; and {len(wrong) - 5} more" if len(wrong) > 5 else "") + f". How to put one back: docs/architecture/session_restore.md. {url}")


# ── the way back ──
def fits(name: str, want: str, grid: Grid) -> str:
    """'whole' when every cell is what the list says; 'data' when all but the job's summary cell is, by the copy's own name; else ''."""
    if want and exactly(grid) == want:
        return "whole"
    m = COPY.match(name)
    if m and C.fingerprint(grid) == m["print"] and (m["tab"] != C.SITE_TAB or C.session_in(grid, "session_code") == m["session"]):
        return "data"
    return ""


def or_none(ask, what: str):
    """What `ask` gives, or None when that place doesn't answer: said, and the next place is tried."""
    try:
        return ask()
    except (SystemExit, *C._google_errors()) as e:
        print(f"::warning::[WARN/API_FAILURE] [saved_tabs] {what} could not be read ({type(e).__name__}: {e})".replace("::error::", ""))
        return None


def google_versions(web):
    """(label, {tab: grid}) of the archive's older versions, newest first; one that can't be opened is said and passed over."""
    for v in reversed(or_none(lambda: C._versions(web, C.ARCHIVE_ID), "Google's list of older versions") or []):
        tabs = or_none(lambda: C._version(web, C.ARCHIVE_ID, v["id"]), f"Google's version of {v['modifiedTime'][:16]}")
        if tabs is not None:
            yield f"Google's version of {v['modifiedTime'][:16]}", tabs


def sources(name: str, archive, state_sheet, versions):
    """(where, the tab as it is held there), nearest first. `versions`: (label, {tab: grid}) of the archive's older versions, newest first."""
    m, ends = COPY.match(name), {}

    def learn(grid):         # the texts whose line ends Excel's format changes ("\r\n" comes back as "\n"), by what they come back as
        ends.update({c.replace("\r\n", "\n"): c for row in grid for c in row if isinstance(c, str) and "\r\n" in c})
    if m:
        base = f"{m['state']} {m['session']} {m['tab']} "
        wanted = [f"{C.SITE_TAB} {m['session']}"] * (m["tab"] == C.SITE_TAB) + [m["tab"]]
        tabs = or_none(lambda: {w.title: C.read(w) for w in state_sheet(m["state"]).worksheets() if w.title in wanted}, f"{m['state']}'s own sheet") or {}
        for title in (t for t in wanted if t in tabs):
            yield f"'{title}' in {m['state']}'s own sheet", tabs[title]
            learn(tabs[title])
        # an earlier or later copy of the same tab: not this one, but nearly all of its texts
        for grid in or_none(lambda: [C.read(w) for w in archive.worksheets() if w.title != name and w.title.startswith(base)], "the archive's other copies") or []:
            learn(grid)
    for label, tabs in versions():
        # Google hands an old version over as an Excel file, which cuts a tab's name at 31 letters. So the likely tabs come first and then
        # every other one: what a tab holds decides (`fits`), never what it is called.
        for title in sorted(tabs, key=lambda t: (t != name, not name.startswith(t[:25]), t)):
            grid = from_excel(tabs[title])
            yield label, grid
            if any(isinstance(c, str) and "\n" in c for row in grid for c in row):      # tried, never assumed: the fingerprint decides
                for back in (lambda c: ends.get(c, c), lambda c: ends.get(c, c.replace("\n", "\r\n"))):
                    yield f"{label}, line ends put back", [[back(c) if isinstance(c, str) else c for c in row] for row in grid]


def from_excel(grid: Grid) -> Grid:
    """An old version's tab as our jobs write it. Whatever Excel's format can't carry comes out different, and the fingerprint then refuses it."""
    return C.tidy([["" if c is None else int(c) if isinstance(c, float) and c.is_integer() else c if isinstance(c, (str, int, float)) else str(c)
                    for c in row] for row in grid])


def first_part(a: Grid, b: Grid) -> str:
    """Where two readings of a tab part, with the cells, so a refusal can be understood."""
    for r, (x, y) in enumerate(zip(a, b), 1):
        for c, (p, q) in enumerate(zip(x + [""] * len(y), y + [""] * len(x)), 1):
            if p != q and not (r == 1 and C._own_note(p) and C._own_note(q)):
                at = next((i for i, (m, k) in enumerate(zip(str(p), str(q))) if m != k), min(len(str(p)), len(str(q))))
                return f"row {r}, column {c}, letter {at + 1}: {str(p)[max(0, at - 20):at + 20]!r} became {str(q)[max(0, at - 20):at + 20]!r} ({type(p).__name__}, {type(q).__name__})"
    return C.difference(a, b)


def find(name: str, want: str, archive, state_sheet, versions) -> Tuple[str, Optional[Grid], str]:
    """(where, grid, 'whole' or 'data') of the best copy that proves itself; ('', None, '') when we hold none."""
    second: Tuple[str, Optional[Grid], str] = ("", None, "")
    for where, grid in sources(name, archive, state_sheet, versions):
        how = fits(name, want, grid)
        if how == "whole":
            return where, grid, how
        if how and not second[0]:
            second = (where, grid, how)
    return second


def mend(archive, ops, state_sheet, versions, name: str, today: str) -> str:
    """Put the archive tab `name` back, prove it, and say where from. A tab that is whole is left alone."""
    known: Dict[str, Tuple[str, int, str]] = {}
    try:
        if ops is not None:
            known = read_list(ops)
    except (Unlisted, *C._google_errors()) as e:
        print(f"::warning::[WARN/DATA_ANOMALY] [saved_tabs] {e}; going by the copy's own name")
    if name not in known and not COPY.match(name):
        raise C.NotSaved(f"'{name}' is not on the list, so nothing says what it held")
    want = known.get(name, ("", 0, today))
    there = {w.title: w for w in archive.worksheets()}
    if name in there and fits(name, want[0], C.read(there[name])) in (("whole",) if want[0] else ("data",)):
        return f"'{name}' is whole; nothing to do"
    where, grid, how = find(name, want[0], archive, state_sheet, versions)
    if grid is None:
        raise C.NotSaved(f"no copy we could read gives back '{name}'; nothing was written. Any place that didn't answer is named above")
    C._put(archive, there, name, grid)
    if known and exactly(grid) != want[0]:
        write_list(ops, {**known, name: (exactly(grid), len(grid), want[2])})
    return f"'{name}' is back from {where}: {len(grid):,} rows, every cell matches" + (
        "" if how == "whole" else ". The job's own summary in row 1 is the one that copy had; the bills are the same")


def mend_page(sheet, archive, state: str, session: str) -> str:
    """Put the bill list a site reads back from the archive's newest whole copy."""
    grids = {w.title: C.read(w) for w in archive.worksheets() if w.title.startswith(f"{state} {session} {C.SITE_TAB} ") and COPY.match(w.title)}
    good = [n for n, g in grids.items() if fits(n, "", g)]
    if not good:
        raise C.NotSaved(f"the archive has no whole bill list of {state} {session}; nothing was written")
    best = max(good, key=lambda n: (len(grids[n]), n))       # the fullest: a list that lacks a bill never takes a fuller one's place
    C._put(sheet, {w.title: w for w in sheet.worksheets()}, f"{C.SITE_TAB} {session}", grids[best])
    return f"'{C.SITE_TAB} {session}' in {state}'s sheet is back from '{best}': {len(grids[best]):,} rows, every cell matches"


# ── the command ──
def _connect(write: bool, drive: bool):
    from google.auth.transport.requests import AuthorizedSession
    from google.oauth2.service_account import Credentials
    import sheets_retry
    base = "https://www.googleapis.com/auth/"
    creds = Credentials.from_service_account_info(json.loads(os.environ["GCP_CREDENTIALS"]), scopes=[
        base + ("spreadsheets" if write else "spreadsheets.readonly"), *([base + "drive.readonly"] if drive else [])])
    return sheets_retry.authorize(creds), AuthorizedSession(creds) if drive else None


def _sheets(client):
    """state -> its sheet, opened once."""
    opened: Dict[str, Any] = {}

    def one(state: str):
        if state not in opened:
            opened[state] = client.open_by_key(C._where(state)[0])
        return opened[state]
    return one


def watch(today: str) -> int:
    broke = ""
    try:
        client = _connect(True, False)[0]
        archive, ops, state_sheet = client.open_by_key(C.ARCHIVE_ID), client.open_by_key(OPS_ID), _sheets(client)
        wrong, new = look(archive, ops, state_sheet, today)
        if new:
            write_list(ops, {**read_list(ops), **new})
            print("\n".join(f"new on the list: {t}, {n:,} rows" for t, (_p, n, _s) in new.items()))
    except Unlisted as e:
        wrong = [str(e)]
    except (Exception, SystemExit) as e:        # told in Slack, once a day, whatever it was: a look that dies quietly is what this job is against
        wrong, broke = [], type(e).__name__     # only its kind: the text can hold a sheet's address, which GitHub hides in this log and Slack doesn't
        print(f"::error::[WARN/API_FAILURE] [saved_tabs] {broke}: {e}")
    print(broke or "\n".join(wrong) or "every saved tab is there and is what it was")
    with open(os.environ["SAY"], "w", encoding="utf-8") as f:
        f.write(message(wrong, os.environ.get("RUN_URL", ""), broke) if wrong or broke else "")
    return 0


def main(argv: List[str]) -> int:
    mode, name = (argv[1] if len(argv) > 1 else ""), os.environ.get("TAB", "").strip()
    if mode not in ("watch", "accept", "mend", "drill") or not os.environ.get("GCP_CREDENTIALS") or mode in ("accept", "mend") and not name:
        print("::error::needs a mode (watch, accept, mend, drill), GCP_CREDENTIALS, and for accept and mend a TAB")
        return 1
    today = f"{datetime.datetime.now(datetime.timezone.utc):%Y-%m-%d}"
    if mode == "watch":
        return watch(today)
    client, web = _connect(mode != "drill", mode in ("mend", "drill"))
    state_sheet = _sheets(client)

    def versions():
        return google_versions(web)

    if mode == "drill":
        import practice
        return practice.drill(client.open_by_key(C.ARCHIVE_ID), state_sheet, versions, today)
    archive = client.open_by_key(C.ARCHIVE_ID)
    ops = or_none(lambda: client.open_by_key(OPS_ID), "the workbook with the list of saved tabs")
    if mode == "mend":
        page = re.fullmatch(r"([A-Z]{2}) %s (\S+)" % C.SITE_TAB, name)
        print(mend_page(state_sheet(page[1]), archive, page[1], page[2]) if page else mend(archive, ops, state_sheet, versions, name, today))
        return 0
    there = {w.title: w for w in archive.worksheets()}
    if mode == "accept" and ops is not None:
        if name == "start":
            if any(w.title == LIST for w in ops.worksheets()):
                raise SystemExit(f"::error::there is a '{LIST}' already; accept one tab by its name")
            grids = {t: C.read(w) for t, w in there.items()}
            bad = [f"'{t}' {why}" for t, g in grids.items() for why in [sound(t, g)] if why]
            if bad:
                raise SystemExit(f"::error::not started: {'; '.join(bad)}")
            write_list(ops, {t: (exactly(g), len(g), today) for t, g in grids.items()})
            print("\n".join(f"{t}: {len(g):,} rows" for t, g in sorted(grids.items())) + f"\n{len(grids)} saved tab(s) on the list")
            return 0
        if name not in there and name in read_list(ops):
            write_list(ops, {t: v for t, v in read_list(ops).items() if t != name})
            print(f"'{name}' was taken off the list: a person says it was deleted on purpose")
            return 0
        if name not in there or COPY.match(name):       # a copy whose name holds its fingerprint can't be right and different
            raise SystemExit(f"::error::'{name}' is {'a copy its own name can judge: mend it' if name in there else 'not in the archive'}")
        known, grid = read_list(ops), C.read(there[name])
        write_list(ops, {**known, name: (exactly(grid), len(grid), known.get(name, ("", 0, today))[2])})
        print(f"'{name}' is on the list as it is now: {len(grid):,} rows")
        return 0
    raise SystemExit("::error::the list can't be opened, so nothing was accepted")


if __name__ == "__main__":
    sys.exit(main(sys.argv))
