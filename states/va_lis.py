"""Virginia's SOURCE adapter for the bill pipeline: LIS session discovery, the authorization gate, the guarded
(counted, truncation-checked) blob fetch, and the structural committee resolver.

The machinery itself lives in calendar_worker + lis_authorization and is SHARED with the calendar worker (one
probe cache, one request counter — LIS-safety guardrails #1/#4). This module only names it, so bill_tracker asks
`STATE.adapter` for its source rather than importing Virginia's modules directly. A new state supplies a module
with the same names (see the list in __all__) or does not use bill_tracker's LIS-shaped pipeline at all — PA's
XML intake is its own adapter (states/pa_adapter.py) because its source contract is different.
"""
from calendar_worker import (  # noqa: F401  (re-exported — the adapter contract)
    safe_fetch_csv,
    get_armored_session,
    get_active_session_info,
    build_committee_maps,
    resolve_committee_from_refid,
    notify_slack,
    session_follow_gate,
    HEADERS,
    SPREADSHEET_ID,
)
from lis_authorization import normalize_session_code  # noqa: F401  (5-digit LIS session code, e.g. "20261")
import datetime
import re

import calendar_worker as _cw

# LIS's per-bill event list: the same list LIS's own bill page shows (verified 2026-12-19, HB1532 and HB9 in 20271).
# One GET per bill, by LIS's own LegislationID (carried on every bill in the bill-list call the job already makes).
BILL_EVENTS_URL = "https://lis.virginia.gov/LegislationEvent/api/GetPublicLegislationEventHistoryListAsync"


def fetch_bill_events(http_session, legislation_id, session_code):
    """One bill's dated events from LIS, as history rows: [{action, date "M/D/YYYY", refid, code}] oldest day first,
    LIS's own order within a day.

    Structural fields only (Standard #3): `EventDate` (date), `ReferenceNumber` (the committee code the history file
    calls the refid, e.g. "H20"), `ChamberCode` (H/S; blank = the event names no chamber, like the history file's
    blank code field). Anything else in ChamberCode becomes "?", which the Action_Where census counts and alerts.
    Raises on a bad status or shape, so the caller counts the failure; an event with no readable date is skipped and
    counted in the returned list's `skipped_no_date` attribute.

    Two things the history file does for us and this list does not (measured 2026-12-28 on HB111, 20261, whose rows
    are in both; see assumptions_audit #219):
      * WITHDRAWN events stay in the list, stamped with a `DeletionDate`. The file leaves them out, so we do too, and
        count them (`skipped_withdrawn`). Shown, they read as actions that happened.
      * A roll call's number is not in `ReferenceNumber` (blank). It is the last part of the event's `VoteItem` link,
        and equals the file's refid. More than one number on an event is not guessed between: left blank, counted
        (`vote_number_unclear`). Voice votes carry no link here, so their number stays blank."""
    resp = http_session.get(BILL_EVENTS_URL, headers=_cw.LEGISLATION_EVENT_HEADERS,
                            params={"legislationID": legislation_id, "sessionCode": session_code}, timeout=15)
    resp.raise_for_status()
    payload = resp.json()
    events = payload.get("LegislationEvents") if isinstance(payload, dict) else None
    if not isinstance(events, list):
        raise ValueError(f"LegislationEvents missing or not a list (keys={list(payload)[:8] if isinstance(payload, dict) else type(payload).__name__})")
    dated = []
    skipped = withdrawn = unclear = 0
    for i, ev in enumerate(events):
        ev = ev if isinstance(ev, dict) else {}   # normalised once: a null/non-object event has no date -> skipped
        if ev.get("DeletionDate"):
            withdrawn += 1
            continue
        when = str(ev.get("EventDate") or "")[:10]
        try:
            day = datetime.date.fromisoformat(when)
        except ValueError:
            skipped += 1
            continue
        chamber = str(ev.get("ChamberCode") or "").strip().upper()
        refid = str(ev.get("ReferenceNumber") or "").strip().upper()
        if not refid:
            numbers = _vote_numbers(ev)
            unclear += len(numbers) > 1
            refid = next(iter(numbers)) if len(numbers) == 1 else ""
        dated.append((day, i, {
            "action": str(ev.get("Description") or "").strip(),
            "date": f"{day.month}/{day.day}/{day.year}",
            "refid": refid,
            "event_code": str(ev.get("EventCode") or "").strip().upper(),   # this and "to": kept for checking, shown nowhere
            "to": f"{ev.get('ReferenceType') or ''}:{ev.get('ReferenceID') or ''}",   # what the action points at
            "code": chamber if chamber in ("H", "S") else (" " if not chamber else "?"),
        }))
    # By day, then in LIS's OWN order, never by the clock time: LIS stamps many actions 00:00, so sorting by time put a
    # committee's assignment before the referral that sent the bill there (assumptions_audit #220). LIS's order is the
    # order its history file has: 49 of 49 shared actions on HB111 and SB102, checked 2026-12-28.
    dated.sort(key=lambda t: (t[0], t[1]))
    rows = _EventRows(r for _d, _i, r in dated if r["action"])
    rows.skipped_no_date, rows.skipped_withdrawn, rows.vote_number_unclear = skipped, withdrawn, unclear
    return rows


# .../vote-details/<bill>/<session>/<number>. A link of any other shape gives no number (gemini_review_patterns #96).
_VOTE_LINK = re.compile(r"/vote-details/[^/]+/[^/]+/([A-Za-z0-9]+)/?$")


def _vote_numbers(event):
    """The roll-call numbers an event links to, by LIS's own link type (`VoteItem`): {"H18V2613128"}, {"SV699"}..."""
    refs = event.get("BillHistoryReferences")
    links = [_VOTE_LINK.search(str(r.get("BillHistoryLink") or "")) for r in (refs if isinstance(refs, list) else [])
             if isinstance(r, dict) and r.get("ActionReferenceType") == "VoteItem"]
    return {m.group(1).upper() for m in links if m}


class _EventRows(list):
    """A list of history rows that also carries what was left out of it."""
    skipped_no_date = 0
    skipped_withdrawn = 0
    vote_number_unclear = 0


def committee_name_for_code(code):
    """LIS committee CODE ("S01") -> chamber-qualified name ("Senate Agriculture, ..."), or "" when unknown.

    Reads calendar_worker.COMMITTEE_CODE_MAP at CALL time: build_committee_maps() REBINDS that global from the
    Committee API each cycle, so a name imported once at module load would keep serving the static fallback."""
    return _cw.COMMITTEE_CODE_MAP.get(str(code).strip().upper(), "")

def committee_code_for_id(lis_id):
    """LIS's internal committee number ("26") -> its code ("S05"), or "". Read live, like committee_name_for_code."""
    return _cw.COMMITTEE_ID_TO_CODE.get(str(lis_id).strip(), "")


def blob_last_modified(url):
    """The Last-Modified LIS sent for a blob this process fetched and accepted (safe_fetch_csv records it only after
    the body passes its completeness and marker checks), or None. Read live: the dict fills as files are fetched.
    Zero extra requests -- feed_liveness judges the stamps the fetches already carried."""
    return _cw._blob_last_modified.get(url)


__all__ = ["safe_fetch_csv", "get_armored_session", "get_active_session_info", "build_committee_maps",
           "resolve_committee_from_refid", "notify_slack", "session_follow_gate", "HEADERS", "SPREADSHEET_ID",
           "normalize_session_code", "committee_name_for_code", "committee_code_for_id", "fetch_bill_events", "blob_last_modified"]
