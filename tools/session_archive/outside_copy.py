#!/usr/bin/env python3
"""A second copy of the saved sessions, for a place outside Google: packed, searched for anything private, and proved to open. (2026-12-30)

NOTHING HERE UPLOADS ANYTHING. Where the pack goes is the owner's choice and is not made (docs/architecture/session_restore.md); whichever it
is, it gets the same bytes. `practice` reads the archive with reading rights only, packs it, and brings every tab back from the pack alone.

WHAT GOES IN is a list, never "everything but": a saved tab of a kind below, with exactly the columns below. A new or renamed column, a cell
beyond them or an unknown kind of tab stops the whole pack, so a new thing is read by a person before it can leave. A state with no site stays out.
THE SEARCH runs on the finished pack, opened again from its bytes: email addresses, phone numbers and keys, in every cell. The few that belong
there (public meeting notices) are allowed by their own fingerprint; one more stops the pack. Nothing found is ever printed, only where and a fingerprint.

ASSUMED, how it breaks, what notices: team positions, notes and contacts are in the sites' own database and never in these sheets. If a job
ever wrote them to a sheet it would be a new tab or a new column, which stops the pack. Free text a job puts in an existing column is only
caught when it holds an address, a number or a key.

  python3 tools/session_archive/outside_copy.py practice
"""
from __future__ import annotations

import gzip
import hashlib
import json
import os
import re
import sys
from typing import Any, Dict, List, Tuple

import saved_tabs as S

sys.path.insert(0, os.path.join(S._ROOT, "tools"))
import secret_scan  # noqa: E402

C = S.C
Grid = List[List[Any]]
_STATUS = ("Status (LIS)", "Status (PA General Assembly)", "Status (California Legislature)")
_BILLS = ["Outcome", "Patron", "Patron ID", "Chamber", "Crossed Over", "Last Committee", "Referrals", "Last Action", "Latest Vote (JSON)",
          "Upcoming (JSON)", "History (JSON)", "Data As Of (UTC)", "Source", "House Floor", "Senate Floor", "Outcome Origin", "Class",
          "Co-Patrons (JSON)"]
_CALENDAR = ["Date", "Time", "SortTime", "Status", "Committee", "Bill", "Outcome", "AgendaOrder", "Source", "Origin", "DiagnosticHint",
             "LegEventRoute", "RefidClass", "ScheduleClass", "TimeClass", "AgendaURL", "MeetingURL"]
