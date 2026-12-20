"""Virginia sessions in the shape legislators/portfolio.py reads.

Two sources, one shape:
* A CLOSED session (2025, 2026): LIS's own bulk files, final once the session ends — BILLS.CSV (sponsor, passed and
  approved flags, last actions), Sponsors.csv (co-patrons), HISTORY.CSV (committee refids), VOTE.CSV (every
  member's vote on every roll call; floor roll calls are the all-digit ids, see is_floor), Members.csv (chamber). Never before 2025 (LIS
  authorization: [[knowledge/lis_api_authorization]]).
* The OPEN session: the Bill_Tracker tab the bill job writes, because LIS's bulk HISTORY.CSV for the open session is
  frozen (measured 2026-12-20: 20271 HISTORY.CSV last written 2026-07-30, holding March 2026 rows) and the bill job
  fills it from LIS's per-bill events ([[failures/assumptions_audit]] #181). Using the tab also means the page counts
  exactly the bills the rest of the site shows.

Definitions (structural only, Standard #3):
* Bills = HB and SB (resolutions are left out; the page says "bills").
* out of committee (closed session) = passed its own chamber (LIS flag) OR a floor roll call in its own chamber (a
  HISTORY refid that is an all-digit VOTE.CSV id). (open session) = the site's own rule
  (web/src/data/legislators_rules.ts outOfCommittee): a floor event either way, a crossing, or an end only a floor
  gives.
* committee = (closed) the first committee it was referred to in its own chamber, from HISTORY's committee refid;
  (open) the committee it sits in now (the tab carries no refids; before the floor that is the first committee).
* passed = passed its own chamber; law = approved by the Governor (LIS flag) or a Chapter number.
"""
from __future__ import annotations

import csv
import datetime
import io
import json
import re
from typing import Callable, Dict, List, Optional, Tuple

COMMITTEE_REFID = re.compile(r"^([HS])(\d{1,2})$")     # LIS committee refid (H14, S02); vote refids add a V suffix
BILL_ID = re.compile(r"^(HB|SB)(\d+)$")
FLOOR_OR_LATER = {"signed", "vetoed", "awaiting_governor", "adopted"}


def _rows(text: str) -> List[dict]:
    return [{k.strip(): (v or "").strip() for k, v in r.items() if k} for r in csv.DictReader(io.StringIO(text))]


def _iso(d: str) -> str:
    try:
        return datetime.datetime.strptime(d.strip(), "%m/%d/%Y").date().isoformat()
    except ValueError:
        return ""


def _label(bill: str) -> str:
    m = BILL_ID.match(bill)
    return f"{m.group(1)} {int(m.group(2))}" if m else bill


_FLOOR_ID = re.compile(r"\d+|SV\d+")


def is_floor(rollcall_id: str) -> bool:
    """A FLOOR roll call. VOTE.CSV is NOT floor-only. Measured 2026-12-20 on 20261 (11,000+ ids), by id shape and
    members voting: House floor = all digits (1,606 ids, 98-100 members); Senate floor = SV + digits (1,668 ids,
    up to 40 members; "Passed Senate", "Constitutional reading dispensed"). Everything else is not a floor vote:
    H<n>V<n> / S<n>V<n> committee and subcommittee votes (10-22 / up to 17 members), C<n>V<n> conference, VSV<n>
    and <id>X records with no history rows. The member counts are re-checked every run (closed_session)."""
    return bool(_FLOOR_ID.fullmatch(rollcall_id))


def votes_by_rollcall(text: str) -> Dict[str, Dict[str, str]]:
    """VOTE.CSV: one ragged line per vote — id, then member id / vote pairs, committee votes included (is_floor).
    A line with no pairs (a vote LIS lists without members) is kept as empty, so its refid still marks the action."""
    out = {}
    for row in csv.reader(io.StringIO(text)):
        if not row or not row[0].strip():
            continue
        pairs = [x.strip() for x in row[1:]]
        out[row[0].strip()] = {pairs[i]: pairs[i + 1] for i in range(0, len(pairs) - 1, 2) if pairs[i]}
    return out


