"""ny_bill_tracker.py - New York OpenLegislation bill-record pipeline.

This is the first New York retune of the Virginia product backend. It keeps the
same lobbyist-facing output shape as `bill_tracker.py` where the data exists,
but swaps the source contract to New York State Senate OpenLegislation:

    https://legislation.nysenate.gov/api/3

The important source difference is explicit: OpenLeg's bill API carries a rich
bill record (status, actions, votes, sponsor, committees, summary), while its
public calendar/committee docs are Senate-centered and state that Assembly
calendar/committee data is not currently sent to OpenLeg. This module therefore
does NOT invent Assembly meeting coverage. It writes bill rows and a
machine-readable completeness object that names the current gaps.

Required env:
  NY_OPENLEG_API_KEY - free OpenLeg API key, passed as `key=` query param.

Optional env:
  NY_OPENLEG_SESSION_YEAR - optional: read this session instead of the current one (odd year).
  NY_OPENLEG_LIMIT - page size, max 1000 per docs; default 1000.
  NY_OPENLEG_MAX_PAGES - local/testing cap; unset means all pages.
  NY_BILL_TRACKER_TAB - destination tab; default NY_Bill_Tracker.
  NY_SPREADSHEET_ID - destination workbook for NY writes.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import os
import re
import time
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional, Tuple
from zoneinfo import ZoneInfo

import gspread
import requests

import publish_breaker
import session_copy


OPENLEG_BASE_URL = "https://legislation.nysenate.gov/api/3"
NY_BILL_TRACKER_TAB = os.environ.get("NY_BILL_TRACKER_TAB", "NY_Bill_Tracker")
# Q is intentionally left empty so the run-level completeness JSON is visually separated from row data.
NY_COMPLETENESS_CELL = "R1"
DEFAULT_TIMEOUT_SECONDS = 30
MAX_HTTP_ATTEMPTS = 3
RETRY_STATUS_CODES = {429, 500, 502, 503, 504}
TAIL_VERIFY_ROWS = 50
# 2026-12 OpenLeg contract change (audit #165): bill LISTING returns summaries only ("bill-info": actions, status,
# sponsor, milestones, signed/vetoed). These fields come only from the per-bill GET /bills/{year}/{printNo}, so they
# are fetched for new or changed bills and kept in a cache between runs (NY_CACHE_DIR, persisted by the workflow).
DETAIL_FIELDS = ("votes", "pastCommittees", "committeeAgendas", "vetoMessages", "approvalMessage")
NY_CACHE_DIR = os.environ.get("NY_CACHE_DIR", ".ny_cache")
DETAIL_SECONDS_DEFAULT = 2700      # per-run budget for per-bill fetches (~9,000 bills at ~0.3 s); job timeout is 60 min
DETAIL_PACE_SECONDS_DEFAULT = 0.2  # <= 5 requests/second to OpenLeg
UPDATES_OVERLAP = _dt.timedelta(days=1)
_PRINT_NO = re.compile(r"^[A-Z]{1,3}[0-9]{1,6}[A-Z]?$")
NY_SHEET_HEADER = [
    "Bill",
    "Title",
    "Status (LIS)",
    "Outcome",
    "Patron",
    "Patron ID",
    "Chamber",
    "Crossed Over",
    "Last Committee",
    "Referrals",
    "Last Action",
    "Latest Vote (JSON)",
    "Upcoming (JSON)",
    "History (JSON)",
    "Data As Of (UTC)",
    "Source",
]
CHAMBER_CODE_MAP = {
    "SENATE": "Senate",
    "SEN": "Senate",
    "ASSEMBLY": "Assembly",
    "ASM": "Assembly",
    "ASSEM": "Assembly",
}


class NYOpenLegError(RuntimeError):
    """Raised for source-contract or API failures that should keep last-known-good."""


def _alert(severity: str, category: str, message: str) -> None:
    """Visible alert path. Slack is best-effort; stdout is always written."""
    line = f"{severity} [NY_BILL_TRACKER/{category}] {message}"
    print(line)
    # Posted directly (requests is in requirements-ny.txt). It used to import calendar_worker.notify_slack, which
    # needs pandas: every NY alert failed to reach Slack (open_anti_patterns #17).
    url = os.environ.get("SLACK_WEBHOOK_URL")
    if not url:
        print("WARN [NY_BILL_TRACKER/UNKNOWN] Slack alert not delivered: SLACK_WEBHOOK_URL is not set")
        return
    try:
        resp = requests.post(url, json={"text": line[:3000]}, timeout=8)
        resp.raise_for_status()
    except Exception as slack_err:
        print(f"WARN [NY_BILL_TRACKER/UNKNOWN] Slack alert not delivered: {slack_err.__class__.__name__}")


def _openleg_error_body(resp: Any, api_key: str, limit: int = 300) -> str:
    """OpenLeg's error reason for the run log: its JSON `message`/`errorCode` when present, else the first `limit`
    characters of the body. The API key is redacted wherever it appears (a server may echo the request URL)."""
    try:
        text = resp.text or ""
    except Exception as read_err:                    # a body that cannot be read is itself reported, not hidden
        return f"<unreadable: {read_err.__class__.__name__}>"
    try:
        data: Any = json.loads(text)
    except ValueError:
        data = None                                   # not JSON: the raw text itself is the evidence, kept below
    if isinstance(data, dict) and (data.get("message") or data.get("errorCode")):
        text = json.dumps({k: data.get(k) for k in ("errorCode", "message", "errorData") if data.get(k) is not None})
    if api_key:
        text = text.replace(api_key, "<key>")
    text = " ".join(text.split())
    return (text[:limit] + "…") if len(text) > limit else (text or "<empty>")


def _clean_bill(value: Any) -> str:
    if value is None:
        return ""
    return str(value).replace(" ", "").upper().strip()


def _items(container: Any) -> List[Any]:
    """OpenLeg list wrappers are usually {'items': list|dict, 'size': n}."""
    if not container:
        return []
    if isinstance(container, list):
        return container
    if isinstance(container, dict):
        raw = container.get("items", [])
        if isinstance(raw, list):
            return raw
        if isinstance(raw, dict):
            return list(raw.values())
    return []


def _size(container: Any) -> int:
    if not container:
        return 0
    if isinstance(container, dict) and isinstance(container.get("size"), int):
        return int(container["size"])
    return len(_items(container))


def _safe_rate(numerator: int, denominator: int) -> float:
    if denominator <= 0:
        return 0.0
    return round(numerator / denominator, 4)


def _sort_key_for_action(action: Dict[str, Any]) -> Tuple[str, int]:
    date = str(action.get("date", "") or "")
    try:
        seq = int(action.get("sequenceNo", 0) or 0)
    except (TypeError, ValueError):
        seq = 0
    return date, seq


def _status_text(status: Dict[str, Any]) -> str:
    status_type = str(status.get("statusType", "") or "").strip()
    status_desc = str(status.get("statusDesc", "") or "").strip()
    return status_desc or status_type


def _norm_chamber(value: Any) -> str:
    code = str(value or "").strip().upper()
    return CHAMBER_CODE_MAP.get(code, "")


def _has_unknown_chamber(value: Any) -> bool:
    return bool(str(value or "").strip()) and not _norm_chamber(value)


def _product_chamber(ny_chamber: str) -> str:
    if ny_chamber == "Assembly":
        return "House"
    if ny_chamber == "Senate":
        return "Senate"
    return ""


def _member_name(member: Any) -> str:
    if not isinstance(member, dict):
        return ""
    return str(member.get("fullName") or member.get("shortName") or "").strip()


def _vote_tally(vote: Dict[str, Any]) -> Dict[str, Any]:
    """Summarize OpenLeg memberVotes without classifying the vote result."""
    buckets: Dict[str, int] = {}
    member_votes = vote.get("memberVotes", {})
    raw_items = member_votes.get("items", {}) if isinstance(member_votes, dict) else {}
    if isinstance(raw_items, dict):
        for code, bucket in raw_items.items():
            if isinstance(bucket, dict) and isinstance(bucket.get("size"), int):
                buckets[str(code)] = int(bucket["size"])
            else:
                buckets[str(code)] = len(_items(bucket))
    aye = buckets.get("AYE", 0) + buckets.get("AYEWR", 0)
    nay = buckets.get("NAY", 0)
    tally = f"{aye}-Y {nay}-N" if buckets else ""
    return {"tally": tally, "breakdown": buckets}


def _latest_vote(votes_container: Any) -> Dict[str, Any]:
    votes = [v for v in _items(votes_container) if isinstance(v, dict)]
    if not votes:
        return {"tally": "", "location": "", "date": ""}
    votes.sort(key=lambda v: str(v.get("voteDate", "") or ""))
    latest = votes[-1]
    committee = latest.get("committee") if isinstance(latest.get("committee"), dict) else {}
    tally = _vote_tally(latest)
    location = committee.get("name") or latest.get("voteType") or ""
    if committee.get("chamber") and committee.get("name"):
        location = f"{_norm_chamber(committee.get('chamber'))} {committee.get('name')}"
    return {
        "tally": tally["tally"],
        "location": str(location).strip(),
        "date": str(latest.get("voteDate", "") or "").strip(),
        "breakdown": tally["breakdown"],
        "vote_type": str(latest.get("voteType", "") or "").strip(),
    }


def _derive_position(item: Dict[str, Any], history: List[Dict[str, str]]) -> Dict[str, Any]:
    bill_type = item.get("billType") if isinstance(item.get("billType"), dict) else {}
    origin_chamber_raw = bill_type.get("chamber")
    origin_chamber = _norm_chamber(origin_chamber_raw)
    current_ny_chamber = origin_chamber
    status = item.get("status") if isinstance(item.get("status"), dict) else {}
    past_committees = [c for c in _items(item.get("pastCommittees")) if isinstance(c, dict)]

    last_committee = str(status.get("committeeName") or "").strip()
    if not last_committee and past_committees:
        past_committees.sort(key=lambda c: str(c.get("referenceDate", "") or ""))
        last_committee = str(past_committees[-1].get("name") or "").strip()

    distinct = []
    unknown_past_committee_chambers = 0
    for committee in sorted(past_committees, key=lambda c: str(c.get("referenceDate", "") or "")):
        raw_committee_chamber = str(committee.get("chamber") or "").strip()
        committee_chamber = _norm_chamber(raw_committee_chamber)
        if raw_committee_chamber and not committee_chamber:
            unknown_past_committee_chambers += 1
        if committee_chamber:
            current_ny_chamber = committee_chamber
        name = str(committee.get("name") or "").strip()
        key = (committee_chamber or raw_committee_chamber, name)
        if name and (not distinct or distinct[-1] != key):
            distinct.append(key)

    for action in history:
        action_chamber = action.get("chamber")
        if action_chamber in ("Senate", "Assembly"):
            current_ny_chamber = action_chamber

    if origin_chamber == "Senate":
        crossed = any(h.get("chamber") == "Assembly" for h in history)
    elif origin_chamber == "Assembly":
        crossed = any(h.get("chamber") == "Senate" for h in history)
    else:
        crossed = False

    return {
        "current_chamber": _product_chamber(current_ny_chamber),
        "current_chamber_ny": current_ny_chamber,
        "origin_chamber": _product_chamber(origin_chamber),
        "origin_chamber_ny": origin_chamber,
        "origin_chamber_raw": str(origin_chamber_raw or "").strip(),
        "crossed_over": crossed,
        "last_committee": last_committee,
        "referral_count": len(distinct),
        "unknown_past_committee_chamber_count": unknown_past_committee_chambers,
    }


def _derive_outcome(item: Dict[str, Any]) -> Tuple[str, str]:
    """Return (outcome, source) from structural OpenLeg fields only."""
    if bool(item.get("signed")):
        return "signed", "signed_boolean"
    if _size(item.get("vetoMessages")):
        return "vetoed", "veto_messages"
    return "unknown_structural", "unresolved_structural"


def _history(item: Dict[str, Any]) -> List[Dict[str, str]]:
    actions = [a for a in _items(item.get("actions")) if isinstance(a, dict)]
    actions.sort(key=_sort_key_for_action)
    history = []
    for action in actions:
        action_text = str(action.get("text", "") or "").strip()
        raw_chamber = str(action.get("chamber", "") or "").strip()
        normalized_chamber = _norm_chamber(raw_chamber)
        entry = {
            "action": action_text,
            "date": str(action.get("date", "") or "").strip(),
            "chamber": normalized_chamber,
        }
        if not action_text:
            entry["action_missing"] = True
        if raw_chamber and not normalized_chamber:
            entry["chamber_raw"] = raw_chamber
        history.append(entry)
    return history


def _agenda_refs(item: Dict[str, Any]) -> List[Dict[str, str]]:
    refs = []
    for agenda_ref in _items(item.get("committeeAgendas")):
        if not isinstance(agenda_ref, dict):
            continue
        agenda_id = agenda_ref.get("agendaId") if isinstance(agenda_ref.get("agendaId"), dict) else {}
        committee_id = agenda_ref.get("committeeId") if isinstance(agenda_ref.get("committeeId"), dict) else {}
        raw_chamber = str(committee_id.get("chamber", "") or "").strip()
        normalized_chamber = _norm_chamber(raw_chamber)
        ref = {
            "year": str(agenda_id.get("year", "") or ""),
            "agenda_number": str(agenda_id.get("number", "") or ""),
            "committee": str(committee_id.get("name", "") or ""),
            "chamber": normalized_chamber,
        }
        if raw_chamber and not normalized_chamber:
            ref["chamber_raw"] = raw_chamber
        refs.append(ref)
    return refs


def _health_status(findings: List[Dict[str, Any]]) -> str:
    severities = {str(f.get("severity", "")).upper() for f in findings}
    if "CRITICAL" in severities:
        return "CRITICAL"
    if "WARN" in severities:
        return "WARN"
    return "INFO"


def _build_health(counters: Dict[str, int], records_written: int) -> Dict[str, Any]:
    findings: List[Dict[str, Any]] = []
    if counters["skipped_malformed_bill"]:
        findings.append({
            "severity": "CRITICAL",
            "code": "MALFORMED_BILL_ID",
            "count": counters["skipped_malformed_bill"],
            "denominator": counters["bills_seen"],
            "message": "OpenLeg returned bill records without a usable bill number; skipped rows require source-contract review.",
        })

    unknown_outcomes = counters.get("outcome_source_unresolved_structural", 0)
    if unknown_outcomes:
        findings.append({
            "severity": "WARN",
            "code": "UNKNOWN_STRUCTURAL_OUTCOME",
            "count": unknown_outcomes,
            "denominator": records_written,
            "message": "No durable structural terminal-outcome field mapped for these bills; raw status is retained for display only.",
        })

    unknown_chambers = (
        counters.get("unknown_origin_chamber", 0)
        + counters.get("unknown_action_chamber", 0)
        + counters.get("unknown_agenda_chamber", 0)
        + counters.get("unknown_past_committee_chamber", 0)
    )
    if unknown_chambers:
        findings.append({
            "severity": "WARN",
            "code": "UNKNOWN_CHAMBER_VALUE",
            "count": unknown_chambers,
            "denominator": records_written,
            "message": "One or more chamber codes were outside the Senate/Assembly structural mapping and were preserved as raw provenance.",
        })

    if counters.get("source_url_missing_session", 0):
        findings.append({
            "severity": "WARN",
            "code": "SOURCE_URL_MISSING_SESSION",
            "count": counters["source_url_missing_session"],
            "denominator": records_written,
            "message": "OpenLeg records without session values cannot receive a public nysenate.gov bill URL.",
        })

    if counters.get("missing_action_text", 0):
        findings.append({
            "severity": "WARN",
            "code": "MISSING_ACTION_TEXT",
            "count": counters["missing_action_text"],
            "denominator": records_written,
            "message": "One or more OpenLeg action records lacked text; the row is preserved with action_missing=true.",
        })

    return {
        "status": _health_status(findings),
        "findings": findings,
        "thresholds": {
            "skipped_malformed_bill": 0,
            "unknown_chamber_value": 0,
            "source_url_missing_session": 0,
            "missing_action_text": 0,
            "unknown_structural_outcome": "review every run until terminal outcome mapping is structurally complete",
        },
    }


def _retry_delay_seconds(resp: Optional[requests.Response], attempt: int) -> float:
    if resp is not None:
        retry_after = resp.headers.get("Retry-After")
        if retry_after:
            try:
                return min(30.0, max(1.0, float(retry_after)))
            except ValueError:
                pass
    return min(8.0, 2.0 ** (attempt - 1))


def bill_to_record(item: Dict[str, Any], fetched_at_utc: str) -> Tuple[Dict[str, Any], Dict[str, int]]:
    """Flatten one OpenLeg bill response into the product row shape plus per-row counters."""
    bill = _clean_bill(item.get("basePrintNo") or item.get("printNo"))
    status = item.get("status") if isinstance(item.get("status"), dict) else {}
    sponsor = item.get("sponsor") if isinstance(item.get("sponsor"), dict) else {}
    sponsor_member = sponsor.get("member") if isinstance(sponsor.get("member"), dict) else {}
    history = _history(item)
    position = _derive_position(item, history)
    outcome, outcome_source = _derive_outcome(item)
    agenda_refs = _agenda_refs(item)

    last_action_date = ""
    if history:
        last_action_date = history[-1]["date"]
    elif status.get("actionDate"):
        last_action_date = str(status.get("actionDate") or "").strip()

    counters = {
        "has_actions": 1 if history else 0,
        "has_votes": 1 if _size(item.get("votes")) else 0,
        "has_sponsor": 1 if _member_name(sponsor_member) else 0,
        "has_summary": 1 if str(item.get("summary", "") or "").strip() else 0,
        "committee_agenda_refs": len(agenda_refs),
        "missing_action_text": sum(1 for h in history if h.get("action_missing")),
        "unknown_origin_chamber": 1 if _has_unknown_chamber(position["origin_chamber_raw"]) else 0,
        "unknown_action_chamber": sum(1 for h in history if h.get("chamber_raw")),
        "unknown_agenda_chamber": sum(1 for r in agenda_refs if r.get("chamber_raw")),
        "unknown_past_committee_chamber": position["unknown_past_committee_chamber_count"],
        f"outcome_source_{outcome_source}": 1,
    }
    session = item.get("session")
    counters["source_url_missing_session"] = 1 if bill and not session else 0
    source_url = f"https://www.nysenate.gov/legislation/bills/{session}/{bill}" if bill and session else ""
    record = {
        "bill": bill,
        "title": str(item.get("title", "") or "").strip(),
        "status_lis": _status_text(status),
        "outcome": outcome,
        "patron": _member_name(sponsor_member),
        "patron_id": str(sponsor_member.get("memberId", "") or "").strip() if sponsor_member else "",
        "chamber": position["current_chamber"],
        "crossed_over": position["crossed_over"],
        "last_committee": position["last_committee"],
        "referral_count": position["referral_count"],
        "latest_vote": _latest_vote(item.get("votes")),
        "upcoming": [],
        "last_action_date": last_action_date,
        "history": history,
        "data_as_of_utc": fetched_at_utc,
        "source": "NY OpenLegislation",
        "source_url": source_url,
        "ny_summary": str(item.get("summary", "") or "").strip(),
        "ny_origin_chamber": position["origin_chamber_ny"],
        "ny_current_chamber": position["current_chamber_ny"],
        "ny_origin_chamber_raw": position["origin_chamber_raw"],
        "ny_agenda_refs": agenda_refs,
    }
    return record, counters


@dataclass
class NYOpenLegClient:
    api_key: str
    base_url: str = OPENLEG_BASE_URL
    timeout: int = DEFAULT_TIMEOUT_SECONDS

    def __post_init__(self) -> None:
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "bill-tracker-ny-engine/0.1 (+https://github.com/tucker2331-design/bill-tracker)",
            "Accept": "application/json",
        })

    def get_json(self, path: str, **params: Any) -> Dict[str, Any]:
        if not self.api_key:
            raise NYOpenLegError("NY_OPENLEG_API_KEY is not set")
        merged = dict(params)
        merged["key"] = self.api_key
        url = f"{self.base_url}{path}"
        last_error: Optional[str] = None
        for attempt in range(1, MAX_HTTP_ATTEMPTS + 1):
            resp: Optional[requests.Response] = None
            try:
                resp = self.session.get(url, params=merged, timeout=self.timeout)
                if resp.status_code in RETRY_STATUS_CODES and attempt < MAX_HTTP_ATTEMPTS:
                    time.sleep(_retry_delay_seconds(resp, attempt))
                    continue
                if resp.status_code == 429:
                    raise NYOpenLegError("OpenLeg returned 429 rate-limit response after retries")
                resp.raise_for_status()
                payload = resp.json()
                if not isinstance(payload, dict):
                    raise NYOpenLegError(f"OpenLeg response for {path} was not a JSON object")
                if payload.get("success") is False:
                    raise NYOpenLegError(f"OpenLeg reported failure for {path}: {payload.get('message')}")
                return payload
            except requests.RequestException as err:
                error_response = getattr(err, "response", None)
                status = getattr(error_response, "status_code", None)
                last_error = err.__class__.__name__
                if status is not None:
                    last_error = f"{last_error} status={status}"
                    # OpenLeg says WHY in the body ({"success": false, "message": ..., "errorCode": ...}). Without it
                    # a 400 is undiagnosable from the run log (2026-12-02 → 12-14, audit #165). Key redacted.
                    last_error += f" body={_openleg_error_body(error_response, self.api_key)}"
                if attempt < MAX_HTTP_ATTEMPTS:
                    time.sleep(_retry_delay_seconds(resp, attempt))
                    continue
                break
        shown = {k: v for k, v in params.items()}          # the request's own params; the key is never in them
        raise NYOpenLegError(
            f"OpenLeg request for {path} {shown} failed after {MAX_HTTP_ATTEMPTS} attempts: "
            f"{last_error or 'unknown error'}"
        )

    def iter_bills(
        self,
        session_year: int,
        *,
        full: bool = False,
        limit: int = 1000,
        max_pages: Optional[int] = None,
    ) -> Iterable[Dict[str, Any]]:
        limit = max(1, min(1000, int(limit)))
        offset = 1
        pages = 0
        while True:
            if full:
                # OpenLeg answers full=true with HTTP 400 since 2026-12 (audit #165); detail comes per bill.
                raise NYOpenLegError("OpenLeg bill listing no longer returns full bills; use get_bill per bill")
            payload = self.get_json(
                f"/bills/{session_year}",
                limit=limit,
                offset=offset,
            )
            result = payload.get("result") if isinstance(payload.get("result"), dict) else {}
            items = _items(result)
            if payload.get("total") is None or payload.get("offsetEnd") is None:
                raise NYOpenLegError("OpenLeg response missing pagination metadata")
            total = int(payload["total"])
            offset_end = int(payload["offsetEnd"])
            if not items:
                if offset_end < total:
                    raise NYOpenLegError(
                        f"OpenLeg returned an empty page before the declared end "
                        f"(offset={offset}, offsetEnd={offset_end}, total={total})"
                    )
                break
            for item in items:
                if not isinstance(item, dict):
                    raise NYOpenLegError(f"OpenLeg bill item at offset {offset} was not a JSON object")
                yield item
            pages += 1
            if offset_end >= total:
                break
            if max_pages is not None and pages >= max_pages:
                break
            offset = offset_end + 1
            time.sleep(0.2)

    def get_bill(self, session_year: int, print_no: str) -> Dict[str, Any]:
        """The full bill (votes, past committees, agendas, veto messages) for one base print number."""
        payload = self.get_json(f"/bills/{session_year}/{print_no}")
        result = payload.get("result")
        if not isinstance(result, dict):
            raise NYOpenLegError(f"OpenLeg bill {session_year}/{print_no} came back without a bill object")
        got = _clean_bill(result.get("basePrintNo") or result.get("printNo"))
        if got != print_no:
            raise NYOpenLegError(f"OpenLeg answered {session_year}/{print_no} with bill {got!r}")
        return result

    def updated_bills(self, session_year: int, since: _dt.datetime, until: _dt.datetime) -> List[str]:
        """Base print numbers of this session's bills OpenLeg processed an update for in [since, until]."""
        out: List[str] = []
        offset = 1
        frm, to = since.strftime("%Y-%m-%dT%H:%M:%S"), until.strftime("%Y-%m-%dT%H:%M:%S")
        while True:
            payload = self.get_json(f"/bills/updates/{frm}/{to}", limit=1000, offset=offset)
            if payload.get("total") is None or payload.get("offsetEnd") is None:
                raise NYOpenLegError("OpenLeg bill-updates response missing pagination metadata")
            items = _items(payload.get("result"))
            for item in items:
                ident = item.get("id") if isinstance(item, dict) else None
                if not isinstance(ident, dict) or not (ident.get("basePrintNo") or ident.get("printNo")):
                    # Fail closed: an update we cannot attribute would be a change we silently miss.
                    raise NYOpenLegError(f"OpenLeg bill-update item has no bill id (keys: "
                                         f"{sorted(ident) if isinstance(ident, dict) else type(ident).__name__})")
                if str(ident.get("session", "")) == str(session_year):
                    out.append(_clean_bill(ident.get("basePrintNo") or ident.get("printNo")))
            total, offset_end = int(payload["total"]), int(payload["offsetEnd"])
            if not items or offset_end >= total:
                if not items and offset_end < total:
                    raise NYOpenLegError(f"OpenLeg bill-updates page empty before the declared end ({offset_end}/{total})")
                break
            offset = offset_end + 1
            time.sleep(0.2)
        return out


