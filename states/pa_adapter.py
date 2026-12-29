"""Pennsylvania intake adapter — LDPC's Bill History export (+ committee-schedule RSS) -> the bill contract.

Produces one record per bill with the SAME keys bill_tracker.py writes for Virginia (bill, title, status_lis,
outcome, outcome_origin, patron, patron_id, chamber, crossed_over, floor_house, floor_senate, last_committee,
referral_count, latest_vote, upcoming, last_action_date, history, data_as_of_utc, source, legislation_class,
copatrons) plus `stage` (PA's own stage list, states/pa.py). `status_lis` keeps its contract name and holds the
source's own words for the latest action.

STRUCTURAL, NOT TEXT (Standard #3). Every routing decision reads a FIELD of the export, never the prose:
  * each <action> carries its own <verb> (a closed, LDPC-generated vocabulary — 59 values on 2025_0), <committee>,
    @actionChamber (H / S / E = the Governor), <date>, <rollCallVote> and <printersNumber>;
  * the verb is matched EXACTLY against VERB_CLASS below (consuming the source's controlled vocabulary — the same
    doctrine as VA's status flags); a verb not in the map is COUNTED (`verbs_unclassified`) and never moves a bill.
  * <fullAction> (the prose line) is displayed verbatim in `history`, never parsed.
Schema, counts and samples: docs/knowledge/pa_bill_history_xml.md (measured on the real 2025_0 export).

NO PREDICTIONS. Outcomes come only from recorded events: a bill is never declared dead from silence inside an open
two-year session. No veto verb existed in the 2025_0 export at intake (2026-10-31); the governor-end verbs below were
added 2026-12-15 from PA's OWN earlier exports (2009_0-2023_0, tools/historical_cache/pa/), each with its measured
neighbours — PA's vocabulary, not a guess. Any verb still unmapped surfaces as `verbs_unclassified`.
"""
from __future__ import annotations

import calendar
import datetime
import html
import io
import re
import xml.etree.ElementTree as ET
import zipfile
from typing import Any, Dict, List, Optional, Tuple

import session_gate

from .pa import PA