# LIS's PATRON_TYPE is "<position> - <role>" ("1 - Chief Patron", "2 - Co-Patron"). The vocabulary is the bill job's
# measured one (bill_tracker.KNOWN_PATRON_ROLES); test_member_stats.py checks the two stay equal (Codex, PR #330).
KNOWN_PATRON_ROLES = frozenset({"Chief Patron", "Chief Co-Patron", "Co-Patron", "Offered",
                                "Incorporated Chief Co-Patron"})


def patron_role(patron_type: str) -> str:
    """The role half of PATRON_TYPE, read the way bill_tracker._build_copatrons reads it."""
    _order, _sep, role = patron_type.strip().partition(" - ")
    return role.strip() or patron_type.strip()


# How a bill ended, when it ended other than in law (portfolio.END_WORDS draws it). Structural only: LIS's own flags
# (closed session) or the bill job's Outcome + Outcome Origin columns (open session), never the status words.
#   "dead"          LIS: Failed  /  tab: Outcome dead
#   "carried_dead"  LIS: Failed AND Carried_over (owner option D, 2026-12-20: Failed wins; the page says it was
#                   carried over)  /  tab: Outcome dead with Outcome Origin structural_flag_carried
#   "carried"       LIS: Carried_over only (continued, still alive next session)  /  tab: Outcome carried_over
#   "vetoed"        LIS: Vetoed and not law (an override makes it law)  /  tab: Outcome vetoed
#   ""              still moving, or became law
def closed_end(r: dict, law: bool) -> str:
    """A closed session's BILLS.CSV row -> end."""
    if law:
        return ""
    if r.get("Vetoed") == "Y":
        return "vetoed"
    failed, carried = r.get("Failed") == "Y", r.get("Carried_over") == "Y"
    return "carried_dead" if failed and carried else "dead" if failed else "carried" if carried else ""


def open_end(outcome: str, origin: str) -> str:
    """The open session's Outcome and Outcome Origin cells -> end."""
    if outcome == "dead":
        return "carried_dead" if origin == "structural_flag_carried" else "dead"
    return {"vetoed": "vetoed", "carried_over": "carried"}.get(outcome, "")


