"""Pennsylvania's Member_Stats tab: every member's legislator-page numbers, one row per member, rebuilt each day by
"PA · Legislators · Update" (pa_legislators.py). Same tab, same row format and same definitions as Virginia's
(legislators/member_stats.py, legislators/portfolio.py); the site assembles each page at view time.

SOURCES, bulk files only (owner rule for PA: never a per-bill page):
  * bills, sponsors, party: PA's Bill History export for each session read (palegis.us, the file the bill job reads),
    parsed and linked by the bill job's own code (legislators/pa_history.session).
  * floor votes: Open States' per-session CSV (CC0), floor roll calls only (pa_history.rollcalls).
  * who sat where: Open States people (the checkout the PA bill job uses); today's names come from the Legislators tab.

PENNSYLVANIA RULES (isolated here, Standard #6): a regular session is two years and starts in an odd year (code
"YYYY_0"); the page shows SHOWN_TERMS sessions ending with the current one (the approved page shows two); the
BENCHMARK_TERMS before them only feed "usual for bills like theirs" and are never shown.

VOTES need a file per session, and Open States' file names carry an id we cannot derive (the list of files is behind a
sign-in; links supplied by the owner 2026-11-18). OPENSTATES_FILES is therefore static config with a runtime check: a
shown session with no file, or one whose voters cannot be identified (pa_history.MAX_VOTER_ID_MISSING), gets no vote
row, and the job publishes why (`member_stats_votes`). The 2027–28 file does not exist until that session has votes.

FAILS LOUD, NEVER PARTIAL. A session that cannot be read whole raises; the tab is kept and the run fails (Slack).
"""
from __future__ import annotations

import datetime
from typing import Callable, Dict, List, Tuple

from . import member_stats as MS
from . import pa_history as PH

SHOWN_TERMS = 2
# Earlier sessions read only for the benchmark. Two, because the seat link degrades further back (measured 2026-12-20,
# sponsor rows without a member id: 2021_0 0.7%, 2019_0 0.8%, 2017_0 3.2% — 1,939 "ambiguous", two people of one
# surname on a seat), and a benchmark keyed on party standing needs the sponsor's party.
BENCHMARK_TERMS = 2
# typed-in session: Open States puts an id in each link that we cannot derive. A session with no link shows no votes and says so.
OPENSTATES_FILES = {
    "2023_0": "https://data.openstates.org/csv/latest/PA_2023-2024_csv_3JyWQ6VzjiKwGqHXux6EyY.zip",
    "2025_0": "https://data.openstates.org/csv/latest/PA_2025-2026_csv_1NfvBd9nhhuuKYmA37pIc7.zip",
}
# Share of a read session's sponsor rows that may stay unlinked before the run stops. Measured 2026-12-20: 2025_0 103 of
# 71,213 (0.1%), 2023_0 135 of 65,091 (0.2%), 2021_0 439 of 62,975 (0.7%), 2019_0 762 of 99,771 (0.8%). A broken people
# checkout or a changed seat format shows up as most rows.
MAX_UNLINKED = 0.02


def codes(active: str) -> Tuple[List[str], List[str]]:
    """(shown, benchmark) session codes, oldest first, for the current regular session `active` ("2025_0")."""
    y = int(active[:4])
    shown = [f"{y - 2 * i}_0" for i in range(SHOWN_TERMS - 1, -1, -1)]
    first = y - 2 * (SHOWN_TERMS - 1)
    bench = [f"{first - 2 * i}_0" for i in range(BENCHMARK_TERMS, 0, -1)]
    return shown, bench


def read_session(code: str, export_bytes: bytes, people, open_: bool, stats: dict, today: datetime.date) -> dict:
    from states import pa_adapter as A
    st: dict = {}
    s = PH.session(code, A.read_export(export_bytes), people, open_, st, today)
    links = st["sponsor_links"]
    unlinked = links["members_sponsor_seats"] - links["members_linked"]
    if unlinked > MAX_UNLINKED * links["members_sponsor_seats"]:
        raise RuntimeError(f"DATA_ANOMALY {code}: {unlinked} of {links['members_sponsor_seats']} sponsor rows have no "
                           f"member id ({links['members_unlinked_by_reason']})")
    stats[code] = st
    return s


def gather(get_export: Callable[[str], bytes], get_votes: Callable[[str], bytes], active: str, people,
           today: datetime.date) -> Tuple[List[dict], List[dict], List[dict], dict]:
    """(shown, benchmark, vote sessions, stats). `get_export(code)` and `get_votes(url)` return a file's bytes and
    raise on any miss."""
    shown_codes, bench_codes = codes(active)
    stats: dict = {"sessions": {}, "votes": {}}
    shown = [read_session(c, get_export(c), people, c == active, stats["sessions"], today) for c in shown_codes]
    bench = [read_session(c, get_export(c), people, False, stats["sessions"], today) for c in bench_codes]
    member_of = PH.member_of(people)
    voted = []
    for s in shown:
        url = OPENSTATES_FILES.get(s["code"])
        if not url:
            stats["votes"][s["code"]] = "no Open States file configured for this session: no vote row"
            continue
        vs: dict = {}
        s["rollcalls"] = PH.rollcalls(get_votes(url), member_of, vs)
        if PH.votes_complete(vs):
            voted.append(s)
            stats["votes"][s["code"]] = {"status": "shown", **vs}
        else:
            s["rollcalls"] = []
            stats["votes"][s["code"]] = {"status": "withheld: too many voters without a member id", **vs}
    return shown, bench, voted, stats


def build(legislators: List[list], shown: List[dict], bench: List[dict], voted: List[dict], now_utc: str
          ) -> Tuple[List[list], dict]:
    """The tab: header + one row per member on the Legislators tab. Pure."""
    by_id, order = MS.legislator_rows(legislators)
    names: Dict[str, str] = {}
    for s in bench + shown:
        names.update(s.get("names", {}))
    names.update({m: r["Name"].strip() for m, r in by_id.items() if r["Name"].strip()})
    grid, stats = MS.grid(order, shown, voted, names, now_utc, benchmark=bench, words=page_words(shown, bench, voted))
    stats.update({"member_stats_term": shown[-1]["label"] if shown else "",
                  "member_stats_sessions": [s["code"] for s in shown],
                  "member_stats_benchmark": [s["code"] for s in bench],
                  "member_stats_vote_sessions": [s["code"] for s in voted]})
    return grid, stats


def page_words(shown: List[dict], bench: List[dict], voted: List[dict]) -> Dict[str, str]:
    """The page words that name years, from the sessions actually read, so a new session rolls them over with no edit
    (web/src/states/pa.ts holds the same words for today's sessions as the fallback). Pure."""
    if not shown:
        return {}
    first, last = int(shown[0]["code"][:4]), int(shown[-1]["code"][:4]) + 1
    since = int((bench or shown)[0]["code"][:4])
    votes = ", ".join(s["label"] for s in voted) or "none complete"
    return {
        "data_start": str(first),
        "span": f"{first}–{str(last)[2:]}",
        "votes_source": f"Open States roll calls ({votes})",
        "carry_info": ("Usual for bills like theirs: how many would have got out of committee if their bills did as "
                       f"well as earlier bills (from {since} on) sent to the same committees by members of the same "
                       "party standing. Bill names: the titles PA publishes."),
    }