# PA's verb vocabulary (exact <verb> values on the 2025_0 export, 2026-10-31) -> structural class.
VERB_CLASS: Dict[str, str] = {
    # into a committee (the <committee> field names it)
    "Referred to": "referral", "Re-referred to": "referral", "Re-committed to": "referral",
    # a resolution the committee itself introduces (live 2025_0 from 2026-12-09: HR600, HR676, both RULES, each then
    # "Reported as committed," -> adopted). Only the House form has ever been seen, so only it is mapped.
    "Originated in House Committee on": "referral",
    # out of a committee
    "Reported as committed,": "reported", "Re-reported as committed,": "reported",
    "Reported as amended,": "reported", "Re-reported as amended,": "reported",
    "Reported with request to re-refer to": "reported", "Re-reported with request to re-refer to": "reported",
    "Reported as amended with Prior Printer's No.": "reported",
    "Re-reported on concurrence, as committed,": "reported", "Re-reported on concurrence, as amended,": "reported",
    "Amended in House Committee on": "committee_amended", "Amended in Senate Committee on": "committee_amended",
    # floor consideration in the acting chamber
    "First consideration,": "floor", "Second consideration,": "floor", "Second consideration, with amendments,": "floor",
    "Third consideration,": "floor", "Third consideration, with amendments,": "floor",
    "Amended on second consideration,": "floor", "Amended on third consideration,": "floor", "Amended,": "floor",
    "Laid on the table,": "floor", "Removed from table,": "floor",
    "Laid on the table (Pursuant to House Rule 71),": "floor", "Laid on the table (Pursuant to Senate Rule 9),": "floor",
    # a reconsidered vote VOIDS that chamber's earlier result until a new vote is recorded (SB49: defeated 10 Jun
    # 2026, reconsidered 16 Jun; SR1: adopted, reconsidered, adopted again — Codex on #254)
    "Vote on final passage reconsidered,": "reconsidered",
    "Vote by which this bill was defeated on final passage, reconsidered,": "reconsidered",
    "Vote by which this resolution was adopted, reconsidered,": "reconsidered",
    "Resolution to discharge committee from further consideration of this bill presented,": "floor",
    "Resolution to discharge committee from further consideration of this bill dropped from calendar,": "floor",
    "Motion to revert to Prior Printer's No.": "floor",
    "Third consideration and final passage,": "passed", "Final passage,": "passed",
    "Third consideration and defeated on final passage,": "defeated",
    "Defeated on final passage,": "defeated",   # 2009_0, 2023_0 (after "Third consideration," / a reconsideration)
    # a resolution's end in one chamber
    "Adopted,": "adopted", "Introduced and adopted,": "adopted",
    # arrival in the second chamber
    "In the Senate": "arrived", "In the House": "arrived",
    # concurrence (origin chamber agrees to the other chamber's amendments)
    "House concurred in Senate amendments,": "concurred", "Senate concurred in House amendments,": "concurred",
    "Senate concurred in House amendments, as amended by the Senate,": "concurred",
    "House concurred in Senate amendments to House amendments,": "concurred",
    "Senate concurred in House amendments to Senate amendments,": "concurred",
    "House concurred in Senate amendments, as amended by the House,": "concurred",
    "House concurred in Senate amendments to House amendments, as amended by the House,": "concurred",
    "Senate concurred in House amendments to Senate amendments, as amended by the House,": "concurred",
    # enrolment and the Governor
    "Signed in House,": "signed_in_chamber", "Signed in Senate,": "signed_in_chamber",
    "Presented to the Governor,": "to_governor", "Approved by the Governor,": "approved", "Act No.": "act",
    # Measured on 2009_0-2023_0 (2026-12-15): "Vetoed by the Governor," always follows "Presented to the Governor,"
    # (70 of 70) and is always followed by "Veto No." (70 of 70), which ends the history or returns the bill to a
    # chamber ("In the Senate" / "In the House" -> `arrived`, which cannot move a stage backwards). An override is
    # recorded by a later "Act No.", which still wins (`act` sets signed).
    "Vetoed by the Governor,": "vetoed", "Veto No.": "vetoed",
    "Approved by the Acting Governor,": "approved",              # 2011_0, 2019_0; then "Act No." (2 of 2)
    "Became Law without Governor's signature,": "act",           # then "Act No." in 29 of 29 — same outcome
    "(Line Item Veto)": "record",   # always AFTER "Act No." (22 of 22): the bill is law; the approval stands
    # record-keeping (no movement)
    "Introduced,": "introduced", "INTRODUCED AS NONCONTROVERSIAL RESOLUTION UNDER RULE 35,": "introduced",
    "(Remarks see House Journal Page": "record", "(Remarks see Senate Journal Page": "record",
    "Corrective Reprint, Printer's No.": "record", "Transmitted as directed,": "record",
    # PA's OWN label for an action it did not classify — counted separately, never moves a bill
    "Undefined Action": "undefined",
}
# The clerk's note that a debate was printed in the journal. Its <date> is the day the note was FILED, months after the
# debate (its own words carry the debate's day), so the row is marked and never counts as that day's news.
FILED_LATER_VERBS = ("(Remarks see House Journal Page", "(Remarks see Senate Journal Page")
_CHAMBER = PA.chambers   # {"H": "House", "S": "Senate"}; "E" (executive) is the Governor, not a chamber
# Stage order. A bill's stage only ever moves FORWARD: after both floors pass, an amended bill goes back to the
# origin chamber's Rules committee for a concurrence vote — measured on 2025_0 (HB257, HB559, HB1042, HB1667) —
# and that referral must not read as a fresh first-committee stage. Adopted resolutions end at `adopted`.
STAGE_RANK = {s.id: i for i, s in enumerate(PA.stages)}


def _advance(cur: str, new: str) -> str:
    return new if STAGE_RANK[new] > STAGE_RANK[cur] else cur


