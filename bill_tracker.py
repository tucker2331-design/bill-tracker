"""bill_tracker.py — structural bill-record pipeline for the lobbyist product (B0/B1).

The forward-build backend for the new product (NOT the old text-driven `backend_worker`). It
REUSES calendar_worker's hardened machinery — the LIS-authorization gate, the counted/guarded
session (guardrail #4), the completeness/truncation-guarded blob fetch (guardrail #1), the
structural committee resolvers, and the Slack alerter — and emits one record per bill to a
`Bill_Tracker` tab that the React/Vite front end reads via gviz.

PR 1 = the SPINE: universe + title + raw LIS status + a derived outcome (raw status always kept) +
the action/date history + the FREE completeness check + the freshness/provenance fields.

PR 2 = STRUCTURAL POSITION, from refids (no text classification, no probabilistic guess): chamber +
crossed-over + last committee + referral count; latest vote WITH its location; upcoming meetings
(DOCKET). LIS's own `status` remains the authoritative "where it is".

PR 3 (this file) = BILLS.CSV ingest (ONE bulk blob — never per-bill, which over 3,645 bills would be
a ban risk): chief PATRON (name + id); a STRUCTURAL-first `outcome` from LIS's OWN fields (Vetoed /
Approved / Chapter_id / Carried_over / Failed / Passed — more reliable than the status keyword, and it
fixes "Continued"→carried_over and chaptered resolutions which the keyword missed); and a SELF-
CALIBRATING outcome check — the keyword fallback is validated each run against LIS's own structural
flags (the oracle), surfaced as a mismatch RATE. No hardcoded status vocabulary to maintain (Standard
#1/#8): LIS is internally inconsistent (its bill feed emits "Continued", absent from its OWN status
reference), so any name allow-list would false-flag forever — the structural reconciliation is the
sustainable check, zero extra LIS calls.
SUBJECT is DEFERRED: LIS publishes NO bulk subject blob (BILLS/HISTORY/DOCKET/VOTE are the only ones)
and the LegislationSubject endpoint is per-bill (a 3,645-call ban risk) — needs a confirmed bulk-safe
source before ingest (see docs/ideas/lis_data_inventory.md §6).

See docs/ideas/product_vision.md, docs/ideas/product_roadmap.md §B0, docs/ideas/lis_data_inventory.md.
"""
import os
import hashlib
import importlib
import re
import json
import time
import random
import datetime

import gspread
import sheets_retry   # Sheets 429: wait and retry, counted (2026-11-01 lost writes)
import sheet_replace   # a tab is replaced in ONE request (audit #179)
import publish_breaker   # never publish a smaller bill list within a session
import session_copy   # a finished session is saved before a new one replaces it
import pytz
import pandas as pd
from html.parser import HTMLParser
from google.oauth2.service_account import Credentials

import states   # Standard #6: every Virginia assumption lives in states/va.py, not in this pipeline
import action_where   # What's new "(In the House)" side tab (additive; Bill_Tracker unchanged)
import bill_events_fill   # history the bulk file is missing, from LIS's per-bill events (audit #181)
import feed_liveness   # is each LIS file still moving? (siblings + clock, zero extra requests)
import cadence   # LIS-safety guardrail #5 — the SHARED cadence decision (same signal the calendar worker maintains)
# When this cycle STARTED (process start, before jitter) -- the cadence marker in Z1 (cadence.IN_WINDOW_MIN_INTERVAL).
CYCLE_START_UTC = datetime.datetime.now(pytz.utc)
def _tick_gate_io_errors():
    """The failures a Tick_Gate write can EXPECT (Sheets API, network, auth). Anything else is a bug and fails loudly
    (case law #105). Gemini #279. Resolved when an exception is being matched, not at import."""
    import google.auth.exceptions
    import requests
    return (gspread.exceptions.GSpreadException, requests.exceptions.RequestException,
            google.auth.exceptions.GoogleAuthError)

# Bill_Tracker tab layout. Data columns run A.. from the left; row-1 METADATA cells (the completeness payload +
# the cadence last-run marker) live in a RESERVED ZONE starting at Z, with blank columns between as headroom.
# History of why this is a rule and not a convention: completeness moved T -> U on 2026-07-30 ONTO the cadence
# marker's U1 and was erased every cycle for two months (fixed 2026-09-28); then the co-patron column was about
# to land on U1 again. Both were the same bug: a new data column (or payload) walking into a metadata cell.
# The checks below run at IMPORT, so a layout that collides fails on the first run, never silently.
from bill_rows import BILL_TRACKER_HEADER, bill_tracker_rows   # shared with every state's writer (PA job)
COMPLETENESS_CELL = "AA1"
METADATA_CELLS = {"completeness": COMPLETENESS_CELL, "cadence_last_run": cadence.BILL_LAST_RUN_CELL}


def _col_number(cell):
    """'AA1' -> 27 (1-based column of an A1 reference)."""
    letters = re.match(r"^([A-Z]+)\d+$", cell)
    if not letters:
        raise ValueError(f"not an A1 cell reference: {cell!r}")
    n = 0
    for ch in letters.group(1):
        n = n * 26 + (ord(ch) - 64)
    return n


if len(set(METADATA_CELLS.values())) != len(METADATA_CELLS):
    raise RuntimeError(f"Bill_Tracker cell collision: two metadata values share a cell {METADATA_CELLS}; "
                       f"one would overwrite the other every cycle")
if min(_col_number(c) for c in METADATA_CELLS.values()) <= len(BILL_TRACKER_HEADER):
    raise RuntimeError(f"Bill_Tracker layout collision: {len(BILL_TRACKER_HEADER)} data columns reach the "
                       f"metadata zone {METADATA_CELLS}; move the metadata cells right before adding a column")

# The legislature this process serves. Selected by BILL_STATE (default VA — the only state this pipeline's LIS
# adapter speaks today). An unknown code fails CLOSED at import (states.get_state raises): never Virginia's rules
# applied to another state's data.
STATE = states.get_state(os.environ.get("BILL_STATE", "VA"))

# Reuse the worker's proven, guarded primitives + structural resolvers — single source of truth — through the
# STATE's source adapter (states/va_lis.py for Virginia), so this pipeline never imports a state's modules by name.
_ADAPTER = importlib.import_module(STATE.adapter)
safe_fetch_csv = _ADAPTER.safe_fetch_csv
get_armored_session = _ADAPTER.get_armored_session
get_active_session_info = _ADAPTER.get_active_session_info
build_committee_maps = _ADAPTER.build_committee_maps            # populates the global COMMITTEE_CODE_MAP …
resolve_committee_from_refid = _ADAPTER.resolve_committee_from_refid   # … which this reads (refid -> committee)
notify_slack = _ADAPTER.notify_slack
session_follow_gate = _ADAPTER.session_follow_gate              # A-1: ban-safe auto-follow of the active session
HEADERS = _ADAPTER.HEADERS
SPREADSHEET_ID = _ADAPTER.SPREADSHEET_ID
normalize_session_code = _ADAPTER.normalize_session_code   # the state's session-code format (LIS: 5-digit "20261")
committee_name_for_code = _ADAPTER.committee_name_for_code   # committee CODE -> name, read live (DOCKET's Com_no)
blob_last_modified = _ADAPTER.blob_last_modified             # a fetched blob's Last-Modified (feed liveness)

BILL_TRACKER_TAB = "Bill_Tracker"
BILL_LIST_URL = STATE.urls["bill_list"]


def _blob_url(blob_code, name):
    return STATE.urls["blob"].format(session=blob_code, file=name)


# Every blob file this job reads (test_feed_liveness.py checks the list against the _blob_url calls in this file, so a
# new file cannot be fetched without being judged). Judged together after the fetches: a file more than two days behind
# its siblings has stopped moving even when our copy matches it (feed_liveness.py; audit #181).
LIS_FILES = ("BILLS.CSV", "Sponsors.csv", "Summaries.csv", "HISTORY.CSV", "DOCKET.CSV")
_TALLY_RE = re.compile(r'(\d+-Y\s+\d+-N(?:\s+\d+-A\w*)?)', re.IGNORECASE)


# W0d — alerts raised here previously went ONLY to stdout + Slack, so they could never reach the Health
# tab's alert panel (which reads the append-only Metrics_History tab). On 2026-07-25 that produced the
# worst possible pairing: a RED accuracy ring with the panel underneath it reporting "All clear". Buffered
# here, flushed once per cycle by `flush_alerts_to_metrics_history` — one batched append, and only when
# something actually fired.
_ALERT_BUFFER = []
METRICS_HISTORY_TAB = "Metrics_History"
METRICS_HISTORY_HEADER = ["RunTimestampUTC", "Status", "Origin", "Outcome"]
# Distinct origins from the calendar worker's system_alert/system_metrics: the two workers run on DIFFERENT
# cadences, so the Health tab must judge "is this alert still live?" against the cadence of the worker that
# RAISED it. Sharing one origin would have made every bill alert look instantly resolved.
BILL_ALERT_ORIGIN = "bill_system_alert"
BILL_METRICS_ORIGIN = "bill_system_metrics"


def _alert(severity, category, message):
    """Categorized, self-describing alert (Standard #4) → Slack if configured; always printed; and buffered
    for Metrics_History so it reaches the Health tab's alert panel (W0d)."""
    line = f"🚨 {severity} [BILL_TRACKER/{category}] {message}"
    print(line)
    # Same tagged shape the front end already parses: "[SEV:CATEGORY] message" (web/src/data/history.ts).
    _ALERT_BUFFER.append((str(severity).upper(), f"[{str(severity).upper()}:{str(category).upper()}] {message}"))
    try:
        notify_slack(line)
    except Exception as _slack_err:   # never swallow silently — the alert path itself must be visible
        print(f"⚠️ notify_slack failed for the above alert: {_slack_err}")


