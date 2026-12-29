#!/usr/bin/env python3
"""Outside checks for a state's published bill list — accuracy, completeness, stability (owner 2026-12-15:
"full health checks for all states … at least up to VA standards").

WHY THIS EXISTS. Pennsylvania, California and New York checked only themselves: each bill job counted what it built
and published that count. Nothing re-read the source on its own and asked whether the PUBLISHED sheet agrees with it.
Virginia has outside checks (accuracy sentinel, completeness tripwire, sustainability audit); these are the same three
categories for the other states, run by a job that is NOT the bill job.

INDEPENDENT BY CONSTRUCTION. The transports are shared (the polite bulk fetchers and the OpenLeg client: they carry
the owner's fetching rules), but the INTERPRETATION is not: this file reads the source's own fields itself — the bill
id, title, chief sponsor and every dated action — and never imports an adapter's record builder. Where the adapter and
this file disagree, one of them is wrong, and the check says so.

THE COMPARISON (pure, `compare`, unit-tested):
  ACCURACY — what we published that the source does not say: a bill the source does not list, a title or chief
    sponsor the source does not carry, a history line (date + words) the source does not have, a latest action that
    is not one of the source's actions.
  COMPLETENESS — what the source says that we did not publish: a bill, or a dated action, missing from the sheet.
  TIMING IS NOT AN ERROR. The source can be newer than the sheet. A bill the source changed AFTER the sheet's own
    as-of time is PENDING (counted and shown, never a failure). When the source gives no per-bill change time
    (New York), a bill is pending when its newest action is dated on or after the day before the sheet's as-of day.
  STABILITY — the published sheet's own shape: header contract, no duplicate bill, the completeness payload readable,
    and room left under Google's 10M-cell workbook ceiling.

OUTPUT. Three rows in the state's own `Check_Results` tab (rewritten each run); the trust-surface guard folds them into
that state's Guard_Status and its incident ledger — one truth pipeline, as for Virginia.

Run:  python3 tools/verification/state_checks.py --state PA [--dry]     (CI: GCP_CREDENTIALS + <STATE>_SPREADSHEET_ID)
Exit: 0 when the checks ran and were written (a failing VERDICT is a row, not a crash); 1 when they could not run.
"""
from __future__ import annotations

import collections
import datetime as _dt
import io
import json
import os
import re
import sys
import time
import xml.etree.ElementTree as ET
import zipfile
from typing import Any, Dict, Iterable, List, Optional, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
import feed_liveness  # noqa: E402  (repo root, inserted above)

RESULTS_TAB = "Check_Results"
RESULTS_HEADER = ["CheckedUTC", "Check", "State", "Value", "Limit", "Detail"]
CELL_CEILING = 10_000_000          # Google Sheets: cells per workbook
CELL_LIMIT_PCT = 80                # stability fails above this share of the ceiling (room for a session's growth)
EXAMPLES = 5

# The columns every state's bill tab shares (bill_rows.BILL_TRACKER_HEADER and ny_bill_tracker.NY_SHEET_HEADER agree
# on the first 16). Column C's label is the state's own ("Status (PA General Assembly)"), so it is not compared.
SHARED_HEADER = ["Bill", "Title", None, "Outcome", "Patron", "Patron ID", "Chamber", "Crossed Over",
                 "Last Committee", "Referrals", "Last Action", "Latest Vote (JSON)", "Upcoming (JSON)",
                 "History (JSON)", "Data As Of (UTC)", "Source"]
COL = {"bill": 0, "title": 1, "status": 2, "patron": 4, "last_action": 10, "history": 13}

# LIVENESS (feed_liveness.py): is the source itself still moving? Our copy matching a frozen source passes accuracy and
# completeness, so a fourth row judges the source's OWN publication stamp against the clock. Only where the source
# stamps itself: PA's export carries exportDate, CA's daily zip its Last-Modified. New York's listing carries no
# publication time (its as-of is when we read it), so NY writes no liveness row until it has a referee.
LIVENESS_STATES = ("PA", "CA")