def closed_session(code: str, label: str, read: Callable[[str], str], committee_name: Dict[str, str],
                   party: Dict[str, str], stats: Optional[dict] = None) -> dict:
    """A finished session from LIS's bulk files. `read(name)` returns a file's text; `committee_name` maps a
    committee refid (H14) to the site's name ("House Labor and Commerce"); `party` maps member id -> party letter.
    `stats` (optional) receives the counts the caller alerts on: bills with no sponsor, unresolved committees."""
    stats = stats if stats is not None else {}
    chamber_of = {r["MBR_MBRNO"]: r["MBR_HOU"] for r in _rows(read("Members.csv")) if r.get("MBR_MBRNO")}
    rollcalls = votes_by_rollcall(read("VOTE.CSV"))
    cos: Dict[str, List[str]] = {}
    sponsor_rows = chief_rows = 0
    for r in _rows(read("Sponsors.csv")):
        b = r.get("BILL_NUMBER", "").replace(" ", "")
        role = patron_role(r.get("PATRON_TYPE", ""))
        sponsor_rows += 1
        if role not in KNOWN_PATRON_ROLES:
            stats["unknown_patron_roles"] = stats.get("unknown_patron_roles", 0) + 1
        if role == "Chief Patron":
            chief_rows += 1
            continue
        if r.get("MEMBER_ID"):
            cos.setdefault(b, []).append(r["MEMBER_ID"])
    if sponsor_rows and not chief_rows:
        # the filter above never fired: LIS changed how it writes the role, and every sponsor would count as their
        # own co-signer (Codex, PR #330). Stop rather than publish an inflated baseline.
        raise ValueError(f"DATA_ANOMALY {code}: {sponsor_rows} Sponsors.csv rows and no Chief Patron among them")
    stats["chief_patron_rows"] = chief_rows
    hist: Dict[str, List[dict]] = {}
    for r in _rows(read("HISTORY.CSV")):
        hist.setdefault(r.get("Bill_id", "").replace(" ", ""), []).append(r)
    bills = []
    for r in _rows(read("BILLS.CSV")):
        bid = r.get("Bill_id", "").replace(" ", "")
        m = BILL_ID.match(bid)
        if not m:
            continue                                      # resolutions: not "bills" on this page (counted below)
        origin = m.group(1)[0]
        sponsor = r.get("Patron_id", "")
        if not sponsor:
            stats["no_sponsor"] = stats.get("no_sponsor", 0) + 1
        cmte, floor_vote = "", False
        for h in hist.get(bid, []):
            ref = h.get("History_refid", "")
            cm = COMMITTEE_REFID.match(ref)
            if cm and not cmte and cm.group(1) == origin:
                cmte = committee_name.get(cm.group(1) + cm.group(2).zfill(2), "")
                if not cmte:
                    stats.setdefault("committee_unresolved", set()).add(ref)
            if is_floor(ref) and ref in rollcalls and h.get("History_description", "")[:1] == origin:
                floor_vote = True                           # LIS's own chamber code (fixed first character)
        passed = r.get(f"Passed_{'house' if origin == 'H' else 'senate'}") == "Y"
        law = r.get("Approved") == "Y" or bool(r.get("Chapter_id"))
        end = closed_end(r, law)
        steps = [(_iso(r.get("Last_house_action_date", "")), "H", r.get("Last_house_action", "")),
                 (_iso(r.get("Last_senate_action_date", "")), "S", r.get("Last_senate_action", "")),
                 (_iso(r.get("Last_conference_action_date", "")), "", r.get("Last_conference_action", "")),
                 (_iso(r.get("Last_governor_action_date", "")), "", r.get("Last_governor_action", ""))]
        steps = [s for s in steps if s[0] and s[2]]
        last = max(steps, key=lambda s: s[0]) if steps else None
        bills.append({"id": _label(bid), "origin": origin, "sponsor": sponsor, "cosponsors": cos.get(bid, []),
                      "cmte": cmte, "out": int(passed or floor_vote), "passed": int(passed), "law": int(law),
                      "end": end, "last": [last[0], last[1], last[2], ""] if last else None,
                      "title": r.get("Bill_description", ""), "name": None})
    rcs = []
    for rid, v in rollcalls.items():
        if not is_floor(rid):
            stats["votes_not_floor"] = stats.get("votes_not_floor", 0) + 1     # committee votes: not "floor votes"
            continue
        chambers = {chamber_of.get(m) for m in v} - {None}
        if len(chambers) == 1:
            rcs.append({"id": rid, "chamber": chambers.pop(), "votes": v})
        elif v:
            stats["rollcall_mixed_or_unknown_chamber"] = stats.get("rollcall_mixed_or_unknown_chamber", 0) + 1
    biggest: Dict[str, int] = {}
    for r in rcs:
        biggest[r["chamber"]] = max(biggest.get(r["chamber"], 0), len(r["votes"]))
    small = [r["id"] for r in rcs if len(r["votes"]) * 2 < biggest[r["chamber"]]]
    if len(small) * 20 > len(rcs):                          # is_floor's id shapes stopped meaning "whole chamber"
        raise ValueError(f"DATA_ANOMALY {code}: {len(small)} of {len(rcs)} floor roll calls have under half their "
                         f"chamber voting (e.g. {small[:3]}); LIS's vote-id shapes may have changed (is_floor)")
    stats["floor_rollcalls_under_half_chamber"] = len(small)
    return {"code": code, "label": label, "open": False, "bills": bills, "rollcalls": rcs,
            "party": {m: party.get(m, "") for m in chamber_of}, "chamber_of": chamber_of}


