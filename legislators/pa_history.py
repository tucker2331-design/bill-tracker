"""Pennsylvania's sessions in the shapes legislators/portfolio.py reads (its module docstring defines them).

BILLS — PA's own Bill History export (palegis.us bulk file, one per two-year session), parsed by the bill job's own
intake (states/pa_adapter.build_records) and linked to PA member ids by the bill job's own seat linker
(states/members.Directory over that session's dates). Nothing here re-reads the XML a second way.
  * cmte: the first "Referred to" in the bill's own chamber (the verb is the export's <verb> element, classified by
    the adapter's fixed VERB_CLASS table; the committee is its <committee> element) — the demo's `first_cmte`
    (tools/calibration/pa/pa_corpus.py).
  * out: a "reported" action in its own chamber after that referral (the demo's `reported1`).
  * passed: a "passed" action in its own chamber. law: the adapter's outcome "signed".
  * party: the party attribute the export prints beside each sponsor for THAT session (counted when one member is
    printed with two parties). chamber_of: the body of the seat the member was linked through.

VOTES — Open States' per-session CSV (CC0), floor roll calls only. Floor vs committee is read from PA's OWN roll-call
link on each vote (vote_sources.url), measured 2026-12-20 on 2023-24 and 2025-26:
  * floor: palegis.us /house/roll-calls/summary, /senate/roll-calls/summary, or the older
    legis.state.pa.us …/RC/Public/rc_view_action*.cfm (11 in 2023-24) — 2,111 (2023-24) and 2,004 (2025-26),
    all but one with at least half the chamber voting;
  * committee: /(house|senate)/committees/roll-call-votes/… — 3,836 and 3,863, every one under half the chamber.
  The vote id cannot be used: 2023-24's votes carry none. A vote with neither link is counted, never guessed.
  Voters join by Open States person id -> PA member id (the person's own palegis.us links, states/members.pa_keys).
"""
from __future__ import annotations

import collections
import csv
import datetime
import io
import re
import urllib.parse
import zipfile
from typing import Dict, Iterable, List, Optional, Tuple

from states import members as M
from states import pa_adapter as A

BILL = re.compile(r"^(H|S)B(\d+)$")
_FLOOR = re.compile(r"^/(house|senate)/roll-calls/summary$")
_FLOOR_OLD = re.compile(r"^/CFDOCS/Legis/RC/Public/rc_view_action\d*\.cfm$", re.I)
_COMMITTEE = re.compile(r"^/(house|senate)/committees/roll-call-votes/")
_ORG = {"lower": "H", "upper": "S"}
_OPTION = {"yes": "Y", "no": "N"}
# Floor roll calls with fewer than half the chamber voting, as a share, before the run stops: measured 1 of 2,111
# (2023-24) and 0 of 2,004 (2025-26). Many more means committee votes are being read as floor votes.
MAX_FLOOR_UNDER_HALF = 0.05
# Share of a session's floor votes whose voter has no PA member id before that session's votes are withheld (the
# page shows no vote row for it, and the job publishes why). Measured 2026-12-20: 2025-26 none; 2023-24 about one in
# ten — Open States left the person id blank for 35 members there (name only). Joining by name would be text matching
# (Standard #3), and ranking members against a cohort missing 35 of them would mis-rank everyone.
MAX_VOTER_ID_MISSING = 0.01


def label(code: str) -> str:
    """PA session code -> the page's term label: "2025_0" -> "2025–26"."""
    y = int(code[:4])
    return f"{y}–{str(y + 1)[2:]}"


def rollcall_kind(urls: Iterable[str]) -> Tuple[str, Optional[Tuple[str, str]]]:
    """('floor', (chamber, number)) | ('committee', None) | ('unknown', None), from PA's own roll-call link."""
    for u in urls:
        p = urllib.parse.urlparse(u)
        q = urllib.parse.parse_qs(p.query)
        m = _FLOOR.match(p.path)
        if m and q.get("rcNum"):
            return "floor", (m.group(1)[0].upper(), q["rcNum"][0])
        if _FLOOR_OLD.match(p.path) and q.get("rc_body") and q.get("rc_nbr"):
            return "floor", (q["rc_body"][0].upper(), q["rc_nbr"][0])
        if _COMMITTEE.match(p.path):
            return "committee", None
    return "unknown", None