def _compact_detail(bill: Dict[str, Any]) -> Dict[str, Any]:
    """The detail fields, with each vote's member lists reduced to per-code COUNTS — all `_vote_tally` reads. A full
    roll call per vote would make the cache ~1 GB; the counts keep it to the size of the fields the record uses."""
    detail = {f: bill.get(f) for f in DETAIL_FIELDS}
    votes = []
    for v in _items(bill.get("votes")):
        if not isinstance(v, dict):
            continue
        mv = v.get("memberVotes") if isinstance(v.get("memberVotes"), dict) else {}
        raw = mv.get("items") if isinstance(mv.get("items"), dict) else {}
        counts = {str(code): {"size": (int(b["size"]) if isinstance(b, dict) and isinstance(b.get("size"), int)
                                       else len(_items(b)))} for code, b in raw.items()}
        votes.append({"voteDate": v.get("voteDate"), "voteType": v.get("voteType"), "committee": v.get("committee"),
                      "memberVotes": {"items": counts}})
    detail["votes"] = {"items": votes, "size": len(votes)}
    return detail


def _fingerprint(summary: Dict[str, Any]) -> str:
    """What the summary listing says about a bill's state. A change means the cached detail may be stale."""
    status = summary.get("status") if isinstance(summary.get("status"), dict) else {}
    parts = [summary.get("activeVersion"), _size(summary.get("actions")), _size(summary.get("milestones")),
             status.get("statusType"), status.get("actionDate"), status.get("committeeName"), status.get("billCalNo"),
             summary.get("signed"), summary.get("vetoed"), summary.get("adopted"), summary.get("substitutedBy")]
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:16]