_RC_RE = re.compile(r"^\(?\s*(\d+)\s*-\s*(\d+)\s*\)?$")   # PA's own tally wire format "(195-8)"
_BILL_RE = re.compile(r"^([HS])([BR])0*(\d+)$")            # parss:Bills entries, e.g. "HB2639"


def normalize_bill_ref(ref: str) -> Optional[str]:
    """A schedule `Bills` entry ("HB2639", "HB02639") -> the record key ("HB2639"); None when it is not a bill id."""
    mm = _BILL_RE.match(ref.upper())   # the same rule the next-meeting join uses in build_records
    return f"{mm.group(1)}{mm.group(2)}{int(mm.group(3))}" if mm else None


_DATE_RE = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{2}|\d{4})$")


def _iso(d: str) -> str:
    """PA's MM/DD/YY (export) or MM/DD/YYYY (RSS) -> YYYY-MM-DD; "" when unreadable — the CALLER counts it
    (action_dates_unreadable / schedule_dates_unreadable). Validated by shape + calendar, so no exception is
    swallowed (house rule bare-except-pass). Two-digit years follow strptime's %y pivot: 69-99 -> 19xx, else 20xx
    (the export reaches back to 1969)."""
    m = _DATE_RE.match(d.strip())
    if not m:
        return ""
    mo, dy, yr = int(m.group(1)), int(m.group(2)), m.group(3)
    year = int(yr) if len(yr) == 4 else (1900 + int(yr) if int(yr) >= 69 else 2000 + int(yr))
    if not (1 <= mo <= 12 and 1 <= dy <= calendar.monthrange(year, mo)[1]):
        return ""
    return f"{year:04d}-{mo:02d}-{dy:02d}"


def bill_key(body: str, typ: str, number: str) -> str:
    """("H", "B", "0017") -> "HB17" — the same clean-id shape as VA's ("HB1")."""
    return f"{body}{typ}{int(number)}"


def sessions_from_index(html: str) -> List[str]:
    """Session codes the data page itself lists (structural: the export link's own query value), oldest first."""
    found = set(re.findall(r"documentType=BillHistoryData&(?:amp;)?session=(\d{4}_\d)", html))
    return sorted(found)


def regular_sessions(html: str, today: datetime.date) -> Tuple[List[str], List[str]]:
    """The REGULAR sessions (index 0; special ones are `_1`, `_2`) the data page lists: (those that can have begun, those that cannot),
    each newest first."""
    listed = [s for s in reversed(sessions_from_index(html)) if s.endswith("_0")]
    regular = [s for s in listed if session_gate.begun("PA", s, today)]
    if not regular:
        raise ValueError("PA data page lists no regular session export — the page changed shape; halting")
    return regular, [s for s in listed if s not in regular]


def newest_with_bills(sessions: List[str], read) -> Tuple[str, ET.Element, str, List[str]]:
    """(session, its export, waiting, problems): the newest session that holds a bill, so one listed before its first bill never
    replaces the finished one. `waiting` = the newer file itself DECLARES 0 bills (its own totalDocuments). An empty file that
    declares anything else is unreadable, not empty, and goes to `problems`. session_gate.verdict shows both."""
    waiting: List[str] = []
    problems: List[str] = []
    for session in sessions[:2]:
        export = read(session)
        if next(export.iter("bill"), None) is not None:
            return session, export, "; ".join(waiting), problems
        declared = export.get("totalDocuments")
        if declared == "0":
            waiting.append(f"Pennsylvania lists session {session}, whose file (dated {export.get('exportDate') or 'unknown'}) says it holds 0 bills")
        else:
            problems.append(f"Pennsylvania lists session {session}, whose file declares {declared or 'no count of'} bills and holds none we can read")
        print(f"::warning::{(waiting + problems)[-1]}; reading the one before it")
    raise ValueError(f"PA's newest sessions ({', '.join(sessions[:2])}) hold no bills; nothing written")