def rollcalls(zip_bytes: bytes, member_of: Dict[str, str], stats: dict) -> List[dict]:
    """Every floor roll call in one Open States PA session file. `member_of`: Open States person id -> PA member id."""
    z = zipfile.ZipFile(io.BytesIO(zip_bytes))
    tables = {"votes": "_votes.csv", "organizations": "_organizations.csv", "sources": "_vote_sources.csv",
              "people": "_vote_people.csv"}
    names = {k: next((n for n in z.namelist() if n.endswith(suffix)), "") for k, suffix in tables.items()}
    missing = [k for k, n in names.items() if not n]
    if missing:
        raise ValueError(f"DATA_ANOMALY: Open States file has no {missing} table ({sorted(z.namelist())[:8]})")

    def rows(key):
        with z.open(names[key]) as f:
            yield from csv.DictReader(io.TextIOWrapper(f, encoding="utf-8"))
    org = {r["id"]: _ORG.get(r.get("classification", ""), "") for r in rows("organizations")}
    urls: Dict[str, List[str]] = collections.defaultdict(list)
    for r in rows("sources"):
        urls[r["vote_event_id"]].append(r.get("url", ""))
    kinds: collections.Counter = collections.Counter()
    floor: Dict[str, dict] = {}
    seen = set()
    for v in rows("votes"):
        ch = org.get(v.get("organization_id", ""), "")
        kind, key = rollcall_kind(urls.get(v["id"], []))
        if kind == "floor" and not ch:
            kind = "unknown"
        kinds[kind] += 1
        if kind != "floor":
            continue
        if key in seen:                                   # the same roll call under an old and a new link
            kinds["floor_duplicate"] += 1
            continue
        seen.add(key)
        floor[v["id"]] = {"id": f"{key[0]}{key[1]}", "chamber": ch, "votes": {}}
    no_id = total = 0
    for r in rows("people"):
        rc = floor.get(r["vote_event_id"])
        if rc is None:
            continue
        total += 1
        m = member_of.get(r.get("voter_id", ""))
        if not m:
            no_id += 1
            continue
        rc["votes"][m] = _OPTION.get(r.get("option", ""), r.get("option", "") or "other")
    out = list(floor.values())
    if not out:
        raise ValueError("DATA_ANOMALY: no floor roll calls in the Open States file (the floor/committee links changed?)")
    size = {ch: max((len(r["votes"]) for r in out if r["chamber"] == ch), default=0) for ch in ("H", "S")}
    under = sum(1 for r in out if len(r["votes"]) < size[r["chamber"]] / 2)
    if under > MAX_FLOOR_UNDER_HALF * len(out):
        raise ValueError(f"DATA_ANOMALY: {under} of {len(out)} floor roll calls have under half the chamber voting "
                         f"(committee votes read as floor?)")
    stats.update({"rollcalls_by_kind": dict(sorted(kinds.items())), "floor_rollcalls": len(out),
                  "floor_rollcalls_under_half_chamber": under, "floor_votes": total, "floor_votes_without_member_id": no_id})
    return out


def votes_complete(stats: dict) -> bool:
    """Whether a session's floor votes identify enough voters to rank anyone (MAX_VOTER_ID_MISSING)."""
    return stats["floor_votes_without_member_id"] <= MAX_VOTER_ID_MISSING * stats["floor_votes"]