class NYDetailCache:
    """Per-bill detail fields between runs: <root>/<session>/bills/<printNo>.json = {"fp", "detail"} plus meta.json
    ({"updates_seen_utc", "pending"} — see attach_details). Files are written whole (temp + rename). An unreadable file is a miss,
    COUNTED in `corrupt` — never a silent hit."""

    def __init__(self, root: str, session_year: int) -> None:
        self.base = os.path.join(root, str(session_year))
        self.dir = os.path.join(self.base, "bills")
        os.makedirs(self.dir, exist_ok=True)
        self.corrupt = 0

    def _path(self, print_no: str) -> str:
        if not _PRINT_NO.match(print_no):
            raise NYOpenLegError(f"refusing to cache an unexpected print number {print_no!r}")
        return os.path.join(self.dir, f"{print_no}.json")

    @staticmethod
    def _write(path: str, data: Dict[str, Any]) -> None:
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, separators=(",", ":"))
        os.replace(tmp, path)

    def get(self, print_no: str) -> Optional[Dict[str, Any]]:
        try:
            with open(self._path(print_no), encoding="utf-8") as f:
                data = json.load(f)
        except FileNotFoundError:
            return None
        except (OSError, ValueError):
            self.corrupt += 1
            return None
        if not isinstance(data, dict) or not isinstance(data.get("detail"), dict) or "fp" not in data:
            self.corrupt += 1
            return None
        return data

    def put(self, print_no: str, fp: str, detail: Dict[str, Any]) -> None:
        self._write(self._path(print_no), {"fp": fp, "detail": detail})

    def meta(self) -> Dict[str, Any]:
        try:
            with open(os.path.join(self.base, "meta.json"), encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
        except FileNotFoundError:
            return {}
        except (OSError, ValueError):
            self.corrupt += 1
            return {}

    def set_meta(self, **values: Any) -> None:
        data = self.meta()
        data.update(values)
        self._write(os.path.join(self.base, "meta.json"), data)


def _parse_utc(value: Any) -> Optional[_dt.datetime]:
    try:
        return _dt.datetime.strptime(str(value), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=_dt.timezone.utc)
    except (TypeError, ValueError):
        return None


def attach_details(
    client: NYOpenLegClient,
    session_year: int,
    summaries: List[Dict[str, Any]],
    cache: NYDetailCache,
    *,
    budget_seconds: float = DETAIL_SECONDS_DEFAULT,
    pace_seconds: float = DETAIL_PACE_SECONDS_DEFAULT,
    complete_universe: bool = True,
    now: Optional[_dt.datetime] = None,
    clock=time.monotonic,
) -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
    """Merge each summary with its detail fields. A bill needs a fresh fetch when it is not cached, it is PENDING (an
    OpenLeg update listed it and no fetch has landed since), or its summary fingerprint changed. Fetches stop at
    `budget_seconds`; a bill still needing one is `detail_missing` (its merged item carries NO detail, so nothing stale
    is shown) and the caller must not publish.

    Two separate pieces of state (Codex #284 — one watermark must not mean two things):
      • `updates_seen_utc` — how far the updates feed has been READ. It advances as soon as the feed is read (the
        bills it lists go into `pending` first), so a large batch is never re-listed run after run.
      • `pending` — bills an update named that still need a fetch. Drained one successful fetch at a time, across as
        many runs as the budget needs. A capped run (`complete_universe=False`) never drops entries for bills outside
        its pages; a full run drops pending bills no longer in the universe, counted."""
    now = now or _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0)
    stats = {"detail_cache_hit": 0, "detail_needed_new": 0, "detail_needed_updated": 0,
             "detail_needed_fingerprint_only": 0, "detail_fetched": 0, "detail_fetch_failed": 0,
             "detail_missing": 0, "detail_updates_listed": 0, "detail_pending_dropped_outside_universe": 0}
    meta = cache.meta()
    pending = {str(p) for p in (meta.get("pending") or []) if isinstance(p, str)}
    seen = _parse_utc(meta.get("updates_seen_utc"))
    if seen is not None:
        listed = client.updated_bills(session_year, seen - UPDATES_OVERLAP, now)
        stats["detail_updates_listed"] = len(set(listed))
        pending |= set(listed)
    # Persist what the feed said BEFORE fetching: a crash mid-fetch keeps the pending set and the read position.
    # First run (no position yet): every bill is new anyway; the feed is read from this moment on.
    cache.set_meta(updates_seen_utc=now.strftime("%Y-%m-%dT%H:%M:%SZ"), pending=sorted(pending))

    need: List[Tuple[str, str]] = []
    cached: Dict[str, Dict[str, Any]] = {}
    universe = set()
    for summary in summaries:
        pn = _clean_bill(summary.get("basePrintNo") or summary.get("printNo"))
        if not pn:
            continue                                 # counted as skipped_malformed_bill by the record builder
        universe.add(pn)
        fp = _fingerprint(summary)
        entry = cache.get(pn)
        if entry is None:
            stats["detail_needed_new"] += 1
            need.append((pn, fp))
        elif pn in pending:
            stats["detail_needed_updated"] += 1
            need.append((pn, fp))
        elif entry["fp"] != fp:
            stats["detail_needed_fingerprint_only"] += 1    # changed but not in the updates feed: watch this count
            need.append((pn, fp))
        else:
            stats["detail_cache_hit"] += 1
            cached[pn] = entry["detail"]

    started = clock()
    for n, (pn, fp) in enumerate(need):
        if clock() - started >= budget_seconds:
            break
        try:
            bill = client.get_bill(session_year, pn)
        except NYOpenLegError as err:
            stats["detail_fetch_failed"] += 1
            print(f"WARN [NY_BILL_TRACKER/API_FAILURE] detail fetch failed for {pn}: {err}")
            continue
        detail = _compact_detail(bill)
        cache.put(pn, fp, detail)
        cached[pn] = detail
        pending.discard(pn)
        stats["detail_fetched"] += 1
        if pace_seconds and n + 1 < len(need):
            time.sleep(pace_seconds)

    if complete_universe:
        gone = pending - universe
        stats["detail_pending_dropped_outside_universe"] = len(gone)
        pending -= gone
    cache.set_meta(pending=sorted(pending))
    stats["detail_pending"] = len(pending)

    merged: List[Dict[str, Any]] = []
    for summary in summaries:
        item = dict(summary)
        pn = _clean_bill(summary.get("basePrintNo") or summary.get("printNo"))
        if pn in cached:
            item.update(cached[pn])
        elif pn:
            stats["detail_missing"] += 1
        merged.append(item)
    stats["detail_cache_corrupt"] = cache.corrupt
    return merged, stats