SHAPES: Dict[str, List[List[str]]] = {
    "Bill_Tracker": [["Bill", "Title", s, *_BILLS, *more] for s in _STATUS for more in ([], ["Pipeline (JSON)"], ["Pipeline (JSON)", "Links (JSON)"])],
    "Sheet1": [_CALENDAR],
    "Action_Where": [["Bill", "Where", "Short"]],
    "Committee_Roster": [["Chamber", "CommitteeKey", "Committee", "MemberId", "Member", "Party", "District", "Role"]],
    "Legislators": [["Member ID", "Name", "Chamber", "District", "Party", "Serving", "Offices (JSON)", "Links (JSON)", "Other IDs (JSON)", "Source",
                     "Data As Of (UTC)", "Email", "Chamber Since"]],
    "Member_Stats": [["Member ID", "Data As Of (UTC)", "Stats 1", "Stats 2"]],
    "Election_Results": [["Chamber", "District", "Date", "Stage", "Special", "Contest Party", "Candidate", "Party", "Votes", "Share", "Rank",
                          "Candidates", "Margin", "Reconciled", "Complete", "Missing Counties", "Source"]],
    "District_Vote": [["Chamber", "District", "Year", "Office", "D", "R", "Other", "Complete", "Missing Counties", "Source"]],
}
LEFT_OUT = {"Legislators": ("Offices (JSON)", "Email")}        # members' phone numbers and addresses: the heading stays, the cells are emptied
STAYS = re.compile(r"^(?:C7_1a_\w+|NY \S+ .+|Sheet1)$")          # an old internal test, a state with no site, and the workbook's empty first tab
STAMP = re.compile(r"^(?:|verified:\d{5}|ADJOURNED|ACTIVE|ONLINE|\d{0,5}|[0-9a-f]{64}|\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ)$")   # what our own jobs stamp beside the columns
LOOK = {"email": re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"), "phone": re.compile(r"(?<![\d.])(?:\+?1[ .-]?)?(?:\(\d{3}\) ?|\d{3}[ .-])\d{3}[ .-]\d{4}(?!\d)")}
# fingerprint of the found text: why it may stay. Read 2026-12-30: contact lines the state itself printed in its public meeting notices
ALLOWED: Dict[str, str] = {
    "78e32ccff05a": "an organization's address in one 2025 Virginia meeting notice", "35c5dfb4c450": "its phone number, in the same notice",
    "fc50386d28c8": "a Virginia Senate office address, in one meeting notice of 2025 and one of 2026"}


class Private(RuntimeError):
    """Something that isn't on the list, or looks private. Nothing may leave."""


def _print(text: str) -> str:
    return hashlib.sha256(text.strip().lower().encode("utf-8")).hexdigest()[:12]


def shape(cell: Any) -> str:
    """What a cell looks like without saying it: letters as a, digits as 0."""
    return repr(re.sub(r"[A-Za-z]", "a", re.sub(r"\d", "0", str(cell)))[:60])


def kind(name: str) -> str:
    """Which list of columns a saved tab must have; '' for the tabs that stay in Google; an unknown one is refused."""
    if STAYS.match(name):
        return ""
    if re.match(r"^Session_\d{5}(?:_\d{8})?$", name):
        return "Sheet1"
    m = S.COPY.match(name)
    if m and m["tab"] in SHAPES:
        return m["tab"]
    raise Private(f"'{name}' is a kind of tab nobody has put on the list")


def listed(name: str, tab: str, grid: Grid) -> Grid:
    """The tab as it may leave, or a refusal."""
    head = grid[0] if grid else []
    cols = next((c for c in SHAPES[tab] if head[:len(c)] == c and all(C._own_note(x) or STAMP.match(str(x)) for x in head[len(c):])), None)
    if cols is None:
        raise Private(f"'{name}' does not have exactly the columns on the list")
    beyond = [f"row {i}, column {j}: {shape(c)}" for i, r in enumerate(grid[1:], 2) for j, c in enumerate(r[len(cols):], len(cols) + 1) if not STAMP.match(str(c))]
    if beyond:
        raise Private(f"'{name}' has {len(beyond)} cell(s) beyond its columns: {'; '.join(beyond[:12])}")
    out = {cols.index(c) for c in LEFT_OUT.get(tab, ())}
    return C.tidy([grid[0]] + [["" if i in out else c for i, c in enumerate(r)] for r in grid[1:]])


def pack(tabs: Dict[str, Grid]) -> bytes:
    """The one file: every listed tab, each with the fingerprint of its own cells. The same tabs always give the same bytes."""
    body = {}
    for name in sorted(tabs):
        tab = kind(name)
        if tab:
            grid = listed(name, tab, tabs[name])
            body[name] = {"cells": S.exactly(grid), "left_out": list(LEFT_OUT.get(tab, ())), "grid": grid}
    if not body:
        raise Private("there is nothing to pack")
    return gzip.compress(json.dumps({"tabs": body}, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), 9, mtime=0)


def checksum(blob: bytes) -> str:
    return hashlib.sha256(blob).hexdigest()


def unpack(blob: bytes, want: str) -> Dict[str, Dict[str, Any]]:
    """The tabs of a pack, after its checksum and every tab's own fingerprint agree."""
    if checksum(blob) != want:
        raise C.NotSaved("the pack is not the one its checksum was made for")
    tabs = json.loads(gzip.decompress(blob))["tabs"]
    bad = [n for n, t in tabs.items() if S.exactly(t["grid"]) != t["cells"]]
    if bad:
        raise C.NotSaved(f"{len(bad)} tab(s) of the pack don't hold what they should: {', '.join(bad)}")
    return tabs


def search(blob: bytes) -> List[str]:
    """Where the pack holds something that looks private; the thing itself is never shown."""
    found = []
    for name, tab in json.loads(gzip.decompress(blob))["tabs"].items():
        for r, row in enumerate(tab["grid"], 1):
            for c, cell in enumerate(row, 1):
                text = str(cell)
                for what, pattern in LOOK.items():
                    for m in pattern.finditer(text):
                        if _print(m[0]) not in ALLOWED:
                            found.append(f"'{name}' row {r}, column {c}: {what} {_print(m[0])}")
                if len(text) > 15:
                    found += [f"'{name}' row {r}, column {c}: {hit[1]}" for hit in secret_scan.scan_bytes(text.encode("utf-8"))]
    return found


def ready(tabs: Dict[str, Grid]) -> Tuple[bytes, str]:
    """(the pack, its checksum), only when the search finds nothing."""
    blob = pack(tabs)
    found = search(blob)
    if found:
        raise Private(f"{len(found)} thing(s) that look private: " + "; ".join(found[:20]))
    return blob, checksum(blob)


def restore(archive, blob: bytes, want: str, name: str) -> str:
    """Put the archive tab `name` back from a pack alone, and prove it."""
    tabs = unpack(blob, want)
    if name not in tabs:
        raise C.NotSaved(f"the pack has no '{name}'")
    t = tabs[name]
    if not t["left_out"] and S.sound(name, t["grid"]):
        raise C.NotSaved(f"'{name}' in the pack {S.sound(name, t['grid'])}")
    C._put(archive, {w.title: w for w in archive.worksheets()}, name, t["grid"])
    return f"{len(t['grid']):,} rows" + (f", without {' and '.join(t['left_out'])}" if t["left_out"] else "")


def practice(archive) -> int:
    import practice as P
    grids = {w.title: C.read(w) for w in archive.worksheets()}
    try:
        blob, want = ready(grids)
    except Private as e:
        print(f"::error::[CRITICAL/DATA_ANOMALY] [outside_copy] {e}")
        return 1
    tabs, failed = unpack(blob, want), 0
    empty = P.Book({})                    # everything in Google is gone
    for name, t in tabs.items():
        said = restore(empty, blob, want, name)
        back, was = C.read(empty.worksheet(name)), grids[name]
        gone = {was[0].index(c) for c in t["left_out"]}
        same = back == C.tidy([was[0]] + [["" if i in gone else c for i, c in enumerate(r)] for r in was[1:]])
        failed += not same
        print(f"{'back' if same else 'NOT THE SAME'}: {name}: {said}")
    print(f"{len(tabs) - failed} of {len(tabs)} tabs came back from the pack alone; {len(blob) / 1e6:.1f} MB, checksum {want}. Stayed out: "
          + ", ".join(sorted(set(grids) - set(tabs))) + ". Nothing was uploaded")
    return 1 if failed else 0


if __name__ == "__main__":
    if sys.argv[1:] != ["practice"]:
        raise SystemExit("::error::the only mode is practice: where the copy goes is not decided")
    sys.exit(practice(S._connect(False, False)[0].open_by_key(C.ARCHIVE_ID)))
