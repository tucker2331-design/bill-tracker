"""Pennsylvania's `Member_Votes` tab: every committee and floor roll call of this session, with who voted which way.

One row per roll call and bill. Collected by pa_member_votes.py; the 2027 member calls read it. The sources, and why there
are two, are in legislators/pa_votes_feed.py.

WHO A VOTER IS (one rule for everybody, nobody named here):
  1. Open States' person id -> that person's PA member id (their own palegis.us link, states/members.pa_keys).
  2. No id on the vote: the one person whose name in Open States' directory is the printed name and who held a seat in
     that chamber on that day. If PA's own members feed lists that member id, it must be the same person.
     When somebody changes chamber, Open States can drop their old seat (seen Dec 2026: a representative sworn in as a
     senator). So when the directory has only one person of that name, and no seat of theirs in that chamber on
     record, their official PA member page for that chamber counts as the seat ("former_page").
  3. Neither: the vote is KEPT under the printed name, counted, and the run fails its last step so Slack hears of it.
  A member already recorded on that roll call is never matched twice.

IS A COMMITTEE VOTE RIGHT? PA publishes no committee votes in bulk, so each one is held against PA's Bill History export:
  same_day   the export moved that bill out of a committee of that chamber on the day of the vote
  other_day  that committee had the bill and it moved on another day
  had_bill   that committee had the bill; no move recorded yet
  no_trace   the export never put the bill in that committee: suspect, counted
Measured on 2025-26 (3,863 committee votes): 3,860 had an official trace, 3,684 (95%) on the same day. HOW FAR THIS GOES: it shows
the vote happened, in that room, on that bill. It cannot show that one member's yes was not a no. For that we have only
that the names add up to the totals, and that the same reader gets PA's floor totals right every time.
"""
from __future__ import annotations

import collections
import datetime
import json
import re
from typing import Callable, Dict, Iterable, List, Optional, Tuple

from states import members as M
from states.pa_roster import committee_key

TAB = "Member_Votes"
HEADER = ["Session", "Roll Call", "Bill", "Date", "Where", "Motion", "Yes", "No", "Votes (JSON)", "Unmatched (JSON)", "Check"]
STATE_CELL = "M1"                       # clear of the eleven columns; what the next run starts from, and the counts
OVERLAP_DAYS = 2                        # asked again each run: the reader may stamp a bill before its vote is in
REPAIRS_A_RUN = 15                      # bills asked for by number because PA lists a vote we lack
LATE_DAYS, GIVE_UP_DAYS = 3, 14         # a missing vote is asked for again between these ages
SIDE = {"yes": "Y", "no": "N"}
_PAGE = re.compile(r"palegis\.us/(house|senate)/members/bio/(\d+)")
_ROOM = re.compile(r"^Committee vote \(([^)]+)\)")     # the room's name as Open States prints it; checked against the export
# Alarm limits, each beside what it was measured at (2025-26 unless said).
MAX_NO_TRACE = 0.02                     # 3 of 3,863 committee votes
MAX_REPORTS_WITHOUT_VOTE = 0.20         # 207 of 3,245 (6%); 2023-24, bills only: 187 of 2,711 (7%)
MIN_REPORTS = 100
Official = Dict[str, List[Tuple[str, str, str, str]]]  # bill -> [(date, "H"/"S", class of the action, committee key)]


def fold(name: str) -> str:
    import unicodedata
    t = "".join(c for c in unicodedata.normalize("NFKD", name or "") if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^A-Z ]", " ", t.upper()).split())


class Voters:
    """Printed voter -> PA member id. `feed`: member id -> (chamber "H"/"S", name) from PA's own session/members feed."""

    def __init__(self, people: Iterable[M.Person], feed: Dict[str, Tuple[str, str]]):
        people = list(people)
        self.feed = feed
        self.by_ocd = {p.ocd_id: next(iter(p.keys)) for p in people if len(p.keys) == 1}
        self.by_name: Dict[str, List[M.Person]] = collections.defaultdict(list)
        for p in people:
            self.by_name[fold(p.name)].append(p)

    def find(self, ocd_id: str, printed: str, chamber: str, day: str) -> Tuple[str, str]:
        """(member id, how) — how is "id", "name", "former_page" or, when there is no id, why not."""
        if ocd_id in self.by_ocd:
            return self.by_ocd[ocd_id], "id"
        body = {"H": "House", "S": "Senate"}[chamber]
        hits = [p for p in self.by_name.get(fold(printed), []) if any(
            c == body and (s or "0000") <= day <= (e or "9999") for c, _d, s, e in p.roles)]
        how, named = "name", self.by_name.get(fold(printed), [])
        if not hits and len(named) == 1 and not any(c == body for c, _d, _s, _e in named[0].roles):
            page = {(c, i) for c, i in _PAGE.findall(" ".join(named[0].links))}
            if (body.lower(), self.by_ocd.get(named[0].ocd_id)) in page:
                hits, how = named, "former_page"
        if len(hits) != 1:
            return "", "not_in_directory" if not hits else "two_people"
        mid = self.by_ocd.get(hits[0].ocd_id, "")
        if not mid:
            return "", "no_member_id"
        there = self.feed.get(mid)                 # PA lists only who serves now, in the chamber they serve in now
        if there and M.surname(there[1]) not in hits[0].surnames:
            return "", "not_confirmed_by_pa"
        return mid, how