def open_session(code: str, label: str, tab: List[List[str]], party: Dict[str, str], chamber_of: Dict[str, str],
                 chambers: Dict[str, str]) -> dict:
    """The session under way from the Bill_Tracker grid (header row first), read by the header names the bill job
    writes. `chambers` = the state's bill-prefix map (states/va.py: {"H": "House", "S": "Senate"})."""
    head = [h.strip() for h in tab[0]]
    col = {h: i for i, h in enumerate(head)}
    need = ["Bill", "Title", "Patron ID", "Outcome", "Crossed Over", "Last Committee", "House Floor",
            "Senate Floor", "Co-Patrons (JSON)", "History (JSON)", "Outcome Origin"]
    missing = [n for n in need if n not in col]
    if missing:
        raise RuntimeError(f"Bill_Tracker has no {missing} column — the bill job's header changed")
    word = {v: k for k, v in chambers.items()}            # "House" -> "H"
    bills = []
    for r in tab[1:]:
        g = lambda n: (r[col[n]] if col[n] < len(r) else "").strip()
        bid = g("Bill").replace(" ", "")
        m = BILL_ID.match(bid)
        if not m:
            continue
        origin = m.group(1)[0]
        own_floor, other_floor = (g("House Floor"), g("Senate Floor")) if origin == "H" else (g("Senate Floor"), g("House Floor"))
        outcome = g("Outcome")
        try:                                      # our own job's JSON: malformed = a bug upstream, never skipped
            co = [c.get("member_id", "") for c in json.loads(g("Co-Patrons (JSON)") or "[]")]
            hist = json.loads(g("History (JSON)") or "[]")
        except ValueError as e:
            raise RuntimeError(f"Bill_Tracker {bid}: unreadable JSON cell ({e})") from e
        last = None
        if hist:
            h = hist[-1]
            act = str(h.get("action", ""))
            where = act[0] if act[1:2] == " " and act[:1] in word.values() else ""  # LIS's fixed chamber-code field
            last = [_iso(str(h.get("date", ""))), where, act[2:] if where else act, ""]
        cmte = g("Last Committee")
        bills.append({"id": _label(bid), "origin": origin, "sponsor": g("Patron ID"), "cosponsors": [c for c in co if c],
                      "cmte": cmte if cmte.startswith(chambers[origin] + " ") else "",
                      "out": int(bool(own_floor or other_floor) or g("Crossed Over").lower() == "yes" or outcome in FLOOR_OR_LATER),
                      "passed": int(own_floor == "passed" or outcome in ("signed", "vetoed", "awaiting_governor")),
                      "law": int(outcome == "signed"), "end": open_end(outcome, g("Outcome Origin")), "last": last,
                      "title": g("Title"), "name": None})
    return {"code": code, "label": label, "open": True, "bills": bills, "rollcalls": [],
            "party": dict(party), "chamber_of": dict(chamber_of)}


def split_years(closed: dict, open_: dict) -> Tuple[dict, dict]:
    """Virginia's first year and the session under way, as TWO rows (owner 2026-12-20: "it says he has 13 bills this
    session, but at the top ... we are tracking the 27 session"). A bill continued from the first year keeps its number
    in the second (2026 HB 1003 is 2027 HB 1003), so it is counted ONCE, in the year it was introduced, with the open
    tab's status (newer: a carried bill that died in 2027 reads dead) and LIS's first-year committee when it has one.
    Such a bill is marked `live`: the site still shows it, so the page may link it. The open row keeps only the bills
    introduced in it."""
    newer = {b["id"]: b for b in open_["bills"]}
    first = []
    for b in closed["bills"]:
        n = newer.pop(b["id"], None)
        if n is None:
            first.append(b)
            continue
        first.append({**b, **{k: n[k] for k in ("out", "passed", "law", "end", "last")},
                      "cmte": b["cmte"] or n["cmte"], "live": True})
    return {**closed, "bills": first}, {**open_, "bills": list(newer.values())}
