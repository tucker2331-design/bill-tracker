"""Virginia's Member_Stats tab: every member's legislator-page numbers, one row per member, rebuilt each day by
"VA · Legislators · Update" (va_legislators.py) after the Legislators and Committee_Roster tabs.

Owner, 2026-12-19: "legislators and reps come and go the info fills into automatically ... we shouldnt have to store a
bunch of individual files for each". So nothing is stored per member: this job reads LIS and the shared tabs, writes
one tab, and the site assembles each page at view time from that tab, the Legislators and Committee_Roster tabs and
the per-district census files (web/src/data/legislator_assemble.ts). A new member's page appears on the next run.

SOURCES, each read every run (closed sessions still move: LIS re-issued 20261's Sponsors.csv after September with a
co-patron added to HB 26, measured 2026-12-20):
  * closed sessions (the regular sessions LIS has authorized that came before the active one): BILLS.CSV,
    Sponsors.csv, HISTORY.CSV, VOTE.CSV, Members.csv from LIS's bulk files (legislators/va_history.closed_session),
    party per member from LIS's member list for THAT session (PartyCode), committee names from LIS's committee list
    for that session. Pre-2025 sessions are never asked for (lis_authorization: legacylis CSV only).
  * the session under way: the Bill_Tracker tab (LIS's bulk HISTORY.CSV for 20271 stopped updating 2026-07-30),
    party and chamber from today's Legislators tab.

VIRGINIA RULE (isolated here, Standard #6): a House term is two years starting in an even year (elected the November
before), so an odd-year session joins the even-year session before it as one row ("2026–27"); a bill continued from
the first year keeps its number (va_history.biennium).

FAILS LOUD, NEVER PARTIAL. Any closed session that cannot be read whole raises, the tab is kept, and the run fails
(Slack): a member's page built from part of the record would undercount without saying so.

Cell size: Google Sheets holds 50,000 characters a cell; a member's JSON is split across "Stats 1..n" cells at
CELL_CHARS and joined by the site.
"""
from __future__ import annotations

import datetime
import json
from typing import Callable, Dict, List, Optional, Tuple

from . import portfolio as P
from . import va_history as VH

TAB = "Member_Stats"
CELL_CHARS = 45000
FILES = ("BILLS.CSV", "Sponsors.csv", "HISTORY.CSV", "VOTE.CSV", "Members.csv")
BLOB = "https://lis.blob.core.windows.net/lisfiles/{code}/{file}"
# Share of a closed session's sponsors with no party before the run stops. A few are routine: members who prefiled and
# left before the session (measured 2026-12-20 on 20251: 4 of 142 sponsors were not in that session's member file,
# e.g. John McGuire and Suhas Subramanyam, who left for Congress in January 2025). Their bills count in the "party
# unknown" group, published as sponsors_without_party. A broken party source shows up as most sponsors, not a few.
MAX_PARTY_MISSING = 0.10


def term_label(year: int) -> str:
    """Virginia House term of a session year: 2026 and 2027 -> "2026–27"."""
    start = year if year % 2 == 0 else year - 1
    return f"{start}–{str(start + 1)[2:]}"


def closed_codes(active: str, authorized) -> List[str]:
    """The regular sessions (code ending 1) LIS has authorized that started before the active one, oldest first."""
    return sorted(c for c in authorized if c.endswith("1") and c < active)


def read_closed(code: str, get_text: Callable[[str], str], committees: List[dict], members: Dict[str, dict],
                stats: dict) -> dict:
    """One closed session, whole. `get_text(file)` returns a bulk file's text (raises on any miss); `committees` and
    `members` are LIS's lists for this session (tools/roster/roster.py)."""
    from states.va_roster import committee_key
    if not members:
        raise RuntimeError(f"API_FAILURE {code}: LIS's member list came back empty; no party to compare with")
    if not committees:
        raise RuntimeError(f"API_FAILURE {code}: LIS's committee list came back empty")
    names = {c["number"]: committee_key(c["chamber"], c["name"]) for c in committees
             if c.get("parent_id") is None and c.get("number")}
    party = {k: m["party"] for k, m in members.items() if m.get("party")}
    texts = {f: get_text(f) for f in FILES}
    s_stats: dict = {}
    s = VH.closed_session(code, code[:4], texts.__getitem__, names, party, s_stats)
    s["names"] = {r["MBR_MBRNO"]: " ".join(r["MBR_NAME"].split())          # departed co-signers' names
                  for r in VH._rows(texts["Members.csv"]) if r.get("MBR_MBRNO")}
    sponsors = {b["sponsor"] for b in s["bills"] if b["sponsor"]}
    no_party = sorted(m for m in sponsors if not party.get(m))
    if sponsors and len(no_party) / len(sponsors) > MAX_PARTY_MISSING:
        raise RuntimeError(f"DATA_ANOMALY {code}: LIS gives no party for {len(no_party)} of {len(sponsors)} sponsors "
                           f"(e.g. {no_party[:5]}); party comparisons would be wrong")
    seats = {ch: {} for ch in ("H", "S")}
    for m, ch in s["chamber_of"].items():
        if ch in seats and party.get(m):
            seats[ch][party[m]] = seats[ch].get(party[m], 0) + 1
    stats[code] = {"bills": len(s["bills"]), "floor_rollcalls": len(s["rollcalls"]), "members_by_party": seats,
                   "sponsors_without_party": len(no_party),
                   **{k: (sorted(v) if isinstance(v, set) else v) for k, v in s_stats.items()}}
    return s