STATES: Dict[str, Dict[str, Any]] = {
    # status_is_action: the published "Status" is the words of the bill's latest action (PA, CA). New York publishes
    # OpenLeg's status object instead, so its status is not compared to the action list.
    # toml: the state's Worker config, whose SPREADSHEET_ID is the site's sheet (not a secret: the sheet's sharing and
    # the Worker's sign-in guard it). The env var wins when set, as in each bill job.
    "PA": {"sheet_env": "PA_SPREADSHEET_ID", "toml": "wrangler.pa.toml", "tab": "Bill_Tracker", "status_is_action": True},
    "CA": {"sheet_env": "CA_SPREADSHEET_ID", "toml": "wrangler.ca.toml", "tab": "Bill_Tracker", "status_is_action": True},
    "NY": {"sheet_env": "NY_SPREADSHEET_ID", "toml": None, "tab": "NY_Bill_Tracker", "status_is_action": False},
}


def sheet_id(state: str) -> str:
    """The state's spreadsheet: <STATE>_SPREADSHEET_ID if set, else its wrangler toml's SPREADSHEET_ID. '' = unknown
    (the caller refuses to run — never falls back to another state's sheet)."""
    cfg = STATES[state]
    sid = os.environ.get(cfg["sheet_env"], "").strip()
    if sid or not cfg["toml"]:
        return sid
    try:
        with open(os.path.join(ROOT, cfg["toml"]), encoding="utf-8") as f:
            m = re.search(r'^SPREADSHEET_ID\s*=\s*"([^"]*)"', f.read(), re.M)
    except OSError as e:
        print(f"⚠️ [state_checks] {state}: cannot read {cfg['toml']} ({type(e).__name__})")
        return ""
    return m.group(1).strip() if m else ""


def norm(s: Any) -> str:
    """Whitespace-insensitive text (the sources wrap long lines; the jobs collapse or strip). Nothing else changes."""
    return " ".join(str(s or "").split())


def _utc(d: _dt.datetime) -> _dt.datetime:
    return d if d.tzinfo else d.replace(tzinfo=_dt.timezone.utc)