def build_ny_bill_records(
    client: NYOpenLegClient,
    session_year: int,
    *,
    limit: int = 1000,
    max_pages: Optional[int] = None,
    cache: Optional[NYDetailCache] = None,
    budget_seconds: float = DETAIL_SECONDS_DEFAULT,
    pace_seconds: float = DETAIL_PACE_SECONDS_DEFAULT,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """`cache` given (production): the listing's summaries are merged with per-bill detail (attach_details).
    `cache` None: the client's items are used as they come (fixtures that already hold full bills)."""
    fetched_at = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    records: List[Dict[str, Any]] = []
    counters: Dict[str, int] = {
        "bills_seen": 0,
        "skipped_malformed_bill": 0,
        "has_actions": 0,
        "has_votes": 0,
        "has_sponsor": 0,
        "has_summary": 0,
        "committee_agenda_refs": 0,
        "missing_action_text": 0,
        "unknown_origin_chamber": 0,
        "unknown_action_chamber": 0,
        "unknown_agenda_chamber": 0,
        "unknown_past_committee_chamber": 0,
        "source_url_missing_session": 0,
    }

    items: Iterable[Dict[str, Any]] = client.iter_bills(session_year, full=False, limit=limit, max_pages=max_pages)
    detail_stats: Dict[str, int] = {}
    if cache is not None:
        items, detail_stats = attach_details(client, session_year, list(items), cache,
                                             budget_seconds=budget_seconds, pace_seconds=pace_seconds,
                                             complete_universe=max_pages is None)
    for item in items:
        counters["bills_seen"] += 1
        record, row_counters = bill_to_record(item, fetched_at)
        if not record["bill"]:
            counters["skipped_malformed_bill"] += 1
            continue
        for key, value in row_counters.items():
            counters[key] = counters.get(key, 0) + value
        records.append(record)

    if not records:
        raise NYOpenLegError("OpenLeg bill universe came back empty - refusing to overwrite")

    unknown_outcome = counters.get("outcome_source_unresolved_structural", 0)
    unknown_chamber = (
        counters["unknown_origin_chamber"]
        + counters["unknown_action_chamber"]
        + counters["unknown_agenda_chamber"]
        + counters["unknown_past_committee_chamber"]
    )
    completeness = {
        "state": "NY",
        "source": "NY OpenLegislation",
        "session_year": session_year,
        "records_written": len(records),
        "bills_seen": counters["bills_seen"],
        "skipped_malformed_bill": counters["skipped_malformed_bill"],
        "has_actions": counters["has_actions"],
        "has_actions_rate": _safe_rate(counters["has_actions"], len(records)),
        "has_votes": counters["has_votes"],
        "has_votes_rate": _safe_rate(counters["has_votes"], len(records)),
        "patron_present": counters["has_sponsor"],
        "patron_missing": len(records) - counters["has_sponsor"],
        "patron_present_rate": _safe_rate(counters["has_sponsor"], len(records)),
        "summary_present": counters["has_summary"],
        "summary_present_rate": _safe_rate(counters["has_summary"], len(records)),
        "committee_agenda_refs": counters["committee_agenda_refs"],
        "unknown_structural_outcome": unknown_outcome,
        "unknown_structural_outcome_rate": _safe_rate(unknown_outcome, len(records)),
        "unknown_chamber_value": unknown_chamber,
        "missing_action_text": counters.get("missing_action_text", 0),
        "source_url_missing_session": counters["source_url_missing_session"],
        # per-bill detail (2026-12 contract, audit #165); empty when built from full fixture items
        **detail_stats,
        "outcome_sources": {
            key.replace("outcome_source_", ""): value
            for key, value in sorted(counters.items())
            if key.startswith("outcome_source_")
        },
        "health": _build_health(counters, len(records)),
        "calendar_scope_note": (
            "OpenLeg bill records include committeeAgendas references, but this engine does not yet "
            "claim full NY meeting coverage. Official OpenLeg docs describe Senate calendar/committee "
            "coverage and state Assembly calendar/committee data is not currently sent to OpenLeg."
        ),
        "checked_at_utc": fetched_at,
    }
    return records, completeness


def _spreadsheet_id() -> str:
    sheet_id = os.environ.get("NY_SPREADSHEET_ID", "").strip()
    if not sheet_id:
        raise RuntimeError(
            "NY_SPREADSHEET_ID not set. Refusing to write New York output without an explicit "
            "NY workbook/sheet target."
        )
    return sheet_id


def runtime_requirements(*, write: bool) -> List[Dict[str, str]]:
    """Return missing/ready runtime inputs without making network calls."""
    checks = [
        {
            "name": "NY_OPENLEG_API_KEY",
            "required_for": "fetch/dry-run/write",
            "status": "ok" if os.environ.get("NY_OPENLEG_API_KEY", "").strip() else "missing",
            "how_to_get": "Create a free New York OpenLegislation API key and set this env var.",
        },
    ]
    if write:
        checks.extend([
            {
                "name": "NY_SPREADSHEET_ID",
                "required_for": "write",
                "status": "ok" if os.environ.get("NY_SPREADSHEET_ID", "").strip() else "missing",
                "how_to_get": "Create/choose the New York Google Sheet and set its spreadsheet ID.",
            },
            {
                "name": "GCP_CREDENTIALS",
                "required_for": "write",
                "status": "ok" if os.environ.get("GCP_CREDENTIALS", "").strip() else "missing",
                "how_to_get": "Use the same service-account JSON pattern as the Virginia workers, shared with the NY sheet.",
            },
        ])
    return checks


def print_runtime_requirements(*, write: bool) -> bool:
    checks = runtime_requirements(write=write)
    print(json.dumps({"write": write, "requirements": checks}, indent=2))
    return all(c["status"] == "ok" for c in checks)


def _sheet_rows(records: List[Dict[str, Any]]) -> List[List[Any]]:
    return [NY_SHEET_HEADER] + [[
        r["bill"], r["title"], r["status_lis"], r["outcome"], r["patron"], r["patron_id"],
        r["chamber"], "yes" if r["crossed_over"] else "no", r["last_committee"],
        r["referral_count"], r["last_action_date"],
        json.dumps(r["latest_vote"], ensure_ascii=False),
        json.dumps(r["upcoming"], ensure_ascii=False),
        json.dumps(r["history"], ensure_ascii=False),
        r["data_as_of_utc"], r["source"],
    ] for r in records]


def _pad_row(row: List[Any], width: int) -> List[str]:
    values = ["" if value is None else str(value) for value in row[:width]]
    return values + [""] * (width - len(values))


def _verify_written_sheet(
    ws: Any,
    records: List[Dict[str, Any]],
    completeness: Dict[str, Any],
    *,
    clear_rows: Optional[int] = None,
) -> Dict[str, Any]:
    expected_rows = len(records) + 1
    tail_limit_row = expected_rows + TAIL_VERIFY_ROWS
    tail_end_row = max(min(clear_rows or tail_limit_row, tail_limit_row), expected_rows)
    expected_bills = [str(r["bill"]) for r in records]

    row1 = ws.row_values(1)
    header = _pad_row(row1, len(NY_SHEET_HEADER))
    if header != NY_SHEET_HEADER:
        raise RuntimeError("NY sheet read-back failed: header row does not match writer contract")

    raw_completeness = _pad_row(row1, 18)[17]
    try:
        written_completeness = json.loads(raw_completeness)
    except json.JSONDecodeError as err:
        raise RuntimeError("NY sheet read-back failed: R1 completeness JSON is not parseable") from err
    if not isinstance(written_completeness, dict):
        raise RuntimeError("NY sheet read-back failed: R1 completeness JSON is not an object")

    for key in ("state", "source", "session_year", "records_written", "bills_seen", "checked_at_utc"):
        if written_completeness.get(key) != completeness.get(key):
            raise RuntimeError(f"NY sheet read-back failed: R1 completeness mismatch for {key}")
    written_health = written_completeness.get("health")
    expected_health = completeness.get("health")
    if not isinstance(written_health, dict) or not isinstance(expected_health, dict):
        raise RuntimeError("NY sheet read-back failed: R1 health object mismatch")
    if written_health.get("status") != expected_health.get("status"):
        raise RuntimeError("NY sheet read-back failed: R1 health status mismatch")

    bill_rows = ws.get_values(f"A2:A{expected_rows}") or []
    actual_bills = [_pad_row(row, 1)[0] for row in bill_rows]
    if actual_bills != expected_bills:
        raise RuntimeError(
            f"NY sheet read-back failed: bill column mismatch "
            f"({len(actual_bills)} read back, {len(expected_bills)} expected)"
        )

    if tail_end_row > expected_rows:
        tail_values = ws.get_values(f"A{expected_rows + 1}:R{tail_end_row}") or []
        stale_tail_cells = sum(1 for row in tail_values for value in row if str(value or "").strip())
        if stale_tail_cells:
            raise RuntimeError("NY sheet read-back failed: stale cells remain below the active payload")

    return {
        "verified_rows": expected_rows,
        "verified_bills": len(expected_bills),
        "verified_tail_through_row": tail_end_row,
        "health_status": written_health.get("status", ""),
        "checked_at_utc": written_completeness.get("checked_at_utc", ""),
    }


def write_ny_bill_tracker(records: List[Dict[str, Any]], completeness: Dict[str, Any]) -> Dict[str, Any]:
    creds_json = os.environ.get("GCP_CREDENTIALS")
    if not creds_json:
        raise RuntimeError("GCP_CREDENTIALS not set")
    gc = gspread.service_account_from_dict(
        json.loads(creds_json),
        scopes=["https://www.googleapis.com/auth/spreadsheets"],
    )
    sheet = gc.open_by_key(_spreadsheet_id())

    rows = _sheet_rows(records)
    need_rows, need_cols = len(rows) + 50, 18

    try:
        ws = sheet.worksheet(NY_BILL_TRACKER_TAB)
        prior = publish_breaker.read_prior(ws, NY_COMPLETENESS_CELL)
        if ws.row_count < need_rows or ws.col_count < need_cols:
            ws.resize(rows=max(ws.row_count, need_rows), cols=max(ws.col_count, need_cols))
    except gspread.exceptions.WorksheetNotFound:
        ws, prior = sheet.add_worksheet(title=NY_BILL_TRACKER_TAB, rows=need_rows, cols=need_cols), None
    return publish_to_worksheet(ws, rows, records, completeness, prior, need_rows)


def publish_to_worksheet(ws: Any, rows: List[List[Any]], records: List[Dict[str, Any]], completeness: Dict[str, Any],
                         prior: Optional[Dict[str, Any]], need_rows: int) -> Dict[str, Any]:
    """The breaker, then the one-batch replace and its read-back. A shrink inside the session (or a session read
    backwards) writes NO rows: the published list stays, R1 gets the prior payload plus the refusal, and a CRITICAL
    alert goes out (publish_breaker.py; a bill the source stops listing keeps its last row)."""
    ok, why, held = publish_breaker.judge(prior, completeness.get("session_year"), len(records),
                                          session_key="session_year", state="NY",
                                          today=_dt.datetime.now(ZoneInfo("America/New_York")).date(),
                                          new_bills=[r[0] for r in rows[1:]], published=lambda: ws.col_values(1)[1:])
    ok, why, held = session_copy.gate((ok, why, held), ws, "NY", prior, completeness.get("session_year"), len(records),
                                      _dt.datetime.now(ZoneInfo("America/New_York")).date(), session_key="session_year")
    if not ok and prior is not None and held is not None:
        publish_breaker.hold(ws, NY_COMPLETENESS_CELL, prior, held, why, completeness.get("checked_at_utc", ""))
        _alert("CRITICAL", "DATA_ANOMALY", f"NY publish held: {why}. The published list stays as it was.")
        return {"held": why}
    rows = publish_breaker.keep_rows(ws, rows, held)
    records = records + [{"bill": b} for b in (held or {}).get("gone", [])]   # the read-back expects them too
    need_rows = max(need_rows, len(rows))
    if ws.row_count < need_rows:   # the kept rows can outgrow the grid sized for the fresh list alone
        ws.resize(rows=need_rows, cols=ws.col_count)
    publish_breaker.note(completeness, why, held, completeness.get("checked_at_utc", ""))
    if held or why.startswith("ok, but"):
        _alert("WARN", "DATA_ANOMALY", f"NY published: {why}.")
    completeness_cell = NY_COMPLETENESS_CELL
    clear_rows = max(ws.row_count, need_rows)
    tail_rows = max(0, clear_rows - len(rows))
    updates = [
        {"range": f"A1:P{len(rows)}", "values": rows},
        {"range": f"Q1:Q{len(rows)}", "values": [[""] for _ in range(len(rows))]},
        {"range": completeness_cell, "values": [[json.dumps(completeness, ensure_ascii=False)]]},
    ]
    if len(rows) > 1:
        updates.append({
            "range": f"R2:R{len(rows)}",
            "values": [[""] for _ in range(len(rows) - 1)],
        })
    if tail_rows:
        updates.append({
            "range": f"A{len(rows) + 1}:R{clear_rows}",
            "values": [[""] * 18 for _ in range(tail_rows)],
        })
    ws.batch_update(updates)
    return _verify_written_sheet(ws, records, completeness, clear_rows=clear_rows)


def current_session_year(client: "NYOpenLegClient", today: Optional[_dt.date] = None) -> int:
    """The session to read, asked of OpenLeg on every run; never typed in (New York register #4: a fixed 2025 would have kept
    collecting the finished session from January 2027 on, with every check green).

    Assumption: a New York session is two calendar years, named by its odd first year. The newest such session that has
    begun is used once OpenLeg lists a bill in it; until then the one before it, so a slow start never empties the tab.
    How it breaks: OpenLeg lists nothing in the new session for weeks. Noticed by: the WARN below, on every such run.
    NY_OPENLEG_SESSION_YEAR overrides it for a manual test."""
    fixed = os.environ.get("NY_OPENLEG_SESSION_YEAR", "").strip()
    if fixed:
        return int(fixed)
    today = today or _dt.datetime.now(ZoneInfo("America/New_York")).date()
    newest = today.year if today.year % 2 else today.year - 1
    total = client.get_json(f"/bills/{newest}", limit=1, offset=1).get("total")
    if total is None:
        raise NYOpenLegError(f"OpenLeg's {newest} listing gives no total; the current session is unknown")
    if int(total) > 0:
        return newest
    _alert("WARN", "TIMING_LAG", f"OpenLeg lists no bills in the {newest} session yet; still reading {newest - 2}")
    return newest - 2


def run_ny_bill_tracker(*, write: bool = True) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    limit = int(os.environ.get("NY_OPENLEG_LIMIT", "1000"))
    raw_max_pages = os.environ.get("NY_OPENLEG_MAX_PAGES", "").strip()
    max_pages = int(raw_max_pages) if raw_max_pages else None
    client = NYOpenLegClient(api_key=os.environ.get("NY_OPENLEG_API_KEY", ""))
    session_year = current_session_year(client)
    cache = NYDetailCache(NY_CACHE_DIR, session_year)
    records, completeness = build_ny_bill_records(
        client,
        session_year,
        limit=limit,
        max_pages=max_pages,
        cache=cache,
        budget_seconds=float(os.environ.get("NY_DETAIL_SECONDS", DETAIL_SECONDS_DEFAULT)),
        pace_seconds=float(os.environ.get("NY_DETAIL_PACE_SECONDS", DETAIL_PACE_SECONDS_DEFAULT)),
    )
    missing = completeness.get("detail_missing", 0)
    if missing:
        # Fail closed: a bill without its detail would show no votes / committees. Publish nothing; the cache keeps
        # this run's fetches and the next run continues. No progress at all is a stall, not a fill: raise.
        progress = (f"{completeness.get('detail_fetched', 0)} bill details fetched this run, {missing} still "
                    f"missing of {completeness.get('bills_seen', 0)} ({completeness.get('detail_fetch_failed', 0)} "
                    f"fetch failures)")
        if not completeness.get("detail_fetched"):
            raise NYOpenLegError(f"per-bill detail made no progress: {progress}; nothing written")
        _alert("WARN", "TIMING_LAG", f"filling the per-bill detail cache: {progress}. Nothing written this run; "
                                     f"the last published NY data stands.")
        return records, completeness
    verification = None
    if write:
        verification = write_ny_bill_tracker(records, completeness)
    print(
        f"NY_Bill_Tracker built: {len(records)} bills for {session_year}; "
        f"{completeness['patron_present']} with sponsor; "
        f"{completeness['has_actions']} with action history."
    )
    if verification and "held" in verification:
        print(f"NY_Bill_Tracker NOT replaced (publish breaker): {verification['held']}")
    elif verification:
        print(f"NY_Bill_Tracker read-back verified: {json.dumps(verification, sort_keys=True)}")
    return records, completeness


def _shape(value: Any, depth: int = 0) -> Any:
    """Keys and sizes of a JSON value, never its text: what a contract probe may print to a public run log."""
    if isinstance(value, dict):
        if depth >= 3:
            return f"dict[{len(value)}]"
        return {k: _shape(v, depth + 1) for k, v in value.items()}
    if isinstance(value, list):
        return f"list[{len(value)}]" + (f" of {_shape(value[0], depth + 1)}" if value and depth < 3 else "")
    return type(value).__name__


def probe_contract(client: "NYOpenLegClient", session_year: int) -> Dict[str, Any]:
    """Phase-2 probe of OpenLeg's bill contract after the 2026-12 change (listing no longer returns full bills).
    Four requests; prints SHAPES only (keys, types, sizes, totals). Audit #165, docs/ny/workflow/source_scoping_protocol."""
    out: Dict[str, Any] = {}

    def attempt(name: str, path: str, **params: Any) -> Optional[Dict[str, Any]]:
        try:
            payload = client.get_json(path, **params)
        except NYOpenLegError as err:
            out[name] = {"error": str(err)[:400]}
            return None
        out[name] = {"total": payload.get("total"), "offsetEnd": payload.get("offsetEnd"),
                     "responseType": payload.get("responseType"), "shape": _shape(payload.get("result"))}
        return payload

    summary = attempt("listing_summary", f"/bills/{session_year}", limit=3, offset=1)
    attempt("listing_ids_only", f"/bills/{session_year}", limit=3, offset=1, idsOnly="true")
    first = _items((summary or {}).get("result")) if summary else []
    print_no = ""
    if first and isinstance(first[0], dict):
        print_no = _clean_bill(first[0].get("basePrintNo") or first[0].get("printNo"))
    if print_no:
        attempt("bill_one", f"/bills/{session_year}/{print_no}")
    else:
        out["bill_one"] = {"error": "no printNo in the summary listing to fetch"}
    end = _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0)
    start = end - _dt.timedelta(days=1)
    attempt("updates_last_day", f"/bills/updates/{start:%Y-%m-%dT%H:%M:%S}/{end:%Y-%m-%dT%H:%M:%S}", limit=3, offset=1)
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description="Build the New York bill tracker engine.")
    parser.add_argument("--dry-run", action="store_true", help="Fetch/build records but do not write Google Sheets.")
    parser.add_argument("--check-config", action="store_true", help="Print required NY runtime inputs and exit.")
    parser.add_argument("--probe-contract", action="store_true",
                        help="Four OpenLeg requests; print response SHAPES only (keys/sizes), then exit.")
    args = parser.parse_args()
    if args.probe_contract:
        client = NYOpenLegClient(api_key=os.environ.get("NY_OPENLEG_API_KEY", ""))
        year = current_session_year(client)
        print(json.dumps(probe_contract(client, year), indent=1, default=str))
        return
    if args.check_config:
        ok = print_runtime_requirements(write=not args.dry_run)
        raise SystemExit(0 if ok else 1)
    try:
        records, completeness = run_ny_bill_tracker(write=not args.dry_run)
        if args.dry_run:
            print(json.dumps({
                "sample": records[:3],
                "completeness": completeness,
            }, indent=2, ensure_ascii=False))
    except Exception as err:
        _alert("CRITICAL", "API_FAILURE", f"NY bill tracker cycle failed: {type(err).__name__}: {err}")
        raise


if __name__ == "__main__":
    main()