def _grid_rows(legislators: List[list]) -> Tuple[Dict[str, dict], List[str]]:
    head = legislators[0]
    need = ["Member ID", "Name", "Chamber", "District", "Party"]
    missing = [n for n in need if n not in head]
    if missing:
        raise RuntimeError(f"Legislators tab has no {missing} column")
    rows = [dict(zip(head, r)) for r in legislators[1:] if r and r[0].strip()]
    return {r["Member ID"].strip(): r for r in rows}, [r["Member ID"].strip() for r in rows]


def build(bill_values: List[list], legislators: List[list], closed: List[dict], active: str, now_utc: str,
          chambers: Dict[str, str]) -> Tuple[List[list], dict]:
    """The tab: header + one row per member on the Legislators tab. Pure: every input is passed in."""
    by_id, order = _grid_rows(legislators)
    word = {v: k for k, v in chambers.items()}                       # "House" -> "H"
    party_now = {m: r["Party"].strip() for m, r in by_id.items() if r["Party"].strip()}
    chamber_now = {m: word[r["Chamber"].strip()] for m, r in by_id.items() if r["Chamber"].strip() in word}
    year = int(active[:4])
    label = term_label(year)
    chamber_of = {**(closed[-1]["chamber_of"] if closed else {}), **chamber_now}
    open_s = VH.open_session(active, str(year), bill_values, party_now, chamber_of, chambers)
    first_year = [s for s in closed if term_label(int(s["code"][:4])) == label]
    earlier = [s for s in closed if term_label(int(s["code"][:4])) != label]
    term = VH.biennium(label, first_year[-1], open_s) if first_year else {**open_s, "label": label}
    sessions = earlier + [term]                                       # carry / ties / first session
    rates = P.expected_rates(sessions)
    names: Dict[str, str] = {}
    for s in closed:
        names.update(s.get("names", {}))
    names.update({m: r["Name"].strip() for m, r in by_id.items() if r["Name"].strip()})
    rows, sizes, empty = [], [], 0
    for m in order:
        carry = P.carry(m, sessions, rates)
        t = P.ties(m, sessions, names)
        body = {"id": m, "first_session": P.first_session(m, sessions), "carry": carry,
                "votes": P.votes(m, closed), "work": t["work"], "ties": t["legislator"],
                "bills": P.bill_rows(m, sessions, [c["session"] for c in carry])}
        if not carry and not body["votes"] and not body["bills"]:
            empty += 1
        text = json.dumps(body, ensure_ascii=False, separators=(",", ":"))
        sizes.append(len(text))
        rows.append([m, now_utc] + [text[i:i + CELL_CHARS] for i in range(0, len(text), CELL_CHARS)])
    width = max([len(r) for r in rows] + [3])
    head = ["Member ID", "Data As Of (UTC)"] + [f"Stats {i}" for i in range(1, width - 1)]
    stats = {"member_stats_rows": len(rows), "member_stats_empty": empty, "member_stats_largest_chars": max(sizes or [0]),
             "member_stats_term": label, "member_stats_sessions": [s["code"] for s in sessions],
             "member_stats_open_bills": len(open_s["bills"])}
    return [head] + [r + [""] * (width - len(r)) for r in rows], stats


def gather(http, active: str, authorized, headers: Optional[dict] = None, blob_get=None) -> Tuple[List[dict], dict]:
    """Every closed session, read whole from LIS (one member list, one committee list, five bulk files each).
    `http` = the guarded LIS API session (states/va_lis); `blob_get` = a plain GET for the bulk files."""
    if blob_get is None:
        import requests
        blob_get = requests.get
    import os
    import sys
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools", "roster"))
    import roster as lis_roster
    from lis_authorization import assert_lis_authorized
    stats: dict = {}
    closed = []
    for code in closed_codes(active, authorized):
        assert_lis_authorized(code)                                   # before any request for it

        def get_text(f, code=code):
            # the bulk files are plain public files: no API key (calendar_worker.safe_fetch_csv); a short body is a
            # cut-off download, never a smaller session
            r = blob_get(BLOB.format(code=code, file=f), timeout=90)
            if getattr(r, "status_code", 0) != 200:
                raise RuntimeError(f"API_FAILURE {code}/{f}: LIS answered {getattr(r, 'status_code', '?')}")
            declared = r.headers.get("Content-Length")
            if declared is not None and declared.isdigit() and len(r.content) < int(declared):   # gzip may unpack larger
                raise RuntimeError(f"API_FAILURE {code}/{f}: {len(r.content)} of {declared} bytes arrived")
            return r.content.decode("latin-1")                        # LIS's bulk files (va_history._rows)
        fetcher = lis_roster.RosterFetcher(code, http.get, headers=headers)
        closed.append(read_closed(code, get_text, fetcher.committees(), fetcher.members(), stats))
        stats[code]["requests"] = fetcher.requests_made + len(FILES)
    return closed, stats


def now_utc() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