def iso(d: Optional[_dt.datetime]) -> str:
    return _utc(d).astimezone(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if d else ""


# ── time stamps in each source's own format ─────────────────────────────────────────────────────────────────────
_US_TZ = {"EST": -5, "EDT": -4, "CST": -6, "CDT": -5, "MST": -7, "MDT": -6, "PST": -8, "PDT": -7}


def parse_us_stamp(s: str) -> Optional[_dt.datetime]:
    """'December 15, 2026 1:30:13 PM EST' (PA's exportDate / lastUpdate) -> aware UTC; None when unreadable."""
    m = re.match(r"^\s*(.+?\d{1,2}:\d{2}:\d{2} [AP]M) ([A-Z]{3})\s*$", s or "")
    if not m or m.group(2) not in _US_TZ:
        return None
    try:
        local = _dt.datetime.strptime(m.group(1), "%B %d, %Y %I:%M:%S %p")
    except ValueError:
        return None
    return local.replace(tzinfo=_dt.timezone(_dt.timedelta(hours=_US_TZ[m.group(2)])))


def parse_iso(s: str) -> Optional[_dt.datetime]:
    try:
        return _utc(_dt.datetime.fromisoformat(str(s).strip().replace("Z", "+00:00")))
    except ValueError:
        return None


def pacific(s: Any) -> Optional[_dt.datetime]:
    """California's TRANS_UPDATE ('2026-12-08 11:53:02', Sacramento local time) -> aware UTC. None for a NULL column."""
    if not isinstance(s, str):
        return None
    try:
        from zoneinfo import ZoneInfo
        return _dt.datetime.strptime(s.strip()[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=ZoneInfo("America/Los_Angeles"))
    except (ValueError, KeyError):
        return None


def mdy(d: str) -> str:
    """PA's action date MM/DD/YY (or YYYY) -> YYYY-MM-DD; '' when unreadable (counted by the caller)."""
    m = re.match(r"^\s*(\d{1,2})/(\d{1,2})/(\d{2}|\d{4})\s*$", d or "")
    if not m:
        return ""
    y = m.group(3)
    year = int(y) if len(y) == 4 else (1900 + int(y) if int(y) >= 69 else 2000 + int(y))
    try:
        return _dt.date(year, int(m.group(1)), int(m.group(2))).isoformat()
    except ValueError:
        return ""


# ── the source, read independently ──────────────────────────────────────────────────────────────────────────────
# Each loader returns (bills, as_of, meta). bills = {bill_id: {"title", "patrons" (the published chief sponsor must be
# one of these), "actions" [(date, words)], "updated" (aware datetime or None)}}. as_of = the source's own publication
# time (None when it gives none).

def pa_session_to_check(listed: List[str], published: str, looked: Optional[_dt.date], bills_and_first) -> str:
    """Which PA session the published list is compared with. The one it says it holds, so a session the state has only listed
    (January, before its first bill) is not read as 5,000 missing bills; but once the newer one holds a bill the site must have moved,
    and it is compared with the newer one, which fails loudly. The single excuse is exact, not a waiting time: the bill job last
    looked (`looked`, its own stamp) on or before the day of that first action. `bills_and_first(session)` = (how many bills that export holds,
    its earliest readable action date or None). Bills with no readable date, or a job with no stamp, are no excuse."""
    newest = listed[-1]
    if published not in listed or published == newest:
        return newest
    bills, first = bills_and_first(newest)
    if not bills or (first is not None and looked is not None and looked <= first):
        return published
    return newest


def _pa_export(f, session: str) -> ET.Element:
    from states.pa import PA
    blob = f.get(PA.urls["bill_history"].format(session=session))
    if blob[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            xmls = [n for n in z.namelist() if n.lower().endswith(".xml")]
            if len(xmls) != 1:
                raise RuntimeError(f"PA export ZIP holds {len(xmls)} XML files, expected 1")
            blob = z.read(xmls[0])
    return ET.fromstring(blob)


def last_look(payload: Optional[dict]) -> Optional[_dt.date]:
    """The day (Pennsylvania's) the bill job last read the source, from its own summary; None when it does not say."""
    from zoneinfo import ZoneInfo
    at = parse_iso(str((payload or {}).get("checked_at_utc") or ""))
    return at.astimezone(ZoneInfo("America/New_York")).date() if at else None


def load_pa(published: str = "", looked: Optional[_dt.date] = None) -> Tuple[Dict[str, dict], Optional[_dt.datetime], dict]:
    from states import pa_fetch
    from states.pa import PA
    f = pa_fetch.PoliteFetcher(os.environ.get("PA_CHECK_CACHE_DIR", ".pa_check_cache"))
    html = f.get(PA.urls["data_index"]).decode("utf-8", "replace")
    regular = sorted(set(re.findall(r"documentType=BillHistoryData&(?:amp;)?session=(\d{4}_0)", html)))
    if not regular:
        raise RuntimeError("PA data page lists no regular-session export")

    def bills_and_first(session: str) -> Tuple[int, Optional[_dt.date]]:
        root = _pa_export(f, session)
        days = [mdy(a.findtext("date") or "") for a in root.iter("action")]
        return sum(1 for _ in root.iter("bill")), min((_dt.date.fromisoformat(d) for d in days if d), default=None)

    session = pa_session_to_check(regular, published, looked, bills_and_first)
    root = _pa_export(f, session)
    bills: Dict[str, dict] = {}
    bad_dates = 0
    for b in root.iter("bill"):
        body, typ, num = ((b.findtext(k) or "").strip() for k in ("body", "type", "number"))
        if not (body and typ and num.isdigit()):
            raise RuntimeError(f"PA bill without a readable id: {body!r} {typ!r} {num!r}")
        seq = [(int(s.get("sequenceNumber")), (s.text or "").strip()) for s in b.iter("sponsor")
               if (s.get("sequenceNumber") or "").isdigit()]
        actions = []
        for a in b.iter("action"):
            d = mdy(a.findtext("date") or "")
            bad_dates += not d
            actions.append((d, norm(a.findtext("fullAction"))))
        bills[f"{body}{typ}{int(num)}"] = {
            "title": norm(b.findtext("shortTitle")),
            "patrons": {norm(min(seq)[1])} if seq else {""},
            "actions": actions,
            "updated": parse_us_stamp(b.get("lastUpdate", "")),
        }
    declared = int(root.get("totalDocuments", "-1"))
    if declared != len(bills):
        raise RuntimeError(f"PA export declares {declared} documents but holds {len(bills)} bills")
    return bills, parse_us_stamp(root.get("exportDate", "")), {"session": session, "newest_listed": regular[-1],
                                                              "action_dates_unreadable": bad_dates}


CA_TYPES = ("AB", "SB", "ACA", "SCA", "ACR", "SCR", "AJR", "SJR", "HR", "SR")   # measures a house originates


def load_ca() -> Tuple[Dict[str, dict], Optional[_dt.datetime], dict]:
    from states import ca_pubinfo
    from states.ca import CA
    from states.ca_fetch import BulkFetcher, newest_daily
    f = BulkFetcher(os.environ.get("CA_CHECK_CACHE_DIR", ".ca_check_cache"))
    name = newest_daily(f.get(CA.urls["index"]).decode("utf-8", "replace"))
    url = CA.urls["index"] + name
    f.get(url)
    ex = ca_pubinfo.Export(f.path(url), ca_pubinfo.load_schema(f.get(CA.urls["index"] + "pubinfo_load.zip")))
    raw = list(ex.rows("BILL_TBL"))
    session = max((r["SESSION_YEAR"] for r in raw), default="")
    rows = {r["BILL_ID"]: r for r in raw if r["SESSION_YEAR"] == session and r["SESSION_NUM"] == "0"
            and r["MEASURE_TYPE"] in CA_TYPES}
    latest = {r["LATEST_BILL_VERSION_ID"]: bid for bid, r in rows.items()}
    title: Dict[str, str] = {}
    for v in ex.rows("BILL_VERSION_TBL"):
        if v["BILL_VERSION_ID"] in latest:
            title[latest[v["BILL_VERSION_ID"]]] = norm(v["SUBJECT"])
    leads: Dict[str, set] = collections.defaultdict(set)
    for a in ex.rows("BILL_VERSION_AUTHORS_TBL"):
        if a["BILL_VERSION_ID"] in latest and str(a.get("CONTRIBUTION") or "").upper().startswith("LEAD"):
            leads[latest[a["BILL_VERSION_ID"]]].add(norm(a["NAME"]))
    actions: Dict[str, list] = collections.defaultdict(list)
    updated: Dict[str, Optional[_dt.datetime]] = {bid: pacific(r["TRANS_UPDATE"]) for bid, r in rows.items()}
    for h in ex.rows("BILL_HISTORY_TBL"):
        if h["BILL_ID"] in rows:
            actions[h["BILL_ID"]].append((str(h.get("ACTION_DATE") or "")[:10], norm(h["ACTION"])))
            t = pacific(h["TRANS_UPDATE_DT"])
            if t and (updated[h["BILL_ID"]] is None or t > updated[h["BILL_ID"]]):
                updated[h["BILL_ID"]] = t
    heard: Dict[Tuple[str, str], set] = collections.defaultdict(set)
    if ex.has("COMMITTEE_HEARING_TBL"):          # absent in a new session's first weeks; the bill job fails if a meeting is listed then
        for h in ex.rows("COMMITTEE_HEARING_TBL"):
            if h["BILL_ID"] in rows:
                heard[(str(h["HEARING_DATE"] or "")[:10], h["LOCATION_CODE"])].add(h["BILL_ID"])
    published = parse_iso(f.published_utc(url))
    judged, silent = silent_meetings(heard, actions, published)
    bills = {}
    for bid, r in rows.items():
        m = re.match(r"^\d{9}([A-Z]+)(\d+)$", bid)
        if not m:
            raise RuntimeError(f"CA bill id unreadable: {bid!r}")
        bills[f"{m.group(1)}{int(m.group(2))}"] = {"title": title.get(bid, ""), "patrons": leads.get(bid) or {""},
                                                  "actions": actions.get(bid, []), "updated": updated[bid]}
    return bills, published, {"source_file": name, "session": session, "bad_rows": dict(ex.bad_rows),
                              "meetings_judged": judged, "meetings_silent": silent}


ACTIONS_IN = 2   # days: California 2025-26, 923 of 923 committee meetings with bills had an action on one of them by then


def silent_meetings(heard: Dict[Tuple[str, str], set], actions: Dict[str, list], published: Optional[_dt.datetime]) -> Tuple[int, List[str]]:
    """(meetings judged, meetings held with no action since on ANY bill they heard). Pure. The referee for a source that keeps its publication
    stamp moving while its actions stand still: our copy matches it and the stamp is fresh, so every other check passes. The meetings
    were listed before the stall, so they give it away. A meeting is judged once ACTIONS_IN whole days have passed at the source."""
    if published is None:
        return 0, []
    last = (published.date() - _dt.timedelta(days=ACTIONS_IN + 1)).isoformat()
    judged, silent = 0, []
    for (day, code), bills in sorted(heard.items()):
        if not day or day > last:
            continue
        judged += 1
        if not any(d >= day for b in bills for d, _ in actions.get(b, [])):   # a later action clears it: the source moves again
            silent.append(f"{day} {code} ({len(bills)} bill{"" if len(bills) == 1 else "s"})")
    return judged, silent


def load_ny(session_year: int) -> Tuple[Dict[str, dict], Optional[_dt.datetime], dict]:
    import ny_bill_tracker as ny
    client = ny.NYOpenLegClient(api_key=os.environ.get("NY_OPENLEG_API_KEY", ""))
    bills: Dict[str, dict] = {}
    fetched = _dt.datetime.now(_dt.timezone.utc)
    for item in client.iter_bills(session_year):
        bid = str(item.get("basePrintNo") or item.get("printNo") or "").replace(" ", "").upper()
        if not bid:
            raise RuntimeError("OpenLeg listed a bill with no print number")
        sp = item.get("sponsor") if isinstance(item.get("sponsor"), dict) else {}
        mem = sp.get("member") if isinstance(sp.get("member"), dict) else {}
        acts = item.get("actions") if isinstance(item.get("actions"), dict) else {}
        items = acts.get("items") if isinstance(acts.get("items"), list) else []
        bills[bid] = {"title": norm(item.get("title")),
                      "patrons": {norm(mem.get("fullName") or mem.get("shortName"))},
                      "actions": [(str(a.get("date") or "")[:10], norm(a.get("text"))) for a in items if isinstance(a, dict)],
                      "updated": None}
    return bills, fetched, {"session": session_year}


# ── the published sheet ──────────────────────────────────────────────────────────────────────────────────────────
def _json_obj(c: str) -> Optional[dict]:
    """The cell as a JSON object, or None when it is brace-shaped but not one (the caller keeps looking)."""
    try:
        v = json.loads(c)
    except ValueError:
        return None
    return v if isinstance(v, dict) else None


def find_payload(header: List[str]) -> Optional[dict]:
    """The bill job's completeness JSON, found by CONTENT in the header row (PA/CA: AA1; NY: R1). None when no cell
    holds one — stability then reports the payload missing (never a silent pass)."""
    for c in header:
        c = (c or "").strip()
        if c.startswith("{") and '"records_written"' in c:
            v = _json_obj(c)
            if v is not None:
                return v
    return None


def published_as_of(payload: Optional[dict]) -> Optional[_dt.datetime]:
    """When the source data we published was itself published: the source's stamp first (CA: the file's
    Last-Modified; PA: the export's own date), else the time we read it."""
    if not payload:
        return None
    if payload.get("source_published_utc"):
        return parse_iso(payload["source_published_utc"])
    if payload.get("export_date"):
        return parse_us_stamp(payload["export_date"])
    return parse_iso(payload.get("checked_at_utc", ""))


def read_published(values: List[List[str]]) -> Tuple[List[str], Dict[str, dict], List[str]]:
    """Sheet values -> (header, {bill: row}, duplicate bill ids). Pure."""
    header = values[0] if values else []
    pub: Dict[str, dict] = {}
    dups: List[str] = []
    for r in values[1:]:
        r = r + [""] * (16 - len(r))
        bill = r[COL["bill"]].strip()
        if not bill:
            continue                                    # Sheets padding below the data (never a bill)
        if bill in pub:
            dups.append(bill)
            continue                                    # counted in dups -> a stability failure
        try:
            hist = json.loads(r[COL["history"]] or "[]")
        except ValueError:
            hist = None                                 # unreadable history -> an accuracy problem (see compare)
        pub[bill] = {"title": r[COL["title"]], "status": r[COL["status"]], "patron": r[COL["patron"]],
                     "last_action": r[COL["last_action"]], "history": hist}
    return header, pub, dups


# ── the comparison (pure) ────────────────────────────────────────────────────────────────────────────────────────
def _pairs(rows: Iterable[Tuple[str, str]]) -> collections.Counter:
    return collections.Counter((d, norm(t)) for d, t in rows)


def compare(src: Dict[str, dict], src_as_of: Optional[_dt.datetime], pub: Dict[str, dict],
            pub_as_of: Optional[_dt.datetime], status_is_action: bool) -> Dict[str, Any]:
    """Accuracy and completeness of `pub` against `src`. Every problem is (bill, kind); a problem on a PENDING bill
    (the source changed it after our data) is counted apart and never fails the check."""
    source_newer = src_as_of is None or pub_as_of is None or src_as_of > pub_as_of
    cutoff_day = (pub_as_of - _dt.timedelta(days=1)).date().isoformat() if pub_as_of else ""

    def pending(bill: str) -> bool:
        s = src.get(bill)
        if not source_newer or s is None:
            return False
        if s["updated"] is not None and pub_as_of is not None:
            return s["updated"] > pub_as_of
        newest = max((d for d, _ in s["actions"] if d), default="")
        return bool(cutoff_day) and newest >= cutoff_day

    acc: List[Tuple[str, str]] = []
    com: List[Tuple[str, str]] = []
    for bill, p in pub.items():
        s = src.get(bill)
        if s is None:
            acc.append((bill, "not in the source"))
            continue
        if norm(p["title"]) != norm(s["title"]):
            acc.append((bill, "title differs"))
        if norm(p["patron"]) not in {norm(x) for x in s["patrons"]}:
            acc.append((bill, "chief sponsor differs"))
        if p["history"] is None or not isinstance(p["history"], list):
            acc.append((bill, "history unreadable"))
            continue
        ours = _pairs((str(h.get("date", "")), h.get("action", "")) for h in p["history"] if isinstance(h, dict))
        theirs = _pairs(s["actions"])
        if ours - theirs:
            acc.append((bill, "history line not in the source"))
        if theirs - ours:
            com.append((bill, "source action missing from history"))
        if status_is_action and (norm(p["status"]) or p["last_action"]) and \
                (p["last_action"], norm(p["status"])) not in theirs:
            acc.append((bill, "latest action not in the source"))
    for bill in src:
        if bill not in pub:
            com.append((bill, "bill missing"))

    def split(probs):
        real = [x for x in probs if not pending(x[0])]
        return real, len(probs) - len(real)

    acc_real, acc_pending = split(acc)
    com_real, com_pending = split(com)
    return {"accuracy": acc_real, "accuracy_pending": acc_pending, "completeness": com_real,
            "completeness_pending": com_pending, "source_bills": len(src), "published_bills": len(pub),
            "source_newer": source_newer}


def stability(header: List[str], dups: List[str], payload: Optional[dict], cells_used: Optional[int]) -> List[str]:
    """The failing stability sub-checks, in words ([] = clean). Pure."""
    bad = []
    for i, want in enumerate(SHARED_HEADER):
        got = (header[i] if i < len(header) else "").strip()
        if want is not None and got != want:
            bad.append(f"header column {i + 1} is {got!r}, contract says {want!r}")
            break
    if dups:
        bad.append(f"{len(dups)} duplicate bill row(s): {', '.join(dups[:EXAMPLES])}")
    if payload is None:
        bad.append("the bill job's completeness payload is missing or unreadable")
    if cells_used is None:
        bad.append("workbook size unreadable")
    elif cells_used * 100 > CELL_CEILING * CELL_LIMIT_PCT:
        bad.append(f"workbook uses {cells_used:,} of {CELL_CEILING:,} cells (limit {CELL_LIMIT_PCT}%)")
    return bad


def _examples(probs: List[Tuple[str, str]]) -> str:
    kinds = collections.Counter(k for _, k in probs)
    first = {}
    for b, k in probs:
        first.setdefault(k, []).append(b)
    return "; ".join(f"{n} {k} (e.g. {', '.join(first[k][:EXAMPLES])})" for k, n in kinds.most_common())


def liveness_row(src_name: str, src_as_of: Optional[_dt.datetime], now: _dt.datetime, silent: Iterable[str] = ()) -> List[Any]:
    """The liveness Check_Results row: the source's own stamp judged by feed_liveness, and the meetings that left no action
    (silent_meetings). Pure."""
    j = feed_liveness.judge({src_name: src_as_of}, now)
    state = {"pass": "pass", "fail": "fail"}.get(j["verdict"], "unknown")
    detail = (j["why"] if j["why"] else f"the source last published {j['newest_utc']}") + \
        f" · stale after {feed_liveness.STALE_AFTER.days} days"
    silent = list(silent)
    if silent:
        return [iso(now), "liveness", "fail", len(j["stale"]) + len(silent), 0,
                f"{len(silent)} committee meetings with no action recorded on any bill they heard, newest {silent[-1]} · {detail}"]
    return [iso(now), "liveness", state, len(j["stale"]) if j["files"] else "", 0, detail]


def result_rows(r: Dict[str, Any], stab: List[str], now: _dt.datetime, src_meta: dict) -> List[List[Any]]:
    """The three Check_Results rows. Pure."""
    t = iso(now)
    src = f"{r['source_bills']:,} bills in the source, {r['published_bills']:,} published"
    acc, com = r["accuracy"], r["completeness"]
    return [
        [t, "accuracy", "fail" if acc else "pass", len(acc), 0,
         (_examples(acc) if acc else "every published title, sponsor and action matches the source")
         + f" · {r['accuracy_pending']} on bills the source changed since our data · {src}"],
        [t, "completeness", "fail" if com else "pass", len(com), 0,
         (_examples(com) if com else "every source bill and action is published")
         + f" · {r['completeness_pending']} on bills the source changed since our data · {src}"],
        [t, "stability", "fail" if stab else "pass", len(stab), 0,
         "; ".join(stab) if stab else "header, no duplicates, payload readable, workbook under the cell limit"],
    ]


def check_names(state: str) -> Tuple[str, ...]:
    return ("accuracy", "completeness", "stability") + (("liveness",) if state in LIVENESS_STATES else ())


def unknown_rows(why: str, now: _dt.datetime, state: str = "") -> List[List[Any]]:
    """The checks could not run: every row says so (never a silent pass)."""
    return [[iso(now), c, "unknown", "", 0, why[:400]] for c in check_names(state)]


RETRY_AFTER = _dt.timedelta(hours=24)   # a daily check: an answer older than a day means today's run never happened


def answered(values: List[List[str]], now: _dt.datetime, state: str) -> bool:
    """Does the results tab already hold a real answer (pass or fail) from the last day for every check? A later try runs
    only when it does not, so a source that was down for an hour costs hours of "unknown", not a day. Pure."""
    got = {r[1]: r for r in values[1:] if len(r) >= 3}
    for c in check_names(state):
        when = parse_iso(got[c][0]) if c in got else None
        if when is None or got[c][2] not in ("pass", "fail") or not _dt.timedelta(0) <= now - when <= RETRY_AFTER:
            return False
    return True


# ── I/O (CI) ───────────────────────────────────────────────────────────────────────────────────────────────────
def _open(sheet_id: str):
    import sheets_retry
    from google.oauth2.service_account import Credentials
    gc = sheets_retry.authorize(Credentials.from_service_account_info(
        json.loads(os.environ["GCP_CREDENTIALS"]), scopes=["https://www.googleapis.com/auth/spreadsheets"]))
    return gc.open_by_key(sheet_id)


def write_results(sh, rows: List[List[Any]]) -> None:
    import gspread
    try:
        ws = sh.worksheet(RESULTS_TAB)
    except gspread.exceptions.WorksheetNotFound:
        ws = sh.add_worksheet(title=RESULTS_TAB, rows=20, cols=len(RESULTS_HEADER))
        print(f"🆕 [state_checks] created the {RESULTS_TAB} tab")
    import sheet_replace   # repo root is on sys.path (module top)
    sheet_replace.replace_tab(ws, [RESULTS_HEADER] + rows)   # ONE request (audit #179)


def run(state: str, dry: bool, if_unknown: bool = False) -> int:
    cfg = STATES[state]
    now = _dt.datetime.now(_dt.timezone.utc)
    sid = sheet_id(state)
    if not sid or not os.environ.get("GCP_CREDENTIALS"):
        print(f"❌ [API_FAILURE] [state_checks] {state}: no spreadsheet id ({cfg['sheet_env']} / {cfg['toml']}) "
              f"or GCP_CREDENTIALS unset")
        return 1
    sh = None
    try:
        sh = _open(sid)
        if if_unknown:
            import gspread
            try:
                before = sh.worksheet(RESULTS_TAB).get_all_values()
            except gspread.exceptions.WorksheetNotFound:
                before = []
            if answered(before, now, state):
                print(f"[state_checks] {state}: today's checks already have an answer; nothing to try again")
                return 0
            print(f"[state_checks] {state}: today's checks have no answer yet; trying again")
        ws = sh.worksheet(cfg["tab"])
        values = ws.get_all_values()
        header, pub, dups = read_published(values)
        payload = find_payload(header)
        cells = sum(w.row_count * w.col_count for w in sh.worksheets())
        t0 = time.time()
        if state == "PA":
            src, src_as_of, meta = load_pa(str((payload or {}).get("session_code") or ""), last_look(payload))
        elif state == "CA":
            src, src_as_of, meta = load_ca()
        else:
            year = int((payload or {}).get("session_year") or 0)
            if not year:
                raise RuntimeError("the NY sheet's completeness payload names no session_year")
            src, src_as_of, meta = load_ny(year)
        print(f"[state_checks] {state}: source read in {time.time() - t0:.0f}s, meta {meta}")
        r = compare(src, src_as_of, pub, published_as_of(payload), cfg["status_is_action"])
        rows = result_rows(r, stability(header, dups, payload, cells), now, meta)
        if state in LIVENESS_STATES:
            rows.append(liveness_row({"PA": "the Bill History export", "CA": "the newest daily zip"}[state],
                                     src_as_of, now, meta.get("meetings_silent", ())))
    # Broad on purpose, and loud: ANY failure — the network, the sheet, or a bug in this file — makes every row
    # `unknown` and the run exit 1 (red), which the guard turns into an incident. A narrower catch would let an
    # unexpected error crash the run before the rows say unknown, leaving the last PASS standing on the page.
    except Exception as e:   # the checks could not run: say so in every row (unknown), never a silent pass
        print(f"❌ [API_FAILURE] [state_checks] {state}: {type(e).__name__}: {e}")
        rows = unknown_rows(f"could not run: {type(e).__name__}: {e}", now, state)
    for row in rows:
        flag = "::error::" if row[2] != "pass" else ""
        print(f"{flag}{state} {row[1]}: {row[2]} ({row[3]}) — {row[5]}")
    if dry:
        return 0
    if sh is None:
        print(f"::error::[state_checks] {state}: the spreadsheet could not be opened — results NOT written; the guard "
              f"reads the previous rows as overdue after 2 days")
        return 1
    write_results(sh, rows)
    print(f"[state_checks] {state}: wrote {len(rows)} rows to {RESULTS_TAB}")
    return 1 if any(r[2] == "unknown" for r in rows) else 0


def main(argv: List[str]) -> int:
    if "--state" not in argv or argv.index("--state") + 1 >= len(argv):
        print("usage: state_checks.py --state PA|CA|NY [--dry] [--if-unknown]")
        return 2
    state = argv[argv.index("--state") + 1].upper()
    if state not in STATES:
        print(f"unknown state {state!r}; known: {', '.join(STATES)}")
        return 2
    return run(state, "--dry" in argv, "--if-unknown" in argv)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