def official_moves(action_parts: Dict[str, List[dict]], histories: Dict[str, List[dict]], verb_class: Dict[str, str]) -> Official:
    """PA's export, as the intake already parsed it, in the shape the committee check reads."""
    out: Official = {}
    for bill, parts in action_parts.items():
        out[bill] = [(h["date"], p["where"], verb_class.get(p["verb"], ""), committee_key("", p["committee"]))
                     for p, h in zip(parts, histories.get(bill, [])) if h["date"]]
    return out


def room_of(motion: str) -> str:
    m = _ROOM.match(motion or "")
    return committee_key("", m[1]) if m else ""


def committee_check(bill: str, day: str, chamber: str, motion: str, official: Official) -> str:
    moves = [a for a in official.get(bill, []) if a[1] == chamber]
    if any(a[0] == day and a[2] in ("reported", "referral") for a in moves):
        return "same_day"
    room = [a for a in moves if a[3] == room_of(motion) and a[3]]
    return "other_day" if any(a[2] == "reported" for a in room) else "had_bill" if room else "no_trace"


def row_of(session: str, key: tuple, bill: str, roll: dict, voters: Voters, official: Official, n: collections.Counter) -> List:
    """One roll call -> one row. Every ballot lands in Votes or Unmatched; none is dropped."""
    kind, chamber = key[0], key[1]
    votes: Dict[str, str] = {}
    lost = []
    day = roll["date"][:10]
    for ocd, printed, option in roll["ballots"]:
        side = SIDE.get(option, "O")               # O: absent, not voting, on leave
        mid, how = voters.find(ocd, printed, chamber, day)
        if mid and mid in votes:
            mid, how = "", "voted_twice"
        n["voters_" + how] += 1
        if mid:
            votes[mid] = side
        else:
            lost.append([printed, side, how])
    check = "" if kind == "floor" else committee_check(bill, day, chamber, roll["motion"], official)
    if not roll["whole"]:
        check = "names_do_not_add_up"
    return [session, "-".join((kind[0].upper(),) + key[1:]), bill, day, f"{chamber} {room_of(roll['motion'])}" if kind == "committee" else chamber,
            roll["motion"], roll["yes"], roll["no"], json.dumps(votes, separators=(",", ":")),
            json.dumps(lost, separators=(",", ":"), ensure_ascii=False), check]


def merge(old: List[List], new: List[List]) -> List[List]:
    """The newest reading of each roll call, rows already on the tab in their old place. A roll call Open States stops
    listing stays: it happened. An earlier session's rows stay too: the model learns from them."""
    by = {tuple(r[:3]): r for r in old}
    by.update({tuple(r[:3]): r for r in sorted(new, key=lambda r: (r[3], r[1], r[2]))})
    return list(by.values())


def changes(before: List[List], after: List[List]) -> List[dict]:
    """The one write: the rows that changed, in place, and the new ones below them. Row 1 is the header."""
    width = chr(64 + len(HEADER))
    text = [[str(c) for c in r] for r in before]
    out = [{"range": f"A{i + 2}:{width}{i + 2}", "values": [r]} for i, r in enumerate(after[:len(before)])
           if [str(c) for c in r] != text[i]]
    if len(after) > len(before):
        out.append({"range": f"A{len(before) + 2}:{width}{len(after) + 1}", "values": after[len(before):]})
    return out


def recheck(rows: List[List], official: Official) -> None:
    """The export catches up after a vote: judge again every committee vote it had not confirmed yet. In place."""
    for r in rows:
        if r[10] in ("had_bill", "no_trace", "other_day"):
            r[10] = committee_check(r[2], r[3], r[1][2], r[5], official)