def sponsor_district(s: ET.Element, extras: Optional[dict] = None) -> str:
    """A sponsor's district number. PA's exports before 2025-26 spell the attribute `distictNumber` (measured
    2026-12-20: the 2023_0 export served that day, 65,091 sponsor rows, no `districtNumber`); the 2025_0 export spells
    it `districtNumber`. Both are read; each misspelt read is counted in extras (never folded silently)."""
    d = s.get("districtNumber")
    if d is None and s.get("distictNumber") is not None:
        d = s.get("distictNumber")
        if extras is not None:
            extras["district_attr_misspelt"] = extras.get("district_attr_misspelt", 0) + 1
    return d or ""


def read_export(blob: bytes) -> ET.Element:
    """The export arrives as a ZIP (content-type says XML) holding one XML file."""
    if blob[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            names = [n for n in z.namelist() if n.lower().endswith(".xml")]
            if len(names) != 1:
                raise ValueError(f"PA export ZIP should hold exactly one XML, found {names}")
            blob = z.read(names[0])
    return ET.fromstring(blob)


def parse_schedule(rss: bytes, chamber: str) -> List[dict]:
    """Committee-schedule RSS -> meetings. Every field is a parss: element (no prose read)."""
    ns = "{https://www.legis.state.pa.us/RSS}"
    out = []
    for it in ET.fromstring(rss).iter("item"):
        def g(k, it=it):
            return (it.findtext(ns + k) or "").strip()
        bills = [b.strip() for b in g("Bills").split(",") if b.strip()]
        out.append({"chamber": chamber, "date": _iso(g("MeetingDate")), "date_raw": g("MeetingDate"),
                    "time": g("MeetingTime"), "committee": g("Committee"), "location": g("Location"),
                    "bills": bills, "bills_raw": g("Bills")})   # raw field text: the calendar's census (empty = source lists none)
    return out


# The bill's own documents, from STRUCTURAL attributes of the export (owner 2026-11-19: "get PA to the same baseline
# as VA" — Virginia's bill page links to LIS; PA's export names each bill's documents itself): the current text
# (printersNumberHistory/number@billTextPdfUrl, highest sequence), the sponsor's co-sponsorship memo
# (cosponsorshipMemo@memoUrl; its text is the memo's own title, shown verbatim) and the supporting documents filed
# for that printer's number (supportingDocuments/pnSupportingDocuments[@relatedPN]/document@documentUrl — fiscal
# notes; actuarial notes live at the Independent Fiscal Office, 16 on 2025_0). Shown as LINKS only: we never fetch
# them (the PA rule: bulk feeds only, never per-bill pages). A URL on any other host is never written: it is counted
# (`links_rejected`, a Health check) — a new host is a decision, not a default.
_PA_DOC_URL = re.compile(r"^https://(?:www\.)?(palegis\.us|ifo\.state\.pa\.us)/[^\s\"'<>]+$")


def plain(text: str) -> str:
    """The export stores some characters as web codes inside its text ("Amnesty &#8211; Former HB 1969"; 12 titles and
    137 bills' document names on 2025_0, 2026-12-29). Decoded, or a visitor reads the code itself."""
    return html.unescape(text).replace("\xa0", " ")


def bill_links(b: ET.Element) -> Tuple[List[dict], int, int]:
    """(links, rejected, duplicates). A URL the export lists twice for one bill is written once and counted
    (4 bills on 2025_0, e.g. SB160 — Gemini #276)."""
    links: List[dict] = []
    seen: set = set()
    rejected = duplicates = 0

    def add(label: str, url: str, kind: str) -> None:
        nonlocal rejected, duplicates
        url = (url or "").strip()
        if not url:
            return
        if not _PA_DOC_URL.match(url):
            rejected += 1
            return
        if url in seen:
            duplicates += 1
            return
        seen.add(url)
        links.append({"label": " ".join(plain(label).split()), "url": url, "kind": kind})

    hist_el = b.find("printersNumberHistory")
    pns = [n for n in (list(hist_el) if hist_el is not None else []) if n.get("billTextPdfUrl")]
    # a missing or non-numeric sequence sorts LAST, never promoted to "current" (0 today; Gemini #276)
    latest = max(pns, key=lambda n: int(n.get("sequence", "")) if n.get("sequence", "").isdigit() else -1) if pns else None
    if latest is not None:
        add(f"Bill text (Printer's No. {(latest.text or '').strip()})", latest.get("billTextPdfUrl", ""), "text")
    memo = b.find("cosponsorshipMemo")
    if memo is not None and memo.get("memoUrl"):
        title = (memo.text or "").strip()
        add(f"Sponsor's memo: {title}" if title else "Sponsor's memo", memo.get("memoUrl", ""), "memo")
    pn = (latest.text or "").strip() if latest is not None else ""
    if pn:   # an empty printer's number must never match a group that names none (0 today; Gemini #276)
        for grp in b.iter("pnSupportingDocuments"):
            if grp.get("relatedPN", "") == pn:
                for d in grp.iter("document"):
                    add((d.text or "").strip() or "Supporting document", d.get("documentUrl", ""), "document")
    return links, rejected, duplicates


def build_records(export: ET.Element, meetings: List[dict], today: datetime.date,
                  now_utc: str, extras: Optional[dict] = None) -> Tuple[List[dict], dict]:
    session_el = export.find("session")
    if session_el is None:
        raise ValueError("PA export has no <session> element — refusing to build (fail closed)")
    declared = int(export.get("totalDocuments", "-1"))
    verbs_unclassified: Dict[str, int] = {}
    undefined_actions = actions_total = bad_dates = links_rejected = links_duplicates = filed_later = 0
    records: List[Dict[str, Any]] = []
    for b in session_el.iter("bill"):
        body, typ, num = ((b.findtext(k) or "").strip() for k in ("body", "type", "number"))
        bill = bill_key(body, typ, num)
        origin = _CHAMBER.get(body, "")
        is_resolution = typ == "R"
        # A CONCURRENT resolution (<subType>C</subType>, 12 on 2025_0) must be adopted by BOTH chambers; a simple one
        # ends at adoption in its own chamber (HR25 was adopted by the House only — not final; Codex on #254).
        concurrent = is_resolution and (b.findtext("subType") or "").strip() == "C"
        adopted_in = set()
        history, latest_vote = [], {"tally": "", "location": "", "date": ""}
        parts: List[dict] = []   # per history row: the structural fields the What's new line is built from
        chamber, crossed, last_committee = origin, False, ""
        referred: List[str] = []
        floor = {"House": "", "Senate": ""}
        outcome, stage = "in_progress", "introduced"
        status = {"action": "", "date": ""}   # the latest action that is not journal bookkeeping
        last_move = ""   # the latest CLASSIFIED verb (record/undefined/unknown excluded) — the pipeline's "parked" test
        for a in b.iter("action"):
            actions_total += 1
            verb = (a.findtext("verb") or "").strip()
            cls = VERB_CLASS.get(verb)
            ac = (a.get("actionChamber") or "").strip()
            act_ch = _CHAMBER.get(ac, "")
            com = (a.findtext("committee") or "").strip()
            date = _iso(a.findtext("date") or "")
            if not date:
                bad_dates += 1
            row: Dict[str, Any] = {"action": (a.findtext("fullAction") or "").strip(), "date": date}
            if verb in FILED_LATER_VERBS:
                row["filed_later"] = True
                filed_later += 1
            history.append(row)
            parts.append({"where": {"H": "H", "S": "S", "E": "G"}.get(ac, "-"), "verb": verb, "committee": com,
                          "chamber": act_ch, "tally": (a.findtext("rollCallVote") or "").strip(), "full": row["action"]})
            if cls != "record":
                # "(Remarks see … Journal Page)" rows are filed after the fact (their <date> is the filing date,
                # e.g. 2026-05-13 for a 2025-09-30 vote), so they are history but never the status.
                status = row
            rc = _RC_RE.match((a.findtext("rollCallVote") or "").strip())
            if rc:
                latest_vote = {"tally": f"{rc.group(1)}-{rc.group(2)}",
                               "location": f"{act_ch} {com}".strip() if com else "Floor", "date": date}
            if cls is None:
                verbs_unclassified[verb] = verbs_unclassified.get(verb, 0) + 1
                continue   # counted above; an unknown verb never moves a bill (no guessing)
            if cls not in ("record", "undefined"):
                last_move = verb
            if cls == "undefined":
                undefined_actions += 1
                continue   # PA's own "Undefined Action" label — counted, displayed in history, never routed
            if act_ch:
                chamber = act_ch
                if act_ch != origin:
                    crossed = True
            second = bool(act_ch) and act_ch != origin
            if cls == "referral" and com:
                last_committee = f"{act_ch} {com}".strip()
                if not referred or referred[-1] != last_committee:
                    referred.append(last_committee)
                stage = _advance(stage, "committee2" if second else "committee1")
            elif cls in ("reported", "committee_amended") and com:
                last_committee = f"{act_ch} {com}".strip()
                if cls == "reported":
                    stage = _advance(stage, "floor2" if second else "floor1")
            elif cls == "floor" and act_ch:
                stage = _advance(stage, "floor2" if second else "floor1")
            elif cls == "passed" and act_ch:
                floor[act_ch] = "passed"
                stage = _advance(stage, "floor2" if second else "floor1")
            elif cls == "defeated" and act_ch:
                if floor[act_ch] != "passed":
                    floor[act_ch] = "defeated"
            elif cls == "adopted" and act_ch:
                floor[act_ch] = "passed"
                adopted_in.add(act_ch)
            elif cls == "reconsidered" and act_ch:
                floor[act_ch] = ""            # the earlier result no longer stands
                adopted_in.discard(act_ch)
            elif cls == "arrived" and act_ch:
                # arriving in the SECOND chamber starts its committee stage; arriving BACK in the origin chamber is
                # the concurrence round.
                stage = _advance(stage, "committee2" if second else "concurrence")
            elif cls in ("concurred", "signed_in_chamber"):
                stage = _advance(stage, "concurrence")
            elif cls == "to_governor":
                stage, outcome = _advance(stage, "governor"), "awaiting_governor"
            elif cls in ("approved", "act"):
                stage, outcome = _advance(stage, "law"), "signed"
            elif cls == "vetoed" and outcome != "signed":   # a veto never undoes a recorded Act (2009-2023: never seen)
                stage, outcome = _advance(stage, "governor"), "vetoed"
        if is_resolution and adopted_in >= ({"House", "Senate"} if concurrent else {origin}):
            outcome, stage = "adopted", _advance(stage, "adopted")
        # Both floors passed = the bill is past floor2 even before any concurrence/enrolment action is recorded.
        if not is_resolution and floor["House"] == "passed" and floor["Senate"] == "passed":
            stage = _advance(stage, "concurrence")
        type_el = b.find("type")
        legislation_class = type_el.get("description", "") if type_el is not None else ""
        # NUMERIC order: sequence numbers run past 99 (5 sponsors are 100-104), so a string sort misorders them
        # (Gemini on #254). A non-numeric number sorts last rather than first, so it can never become the chief.
        sponsors = sorted(b.iter("sponsor"), key=lambda s: (0, int(s.get("sequenceNumber", "")))
                          if s.get("sequenceNumber", "").isdigit() else (1, 0))
        chief = sponsors[0] if sponsors else None
        last_action = status
        if extras is not None:
            extras.setdefault("action_parts", {})[bill_key(body, typ, num)] = parts
            # Each sponsor's SEAT as the export gives it (body + districtNumber), chief first, then co-sponsors in the
            # record's order: states/members.py links them to PA member ids (the bill tab's Patron ID, as Virginia).
            extras.setdefault("sponsor_seats", {})[bill] = [
                ({"H": "House", "S": "Senate"}.get(s.get("body", ""), ""), sponsor_district(s, extras),
                 (s.text or "").strip()) for s in sponsors]
            # each sponsor's party as the export prints it for THIS session, same order (the member pages' majority and
            # party comparisons; the bill tab does not publish it)
            extras.setdefault("sponsor_party", {})[bill] = [s.get("party", "") for s in sponsors]
        links, rej, dup = bill_links(b)
        links_rejected += rej
        links_duplicates += dup
        records.append({
            "bill": bill,
            "title": plain(b.findtext("shortTitle") or "").strip(),
            "status_lis": last_action["action"],                 # the source's own words (contract key name kept)
            "stage": stage,
            # The pipeline map's station + whether the bill is PARKED there: its latest classified action tabled it
            # ("Laid on the table…") or sent it back to a committee ("Re-committed to") and nothing has moved it
            # since. In PA tabling parks a bill (255 of 325 House bills on the House floor sit tabled by vote,
            # 2025_0); it does not end it. Structural: the verb, never the prose.
            "pipeline": {"stage": stage, "parked": outcome == "in_progress"
                         and (last_move.startswith("Laid on the table") or last_move == "Re-committed to")},
            "outcome": outcome,
            "outcome_origin": "structural_verb",                 # every outcome comes from a <verb> field
            "patron": (chief.text or "").strip() if chief is not None else "",
            "patron_id": "",                                     # filled by states/members.py from the seat
            "chamber": chamber,
            "crossed_over": crossed,                             # reached the second chamber (PA has no deadline)
            "floor_house": floor["House"],
            "floor_senate": floor["Senate"],
            "last_committee": last_committee,
            "referral_count": len(referred),
            "latest_vote": latest_vote,
            "upcoming": [],                                      # filled from the schedule join below
            "last_action_date": last_action["date"],
            "history": history,
            "data_as_of_utc": now_utc,
            "source": PA.source_name,
            "legislation_class": legislation_class,
            "copatrons": [{"name": (s.text or "").strip(), "member_id": "", "role": "Cosponsor",
                           "party": s.get("party", ""), "district": sponsor_district(s)}
                          for s in sponsors[1:]],
            "links": links,
        })
    # NEXT MEETING — joined ONLY on the schedule's structural agenda field (parss:Bills). A meeting of the bill's
    # committee with no listed bills is NOT evidence the bill is up, so committee-name matching is never used.
    by_bill = {r["bill"]: r for r in records}
    sched_with_bills = sched_unmatched = sched_bad_dates = 0
    for m in meetings:
        if not m["date"]:
            sched_bad_dates += 1
            continue   # counted; an undatable meeting is never placed on a bill
        if m["bills"]:
            sched_with_bills += 1
        for ref in m["bills"]:
            mm = _BILL_RE.match(ref.upper())
            r = by_bill.get(f"{mm.group(1)}{mm.group(2)}{int(mm.group(3))}") if mm else None
            if r is None:
                sched_unmatched += 1
                continue   # counted: an agenda entry that names no bill in this export
            if m["date"] >= today.isoformat():
                r["upcoming"].append({"date": m["date"], "committee": m["committee"], "time": m["time"]})
    for r in records:
        r["upcoming"].sort(key=lambda x: x["date"])
    completeness = {
        "state": PA.code,
        "session_code": f"{session_el.get('year')}_{session_el.get('session')}",
        "export_date": export.get("exportDate", ""),
        "universe_declared": declared,                  # the export's own totalDocuments …
        "records_written": len(records),                # … must equal what we parsed
        "actions_total": actions_total,
        "actions_filed_later": filed_later,             # journal page notes: dated the day they were filed
        "verbs_unclassified": sum(verbs_unclassified.values()),
        "verbs_unclassified_sample": sorted(verbs_unclassified)[:10],
        "undefined_actions": undefined_actions,          # PA's own "Undefined Action" label
        "action_dates_unreadable": bad_dates,
        "schedule_meetings": len(meetings),
        "schedule_meetings_with_bills": sched_with_bills,
        "schedule_bill_refs_unmatched": sched_unmatched,
        "schedule_dates_unreadable": sched_bad_dates,
        "bills_with_text_link": sum(1 for r in records if any(x["kind"] == "text" for x in r["links"])),
        "bills_with_memo_link": sum(1 for r in records if any(x["kind"] == "memo" for x in r["links"])),
        "links_rejected": links_rejected,
        "links_duplicates_dropped": links_duplicates,
        "checked_at_utc": now_utc,
    }
    return records, completeness


# Verbs whose number follows in the prose ("Act No. 2 of 2026", "… Journal Page 1234"): the short line keeps the
# source's full action for these, since the number is not a structured field.
_NUMBER_IN_PROSE = ("No.", "Page")


def keep_full_reason(part: dict) -> str:
    """Why an action's line keeps the source's own text instead of being built from structure ("" = it is built).
    The three reasons, each a structural fact about the action: its verb ends in a number written in prose; it has no
    verb; or its verb is PA's own "Undefined Action". The census (pa_bill_tracker) counts lines per reason."""
    verb = part["verb"].rstrip(", ").strip()
    if not verb:
        return "no_verb"
    if verb.endswith(_NUMBER_IN_PROSE):
        return "number_in_prose"
    if VERB_CLASS.get(part["verb"]) == "undefined":
        return "undefined_action"
    return ""


def short_line(part: dict, committee_display: Dict[str, str]) -> Tuple[str, bool]:
    """One What's new line from an action's STRUCTURAL fields, in sentence case, without the date:
    verb + committee (the roster's display name when the room is known) + the roll-call tally.
    Returns (line, used_full_action). An all-capitals verb or committee is lowered after its first letter
    (display only; nothing is decided from the text)."""
    verb = part["verb"].rstrip(", ").strip()
    # PA's own "Undefined Action" label carries no meaning; the description says what happened (Codex #260:
    # HB1099 "Motion to reconsider final passage") — keep the source line.
    if keep_full_reason(part):
        return part["full"], True
    if verb.isupper():
        verb = verb[0] + verb[1:].lower()
    com = part["committee"]
    if com:
        disp = committee_display.get(f"{part['chamber']} {com}".strip())
        com = disp if disp else (com[0] + com[1:].lower() if com.isupper() else com)
    tally = part["tally"]
    return " ".join(x for x in (verb, com, tally if tally.startswith("(") else (f"({tally})" if tally else "")) if x), False


def run_intake(fetcher, session: Optional[str], today: datetime.date, now_utc: str):
    """Fetch (politely) and build. `session=None` discovers the current regular session from the data page."""
    records, comp, _export, _meetings = run_intake_full(fetcher, session, today, now_utc)
    return records, comp


def run_intake_full(fetcher, session: Optional[str], today: datetime.date, now_utc: str, extras: Optional[dict] = None):
    """run_intake, also handing back the parsed export and schedule (the calendar job reuses them: no new request)."""
    if session is None:
        listed, early = regular_sessions(fetcher.get(PA.urls["data_index"]).decode("utf-8", "replace"), today)
        session, export, waiting, problems = newest_with_bills(
            listed, lambda s: read_export(fetcher.get(PA.urls["bill_history"].format(session=s))))
        if early:
            problems.append(f"Pennsylvania's data page lists session(s) that cannot have begun yet: {', '.join(early)}")
    else:
        export, waiting, problems = read_export(fetcher.get(PA.urls["bill_history"].format(session=session))), "", []
    meetings = []
    for ch in ("house", "senate"):
        meetings += parse_schedule(fetcher.get(PA.urls["committee_schedule"].format(chamber=ch)), ch)
    records, comp = build_records(export, meetings, today, now_utc, extras)
    if comp["records_written"] != comp["universe_declared"]:
        raise ValueError(f"PA export declares {comp['universe_declared']} documents but {comp['records_written']} "
                         f"parsed — refusing to publish a partial universe (fail closed)")
    comp.update({"session_waiting": waiting, "session_problems": problems})   # what the data page says and we did not follow
    return records, comp, export, meetings