def flush_alerts_to_metrics_history(sheet, completeness=None):
    """Append this cycle's buffered alerts + ONE heartbeat row to Metrics_History.

    FAIL-OPEN (mirrors the calendar worker's contract): the alert ledger must never break the run that
    produced the data. The heartbeat is written even when nothing fired — it is how the Health tab knows
    THIS worker's latest cycle, so a bill alert is judged live/resolved against the bill worker's own clock
    rather than the calendar worker's (which ticks far more often)."""
    stamp = datetime.datetime.now(pytz.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    beat = {}
    if completeness:
        # A few numbers worth trending; kept small (this row is appended every cycle, ~45d retention).
        for k in ("records_written", "universe_count", "outcome_unverified", "outcome_impeached",
                  "outcome_keyword_mismatches", "patron_present"):
            v = completeness.get(k)
            if isinstance(v, int):
                beat[k] = v
    if sheets_retry.retries():   # the per-minute Sheets limit was hit and waited out: visible, never silent
        _gave_up = sheets_retry.exhausted()
        _alert("WARN" if _gave_up else "INFO", "API_FAILURE",
               f"Sheets rate limit (429) hit {sheets_retry.retries()} time(s) this cycle; "
               + (f"{_gave_up} call(s) still failed after every retry." if _gave_up else "every call recovered on retry."))
    rows = [[stamp, "OK", BILL_METRICS_ORIGIN, json.dumps(beat, ensure_ascii=False)]]
    rows += [[stamp, sev, BILL_ALERT_ORIGIN, msg] for sev, msg in _ALERT_BUFFER]
    try:
        try:
            ws = sheet.worksheet(METRICS_HISTORY_TAB)
        except gspread.exceptions.WorksheetNotFound:
            ws = sheet.add_worksheet(title=METRICS_HISTORY_TAB, rows=1000, cols=len(METRICS_HISTORY_HEADER))
            ws.update(values=[METRICS_HISTORY_HEADER], range_name="A1")
        ws.append_rows(rows, value_input_option="RAW")
        print(f"📈 Metrics_History: +{len(rows)} row(s) from the bill worker "
              f"({len(_ALERT_BUFFER)} alert(s) + 1 heartbeat).")
    except Exception as _mh_err:   # fail-open: never break the cycle over the alert ledger
        print(f"⚠️ [BILL_TRACKER] Metrics_History append failed (non-fatal): {_mh_err}")
    else:
        # A failed append must leave the alerts available to the best-effort retry in this process.
        # This is not a durable outbox: process termination still loses an unpersisted buffer.
        _ALERT_BUFFER.clear()


# Outcome-provenance vocabulary (docs/architecture/source_precedence). CLOSED set: which rung produced the
# published outcome. `unresolved` is reserved for a future tie (two equally-authoritative sources disagreeing
# with no principle to discriminate) — measured at zero today across 37,832 calendar rows and 3,645 bills, and
# it exists so that case degrades into a visible honest state instead of an invented winner.
OUTCOME_ORIGINS = ("structural_flag", "structural_flag_carried", "keyword_fallback", "unresolved")
# `structural_flag_carried`: LIS's own flags say BOTH carried over AND failed, and failed won (owner option D,
# 2026-12-19, docs/ideas/carryover_session_display.md). Still LIS's flags = the oracle, so it counts as verified
# exactly like `structural_flag`; the separate value is what tells the site to say "carried over from the last
# session" beside "Dead", with no new column and no text reading.

# The closed set of outcomes meaning the bill's fate is SETTLED. Used to split the flagless population into
# ABSENT (still in progress → LIS has no terminal flag because there is no terminal fact yet: correct
# upstream behaviour, disclosed with its denominator, never alarmed) vs a genuine ANOMALY (the status says
# decided while LIS's own flags say nothing — real drift worth hearing about). Deriving the expectation from
# the bill's own settled-ness is STRUCTURAL and self-maintaining; the alternative — muting alerts for the
# first N days of a session — is a clock-based guess that mutes real failures in that window and needs a
# human to re-tune every year (Standards #1/#8). Owner-raised 2026-07-26.
# Membership is asserted against `_derive_outcome`'s full vocabulary by test_bill_outcome_provenance.py, so
# a new outcome value cannot silently land on the wrong side of this split.
_TERMINAL_OUTCOMES = frozenset({"signed", "vetoed", "dead", "carried_over", "awaiting_governor"})

# Alarm floors for the UNVERIFIED-population delta guard (see `unverified_jump_is_alarming`).
_UNVERIFIED_ABS_JUMP = 25   # bills appearing in one cycle
_UNVERIFIED_MIN_BASE = 10   # below this, a "doubling" is noise, not signal


def unverified_jump_is_alarming(prior, current, prior_universe=None, current_universe=None):
    """Should a rise in the UNVERIFIED population raise an alarm? Pure + golden-tested.

    UNVERIFIED = bills where no structural flag exists, so we publish a text-derived outcome no oracle
    confirms. A DELTA guard, never an absolute floor: the population is legitimately large early in a
    session and ~0 off-season, so a fixed threshold either screams every January or never fires
    (pre-push #14 — prefer delta-vs-baseline for metrics whose floor depends on system behaviour).

    THE CALIBRATION THAT MATTERS (pre-push #14, caught while auditing this very change): a raw count delta
    would fire every session opening, when thousands of NEW bills are introduced before LIS has assigned
    any flags — expected behaviour, not an anomaly. So growth that the UNIVERSE explains is subtracted: we
    alarm on unverified rising FASTER than the bill universe. Session start (+3,000 bills, +3,000
    unverified) is silent; LIS dropping flags on bills it already flagged (+500 unverified, +0 universe)
    is loud — which is the failure we actually want to hear about.

    `prior is None` (first run / unreadable prior payload) → False: no baseline means no comparison, which
    is honest rather than a fabricated one. Universe figures are optional; when absent the guard falls back
    to the raw delta (still correct, just less specific).
    """
    if prior is None or current <= prior:
        return False
    unexplained = current - prior
    if prior_universe is not None and current_universe is not None:
        # Only the growth the universe does NOT explain counts. Clamped at 0 — a shrinking universe must
        # never manufacture a negative allowance and turn a benign cycle into an alarm.
        unexplained -= max(0, current_universe - prior_universe)
        if unexplained <= 0:
            return False
    # BOTH tests run on the UNEXPLAINED growth. Testing the second against the raw `current` was a bug the
    # goldens caught: at session start the raw count is huge for a legitimate reason, so a raw "has it
    # doubled?" fired even when the universe fully explained the rise.
    return unexplained >= _UNVERIFIED_ABS_JUMP or unexplained >= max(prior, _UNVERIFIED_MIN_BASE)


def _clean_bill(bill):
    """Match the worker's CleanBill convention so the universe and HISTORY join 1:1.
    NA/None-safe so a missing id reads as '' (and is skipped), never the literal 'NONE'/'<NA>'."""
    if bill is None or (not isinstance(bill, str) and pd.isna(bill)):
        return ""
    return str(bill).replace(" ", "").upper().strip()


def _parse_date(s):
    """Parse a DOCKET meeting date. Returns a `date`, or None on anything unparseable (never raises).

    Heuristic (Standard #1):
      - ASSUMES LIS publishes DOCKET dates in one of `%m/%d/%Y`, `%Y-%m-%d`, `%m/%d/%y`.
      - BREAKS if LIS introduces a new date format → that row returns None.
      - RUNTIME CHECK: every None is counted into `completeness.docket_unparseable_dates`
        (with its `docket_rows_total` denominator) so a format change surfaces as a rising
        rate instead of silently dropping upcoming meetings.
    """
    s = str(s).strip()
    for fmt in ("%m/%d/%Y", "%Y-%m-%d", "%m/%d/%y"):
        try:
            return datetime.datetime.strptime(s, fmt).date()
        except (ValueError, TypeError):
            continue   # try the next format; exhausting all of them → None, counted by the caller
    return None


# Outcome is a CONVENIENCE label; the RAW LIS status is ALWAYS kept on the record. PR3 makes it
# STRUCTURAL-first: `_outcome_from_flags` reads LIS's OWN boolean flags from BILLS.CSV; the keyword
# path below is the FALLBACK for a bill absent from BILLS.CSV (consuming the controlled Status string,
# never free description text). "carried_over" is distinct from "dead": a continued bill returns next
# session — the PR1 keyword set wrongly folded "Continued" into in_progress/dead.
# The vocabulary itself is the STATE's (states/va.py `outcome_vocab`); only the precedence lives here.
_OUTCOME_SIGNED = tuple(STATE.outcome_vocab["signed"])
_OUTCOME_VETOED = tuple(STATE.outcome_vocab["vetoed"])
_OUTCOME_CARRIED = tuple(STATE.outcome_vocab["carried_over"])   # carried over to the next session — NOT dead/failed
_OUTCOME_DEAD = tuple(STATE.outcome_vocab["dead"])
_OUTCOME_AWAITING = tuple(STATE.outcome_vocab["awaiting_governor"])   # NOTE: "passed" handled separately — a
                                            # single-chamber "Passed House"/"Passed Senate" is mid-process

# Per-chamber FLOOR outcome (for the Timeline's Floor stages). LIS records floor events in its OWN
# controlled action vocabulary, which NAMES the chamber — consuming those controlled phrases (never free
# prose), gated on the acting chamber:
#   passage — "(Read third time and) passed House/Senate", plus the voice-vote form "Agreed to by
#     House/Senate". A committee-substitute "agreed to" is NOT a floor passage — the `by (House|Senate)`
#     clause excludes it (it reads "committee substitute agreed to", no "by <chamber>").
#   defeat — "(Read third time and) defeated by House/Senate": the bill REACHED that floor and was voted
#     down (~29 instances in 2026 vs 834+ passages). NOT the procedural "substitute/amendments rejected
#     by X" votes — those reject the OTHER chamber's changes on bills that often still pass (e.g. HB55
#     was "Defeated by Senate," reconsidered, and SIGNED — which is also why passage WINS over defeat).
# Validated self-calibrating vs the structural outcome (Standard #1): 1157/1157 fully-passed BILLS show
# both chambers passed; 0 died/carried bills show both.
# The phrases are the STATE's (states/va.py `floor_patterns`).
_PASS_HOUSE_RE = STATE.floor_patterns["House"]["passed"]
_PASS_SENATE_RE = STATE.floor_patterns["Senate"]["passed"]
_DEFEAT_HOUSE_RE = STATE.floor_patterns["House"]["defeated"]
_DEFEAT_SENATE_RE = STATE.floor_patterns["Senate"]["defeated"]


def _outcome_from_flags(meta):
    """STRUCTURAL outcome (Standard #3) from BILLS.CSV's OWN fields; None if none is set (→ caller falls
    back to the keyword path). Precedence is most-terminal-first, validated against every status×flag
    combo in the live 2026 data: a vetoed bill also flags Passed (Vetoed wins); an Incorporated bill
    flags Failed; a Continued bill flags Carried_over (returns next session); and a `Chapter_id` (a
    chapter in the Acts of Assembly) means ENACTED whether or not `Approved` is set — that covers joint
    resolutions, which chapter WITHOUT a Governor's signature (so `Approved=N` yet they are signed/done;
    the keyword-vs-structural reconciliation surfaced these as the 8 HJ/SJ "Acts of Assembly Chapter"
    cases)."""
    if not meta:
        return None
    if meta.get("vetoed"):                            return "vetoed"
    if meta.get("approved") or meta.get("chaptered"): return "signed"   # gov-signed OR chaptered resolution
    if _carried_then_failed(meta):                    return "dead"     # option D: LIS's Failed wins
    if meta.get("carried_over"):                      return "carried_over"
    if meta.get("failed"):                            return "dead"     # covers Failed + Incorporated
    if meta.get("passed"):                            return "awaiting_governor"
    return None


def _carried_then_failed(meta):
    """LIS's own flags say the bill was carried over AND has since failed (owner option D, 2026-12-19).

    Measured 2026-12-20 on LIS's BILLS.CSV: all 443 bills carried out of 2026 flag Carried_over=Y AND Failed=Y in
    both the 2026 and the 2027 file, after LIS logged "Left in Committee" on 11/17/2026 (event H2094). While they were
    still alive between sessions they flagged Carried_over only. So the pair, not a date window, is the test: a carried
    bill that is still alive keeps "carried_over"; one LIS has failed reads "dead". If LIS revives one (it clears
    Failed), the next run reads it as carried again with no code change. Structural flags only, never the status text.
    ASSUMES the source sets both flags on a carried bill that died (VA: verified above). A state whose source has no
    carried-over flag never reaches this (PA, CA: their adapters write their own outcomes)."""
    return bool(meta) and bool(meta.get("carried_over")) and bool(meta.get("failed"))


def _derive_outcome(raw_status):
    """KEYWORD-fallback outcome over the controlled Status string (used only when BILLS.CSV lacks the
    bill). The raw status is the authoritative field on the record; this is a convenience label."""
    s = str(raw_status).lower()
    if any(k in s for k in _OUTCOME_VETOED):
        return "vetoed"
    if any(k in s for k in _OUTCOME_SIGNED):
        return "signed"
    if any(k in s for k in _OUTCOME_CARRIED):   # before DEAD: "continued to" must not read as dead
        return "carried_over"
    if any(k in s for k in _OUTCOME_DEAD):      # before the "passed" check: "passed by indefinitely" is dead
        return "dead"
    if any(k in s for k in _OUTCOME_AWAITING):
        return "awaiting_governor"
    if "passed" in s:
        # A single-chamber pass ("Passed House"/"Passed Senate") is still mid-process; only a full pass
        # (bare "Passed" / "Passed Both") awaits the Governor (Qodo #162 — don't read one chamber as done).
        if ("house" in s or "senate" in s) and "both" not in s:
            return "in_progress"
        return "awaiting_governor"
    return "in_progress"


# NOTE (sustainability, Standard #1/#8): the bill-level `outcome` is derived STRUCTURALLY from
# BILLS.CSV's own fields (above), NOT from a hardcoded status-name vocabulary — so a new LIS status
# never needs a human to "extend a table". The keyword path is only a fallback for flagless bills, and
# it is itself runtime-VALIDATED by the structural-vs-keyword reconciliation in build_bill_records
# (LIS's own flags are the oracle). We deliberately do NOT diff against a status-name allow-list:
# LIS is internally inconsistent (its bill feed emits bare "Continued", which is absent from its OWN
# GetLegislationStatusListAsync reference), so any name allow-list — hardcoded or fetched — would
# false-flag forever. See docs/ideas/lis_data_inventory.md §6 / docs/log.md (2026-06-22).


def _build_bills_meta(blob_code):
    """BULK ingest of BILLS.CSV (one guarded blob — NEVER per-bill) → (meta, row_count, skipped_no_bill)
    where meta is {clean_bill: {patron_name, patron_id, vetoed, approved, chaptered, carried_over,
    failed, passed}}. `chaptered` is `Chapter_id` presence (a chapter in the Acts of Assembly = enacted,
    incl. resolutions that chapter without a Governor's signature). Enrichment only: on an empty/failed
    fetch or a missing bill column, returns ({}, 0, 0) and the caller fails soft (keyword-only outcome,
    empty patron) AND alerts on the total-failure case (bills_meta_rows == 0)."""
    df = safe_fetch_csv(_blob_url(blob_code, "BILLS.CSV"))
    if df.empty:
        return {}, 0, 0
    cols = {c.lower(): c for c in df.columns}
    bill_col = next((cols[c] for c in ("bill_id", "billnumber", "bill_number") if c in cols), None)
    if not bill_col:
        return {}, 0, 0

    def series(name):   # NA-safe column or all-empty placeholder (no iterrows, no `… or ''` on pd.NA).
        # Tolerate minor LIS header variants (Patron_name vs PatronName) by also trying the
        # underscore-stripped key (Gemini #162); cols keys are already lower-cased.
        c = cols.get(name) or cols.get(name.replace("_", ""))
        return df[c].fillna("").astype(str) if c else [""] * len(df)

    def is_y(v):
        return str(v).strip().upper() == "Y"

    # The bill's LATEST action date across LIS's four "last action" columns, plus LIS's own id for that action. Read
    # as dates and an id (structural), never the action text. Used by bill_events_fill to tell whether our history
    # is behind LIS (audit #181): HISTORY.CSV froze on 2026-07-30 while this file kept updating nightly.
    last_dates = [series(c) for c in ("last_house_action_date", "last_senate_action_date",
                                      "last_conference_action_date", "last_governor_action_date")]
    meta, skipped_no_bill = {}, 0
    for b, pnm, pid, vet, app, chap, car, fail, pas, actid, *dates in zip(
            df[bill_col].map(_clean_bill), series("patron_name"), series("patron_id"),
            series("vetoed"), series("approved"), series("chapter_id"),
            series("carried_over"), series("failed"), series("passed"), series("last_actid"), *last_dates):
        if not b:
            skipped_no_bill += 1   # malformed BILLS.CSV row, no bill id — counted (source-miss visibility)
            continue
        parsed = [d for d in (_parse_date(x) for x in dates if str(x).strip()) if d is not None]
        latest = max(parsed) if parsed else None
        meta[b] = {
            "patron_name": pnm.strip(), "patron_id": pid.strip(),
            "vetoed": is_y(vet), "approved": is_y(app), "chaptered": bool(chap.strip()),
            "carried_over": is_y(car), "failed": is_y(fail), "passed": is_y(pas),
            "latest_action_date": latest,
            "latest_action_sig": f"{actid.strip()}|{latest.isoformat() if latest else ''}",
        }
    return meta, len(df), skipped_no_bill


# LIS's PATRON_TYPE vocabulary (Sponsors.csv), measured on 20261: "Chief Patron" 3,645, "Co-Patron" 11,040,
# "Chief Co-Patron" 948, "Offered" 220, "Incorporated Chief Co-Patron" 22. The role is published VERBATIM; we
# never interpret it. Anything outside this set is COUNTED (copatron_unknown_roles), not dropped or guessed.
KNOWN_PATRON_ROLES = frozenset({"Chief Patron", "Chief Co-Patron", "Co-Patron", "Offered",
                                "Incorporated Chief Co-Patron"})


def _build_copatrons(blob_code):
    """BULK ingest of Sponsors.csv (one guarded blob, same host and guard as BILLS/HISTORY/DOCKET; never
    per-bill) -> ({clean_bill: [{name, member_id, role}]}, stats). The chief patron is EXCLUDED here (the record
    already carries it); everyone else is listed in LIS's own order (the numeric prefix of PATRON_TYPE).

    Replaces the E6 plan: the per-bill LegislationPatron endpoint's parameters were never resolved, and this
    bulk file carries the same list structurally. Enrichment only: an empty/failed fetch returns ({}, stats with
    rows=0) and the caller alerts; a bill with no co-patrons gets [] (an honest empty, not a failure)."""
    stats = {"rows": 0, "skipped_no_bill": 0, "unknown_roles": 0}
    df = safe_fetch_csv(_blob_url(blob_code, "Sponsors.csv"),
                        markers=(b"BILL_NUMBER", b"PATRON_TYPE"))
    if df.empty:
        return {}, stats
    # case- and underscore-insensitive, so BILL_NUMBER / BillNumber / bill_number all resolve (Gemini #239)
    cols = {c.lower().replace("_", ""): c for c in df.columns}
    need = ("billnumber", "membername", "memberid", "patrontype")
    if not all(c in cols for c in need):
        stats["missing_columns"] = [c for c in need if c not in cols]
        return {}, stats
    stats["rows"] = len(df)
    out = {}
    for b, nm, mid, pt in zip(df[cols["billnumber"]].map(_clean_bill),
                              df[cols["membername"]].fillna("").astype(str),
                              df[cols["memberid"]].fillna("").astype(str),
                              df[cols["patrontype"]].fillna("").astype(str)):
        if not b:
            stats["skipped_no_bill"] += 1          # counted (source-miss visibility), never silent
            continue
        order_s, _sep, role = pt.strip().partition(" - ")
        role = role.strip() or pt.strip()
        if role not in KNOWN_PATRON_ROLES:
            stats["unknown_roles"] += 1            # published verbatim anyway; the counter surfaces drift
        if role == "Chief Patron":
            continue
        try:
            order = int(order_s)
        except ValueError:
            order = 10**6                           # unordered rows sort last, still shown
        out.setdefault(b, []).append((order, {"name": nm.strip(), "member_id": mid.strip(), "role": role}))
    return {b: [x for _o, x in sorted(v, key=lambda t: t[0])] for b, v in out.items()}, stats


# LIS's SUMMARY_TYPE vocabulary (Summaries.csv), measured on 20261 (5,776 rows): introduced 3,637, passed 1,156,
# passed House 528, passed Senate 341, enacted with Governor's recommendation 114. The file is sorted by document
# id, NOT by date (114 of 1,307 multi-version bills are out of lifecycle order in file order), so "the latest
# summary" needs this rank. Same-rank ties (passed House / passed Senate) keep file order. A type outside this
# map is still published, with an EMPTY rank, and counted -- the app never picks it as "latest" on a guess.
SUMMARY_STAGE_RANK = dict(STATE.summary_stage_rank)   # the vocabulary is the STATE's (states/va.py)
BILL_SUMMARIES_TAB = "Bill_Summaries"
BILL_SUMMARIES_HEADER = ["Bill", "Summary Type", "Stage Rank", "Summary"]
# Content hash of the last rows written, in a metadata cell clear of the data (A..D). Summaries barely change
# once a session ends, and the tab is ~3.8 MB: an identical cycle skips the rewrite instead of re-sending it
# every 15 minutes in-window. Any read failure falls through to a full write (fail toward freshness).
BILL_SUMMARIES_HASH_CELL = "F1"
_SUM_BILL_RE = re.compile(r"^([A-Z]+)0*(\d+)$")


class _TextOnly(HTMLParser):
    """LIS summaries are small HTML fragments (<p class=sumtext><b>Catchline.</b> ...). Keep the text, drop every
    tag -- the app renders plain text, so nothing from the feed is ever injected as markup."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)


def _summary_text(fragment):
    p = _TextOnly()
    p.feed(fragment or "")
    p.close()
    return " ".join("".join(p.parts).split())


def _build_summaries(blob_code):
    """BULK ingest of Summaries.csv (one guarded blob; ETag-cached, so a steady cycle is a 304) -> (rows for the
    Bill_Summaries tab, stats). One row per summary version: [bill, LIS type verbatim, stage rank or "", plain
    text]. Bill ids are LIS's zero-padded form (HB0001) normalized to the tracker's (HB1) -- an id that doesn't
    fit the prefix+digits shape is counted and skipped, never guessed."""
    stats = {"rows": 0, "bills": 0, "skipped_bad_bill": 0, "unknown_types": 0, "empty_text": 0}
    df = safe_fetch_csv(_blob_url(blob_code, "Summaries.csv"),
                        markers=(b"SUM_BILNO", b"SUMMARY_TYPE"))   # its own schema markers (Codex #240)
    if df.empty:
        return [], stats
    cols = {c.lower(): c for c in df.columns}
    need = ("sum_bilno", "summary_type", "summary_text")
    if not all(c in cols for c in need):
        stats["missing_columns"] = [c for c in need if c not in cols]
        return [], stats
    stats["rows"] = len(df)
    out, bills = [], set()
    # fillna first: a bare astype(str) turns a missing cell into the literal "nan" (Gemini #240)
    for raw_bill, typ, html in zip(df[cols["sum_bilno"]].fillna("").astype(str),
                                   df[cols["summary_type"]].fillna("").astype(str),
                                   df[cols["summary_text"]].fillna("").astype(str)):
        m = _SUM_BILL_RE.match(raw_bill.replace(" ", "").upper())
        if not m:
            stats["skipped_bad_bill"] += 1          # counted (source-miss visibility), never silent
            continue
        bill = f"{m.group(1)}{int(m.group(2))}"
        typ = typ.strip()
        rank = SUMMARY_STAGE_RANK.get(typ)
        if rank is None:
            stats["unknown_types"] += 1
        text = _summary_text(html)
        if not text:
            stats["empty_text"] += 1
            continue
        bills.add(bill)
        out.append([bill, typ, "" if rank is None else rank, text])
    stats["bills"] = len(bills)
    return out, stats


def _drop_older_summaries(sheet, session):
    """Blank the tab when its stamp ("20271:<hash>") names an older session. A stamp with no session (before 2026-12-28) is kept."""
    if not session:
        return False
    try:
        ws = sheet.worksheet(BILL_SUMMARIES_TAB)
    except gspread.exceptions.WorksheetNotFound:
        return False
    was = str(ws.acell(BILL_SUMMARIES_HASH_CELL).value or "").partition(":")
    if not was[1] or not was[0].isdigit() or was[0] >= session:
        return False
    sheet_replace.replace_tab(ws, [[""]], width=len(BILL_SUMMARIES_HEADER), cells={BILL_SUMMARIES_HASH_CELL: ""})
    print(f"📦 [BILL_TRACKER] {BILL_SUMMARIES_TAB}: the summaries of {was[0]} are not shown for {session}")
    return True


def write_bill_summaries(sheet, rows, stats, session=""):
    """Replace the Bill_Summaries tab. The app reads it LAZILY (one bill per query, when a bill card opens), so
    the ~3.8 MB of summary text never rides on the main Bill_Tracker load (already ~7 MB).

    A failed/empty fetch leaves the tab UNTOUCHED (last good summaries stay; summaries almost never change after
    passage) and the caller alerts -- clearing it would turn an LIS hiccup into "no summary" on every bill.
    That holds within a session. Bill numbers start again in a later one, so a kept HB1 would be another bill's summary: when
    the saved ones are an older session's (the stamp names it), the tab is blanked, header too, and the site says "not
    available" until LIS has the new file (assumptions_audit #224)."""
    if not rows:
        return _drop_older_summaries(sheet, session)
    grid = [BILL_SUMMARIES_HEADER] + rows
    digest = f"{session}:" + hashlib.sha256(json.dumps(grid, ensure_ascii=False).encode("utf-8")).hexdigest()
    try:
        ws = sheet.worksheet(BILL_SUMMARIES_TAB)
        try:
            if ws.acell(BILL_SUMMARIES_HASH_CELL).value == digest:
                return False                                   # identical to what is already published
        except gspread.exceptions.APIError as _hash_err:
            print(f"ℹ️  [BILL_TRACKER] {BILL_SUMMARIES_TAB} hash unreadable ({_hash_err}); rewriting.")
        need_cols = _col_number(BILL_SUMMARIES_HASH_CELL)
        if ws.row_count < len(grid) + 50 or ws.col_count < need_cols:
            ws.resize(rows=max(ws.row_count, len(grid) + 50), cols=max(ws.col_count, need_cols))
    except gspread.exceptions.WorksheetNotFound:
        ws = sheet.add_worksheet(title=BILL_SUMMARIES_TAB, rows=len(grid) + 50, cols=_col_number(BILL_SUMMARIES_HASH_CELL))
    # Never clear first (Codex #240): if the write failed after a clear, the tab would sit EMPTY while the caller
    # believes the last good summaries survive. Overwrite in place (one atomic call), THEN blank any stale tail
    # rows, and only THEN stamp the hash -- so a failure at either step leaves an old hash, and the next cycle
    # rewrites instead of skipping a half-replaced tab.
    ws.batch_update([{"range": "A1", "values": grid}])
    last_col = re.sub(r"\d+", "", gspread.utils.rowcol_to_a1(1, len(BILL_SUMMARIES_HEADER)))
    if ws.row_count > len(grid):
        ws.batch_clear([f"A{len(grid) + 1}:{last_col}{ws.row_count}"])
    ws.update(values=[[digest]], range_name=BILL_SUMMARIES_HASH_CELL)
    return True


def _chamber_of(ident, kind):
    """Chamber named by a bill number's or refid's prefix letter, from the STATE's chamber map. An unknown prefix
    is a contract break: alerted (DATA_ANOMALY) and then given the map's LAST chamber — exactly the pre-split
    behaviour ("not H" read as Senate), so the split changes no VA output while the anomaly becomes visible."""
    prefix = str(ident)[:1].upper()
    if prefix in STATE.chambers:
        return STATE.chambers[prefix]
    fallback = list(STATE.chambers.values())[-1]
    _alert("WARN", "DATA_ANOMALY", f"{STATE.code}: {kind} {ident!r} has no known chamber prefix "
                                   f"{sorted(STATE.chambers)}; placed in {fallback}")
    return fallback


_LIS_CHAMBER_CODE = {"H": "H", "S": "S"}


def _row_committee(r):
    """(committee name, chamber, source, disagreed) for a history row's refid. ("", "", "", False) when it names no
    committee; ("", "", source, True) when it CONTRADICTS the row's own chamber code. Audit #182: LIS's per-bill event
    list attached House committee H10 to two Senate rows it itself codes "S" (SB102 and SB139, "Left in Finance and
    Appropriations"); trusting the refid drew both bills as crossed over into House Finance. A refid that contradicts
    its own row is not evidence of anything, so it places nothing; the row's LIS code still says where it happened
    (_action_where). HISTORY.CSV never did this (10,011 of 10,011 agree, measured 2026), so no row from that file
    changes. Pure: the caller counts `disagreed` (gemini_review_patterns #62)."""
    refid = str(r.get("refid", "")).strip()
    if not refid:
        return "", "", "", False
    name, source = resolve_committee_from_refid(refid)
    if not name:
        return "", "", "", False
    chamber = _chamber_of(refid, "refid")
    lis = _LIS_CHAMBER_CODE.get(r.get("code", "?"), "")
    if lis and action_where.CODE.get(chamber, "") != lis:
        return "", "", source, True
    return name, chamber, source, False


def _derive_position(rows, bill):
    """STRUCTURAL position from refids only (rows oldest→newest). All CERTAIN facts — never a guess:
      - chamber: the chamber of the most recent committee action (origin until it crosses).
      - crossed_over: it had a committee action in the chamber OPPOSITE its origin (the crossover fact).
      - last_committee: the committee of its most recent committee-bearing refid.
      - referral_count: distinct sequential committees it was REFERRED to (refid_direct), i.e. how many
        committees it has moved through (the 1st/2nd/3rd-referral badge)."""
    origin = _chamber_of(bill, "bill")
    last_committee, current_chamber, crossed = "", origin, False
    referred = []
    for r in rows:
        name, chamber, source, _disagreed = _row_committee(r)
        if not name:
            continue   # non-committee action (floor/admin), or a self-contradicting refid (audit #182) — no
                       # position info; the row is still kept in `history`
        current_chamber, last_committee = chamber, name
        if chamber != origin:
            crossed = True
        if source == "refid_direct" and (not referred or referred[-1] != name):
            referred.append(name)   # a new committee it was referred TO
    return {"current_chamber": current_chamber, "crossed_over": crossed,
            "last_committee": last_committee, "referral_count": len(referred)}


def _chief_patron_from_universe(item):
    """Chief patron (full name, member number) from the bill-universe payload's OWN `Patrons` list —
    LIS's authoritative structural field (Standard #3). Returns ("", "") on any absence/shape surprise
    so the caller falls back to BILLS.CSV. Full name "Jeion A. Ward" vs BILLS.CSV's surname "Ward".

    HEURISTIC (Standard #1):
      - ASSUMES `Patrons` is a LIST of DICT entries, the chief carrying PatronTypeID==1 (or Name=="Chief
        Patron"), with `MemberDisplayName` = full name and `MemberNumber` = the "H0173"/"S0012" id that
        MATCHES BILLS.CSV's Patron_id format (verified live 2026-07-04 — NOT the numeric MemberID 419,
        which would mismatch the fallback's format, so it is deliberately NOT used).
      - BREAKS if LIS returns Patrons as a non-list, non-dict elements, or renames the fields → this
        returns ("", "") and the row falls back to the BILLS.CSV surname (a display regression, never a
        crash — Standard #6 zero-trust: the whole cycle must not abort on one odd payload; Qodo #195).
      - RUNTIME CHECK: `completeness.patron_fullname_universe(+_rate)` tracks coverage every cycle; a drop
        from ~100% is the alarm that the shape drifted (Standard #7 — surfaced as a rate)."""
    pats = item.get("Patrons")
    if not isinstance(pats, list):
        return "", ""
    dicts = [p for p in pats if isinstance(p, dict)]
    if not dicts:
        return "", ""
    chief = next((p for p in dicts if p.get("PatronTypeID") == 1 or p.get("Name") == "Chief Patron"),
                 dicts[0])
    # MemberNumber only (the BILLS.CSV-consistent "H0173" format); if absent, leave the id empty rather
    # than substitute the format-incompatible numeric MemberID (Qodo #195).
    return str(chief.get("MemberDisplayName") or "").strip(), str(chief.get("MemberNumber") or "").strip()


def _derive_floor(rows):
    """STRUCTURAL per-chamber floor outcome for the Timeline's Floor stages. Reads LIS's OWN controlled
    action vocabulary (the regexes above), which names the chamber — consuming the source, not parsing free
    prose (Standard #3), the same basis as the outcome derivation. Returns {house, senate} each in
    {"passed", "defeated", ""}: "passed" = cleared that chamber's floor; "defeated" = REACHED that floor and
    was voted down (so the Timeline places its ✕ at Floor, not Committee); "" = no floor event. Passage WINS
    over defeat (a defeated bill can be reconsidered and then pass — HB55). The self-calibrating cross-check
    (a fully-passed BILL must show both passed; a died bill must not) lives in build_bill_records'
    reconciliation counters."""
    house = senate = ""
    for r in rows:
        act = str(r.get("action", ""))
        if house != "passed" and _PASS_HOUSE_RE.search(act):
            house = "passed"
        elif not house and _DEFEAT_HOUSE_RE.search(act):
            house = "defeated"
        if senate != "passed" and _PASS_SENATE_RE.search(act):
            senate = "passed"
        elif not senate and _DEFEAT_SENATE_RE.search(act):
            senate = "defeated"
    return {"house": house, "senate": senate}


def _latest_vote(rows):
    """Most recent recorded vote → {tally, location, date}. The location is STRUCTURAL (the committee
    from the vote refid, else Floor). The tally is a DISPLAY of LIS's OWN published tally string —
    showing it, never classifying on it.

    Granularity note (re: the calendar's meeting-time rule): this carries the vote's DATE, not a
    meeting TIME, on purpose. The card's "latest vote" summarises a PAST vote, for which date +
    location + tally is the complete, decision-relevant record. Meeting-TIME accuracy is the calendar
    subsystem's domain (X-Ray Section 9) — that separate, 100%-accurate engine owns the time lens; we
    do not duplicate its convene-time resolution here.

    Heuristic (Standard #1):
      - ASSUMES LIS writes tallies in its published `N-Y N-N [N-A...]` form (the `_TALLY_RE` shape).
      - BREAKS if LIS changes that surface form → a real vote could read as no-vote (empty tally).
      - RUNTIME CHECK: a structural cross-check (votes present in VOTE.CSV vs. tallies surfaced) is a
        future follow-up; until then the LIS bill-page link on the card is the authoritative backstop.
    """
    for r in reversed(rows):   # newest first
        m = _TALLY_RE.search(str(r.get("action", "")))
        if m:
            name, _src = resolve_committee_from_refid(str(r.get("refid", "")).strip())
            return {"tally": m.group(1).strip(), "location": name or "Floor", "date": r.get("date", "")}
    return {"tally": "", "location": "", "date": ""}


# LIS's HISTORY description column opens with a one-letter chamber code field: "H " (House), "S " (Senate), or a
# blank (no chamber: Acts of Assembly, the Governor). Fixed position, closed vocabulary — read as a CODE, never as prose.
def _action_where(rows, bill, stats=None):
    """WHERE each history row happened, one code per row (action_where.py).

    1. STRUCTURAL first: the chamber of the row's OWN committee refid.
    2. Otherwise LIS's own chamber code (the description's fixed first character, H/S) — owner 2026-11-01: "100%
       accuracy, consistency, and coverage". Validated every run: where a row has BOTH, they must agree; a
       disagreement is counted (`action_where_disagree`) and alerted, and the row's OWN code is kept -- its refid
       contradicts it, so the refid is not evidence (audit #182, _row_committee).
    3. LIS's code field is blank (Acts of Assembly, Governor's actions, conference reports: 4,166 rows in 2026) ->
       "0" = the source lists no chamber, shown as "(No chamber)" — true, never a guessed chamber.
    4. Anything else (the raw line had no code field) -> "-": counted as `action_where_unknown` and ALERTED, so a
       row that should be labelled can never fall silently into "No chamber". 0 rows on 2026.
    Census on 2026 (raw HISTORY): H 35,269 + S 25,985 + blank 4,160 = 65,414 — every row in an explicit form.

    Measured on the cached 2026 HISTORY (65,414 rows): 10,011 rows have a committee refid and every one agrees with
    the LIS code (10,011/10,011). Carrying the committee position FORWARD was rejected: wrong on 12,454 of 61,248."""
    codes = []
    for r in rows:
        name, chamber, _source, disagreed = _row_committee(r)   # a refid contradicting its own row is dropped (#182)
        if disagreed and stats is not None:
            stats["action_where_disagree"] = stats.get("action_where_disagree", 0) + 1
            stats.setdefault("action_where_disagree_sample", []).append(f"{bill}:{r.get('refid', '')}")
        structural = action_where.CODE.get(chamber, "") if name else ""
        raw_code = r.get("code", "?")                 # captured at ingestion from the raw line (never prose)
        lis = _LIS_CHAMBER_CODE.get(raw_code, "")
        lis_blank = raw_code == " "                    # LIS's code field is blank: it lists no chamber
        code = structural or lis or (action_where.NO_CHAMBER if lis_blank else action_where.UNKNOWN)
        if stats is not None:
            key = ("action_where_structural" if structural else "action_where_lis_code" if lis
                   else "action_where_no_chamber" if lis_blank else "action_where_unknown")
            stats[key] = stats.get(key, 0) + 1
        codes.append(code)
    return "".join(codes)


def _fill_history_from_events(http_session, blob_code, universe, bills_meta, hist_by_bill, extras):
    """Fill missing history from the state's per-bill event list, then count what is still behind. Returns the
    completeness fields. Fetching runs only when the live job passed the `Bill_Events` cache in
    `extras["events_cache_grid"]` (a list of rows, possibly just the header); without it (tests, the golden replay)
    nothing is fetched and the counter still reports the gap. A state whose adapter has no `fetch_bill_events`
    never fetches either."""
    ids = {}
    for item in universe:
        b = _clean_bill(item.get("LegislationNumber", ""))
        if b:
            ids[b] = item.get("LegislationID")
    source = {b: {"latest": m.get("latest_action_date"), "sig": f"{bill_events_fill.READING}|{m.get('latest_action_sig', '')}"}
              for b, m in bills_meta.items() if b in ids}
    stats = {"events_due": 0, "events_backlog": 0, "events_no_id": 0, "events_fetched": 0,
             "events_fetch_failed": 0, "events_fetch_failed_sample": [], "events_skipped_no_date": 0,
             "events_filled_bills": 0, "events_rows_added": 0, "events_cache_unreadable_rows": 0,
             "events_fill_ran": False}
    grid = (extras or {}).get("events_cache_grid")
    fetcher = getattr(_ADAPTER, "fetch_bill_events", None)
    if grid is not None and fetcher is not None:
        cache, bad = bill_events_fill.load_cache(grid, blob_code)
        # Deciding WHAT to fetch needs BILLS.CSV's change signal; using what is already cached does not. On a night
        # BILLS.CSV fails, the cache is still merged, so filled bills never lose their dates (Codex P2 #323, lesson #60).
        if source:
            to_fetch, planned = bill_events_fill.plan(ids, source, hist_by_bill, cache, _parse_date)
            got = bill_events_fill.fetch(to_fetch, ids, source, cache,
                                         lambda lid: fetcher(http_session, lid, blob_code))
            stats.update(planned, **got)
            if got["events_fetch_failed"]:
                _alert("WARN", "API_FAILURE",
                       f"LIS bill events: {got['events_fetch_failed']} of {len(to_fetch)} fetches failed "
                       f"(e.g. {got['events_fetch_failed_sample'][:3]}); those bills keep their older history.")
        merged = bill_events_fill.merge(hist_by_bill, cache, set(ids), _parse_date)
        stats.update(merged, events_cache_unreadable_rows=bad, events_fill_ran=True)
        extras["events_cache"] = cache          # run_bill_tracker writes it back after a successful publish
        if bad:
            _alert("WARN", "DATA_ANOMALY", f"{bill_events_fill.EVENTS_TAB}: {bad} cached row(s) unreadable; refetched.")
    # UNKNOWN, not 0, when BILLS.CSV gave no dates: a missing source must never read as "nothing behind" (audit #15).
    dated = sum(1 for v in source.values() if v["latest"] is not None)
    behind, sample = bill_events_fill.count_behind(source, hist_by_bill, _parse_date) if dated else (None, [])
    stats.update(history_behind_lis=behind, history_behind_lis_sample=sample, history_behind_lis_of=dated)
    return stats


CLASS_PAGE = 1000   # bills per LegislationSearch call (LIS caps an answer; measured 2026-12-14: 1,000 of 3,645)


def fetch_bill_classes(http_session, blob_code, bills):
    """{bill number: LIS LegislationClass}, bills LIS does not list under this session, groups read, note. FAIL-OPEN: a group that fails leaves its bills without a
    class and the reason in `note` (the UI then shows those bills ungrouped; a blank class is an honest absence).

    ASKED BY BILL NUMBER, CLASS_PAGE at a time (audit #192). LIS answers at most CLASS_PAGE bills per call and IGNORES
    PageNumber (measured 2026-12-30 on 20261: page 2 repeats page 1, so 1,000 of 3,645 bills had a class). Its own
    screens name the bills they want instead, in one comma-separated LegislationNumber; so do we, from the session's own
    bill list. ASSUMES LIS keeps honouring that list: a bill nobody asked for in an answer is dropped and reported, and
    a bill left out shows in `class_missing` (Health)."""
    bill_class, not_listed, groups, notes = {}, set(), 0, []
    for at in range(0, len(bills), CLASS_PAGE):
        ask, where = bills[at:at + CLASS_PAGE], f"group {at // CLASS_PAGE + 1}"
        try:
            resp = http_session.post(
                STATE.urls["legislation_search"],
                headers={**HEADERS, "Content-Type": "application/json; charset=utf-8",
                         "X-Pagination": json.dumps({"PageNumber": 1, "PageSize": CLASS_PAGE})},
                json={"SessionCode": blob_code, "LegislationNumbers": [{"LegislationNumber": ",".join(ask)}]}, timeout=30)
            if resp.status_code == 204:   # LIS's "none of these" (knowledge/lis_api_reference): carried bills are listed under their old session
                groups += 1
                not_listed.update(ask)
                continue
            if not (resp.status_code == 200 and resp.content[:1] == b"{"):
                notes.append(f"{where}: HTTP {resp.status_code}, not a JSON object")
                continue
            got = {str(b.get("LegislationNumber") or "").strip(): str(b.get("LegislationClass") or "").strip()
                   for b in resp.json().get("Legislations") or []}
        except Exception as e:
            # Surfaced, never swallowed (Standard #4). A blank class is an honest absence, not a wrong label.
            notes.append(f"{where}: fetch failed: {type(e).__name__}: {e}"[:300])
            continue
        groups += 1
        strays = len(got.keys() - set(ask))
        if strays:
            notes.append(f"{where}: {strays} bill(s) we did not ask for: LIS ignored the list")
        else:
            not_listed.update(n for n in ask if n not in got)
        bill_class.update({n: got[n] for n in ask if got.get(n)})
    note = "; ".join(notes)
    print(f"📑 LegislationClass: {len(bill_class)} of {len(bills)} bills classified ({groups} group(s))"
          + (f" — ⚠️  {note}" if note else ""))
    return bill_class, not_listed, groups, note


def class_gaps(records, bills_meta, not_listed):
    """How many bills have no class, in two counts. class_missing: LIS should have classified them this session and did
    not (0 is the only healthy value). class_missing_carried: carried in from the last session, so LIS answered and left
    them out, because it lists them under THAT session; shown, not a failure. The carried-over flag alone is not enough:
    a finished session puts it on its OWN bills that move on (446 in 2026), and those need a class too."""
    without = [r["bill"] for r in records if not r["legislation_class"]]
    carried_in = sum(1 for b in without if b in not_listed and (bills_meta.get(b) or {}).get("carried_over"))
    return {"class_missing": len(without) - carried_in, "class_missing_carried": carried_in}


def build_bill_records(http_session, session_code, extras=None):
    """Build one structural record per bill. Returns (records, completeness).
    `extras` (a dict, optional) receives side outputs that are NOT part of Bill_Tracker — today `action_where`
    ({bill: codes}) for the Action_Where tab — so Bill_Tracker's bytes never depend on them."""
    blob_code = normalize_session_code(session_code)   # 5-digit (reuse, don't re-implement)

    # 1) Authoritative bill UNIVERSE (titles + status + the completeness source).
    resp = http_session.get(BILL_LIST_URL, headers=HEADERS,
                            params={"sessionCode": blob_code}, timeout=30)
    resp.raise_for_status()
    payload = resp.json()
    if not isinstance(payload, dict):   # explicit, not precedence-dependent (Qodo #159)
        raise RuntimeError("bill universe response was not a JSON object — refusing to overwrite "
                           "(fail-safe: keep last-known-good).")
    universe = payload.get("Legislations") or []
    if not universe:
        raise RuntimeError("bill universe came back empty — refusing to overwrite with nothing "
                           "(fail-safe: keep last-known-good).")

    # 1a) Session DISPLAY NAME — FAIL-OPEN. A label is cosmetic; the bill data is not. If this lookup
    # fails the sheet still writes and the front end falls back to showing the raw session code, which is
    # honest. Never invent the label from the code's digits (see the completeness comment below).
    session_display = ""
    try:
        _sresp = http_session.get(STATE.urls["session_list"],
                                  headers=HEADERS, timeout=30)
        _sresp.raise_for_status()
        _sdata = _sresp.json()
        _slist = _sdata if isinstance(_sdata, list) else next(
            (v for v in _sdata.values() if isinstance(v, list)), [])
        for _s in _slist:
            if str(_s.get("SessionCode", "")).strip() == blob_code:
                _name, _year = str(_s.get("DisplayName", "")).strip(), _s.get("SessionYear")
                if _name and _year:
                    session_display = f"{_year} {_name}"
                break
        if not session_display:
            print(f"⚠️ Session {blob_code} not found in GetSessionListAsync (or it carried no "
                  f"DisplayName/SessionYear) — the header will show the raw code.")
    except Exception as _sess_err:
        print(f"⚠️ Session display-name lookup failed ({_sess_err}) — the header will show the raw code. "
              f"Bill data is unaffected.")

    # 1b) LEGISLATION CLASS — one extra POST per 1,000 bills (see fetch_bill_classes, audit #192).
    #
    # WHY A SECOND CALL: the universe endpoint above carries `LegislationTypeCode` (R/B/J) which separates
    # resolutions from bills but NOT a commending resolution from a substantive one — SR2001 ("2026 Special
    # Session I operating resolution") is `R` exactly like "Commending the Petersburg High School boys'
    # basketball team". Only `LegislationClass` splits them. Verified 2026-07-30 against session 20262.
    #
    # WHY IT MATTERS: that session is 215 commending + 80 memorial = 295 of 300 ceremonial. Without this the
    # 5 real bills are buried. The regular session 20261 sampled 100 and had ZERO ceremonial, so this can
    # never quietly filter real work in a normal session.
    #
    # FAIL-OPEN: a failure here leaves every class blank and the UI shows one ungrouped list — the product
    # it is today. It must NEVER block the write, because a grouping nicety is not worth losing a cycle.
    bill_class, class_not_listed, class_pages, class_note = fetch_bill_classes(
        http_session, blob_code,
        list(dict.fromkeys(n for n in (str(b.get("LegislationNumber") or "").strip() for b in universe) if n)))
    if extras is not None:
        extras["class_not_listed"] = {_clean_bill(n) for n in class_not_listed}   # for whoever must know WHY a class is blank (rebuild_va.py)

    # 2) HISTORY (guarded) → per-bill rows WITH the refid (needed for the structural position).
    hist_df = safe_fetch_csv(_blob_url(blob_code, "HISTORY.CSV"))
    if hist_df.empty:
        raise RuntimeError("HISTORY.CSV came back empty — refusing to overwrite with empty histories "
                           "(fail-safe: keep last-known-good).")
    cols = {c.lower(): c for c in hist_df.columns}
    bill_col = next((cols[c] for c in ("billnumber", "bill_number", "bill_id") if c in cols), None)
    desc_col = next((cols[c] for c in ("description", "history_description", "action") if c in cols), None)
    date_col = next((cols[c] for c in ("historydate", "history_date", "date") if c in cols), None)
    refid_col = next((cols[c] for c in ("history_refid", "refid") if c in cols), None)
    if not (bill_col and desc_col):
        raise RuntimeError(f"HISTORY.CSV missing the bill/description columns (cols={list(hist_df.columns)}) "
                           "— refusing to overwrite with empty histories (fail-safe).")
    hist_by_bill = {}
    bills = hist_df[bill_col].map(_clean_bill)
    descs = hist_df[desc_col].fillna("").astype(str)
    dates = hist_df[date_col].fillna("").astype(str) if date_col else [""] * len(hist_df)
    refids = hist_df[refid_col].fillna("").astype(str) if refid_col else [""] * len(hist_df)
    for b, act, dt, rf in zip(bills, descs, dates, refids):
        # LIS's fixed-position chamber code, read from the RAW line before the strip below: "H " / "S " / " " (blank).
        # A description that is ONLY the code ("S ", 6 rows in 2026) would otherwise lose it to the strip.
        code = (act[:1] if act[:1] in ("H", "S") and act[1:2] in (" ", "") else
                " " if act[:1] == " " else "?")
        act = act.strip()
        if b and act:
            # Normalize the refid at this ingestion boundary — resolve_committee_from_refid matches
            # case-sensitive `^[HS]…` regexes, so a lowercase/mixed-case refid from LIS would silently
            # fail to resolve (Gemini #161). Upper-case once here so every downstream read is clean.
            hist_by_bill.setdefault(b, []).append(
                {"action": act, "date": dt.strip(), "refid": rf.strip().upper(), "code": code})

    # 3) Committee maps (populates the global COMMITTEE_CODE_MAP for resolve_committee_from_refid).
    #    Enrichment only: build_committee_maps already has its OWN static fallback, so this broad
    #    catch is a deliberate belt-and-suspenders guard for a truly unexpected failure — it must
    #    never sink the spine. Kept broad ON PURPOSE (any failure here is acceptable to absorb), but
    #    the alert carries the exception TYPE so an unexpected mode is still diagnosable, not hidden.
    try:
        build_committee_maps(http_session, blob_code)
    except Exception as _cm_err:
        _alert("WARN", "API_FAILURE",
               f"committee map build failed ({type(_cm_err).__name__}: {_cm_err}); using static fallback.")

    # 4) DOCKET (guarded) → upcoming committee meetings per bill. Empty off-season is correct, not an error.
    #
    # LIS's real DOCKET.CSV header is `Com_no, Doc_date, Doc_no, Bill_no` (cached 20261 copy, 2,525 rows). Until
    # 2026-10-31 the bill lookup lacked `bill_no`, so the whole block was skipped WITHOUT an alert and every bill
    # published `upcoming: []` (open_anti_patterns #15, assumptions_audit #152). The committee arrives as a CODE
    # (`Com_no`, e.g. "S01"), resolved STRUCTURALLY through the committee code map — never by text.
    docket_by_bill = {}
    docket_rows_raw = 0                     # rows LIS sent (the denominator for the two counters below)
    docket_columns_unrecognised = 0         # 1 when rows arrived but no bill/date column was recognised
    docket_committee_unmatched = 0          # docket rows whose committee code the map could not name
    docket_unmatched_codes = set()
    doc_df = safe_fetch_csv(_blob_url(blob_code, "DOCKET.CSV"))
    if not doc_df.empty:
        docket_rows_raw = len(doc_df)
        dcols = {c.lower(): c for c in doc_df.columns}
        dbill = next((dcols[c] for c in ("billnumber", "bill_number", "bill_id", "bill_no", "bill") if c in dcols), None)
        ddate = next((dcols[c] for c in ("meetingdate", "meeting_date", "docketdate", "date", "doc_date") if c in dcols), None)
        dcomm = next((dcols[c] for c in ("committeename", "committee_name", "committee", "ownername", "description") if c in dcols), None)
        dcode = next((dcols[c] for c in ("com_no", "committeenumber", "committee_number", "committee_code") if c in dcols), None)
        if dbill and ddate:
            dbills = doc_df[dbill].map(_clean_bill)
            ddates = doc_df[ddate].fillna("").astype(str)
            dcomms = doc_df[dcomm].fillna("").astype(str) if dcomm else [""] * len(doc_df)
            dcodes = doc_df[dcode].fillna("").astype(str) if dcode else [""] * len(doc_df)
            for b, dt, cm, code in zip(dbills, ddates, dcomms, dcodes):
                if b:
                    committee = str(cm).strip()
                    code = str(code).strip().upper()
                    if not committee and code:
                        committee = committee_name_for_code(code)
                        if not committee:
                            # Published with a blank committee (the date still stands) and COUNTED — a new
                            # committee LIS created mid-session, or a map that failed to rebuild.
                            docket_committee_unmatched += 1
                            docket_unmatched_codes.add(code)
                    docket_by_bill.setdefault(b, []).append({"date": str(dt).strip(), "committee": committee})
        else:
            docket_columns_unrecognised = 1
            _alert("WARN", "DATA_ANOMALY",
                   f"DOCKET.CSV for {blob_code} has {docket_rows_raw} rows but no recognisable bill/date column "
                   f"(cols={list(doc_df.columns)}); every bill publishes NO upcoming meetings this cycle. LIS "
                   f"likely renamed its docket columns — update the column names in bill_tracker step 4.")
    if docket_committee_unmatched:
        _alert("WARN", "COMMITTEE_DRIFT",
               f"DOCKET.CSV: {docket_committee_unmatched} of {docket_rows_raw} rows carry committee codes the "
               f"committee map cannot name ({sorted(docket_unmatched_codes)[:10]}); published with a blank committee.")
    # 5) BILLS.CSV (one guarded BULK blob) → chief patron + structural outcome flags for every bill.
    bills_meta, bills_meta_rows, bills_skipped_no_bill = _build_bills_meta(blob_code)
    # 5a) History the bulk file is MISSING, from LIS's per-bill event list (bill_events_fill.py, audit #181).
    fill_stats = _fill_history_from_events(http_session, blob_code, universe, bills_meta, hist_by_bill, extras)
    # 5b) Sponsors.csv (one guarded BULK blob) -> co-patrons for every bill.
    copatrons_by_bill, copatron_stats = _build_copatrons(blob_code)
    if copatron_stats["rows"] == 0:
        _alert("WARN", "API_FAILURE",
               f"Sponsors.csv unavailable or unreadable for {blob_code} ({copatron_stats}); co-patrons published "
               f"empty this cycle -- the rest of the record is unaffected.")

    # Virginia-local (ET) date — NOT the runner's UTC date. An evening run on a UTC CI box would
    # otherwise treat tomorrow as "today" and drop a meeting still scheduled for today in ET
    # (Gemini/Qodo #161). The legislature's own zone comes from the STATE (VA: America/New_York).
    today = datetime.datetime.now(pytz.timezone(STATE.timezone)).date()

    now_utc = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    records, universe_bills, skipped_universe = [], set(), 0
    docket_unparseable, docket_rows_total = 0, 0   # the metric + its denominator (Standard #7)
    outcome_structural, outcome_keyword, patron_present = 0, 0, 0   # trust counters (coverage of the bulk join)
    carried_failed = 0   # option D: bills LIS flags carried over AND failed (published as dead; Health counts them)
    patron_fullname_universe = 0   # bills whose chief-patron FULL name came from the universe (vs BILLS.CSV surname)
    outcome_mismatches = []   # LIS-internal: its status STRING disagrees with its own FLAGS (we publish the flag)
    unverified_bills = []     # no structural flag exists → we published a text-derived value NO oracle confirms
    # …of those, the ones whose own status says the bill is SETTLED. A flagless in-progress bill is ABSENT
    # (nothing to flag yet); a flagless SETTLED bill is the real anomaly. This is the alarm's population.
    unverified_terminal_bills = []
    # Floor-passage self-calibration (Standard #1): among fully-passed BILLS (HB/SB — resolutions are
    # single-chamber and excluded), how many DON'T show both floor passages? Should be ~0; a rising rate
    # means LIS drifted its "passed House/Senate" action vocabulary. floor_both_expected is the denominator.
    floor_house_bills = floor_senate_bills = floor_both_expected = floor_both_missing = 0
    for item in universe:
        bill = _clean_bill(item.get("LegislationNumber", ""))
        if not bill:
            skipped_universe += 1   # surfaced in completeness (source-miss visibility), never silent
            continue
        universe_bills.add(bill)
        rows = hist_by_bill.get(bill, [])
        position = _derive_position(rows, bill)
        upcoming = []
        for d in docket_by_bill.get(bill, []):
            docket_rows_total += 1         # the denominator for the unparseable-rate metric
            meeting_day = _parse_date(d["date"])
            if meeting_day is None:
                docket_unparseable += 1    # counted (over docket_rows_total), not silently dropped
                continue                   # malformed date → skip this meeting; surfaced as a rate
            if meeting_day >= today:       # future meetings only (empty off-season, correctly)
                upcoming.append((meeting_day, d))
        # CHRONOLOGICAL, earliest first: DOCKET.CSV is ordered by committee, and every reader takes upcoming[0] as
        # "the next hearing" (War Room groups, the bill card's fallback). 157 of 1,162 bills had a later meeting
        # first on the 2026 replay (Codex #253). sorted() is stable, so same-day meetings keep LIS's order.
        upcoming = [d for _day, d in sorted(upcoming, key=lambda x: x[0])]

        raw_status = str(item.get("LegislationStatus", "") or "").strip()
        meta = bills_meta.get(bill)
        structural_outcome = _outcome_from_flags(meta)   # STRUCTURAL-first (Standard #3)
        keyword_outcome = _derive_outcome(raw_status)    # always computed — also the reconciliation probe
        # PROVENANCE (W0c, docs/architecture/source_precedence): record WHICH RUNG produced the published
        # outcome, the same way the calendar stamps `Origin` on every row. Without this the adjudication
        # verdict — "the sources disagreed AND we published the oracle's value" — was computed here and then
        # THROWN AWAY, leaving only a bare mismatch rate downstream. That discarded verdict is the root cause
        # of the 2026-07-25 false red: the rate tripped a threshold even though every published value was the
        # authoritative one. With the origin on the row, `published_output_impeached` is derivable downstream
        # for free, and the genuinely-unverified rows stop being invisible.
        if structural_outcome:
            outcome, outcome_structural = structural_outcome, outcome_structural + 1
            outcome_origin = "structural_flag"   # published LIS's OWN flag = the oracle ⇒ NOT impeached
            if _carried_then_failed(meta):
                outcome_origin = "structural_flag_carried"   # still LIS's flags; tells the site "carried over"
                carried_failed += 1
            # Self-calibrating runtime check (Standard #1): LIS's OWN flags are the oracle. A keyword
            # outcome that disagrees means the status STRING and the FLAGS disagree — an observation about
            # LIS's internal consistency, NOT about our accuracy (we published the flag). See the completeness
            # payload comment: this is deliberately no longer an accuracy alarm.
            if keyword_outcome != structural_outcome:
                outcome_mismatches.append(bill)
        else:
            # No oracle exists for this bill: we publish a value derived from LIS's status TEXT that nothing
            # structural confirms. This is the genuinely UNVERIFIED population (fail-closed doctrine — the
            # one the surface must disclose), and it is what the alarm now watches.
            outcome, outcome_keyword = keyword_outcome, outcome_keyword + 1   # flagless (early-stage) bill
            outcome_origin = "keyword_fallback"
            unverified_bills.append(bill)
            # ABSENT vs UNVERIFIED, decided STRUCTURALLY rather than by a clock (owner 2026-07-26: "is there
            # a better way to account for recently introduced / never-made-it-past-prefile bills than
            # silencing alerts the first couple of days?"). A bill still in progress HAS no terminal
            # disposition, so LIS having no terminal flag for it is correct upstream behaviour, not a gap —
            # counting it as unverified would permanently inflate the population and, under fail-closed,
            # keep the days-clean ledger pinned at zero (docs/architecture/source_precedence.md).
            # The expectation comes from our OWN already-computed derivation, not new text parsing and not a
            # date window: `_TERMINAL_OUTCOMES` is the closed set of dispositions that mean the bill's fate
            # is settled. Non-terminal → ABSENT (expected, disclosed with its denominator, no alarm).
            # Terminal-per-the-status-string but NO structural flag → a real anomaly: LIS says the bill is
            # decided while its own flags don't, which is precisely the drift worth hearing about.
            if keyword_outcome in _TERMINAL_OUTCOMES:
                unverified_terminal_bills.append(bill)
        # Chief patron: PREFER the bill-universe payload's OWN Patrons list — LIS's authoritative field,
        # carrying the FULL name ("Jeion A. Ward") + member number, vs BILLS.CSV's surname-only ("Ward").
        # Same call we already make (zero extra LIS traffic). BILLS.CSV is the fallback if LIS ever drops
        # Patrons from the list endpoint. NB: this bulk endpoint carries ONLY the chief patron
        # (PatronTypeID==1) — verified all 3,645 lists are size 1 — so co-patrons remain a separate,
        # bounded per-member backfill, not sourceable here (2026-07-04).
        u_name, u_id = _chief_patron_from_universe(item)
        patron = u_name or (meta["patron_name"] if meta else "")
        patron_id = u_id or (meta["patron_id"] if meta else "")
        if patron:
            patron_present += 1
        if u_name:
            patron_fullname_universe += 1   # coverage of the richer source; a drop = LIS changed the list shape
        floor = _derive_floor(rows)
        floor_house_bills += floor["house"] == "passed"
        floor_senate_bills += floor["senate"] == "passed"
        # Self-calibrating reconciliation: a fully-passed BILL (HB/SB, not a single-chamber resolution)
        # must have cleared BOTH floors. Count the exceptions as a rate (Standard #1/#7).
        if outcome in ("awaiting_governor", "signed", "vetoed") and STATE.two_chamber_bill_re.match(bill):
            floor_both_expected += 1
            if not (floor["house"] == "passed" and floor["senate"] == "passed"):
                floor_both_missing += 1
        records.append({
            "bill": bill,
            "title": str(item.get("Description", "") or "").strip(),
            "status_lis": raw_status,                                # authoritative, always shown
            "outcome": outcome,                                      # structural-first, keyword fallback
            "outcome_origin": outcome_origin,                        # WHICH rung produced it (provenance)
            "patron": patron,                                        # chief patron FULL name (universe payload; BILLS.CSV surname fallback)
            "patron_id": patron_id,
            "chamber": position["current_chamber"],
            "crossed_over": position["crossed_over"],
            "floor_house": floor["house"],                           # ""|"passed"|"defeated" (Timeline Floor stage)
            "floor_senate": floor["senate"],                         # ""|"passed"|"defeated" (Timeline Floor stage)
            "last_committee": position["last_committee"],
            "referral_count": position["referral_count"],
            "latest_vote": _latest_vote(rows),                       # {tally, location, date}
            "upcoming": upcoming,                                    # [{date, committee}] (empty off-season)
            "last_action_date": rows[-1]["date"] if rows else "",
            "history": [{"action": r["action"], "date": r["date"]} for r in rows],  # UI doesn't need refids
            "data_as_of_utc": now_utc,                               # trust: freshness
            "source": STATE.source_name,                             # trust: provenance
            # LIS's own class. Blank when the class call failed — the UI then shows one ungrouped list
            # rather than guessing, because a wrong label is worse than no label.
            "legislation_class": bill_class.get(bill, ""),
            # [{name, member_id, role}] in LIS's order, chief patron excluded. [] = LIS lists none; None = unknown
            # (Sponsors.csv down this cycle) -- written as an EMPTY cell so the app says "not available" rather
            # than "none". The two must never collapse into one value (pre-push audit #15).
            "copatrons": copatrons_by_bill.get(bill, []) if copatron_stats["rows"] else None,
        })
        if extras is not None:
            extras.setdefault("action_where", {})[bill] = _action_where(rows, bill,
                                                                       extras.setdefault("action_where_stats", {}))

    # 5) COMPLETENESS (the top trust signal, free).
    history_bills = set(hist_by_bill)
    completeness = {
        # Human-readable session, STRUCTURAL not inferred: `Session/api/GetSessionListAsync` carries
        # `DisplayName` ("Regular Session" / "Special Session I") and `SessionYear`, so the label is LIS's
        # own words. The tempting shortcut — read the last digit of "20262" and call anything != 1 a special
        # session — is an inference about a code format nobody promised us (Standard #1/#3). Empty string
        # when the lookup fails; the front end then shows the raw code rather than a guess.
        "session_display": session_display,
        # The AUTHORITATIVE session code. The front end previously had to infer it as `${year}1`, which is
        # wrong for every special session — measured 2026-07-31: the live sheet holds session 20262 and the
        # inference produced "20261", so bill links pointed at the wrong session entirely.
        "session_code": blob_code,
        "universe_count": len(universe_bills),
        "records_written": len(records),
        "history_bills": len(history_bills),
        "prefiled_no_history": len(universe_bills - history_bills),
        # The instrument that was missing (audit #181): bills whose latest action in LIS's nightly BILLS.CSV is newer
        # than our newest history row, counted AFTER the event fill. 0 is the only healthy value. It does not care
        # WHY a bill is behind, so it also catches the next unknown way a source goes stale.
        **fill_stats,
        # LIS's class coverage (open_anti_patterns #21, audit #192): see class_gaps.
        "class_classified": sum(1 for r in records if r["legislation_class"]),
        **class_gaps(records, bills_meta, class_not_listed),
        "class_pages": class_pages,
        "class_note": class_note,
        "in_history_not_in_universe": sorted(history_bills - universe_bills),  # should be empty
        "skipped_malformed_universe": skipped_universe,
        # Unparseable DOCKET dates as a RATE with its explicit denominator (Standard #7), not a bare
        # count — so a format change reads as a rising fraction regardless of docket size.
        "docket_unparseable_dates": docket_unparseable,
        "docket_rows_total": docket_rows_total,
        "docket_unparseable_rate": round(docket_unparseable / docket_rows_total, 4) if docket_rows_total else 0.0,
        # DOCKET ingest health (assumptions_audit #152). rows_raw = what LIS sent; columns_unrecognised = 1 means
        # rows arrived but none could be read (so every `upcoming` is empty); committee_unmatched counts rows whose
        # Com_no code the committee map could not name (the codes are listed so the drift is diagnosable).
        "docket_rows_raw": docket_rows_raw,
        "docket_columns_unrecognised": docket_columns_unrecognised,
        "docket_committee_unmatched": docket_committee_unmatched,
        "docket_committee_unmatched_codes": sorted(docket_unmatched_codes)[:20],
        # BILLS.CSV bulk-join coverage (trust: did the patron/outcome enrichment actually reach the bills?)
        "bills_meta_rows": bills_meta_rows,
        "bills_skipped_no_bill": bills_skipped_no_bill,   # malformed BILLS.CSV rows (no bill id), counted
        # Sponsors.csv (co-patrons). copatron_rows == 0 means the source was down, so an empty co-patron list
        # that cycle is "unknown", not "none"; unknown_roles counts PATRON_TYPE values outside the measured
        # vocabulary (published verbatim anyway -- the count is the drift signal).
        "copatron_rows": copatron_stats["rows"],
        "copatron_bills": sum(1 for r in records if r["copatrons"]),   # None (unknown) counts as 0 here
        "copatron_skipped_no_bill": copatron_stats["skipped_no_bill"],
        "copatron_unknown_roles": copatron_stats["unknown_roles"],
        "outcome_structural": outcome_structural,
        "outcome_carried_failed": carried_failed,   # LIS flags carried over AND failed -> dead (option D)
        "outcome_keyword_fallback": outcome_keyword,
        "patron_present": patron_present,
        "patron_missing": len(records) - patron_present,
        # Coverage of the RICHER chief-patron source (universe full name vs BILLS.CSV surname). Steady ≈
        # records_written; a drop means LIS stopped carrying Patrons on the list endpoint and we fell back
        # to surnames (a display regression, not a data loss — surfaced, per Standard #7).
        "patron_fullname_universe": patron_fullname_universe,
        "patron_fullname_universe_rate": round(patron_fullname_universe / len(records), 4) if records else 0.0,
        # ── LIS-INTERNAL consistency observation (NOT an accuracy metric — re-aimed 2026-07-25) ──────────
        # Among bills LIS gives structural flags for, how often does LIS's own status STRING disagree with
        # LIS's own FLAGS? We publish the flag (the oracle), so a disagreement here does NOT impeach our
        # output — it reports that LIS's two surfaces disagree with each other. On 2026-07-25 this read
        # 12.2% (443/3,633: LIS batch-marked interim carryover in the flags and left the strings alone) and
        # tripped a RED accuracy ring while every published value was correct. It is deliberately no longer
        # an alarm; `outcome_impeached` below is the accuracy-bearing number.
        "outcome_keyword_mismatches": len(outcome_mismatches),
        "outcome_keyword_mismatch_rate": round(len(outcome_mismatches) / outcome_structural, 4) if outcome_structural else 0.0,
        "outcome_mismatch_sample": sorted(outcome_mismatches)[:10],
        # ── The ACCURACY-bearing numbers (what the trust surface must key on) ────────────────────────────
        # impeached = we published a value the authoritative source contradicts. Structurally 0 here: every
        # flagged bill publishes the flag itself, so our value cannot disagree with the oracle. Emitted
        # explicitly (rather than left implicit) so the surface reads a VERDICT, not a raw disagreement rate.
        "outcome_impeached": 0,
        # UNVERIFIED = we published a text-derived outcome that NO oracle confirms (flagless bills). This is
        # the population fail-closed doctrine says to disclose — and the one nothing alarmed on before.
        "outcome_unverified": outcome_keyword,
        "outcome_unverified_rate": round(outcome_keyword / len(records), 4) if records else 0.0,
        "outcome_unverified_sample": sorted(unverified_bills)[:10],
        # The unverified population SPLIT by whether a flag was ever owed (structural, not clock-based):
        #   absent   = still in progress → LIS has no terminal fact to flag yet. Expected; disclosed, never alarmed.
        #   terminal = its own status says SETTLED, yet no structural flag exists → the real anomaly.
        # This is what lets a session opening (+thousands of new in-progress bills) stay silent without
        # muting anything, and it needs no annual re-tuning (Standards #1/#8).
        "outcome_unverified_terminal": len(unverified_terminal_bills),
        "outcome_unverified_terminal_sample": sorted(unverified_terminal_bills)[:10],
        "outcome_unverified_absent": outcome_keyword - len(unverified_terminal_bills),
        # Floor-passage coverage + self-calibrating reconciliation (Timeline Floor stages). The mismatch
        # rate is the share of fully-passed BILLS not showing both floor passages — a drift signal on LIS's
        # "passed House/Senate" vocabulary; steady ≈ 0 on 2026 data.
        "floor_passage_house_bills": floor_house_bills,
        "floor_passage_senate_bills": floor_senate_bills,
        "floor_passage_both_expected": floor_both_expected,
        "floor_passage_both_missing": floor_both_missing,
        "floor_passage_reconcile_rate": round(floor_both_missing / floor_both_expected, 4) if floor_both_expected else 0.0,
        "checked_at_utc": now_utc,
    }
    # Self-calibrating check must ALERT, not just sit in the JSON (Standard #4; CodeRabbit #191). Steady
    # state is 0 (validated 1157/1157); >1% of fully-passed bills missing a floor passage means LIS drifted
    # its "passed House/Senate" action vocabulary and the Timeline's Floor stages are silently under-counting.
    if floor_both_expected and (floor_both_missing / floor_both_expected) > 0.01:
        _alert("WARN", "DATA_ANOMALY",
               f"floor-passage reconcile drift: {floor_both_missing}/{floor_both_expected} fully-passed "
               f"bills lack both floor passages ({100 * floor_both_missing / floor_both_expected:.1f}%; "
               f"steady ≈ 0). LIS's floor-passage vocabulary may have changed — check _PASS_HOUSE_RE / "
               f"_PASS_SENATE_RE against current HISTORY actions.")
    return records, completeness


def _publish_bill_tick_after_success(sheet):
    """Tick gate, success path (going private A1, Codex #279): THIS cycle succeeded, so the bill's Tick_Gate row moves
    forward from the cycle's START, using the shared meeting windows (Sheet1!AC1). Non-fatal: a failure is alerted
    and only means Cloudflare offers every tick until the row is written."""
    try:
        raw_state = sheet.worksheet("Sheet1").acell(cadence.CADENCE_STATE_CELL).value
        now_utc = datetime.datetime.now(pytz.utc)
        nxt = cadence.next_due(raw_state, now_utc, cadence.floors_for("bill", STATE.code), CYCLE_START_UTC)
        cadence.write_tick_gate(sheet, "bill_tracker.yml", nxt, now_utc, "full cycle succeeded")
        print(f"⏱️ Tick gate: next bill cycle due {nxt:%Y-%m-%d %H:%M} UTC")
    except _tick_gate_io_errors() as e:   # audited: categorized alert; the cycle's own writes are already done
        _alert("WARN", "API_FAILURE", f"tick gate write after the cycle failed ({type(e).__name__}: {e}) — Cloudflare "
               f"dispatches every tick until it is written.")


def _read_events_cache():
    """Rows of the `Bill_Events` tab (bill_events_fill.py). [] when the tab does not exist yet (first run: everything
    behind is fetched, capped per run). None, with an alert, when it cannot be read: the caller then fetches nothing
    this run rather than refetch blind."""
    creds_json = os.environ.get("GCP_CREDENTIALS")
    if not creds_json:
        return None
    try:
        gc = sheets_retry.authorize(Credentials.from_service_account_info(
            json.loads(creds_json), scopes=["https://www.googleapis.com/auth/spreadsheets"]))
        try:
            ws = gc.open_by_key(SPREADSHEET_ID).worksheet(bill_events_fill.EVENTS_TAB)
        except gspread.exceptions.WorksheetNotFound:
            return []
        return sheets_retry.call_with_retry(ws.get_all_values, label="Bill_Events read")
    except (gspread.exceptions.APIError, gspread.exceptions.GSpreadException, ValueError) as err:
        _alert("WARN", "API_FAILURE", f"{bill_events_fill.EVENTS_TAB} read failed ({type(err).__name__}: {err}); "
                                      f"no LIS event fetch this run, history may stay behind LIS.")
        return None


def write_bill_tracker(records, completeness):
    """Write records + a completeness summary to the Bill_Tracker tab (create if missing).
    Resizes the grid first — gspread.update does NOT auto-expand and errors past the grid.

    RETURNS `(prior_unverified, prior_universe, sheet, published)`:
      * `published` — False when the publish breaker HELD this run (publish_breaker.py): no row was written, and the
        caller must not publish any other tab built from this run either (Codex #317: a held bill tab with a fresh
        Bill_Summaries tab beside it would show another session's summary on a reused bill id).
      * `prior_unverified`, `prior_universe` — last cycle's counts (read from the completeness cell *before* the overwrite), or
        None when there is no usable prior payload. The caller uses it as the baseline for the
        unverified-population delta guard — a fixed threshold can't work there (the population is
        legitimately large in-session, ~0 off-season). None means "no baseline", and the caller then
        declines to alarm rather than inventing a comparison.
      * `sheet` — the already-authorized workbook handle, so the end-of-cycle Metrics_History flush (W0d)
        reuses this connection instead of re-authenticating."""
    creds_json = os.environ.get("GCP_CREDENTIALS")
    if not creds_json:
        raise RuntimeError("GCP_CREDENTIALS not set")
    gc = sheets_retry.authorize(Credentials.from_service_account_info(
        json.loads(creds_json), scopes=["https://www.googleapis.com/auth/spreadsheets"]))
    sheet = gc.open_by_key(SPREADSHEET_ID)

    # House Floor / Senate Floor are APPENDED (cols Q,R) so the existing A..P column indices the front
    # end reads stay stable; the metadata cells sit in the reserved zone clear of the data.
    # Values: "passed" (cleared that floor) | "defeated" (reached that floor, voted down) | "" (no floor event).
    # "Class" is LIS's own LegislationClass (Legislation / Commending Resolution / Memorial Resolution /
    # Budget / Procedural). APPENDED at T so every A..S index the front end reads stays put; the
    # completeness payload moves one right to U. Measured 2026-07-30: session 20262 is 215 commending +
    # 80 memorial = 295 of 300 ceremonial, so without this column a special session buries its 5 real
    # bills. Structural field, never a keyword match on the title (Standard #3).
    rows = bill_tracker_rows(records)   # header + rows, width-checked (bill_rows.py)
    # Data A..U (U = co-patrons, appended so every A..T index the front end reads stays put). The row-1
    # metadata cells live in the reserved zone (Z1 cadence marker, AA1 completeness -- see BILL_TRACKER_HEADER
    # and the import-time checks). The FRONT END finds completeness by CONTENT (the cell that parses as JSON
    # carrying `universe_count`), so moving it needs no front-end change. See web/src/data/gviz.ts.
    completeness_cell, need_rows = COMPLETENESS_CELL, len(rows) + 50
    need_cols = max(_col_number(c) for c in METADATA_CELLS.values())

    try:
        ws = sheet.worksheet(BILL_TRACKER_TAB)
        if ws.row_count < need_rows or ws.col_count < need_cols:   # grow to fit (update won't auto-expand)
            ws.resize(rows=max(ws.row_count, need_rows), cols=max(ws.col_count, need_cols))
    except gspread.exceptions.WorksheetNotFound:
        ws = sheet.add_worksheet(title=BILL_TRACKER_TAB, rows=need_rows, cols=need_cols)

    # Read the PRIOR completeness payload before clearing — this is the only moment last cycle's numbers
    # are still on the sheet. Wrapped: a missing/garbled prior payload must never block today's write.
    prior_unverified = None
    prior_universe = None
    prior_payload = None   # the whole prior payload, for the publish breaker (publish_breaker.py)
    try:
        _raw_prior = ws.acell(completeness_cell).value
        if _raw_prior:
            _prior = json.loads(_raw_prior)
            prior_payload = _prior if isinstance(_prior, dict) else None
            _pv = _prior.get("outcome_unverified")
            if isinstance(_pv, int):
                prior_unverified = _pv
            _pu = _prior.get("universe_count")
            if isinstance(_pu, int):
                prior_universe = _pu
    except (gspread.exceptions.APIError, ValueError, TypeError, AttributeError) as _prior_err:
        # Categorized + visible (Standard #4) — never a bare except, never silent. No baseline this cycle.
        print(f"ℹ️  [BILL_TRACKER] no usable prior completeness payload ({type(_prior_err).__name__}: "
              f"{_prior_err}) — the unverified-delta guard has no baseline this cycle and will not alarm.")

    # Write-time invariant on the new provenance column, mirroring the calendar worker's I2 and the lesson
    # of audit #176 (a producer emitted an Origin the validator didn't know, and a false alarm fired
    # forever). Here the failure would be quieter and worse: an unregistered origin means the trust surface
    # cannot tell whether those rows are oracle-confirmed. Counted + alerted, never silently written.
    _bad_origins = {}
    for _r in records:
        _o = _r.get("outcome_origin")
        if _o not in OUTCOME_ORIGINS:
            _bad_origins[_o] = _bad_origins.get(_o, 0) + 1
    if _bad_origins:
        _alert("CRITICAL", "DATA_ANOMALY",
               f"unregistered outcome_origin value(s) {_bad_origins} across {sum(_bad_origins.values())} "
               f"of {len(records)} bills — the trust surface cannot classify those rows as verified or not. "
               f"Register the value in OUTCOME_ORIGINS or fix the producer.")

    # Publish breaker (publish_breaker.py): never replace the tab with a SMALLER bill list within the same session, nor
    # with an older session. Measured: no in-session shrink in 89 VA publishes; the only drop that was not a new
    # session was the session read backwards (#163). On HOLD the rows stay, the prior payload is stamped with the
    # refusal (Health counts it), and the tick gate is NOT moved, so the next tick retries. A bill the source stops
    # listing is never dropped: its last row stays, and Health stays red until it is listed again.
    _held_ok, _held_why, _held = publish_breaker.judge(
        prior_payload, completeness.get("session_code"), completeness.get("records_written", len(records)),
        state=STATE.code, today=CYCLE_START_UTC.astimezone(pytz.timezone(STATE.timezone)).date(),
        new_bills=[r[0] for r in rows[1:]], published=lambda: ws.col_values(1)[1:])
    _held_ok, _held_why, _held = session_copy.gate(
        (_held_ok, _held_why, _held), ws, STATE.code, prior_payload, completeness.get("session_code"),
        completeness.get("records_written", len(records)),
        CYCLE_START_UTC.astimezone(pytz.timezone(STATE.timezone)).date(), skip=STATE.session_copy_skip)
    if not _held_ok:
        publish_breaker.hold(ws, completeness_cell, prior_payload, _held, _held_why,
                             CYCLE_START_UTC.strftime("%Y-%m-%dT%H:%M:%SZ"))
        completeness["publish_held_runs"] = _held["runs"]
        _alert("CRITICAL", "DATA_ANOMALY",
               f"Bill_Tracker NOT replaced — {_held_why}. The previous {prior_payload.get('records_written')} bills stay "
               f"on the site. A truncated or partial source read is the usual cause.")
        return prior_unverified, prior_universe, sheet, False
    rows = publish_breaker.keep_rows(ws, rows, _held)
    if ws.row_count < len(rows) + 1:
        ws.resize(rows=len(rows) + 1)
    publish_breaker.note(completeness, _held_why, _held, CYCLE_START_UTC.strftime("%Y-%m-%dT%H:%M:%SZ"))
    if _held or _held_why.startswith("ok, but"):
        _alert("WARN", "DATA_ANOMALY", f"Bill_Tracker published — {_held_why}.")

    # ONE request replaces the whole tab: rows + the completeness summary (front-end trust header) + the guardrail-#5
    # last-run marker (cadence.BILL_LAST_RUN_CELL, Z1), with blanks over everything else (what ws.clear() did). It was
    # clear() then write — two calls — so a failed write left the site with NO bills until the next good cycle
    # (assumptions_audit #179). The marker is written ONLY on a successful cycle (we only reach here on success), so a
    # failed run leaves the prior marker → the next scheduled tick sees a stale marker and is eligible to run
    # (fail-toward-freshness). Same write-on-success discipline as the calendar worker's AA1/AC1.
    sheet_replace.replace_tab(ws, rows, cells={
        completeness_cell: json.dumps(completeness, ensure_ascii=False),
        cadence.BILL_LAST_RUN_CELL: CYCLE_START_UTC.strftime("%Y-%m-%dT%H:%M:%SZ"),   # the cycle's START (cadence.py)
    })
    _publish_bill_tick_after_success(sheet)
    return prior_unverified, prior_universe, sheet, True


def _flush_best_effort(sheet=None, completeness=None):
    """Get this cycle's buffered alerts to Metrics_History from ANY exit path, opening a connection if the
    cycle died before one existed.

    WHY (CodeRabbit #227, P2): the normal flush sits at the very end of `run_bill_tracker`, so every early
    `return` — a failed session discovery, an authorization halt — buffered a CRITICAL alert and then
    dropped it. Those are precisely the cycles the Health panel most needs to describe: the tab would show
    a stale "all clear" while the worker had actually refused to run. Same class as W0d itself (an alert
    that structurally cannot reach the surface), just on the failure paths.

    FAIL-OPEN: reporting must never mask the condition being reported, so every error here is printed and
    swallowed — the caller's own control flow (`return` / `raise`) is untouched.
    """
    try:
        if sheet is None:
            creds = os.environ.get("GCP_CREDENTIALS")
            if not creds:
                return                      # local/dev run with no creds: stdout already carried the alert
            gc = sheets_retry.authorize(Credentials.from_service_account_info(
                json.loads(creds), scopes=["https://www.googleapis.com/auth/spreadsheets"]))
            sheet = gc.open_by_key(SPREADSHEET_ID)
        flush_alerts_to_metrics_history(sheet, completeness)
    except Exception as flush_err:
        print(f"⚠️ [BILL_TRACKER] could not report this cycle to Metrics_History: {flush_err}")


def run_bill_tracker():
    try:
        http_session = get_armored_session()   # counted/guarded (guardrail #4)

        # Session derived at runtime from the Session API (Standard #5 — never hardcoded).
        info, ok, _auth_failed = get_active_session_info(http_session)
        if not ok or not info or not info.get("code"):
            _alert("CRITICAL", "API_FAILURE",
                   "could not derive the active session; skipped (kept last-known-good).")
            _flush_best_effort()          # the panel must SAY the worker refused to run (CodeRabbit #227)
            return
        session_code = str(info["code"])
        if info.get("held_back_from"):
            # LIS flagged only an OLDER session than the live sheet's (audit #163): held on the sheet's session.
            _alert("CRITICAL", "DATA_ANOMALY",
                   f"session choice held on {session_code}: LIS flags only {info['held_back_from']}, which is older "
                   f"than the session the live sheet holds. Not following it backwards.")
        if info.get("waiting"):
            _alert("WARN", "TIMING_LAG", f"{info['waiting']}; still reading {session_code}.")
        for _cat, _words in info.get("problems") or []:
            _alert("WARN", _cat, f"{_words}; still reading {session_code}.")

        # LIS-authorization gate (ban-safe): never pull data for an unauthorized session. A-1: auto-follow
        # the active session LIS declares (probe-verified in session_follow_gate) instead of a hard annual
        # halt; historical sessions stay frozen; halts only if LIS actually refuses the key. Shares the S2
        # probe cache with the calendar worker (the probe fires once across both).
        proceed, halt_reason = session_follow_gate(session_code, http_session)
        if not proceed:
            _alert("CRITICAL", "API_FAILURE", f"LIS authorization halt — session {session_code}: {halt_reason}")
            _flush_best_effort()          # ditto: an authorization halt must reach the Health tab
            return

        extras = {"events_cache_grid": _read_events_cache()}
        if extras["events_cache_grid"] is None:
            del extras["events_cache_grid"]     # unreadable this run: fetch nothing (the behind-count still reports)
        records, completeness = build_bill_records(http_session, session_code, extras)
        # Read by the guard (session_gate.verdict): what LIS says about sessions this run did not follow.
        completeness.update({"session_waiting": info.get("waiting") or "", "session_problems": [w for _, w in info.get("problems") or []]})
        # Summaries (one guarded bulk blob) go to their OWN tab, read lazily by the bill card -- built before the
        # main write so their counts ride in this cycle's completeness payload.
        summary_rows, summary_stats = _build_summaries(completeness["session_code"])
        completeness.update({"summary_rows": summary_stats["rows"], "summary_bills": summary_stats["bills"],
                             "summary_skipped_bad_bill": summary_stats["skipped_bad_bill"],
                             "summary_unknown_types": summary_stats["unknown_types"],
                             "summary_empty_text": summary_stats["empty_text"]})
        # Is each LIS file still moving? Judged on the Last-Modified stamps the fetches above already carried.
        completeness.update(feed_liveness.payload(feed_liveness.judge(
            {name: feed_liveness.parse_http_date(blob_last_modified(_blob_url(completeness["session_code"], name)))
             for name in LIS_FILES}, datetime.datetime.now(datetime.timezone.utc))))
        _aw = extras.get("action_where_stats", {})
        # CENSUS on Health (owner 2026-11-01, case law #155): the What's new "No chamber" bucket must hold only rows LIS
        # leaves blank. These two are 0 on a healthy cycle; the Health screen reads them from this payload.
        completeness.update({"action_where_unknown": _aw.get("action_where_unknown", 0),
                             "action_where_disagree": _aw.get("action_where_disagree", 0),
                             "action_where_no_chamber": _aw.get("action_where_no_chamber", 0)})
        prior_unverified, prior_universe, _sheet, published = write_bill_tracker(records, completeness)
        if not published:
            # The breaker held this run (CRITICAL already raised). Every tab built from it holds too: Action_Where and
            # Bill_Summaries are keyed to the bill rows, and summaries are looked up by bill id alone (Codex #317).
            print(f"⏸️  [BILL_TRACKER] publish held ({completeness.get('publish_breaker')}); "
                  f"{action_where.ACTION_WHERE_TAB} and {BILL_SUMMARIES_TAB} also left as last published.")
            _flush_best_effort(_sheet, completeness)
            return
        if _aw.get("action_where_unknown"):
            _alert("WARN", "DATA_ANOMALY", f"Action_Where: {_aw['action_where_unknown']} history rows carry no LIS chamber "
                                           f"code field at all (steady state 0) — LIS may have changed the HISTORY "
                                           f"description format; those rows show no bracket. {_aw}")
        if _aw.get("action_where_disagree"):
            _alert("WARN", "DATA_ANOMALY", f"Action_Where: {_aw['action_where_disagree']} history rows where LIS's chamber "
                                           f"code disagrees with the committee refid's chamber (steady state 0); the "
                                           f"row's own code is shown and that refid places nothing (audit #182). "
                                           f"LIS's data contradicts itself on these rows. {_aw}")
        try:
            # What's new "(In the House)" — a separate, additive tab (Bill_Tracker stays byte-identical).
            action_where.write(_sheet, action_where.rows_for(extras.get("action_where", {})))
        except (gspread.exceptions.APIError, gspread.exceptions.GSpreadException) as _aw_err:
            _alert("WARN", "API_FAILURE", f"{action_where.ACTION_WHERE_TAB} write failed ({type(_aw_err).__name__}: "
                                          f"{_aw_err}); What's new shows actions without where they happened.")
        if extras.get("events_cache") is not None:
            try:
                for _code, _n in bill_events_fill.keep_finished(_sheet, extras["events_cache_grid"],
                                                                completeness["session_code"]).items():
                    print(f"📦 {bill_events_fill.EVENTS_TAB}_{_code}: kept the actions of {_n} bills of a finished session")
                _grid, _oversize = bill_events_fill.cache_rows(extras["events_cache"], completeness["session_code"],
                                                               {r["bill"] for r in records},
                                                               records[0]["data_as_of_utc"] if records else "")
                sheet_replace.replace_or_create(_sheet, bill_events_fill.EVENTS_TAB, _grid,
                                                width=len(bill_events_fill.EVENTS_HEADER))
                if _oversize:
                    _alert("WARN", "DATA_ANOMALY", f"{bill_events_fill.EVENTS_TAB}: {_oversize} bill(s) have more events "
                                                   f"than one cell holds; used this run, fetched again next run.")
            except (gspread.exceptions.APIError, gspread.exceptions.GSpreadException, ValueError) as _ev_err:
                _alert("WARN", "API_FAILURE", f"{bill_events_fill.EVENTS_TAB} write failed ({type(_ev_err).__name__}: "
                                              f"{_ev_err}); this run's history is published, next run refetches.")
        if completeness["history_behind_lis"] is None and completeness["records_written"]:
            _alert("WARN", "API_FAILURE", "BILLS.CSV gave no action dates this run, so whether our history is behind "
                                          "LIS is UNKNOWN (Health shows no reading); cached LIS events were still used.")
        elif completeness["history_behind_lis"]:
            _alert("WARN", "DATA_ANOMALY",
                   f"{completeness['history_behind_lis']} of {completeness['history_behind_lis_of']} bills: LIS's "
                   f"BILLS.CSV shows an action newer than our history (e.g. {completeness['history_behind_lis_sample'][:5]}); "
                   f"{completeness['events_backlog']} wait for the next run's event fetch, "
                   f"{completeness['events_fetch_failed']} fetches failed this run.")
        if completeness["class_missing"]:
            _alert("WARN", "DATA_ANOMALY", f"LegislationClass: {completeness['class_missing']} bill(s) of this session "
                                           f"have no class from LIS ({completeness['class_pages']} group(s) read"
                                           f"{'; ' + completeness['class_note'] if completeness['class_note'] else ''}); "
                                           f"they show ungrouped.")
        if completeness["feeds_stale"]:
            _alert("WARN", "DATA_ANOMALY", f"LIS files that stopped updating: {completeness['feeds_why']}. Our copy "
                                           f"still matches them, so the outside checks pass; the data is old.")
        elif completeness["feeds_stale"] is None or completeness["feeds_together"] is False:
            _alert("WARN", "DATA_ANOMALY", f"LIS file freshness could not be judged this run "
                                           f"({completeness['feeds_why'] or 'no stamps'}).")
        if not summary_rows:
            _alert("WARN", "API_FAILURE",
                   f"Summaries.csv unavailable or unreadable ({summary_stats}); {BILL_SUMMARIES_TAB} left as last "
                   f"cycle's unless those are an older session's.")
        try:
            write_bill_summaries(_sheet, summary_rows, summary_stats, completeness["session_code"])
        except (gspread.exceptions.APIError, gspread.exceptions.GSpreadException) as _sum_err:
            # Enrichment only: the bill record is already written. Categorized + visible, never silent.
            _alert("WARN", "API_FAILURE", f"{BILL_SUMMARIES_TAB} write failed ({type(_sum_err).__name__}: "
                                          f"{_sum_err}); bill cards keep last cycle's summaries.")
        if summary_rows:
            if summary_stats["unknown_types"] or summary_stats["skipped_bad_bill"]:
                _alert("WARN", "DATA_ANOMALY",
                       f"Summaries.csv drift: {summary_stats['unknown_types']} row(s) with a SUMMARY_TYPE outside "
                       f"{sorted(SUMMARY_STAGE_RANK)} (published unranked), {summary_stats['skipped_bad_bill']} "
                       f"with a bill id we could not read (skipped).")
        crossed = sum(1 for r in records if r["crossed_over"])
        print(f"✅ Bill_Tracker written: {len(records)} bills "
              f"({completeness['prefiled_no_history']} prefiled-no-history, {crossed} crossed over, "
              f"{completeness['patron_present']} with patron). "
              f"Completeness: {completeness['records_written']}/{completeness['universe_count']} of the "
              f"universe; {len(completeness['in_history_not_in_universe'])} in-history-not-in-universe; "
              f"{completeness['skipped_malformed_universe']} skipped. "
              f"Outcome: {completeness['outcome_structural']} structural / "
              f"{completeness['outcome_keyword_fallback']} keyword-fallback; "
              f"keyword-vs-structural mismatch {completeness['outcome_keyword_mismatch_rate']:.2%}.")
        if completeness["in_history_not_in_universe"]:
            _alert("WARN", "DATA_ANOMALY",
                   f"{len(completeness['in_history_not_in_universe'])} bills in HISTORY but absent from "
                   f"the universe: {completeness['in_history_not_in_universe'][:10]}")
        # ── RE-AIMED 2026-07-25 (docs/architecture/source_precedence, incident_counter §3c) ──────────────
        # The keyword-vs-structural mismatch RATE is no longer an alarm. It measures LIS's INTERNAL
        # consistency (its status STRING vs its own FLAGS), not our accuracy: on a mismatch we publish the
        # FLAG — the oracle — so our output is not impeached. Alarming on it produced a RED accuracy ring on
        # 2026-07-25 (12.2%, 443/3,633) when LIS batch-marked interim carryover in the flags without touching
        # the strings, while every value we published was correct. It stays VISIBLE as an upstream-drift
        # observation (printed + in the payload); it no longer claims our data is wrong.
        if completeness["outcome_keyword_mismatch_rate"] > 0.01:
            print(f"ℹ️  [BILL_TRACKER/upstream-observation] LIS status-string vs LIS-flag disagreement "
                  f"{completeness['outcome_keyword_mismatch_rate']:.2%} "
                  f"({completeness['outcome_keyword_mismatches']} of {completeness['outcome_structural']}, "
                  f"e.g. {completeness['outcome_mismatch_sample']}). We publish the FLAG, so no published "
                  f"value is impeached — this reports LIS disagreeing with itself, not a defect in our data.")
        # What DOES deserve an alarm: the genuinely UNVERIFIED population — bills with no structural flag,
        # where we publish a text-derived outcome NO oracle confirms (fail-closed doctrine). The rule itself
        # lives in `unverified_jump_is_alarming` (pure + golden-tested); `prior_unverified` is last cycle's
        # value, read from the sheet before the overwrite.
        if unverified_jump_is_alarming(prior_unverified, completeness["outcome_unverified"],
                                       prior_universe, completeness.get("universe_count")):
            _alert("WARN", "DATA_ANOMALY",
                   f"UNVERIFIED outcomes jumped {prior_unverified} → {completeness['outcome_unverified']} "
                   f"of {completeness['records_written']} bills "
                   f"(e.g. {completeness['outcome_unverified_sample']}) — these publish a text-derived "
                   f"outcome no structural flag confirms. A jump means LIS stopped emitting flags for a "
                   f"population it used to flag; check BILLS.CSV coverage.")
        # The SHARP half of the same signal, and the reason this needs no start-of-session muting: a bill
        # whose own status says it is SETTLED but which carries no structural flag. Unlike the population
        # above, this one has no legitimate steady state — a settled bill always has a disposition — so it
        # takes an ABSOLUTE floor rather than a delta, and it cannot be inflated by a wave of newly
        # introduced (in-progress) bills. Owner-raised 2026-07-26: the structural alternative to silencing
        # alerts for the first days of a session.
        if completeness["outcome_unverified_terminal"]:
            _alert("WARN", "DATA_ANOMALY",
                   f"{completeness['outcome_unverified_terminal']} bill(s) read as SETTLED by LIS's status "
                   f"but carry no structural flag "
                   f"(e.g. {completeness['outcome_unverified_terminal_sample']}) — LIS's own status and "
                   f"flags disagree about whether these are decided; we published the text-derived outcome, "
                   f"which nothing structural confirms.")
        # BILLS.CSV TOTAL failure (fetch empty or bill column undetected) — distinct from partial
        # under-coverage: every bill lost its patron + structural outcome this cycle (CodeRabbit #162).
        if completeness["copatron_unknown_roles"]:
            _alert("WARN", "DATA_ANOMALY",
                   f"{completeness['copatron_unknown_roles']} Sponsors.csv row(s) carry a PATRON_TYPE outside "
                   f"{sorted(KNOWN_PATRON_ROLES)} -- published verbatim; LIS may have added a patron role.")
        if completeness["bills_meta_rows"] == 0 and completeness["records_written"] > 0:
            _alert("WARN", "API_FAILURE",
                   "BILLS.CSV fetched/parsed to 0 rows — patron + structural outcome UNAVAILABLE this "
                   "cycle; fell back to keyword-only outcome + empty patron (spine still written).")
        # Partial under-coverage (BILLS.CSV present but didn't cover the universe): a different signal.
        elif completeness["patron_missing"] > 0.05 * max(1, completeness["records_written"]):
            _alert("WARN", "DATA_ANOMALY",
                   f"patron missing for {completeness['patron_missing']}/{completeness['records_written']} "
                   f"bills — BILLS.CSV partially under-covered the universe (schema/join issue).")
        # Flush the cycle's alerts + heartbeat LAST, once every check above has had its say (W0d). Placed
        # here rather than inside write_bill_tracker because the alert checks run AFTER the write.
        flush_alerts_to_metrics_history(_sheet, completeness)
    except Exception as e:
        _alert("CRITICAL", "API_FAILURE", f"bill_tracker cycle failed: {type(e).__name__}: {e}")
        # A cycle that DIED is exactly when the Health tab most needs to say so. Pre-push audit #11: the
        # recovery-carrying side effect must not sit behind a gate that can stay permanently true — an early
        # failure (before the sheet is opened) would otherwise be permanently unable to report itself, which
        # is the silent-death case. So if no connection exists yet, open one; the whole path is wrapped, and
        # `raise` still fires, so a failure to report can never mask the original failure.
        _flush_best_effort(locals().get("_sheet"))
        raise


def _cadence_should_run():
    """Guardrail #5 for the bill worker: consult the SHARED meeting-window signal (Sheet1!AC1, maintained by
    the calendar worker) plus this worker's OWN last-run marker (Bill_Tracker!Z1) to decide fast vs slow.

    Returns True to PROCEED, False to SKIP. Reads Sheets only — ZERO LIS on a skip. FAILS OPEN (returns True)
    on ANY error, and on a missing/unreadable AC1 (empty state → EMPTY tier) or missing Z1 (→ no marker →
    run): a cadence read problem must never silence the worker (Standard #4, fail-toward-freshness). Pure
    decision logic lives in cadence.py (unit-tested); this is just the I/O wrapper.
    """
    try:
        creds_json = os.environ.get("GCP_CREDENTIALS")
        if not creds_json:
            return True   # no creds here == a local/dev invocation; let the normal path handle auth
        gc = sheets_retry.authorize(Credentials.from_service_account_info(
            json.loads(creds_json), scopes=["https://www.googleapis.com/auth/spreadsheets"]))
        sheet = gc.open_by_key(SPREADSHEET_ID)
        raw_state = sheet.worksheet("Sheet1").acell(cadence.CADENCE_STATE_CELL).value
        last_raw = None
        try:
            last_raw = sheet.worksheet(BILL_TRACKER_TAB).acell(cadence.BILL_LAST_RUN_CELL).value
        except gspread.exceptions.WorksheetNotFound:
            last_raw = None   # tab not created yet (first deploy) → no marker → run (expected, benign)
        except Exception as _u1_err:
            # A REAL Sheets/API error reading Z1 (not just first-deploy): don't swallow it silently (Qodo
            # #198). Surface it, then still default to "no marker → run" (fail-toward-freshness).
            print(f"⚠️ Cadence: couldn't read {BILL_TRACKER_TAB}!{cadence.BILL_LAST_RUN_CELL} "
                  f"({type(_u1_err).__name__}: {_u1_err}) — treating as no marker (will run).")
            last_raw = None
        floors, now_utc, last_marker = cadence.floors_for("bill", STATE.code), datetime.datetime.now(pytz.utc), \
            cadence.parse_marker(last_raw)
        run, tier, why = cadence.decide(
            raw_state, now_utc, datetime.datetime.now(pytz.timezone(STATE.timezone)), floors, last_run_utc=last_marker)
        print(f"⏱️ Cadence gate (guardrail #5): {why}")
        # Tick gate (going private A1; mirrors calendar_worker __main__): publish WHEN the next full cycle could run, so
        # Cloudflare's tick starts a GitHub job only then. From the LAST SUCCESSFUL marker, never this cycle's: a due
        # cycle that then fails leaves the row "due" and the next tick retries (Codex #279); the row moves forward in
        # write_bill_tracker on success. A failed write is reported and harmless (the tick then dispatches every
        # 15 minutes, as before) and never changes this decision.
        try:
            nxt = cadence.next_due(raw_state, now_utc, floors, last_marker)
            cadence.write_tick_gate(sheet, "bill_tracker.yml", nxt, now_utc, why)
            print(f"⏱️ Tick gate: next bill cycle due {nxt:%Y-%m-%d %H:%M} UTC")
        except _tick_gate_io_errors() as tg_err:   # audited: categorized alert; the gate decision above stands
            _alert("WARN", "API_FAILURE", f"tick gate write failed ({type(tg_err).__name__}: {tg_err}) — Cloudflare "
                   f"dispatches every tick until it is written.")
        return run
    except Exception as e:
        # Fail OPEN (run), but ROUTE the error through the categorized alerter — not just print (Qodo #198):
        # a recurring gate failure is an operational signal, not a transient to swallow.
        _alert("WARN", "API_FAILURE", f"cadence gate error ({type(e).__name__}: {e}) — running this cycle "
               f"(fail-open). Investigate if it persists.")
        return True


def _scheduled_gate():
    """Ban-safety for SCHEDULED runs only (mirrors calendar_worker.py __main__; keep in sync). Returns
    True if the cycle should PROCEED, False to SKIP — the caller, not this helper, exits (Gemini #163:
    no sys.exit inside a helper → unit-testable). Manual dispatch always proceeds (returns True
    immediately). Two ban-safety behaviours for scheduled runs:
      - QUIET HOURS: skip 11pm–6am ET — no GA business overnight and the bill data is static then, so a
        scheduled hit is pure, pointless LIS exposure → return False.
      - JITTER (guardrail #2): a fixed cron fires at the same wall-clock instant every cycle (a needless
        metronome signature); delay a small random amount to decorrelate from the tick → return True.

    Heuristic config (Standard #1):
      - ASSUMES `JITTER_MAX_SECONDS` is a non-negative int (default 180); `GITHUB_EVENT_NAME` is set by
        the Actions runner ('schedule' vs 'workflow_dispatch').
      - BREAKS if `JITTER_MAX_SECONDS` is malformed → caught, defaulted to 180, AND surfaced as a WARN
        (never a silent fallback). A missing `GITHUB_EVENT_NAME` (e.g. a local run) reads as non-schedule
        → proceeds immediately, the safe default.
      - RUNTIME CHECK: the malformed-config WARN above; quiet-hours/jitter decisions are printed every
        scheduled run so the log is self-describing. See docs/knowledge/lis_api_safety.md.
    """
    if not cadence.is_scheduled_tick(os.environ):   # GitHub cron or Cloudflare's tick=scheduled dispatch
        return True
    quiet_start_et, quiet_end_et = 23, 6
    et_hour = datetime.datetime.now(pytz.timezone(STATE.timezone)).hour
    in_quiet = ((et_hour >= quiet_start_et or et_hour < quiet_end_et)   # midnight-spanning window
                if quiet_start_et > quiet_end_et else (quiet_start_et <= et_hour < quiet_end_et))
    if in_quiet:
        print(f"😴 Quiet hours ({quiet_start_et}:00–{quiet_end_et}:00 ET): ET hour={et_hour}; "
              f"scheduled run skipped (no GA business overnight; manual dispatch bypasses).")
        return False
    # LIS-safety guardrail #5: activity-correlated cadence (mirrors calendar_worker __main__; keep in sync).
    # The bill worker fires on a fast (hourly) cron and self-throttles here — hourly when the legislature is
    # active (a meeting on the SHARED calendar signal, Sheet1!AC1), ~6h when the forward calendar is empty.
    # ZERO LIS on a skip. Checked AFTER quiet hours (cheapest first) and BEFORE jitter (never sleep to skip).
    if not _cadence_should_run():
        return False
    raw_jitter = os.environ.get("JITTER_MAX_SECONDS", "180")
    try:
        jitter_max = max(0, int(raw_jitter))
    except (ValueError, TypeError):
        jitter_max = 180   # a malformed env var must never crash the run — but it must NOT be silent
        _alert("WARN", "UNKNOWN", f"JITTER_MAX_SECONDS malformed ({raw_jitter!r}); using default 180s.")
    if jitter_max:
        jitter = random.randint(0, jitter_max)
        print(f"🎲 Jitter (guardrail #2): sleeping {jitter}s (of max {jitter_max}s) before the "
              f"scheduled cycle — decorrelate from the cron tick.")
        time.sleep(jitter)
    return True


if __name__ == "__main__":
    if _scheduled_gate():       # quiet-hours + jitter for scheduled runs (always True for manual dispatch)
        run_bill_tracker()      # else: scheduled run skipped (quiet hours) — clean exit 0