def reports_without_vote(rows: List[List], official: Official, before: str) -> Tuple[int, List[Tuple[str, str]]]:
    """(committee reports PA lists up to `before`, [(bill, day)] of those with no committee vote within 3 days)."""
    have = collections.defaultdict(list)
    for r in rows:
        if r[1][0] == "C":
            have[r[2], r[1][2]].append(datetime.date.fromisoformat(r[3]))
    total, miss = 0, []
    for bill, moves in official.items():
        for day, ch, cls, _room in moves:
            if cls != "reported" or day > before:
                continue
            total += 1
            d = datetime.date.fromisoformat(day)
            if not any(abs((x - d).days) <= 3 for x in have[bill, ch]):
                miss.append((bill, day))
    return total, miss


def floor_gaps(rows: List[List], official_floor: Dict[tuple, dict], bill_of: Callable[[str], Optional[str]]) -> dict:
    """The stored floor votes against PA's own feed (pa_votes_feed.official_floor)."""
    ours = {tuple(r[1].split("-")[1:3]): (int(r[6]), int(r[7])) for r in rows if r[1][0] == "F"}
    on_a_bill = {k: b for k, o in official_floor.items() if (b := bill_of(o["title"]))}
    return {"official": len(on_a_bill), "matched": sum(k in ours for k in on_a_bill),
            "different": sorted(k for k in on_a_bill if k in ours and official_floor[k]["tally"] != ours[k]),
            "missing": sorted((k, b, official_floor[k]["when"]) for k, b in on_a_bill.items() if k not in ours)}


def alarms(s: dict) -> List[str]:
    """Why a person should look. The rows are written first: a vote is never held back for a name."""
    bad = []
    if s["ballots_unmatched"]:
        bad.append(f"DATA_ANOMALY: {s['ballots_unmatched']} votes by {len(s['unmatched_names'])} member(s) match nobody in the "
                   f"directory; kept under the printed name")
    if s["floor_different"]:
        bad.append(f"DATA_ANOMALY: {s['floor_different']} floor vote(s) differ from Pennsylvania's own totals")
    if s["floor_missing_late"]:
        bad.append(f"TIMING_LAG: {s['floor_missing_late']} floor vote(s) Pennsylvania lists are still missing after {LATE_DAYS} days")
    if s["committee_votes"] >= MIN_REPORTS and s["committee_no_trace"] > MAX_NO_TRACE * s["committee_votes"]:
        bad.append(f"DATA_ANOMALY: {s['committee_no_trace']} of {s['committee_votes']} committee votes have no official trace")
    if s["reports"] >= MIN_REPORTS and s["reports_without_vote"] > MAX_REPORTS_WITHOUT_VOTE * s["reports"]:
        bad.append(f"TIMING_LAG: {s['reports_without_vote']} of {s['reports']} committee reports have no recorded vote")
    if s["names_do_not_add_up"]:
        bad.append(f"DATA_ANOMALY: on {s['names_do_not_add_up']} roll call(s) the names do not add up to the totals")
    if s["no_pa_link"]:
        bad.append(f"DATA_ANOMALY: {s['no_pa_link']} vote(s) carry no Pennsylvania link, so they could not be filed")
    return bad


def summary(rows: List[List], official: Official, floor: dict, no_pa_link: int, today: datetime.date) -> dict:
    late = (today - datetime.timedelta(days=LATE_DAYS)).isoformat()
    checks = collections.Counter(r[10] for r in rows if r[1][0] == "C")
    lost = collections.Counter(x[0] for r in rows for x in json.loads(r[9]))
    total, miss = reports_without_vote(rows, official, late)
    from email.utils import parsedate_to_datetime

    def old(when):
        return parsedate_to_datetime(when).date().isoformat() <= late
    return {"roll_calls": len(rows), "floor_votes": sum(r[1][0] == "F" for r in rows), "committee_votes": sum(checks.values()),
            "committee_same_day": checks["same_day"], "committee_other_day": checks["other_day"],
            "committee_had_bill": checks["had_bill"], "committee_no_trace": checks["no_trace"],
            "names_do_not_add_up": sum(r[10] == "names_do_not_add_up" for r in rows), "no_pa_link": no_pa_link,
            "ballots": sum(len(json.loads(r[8])) for r in rows) + sum(lost.values()), "ballots_unmatched": sum(lost.values()),
            "unmatched_names": dict(lost.most_common(10)), "floor_official": floor["official"], "floor_matched": floor["matched"],
            "floor_different": len(floor["different"]), "floor_missing": len(floor["missing"]),
            "floor_missing_late": sum(old(w) for _k, _b, w in floor["missing"]), "reports": total, "reports_without_vote": len(miss),
            "last_vote": max((r[3] for r in rows), default="")}