def session(code: str, export_root, people: List[M.Person], open_: bool, stats: dict,
            today: datetime.date) -> dict:
    """One session's bills, sponsors and party from PA's export (the bill job's parser and linker). No roll calls:
    the caller adds them from Open States. `today` is required and is PA's local date (the caller converts from UTC):
    a naive date.today() on a UTC runner is a day ahead in the evening (gemini_review_patterns #38/#47)."""
    extras: dict = {}
    recs, comp = A.build_records(export_root, [], today, "", extras)
    if comp["records_written"] != comp["universe_declared"]:
        raise ValueError(f"DATA_ANOMALY {code}: export declares {comp['universe_declared']} documents, "
                         f"{comp['records_written']} parsed")
    start, end, _ = M.window((h["date"] for r in recs for h in (r.get("history") or []) if h.get("date")), today)
    directory = M.Directory(people, start, end)
    link = M.link_records(recs, extras.get("sponsor_seats", {}), directory)
    party: Dict[str, str] = {}
    party_conflicts = set()
    chamber_of: Dict[str, str] = {}
    bills = []
    for r in recs:
        m = BILL.match(r["bill"])
        ids = [r.get("patron_id", "")] + [c.get("member_id", "") for c in (r.get("copatrons") or [])]
        seats = extras.get("sponsor_seats", {}).get(r["bill"], [])
        parties = extras.get("sponsor_party", {}).get(r["bill"], [])
        for i, mid in enumerate(ids):
            if not mid:
                continue
            if i < len(parties) and parties[i]:
                if party.get(mid, parties[i]) != parties[i]:
                    party_conflicts.add(mid)
                party.setdefault(mid, parties[i])
            if i < len(seats) and seats[i][0]:
                chamber_of.setdefault(mid, seats[i][0][0])
        if not m:
            continue                                      # resolutions are not "bills" on this page
        origin = m.group(1)
        own = {"H": "House", "S": "Senate"}[origin]
        parts = extras.get("action_parts", {}).get(r["bill"], [])
        hist = r.get("history") or []
        first = next((i for i, p in enumerate(parts) if p["verb"] == "Referred to"
                      and A.VERB_CLASS.get(p["verb"]) == "referral" and p["chamber"] == own and p["committee"]), None)
        out = first is not None and any(A.VERB_CLASS.get(p["verb"]) == "reported" and p["chamber"] == own
                                        for p in parts[first + 1:])
        passed = any(A.VERB_CLASS.get(p["verb"]) == "passed" and p["chamber"] == own for p in parts)
        last = None
        if parts and hist:
            p, h = parts[-1], hist[-1]
            last = [h.get("date", ""), {"House": "H", "Senate": "S"}.get(p["chamber"], ""), h.get("action", ""),
                    p["committee"]]
        bills.append({"id": f"{origin}B {int(m.group(2))}", "origin": origin, "sponsor": r.get("patron_id", ""),
                      "cosponsors": [x for x in ids[1:] if x],
                      "cmte": f"{own} {parts[first]['committee']}" if first is not None else "",
                      "out": int(out), "passed": int(passed), "law": int(r.get("outcome") == "signed"),
                      "end": end_of(r.get("outcome", ""), open_), "last": last, "title": r.get("title", ""),
                      "name": None})
    names = {k: p.name for k, p in directory.by_key.items()}
    stats.update({"bills": len(bills), "documents": len(recs), "window": [start, end],
                  "sponsor_links": {k: link[k] for k in ("members_sponsor_seats", "members_linked",
                                                         "members_unlinked_by_reason")},
                  "members_with_two_parties": sorted(party_conflicts),
                  "district_attr_misspelt": extras.get("district_attr_misspelt", 0)})
    return {"code": code, "label": label(code), "open": open_, "bills": bills, "rollcalls": [],
            "party": party, "chamber_of": chamber_of, "names": names}


def end_of(outcome: str, open_: bool) -> str:
    """How a bill ended (portfolio's `end`), from the adapter's outcome. PENNSYLVANIA RULE (isolated here, Standard #6):
    a bill not enacted by the end of the two-year session dies with it; nothing carries into the next session (a
    returning idea is a new bill with a new number). So in a CLOSED session every bill that is not law and not vetoed
    reads "dead". Breaks if PA ever carries bills over. Nothing watches for that today: it would show as a closed
    session's bill with an action dated after the session ended, which no check reads yet."""
    if outcome == "signed":
        return ""
    if outcome == "vetoed":
        return "vetoed"
    return "" if open_ else "dead"


def member_of(people: Iterable[M.Person]) -> Dict[str, str]:
    """Open States person id -> PA member id, for people with exactly one PA id (the rest are counted by the caller)."""
    return {p.ocd_id: next(iter(p.keys)) for p in people if len(p.keys) == 1}
