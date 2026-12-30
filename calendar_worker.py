import os
import sys
import json
import time
import random
import threading
import hashlib
import requests
import gspread
import sheets_retry   # Sheets 429: wait and retry, counted (2026-11-01 lost writes)
import bill_events_fill   # the actions LIS's bulk history file is missing, already fetched by the bill job
import feed_liveness   # source-owned publication clocks; no additional requests
import sheet_replace   # a tab is replaced in ONE request (assumptions_audit #179)
import pandas as pd
import re
import io
import csv
import tempfile
import traceback
import urllib.parse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import pytz
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from google.oauth2.service_account import Credentials
from bs4 import BeautifulSoup
import pdfplumber
import logging
import cadence   # LIS-safety guardrail #5 (activity-correlated cadence) — pure module, no back-import
# When this cycle STARTED (process start, before jitter) -- the cadence marker in AC1 (cadence.IN_WINDOW_MIN_INTERVAL).
CYCLE_START_UTC = datetime.now(timezone.utc)
def _tick_gate_io_errors():
    """The failures a Tick_Gate write can EXPECT (Sheets API, network, auth). Anything else is a bug and fails loudly
    (case law #105: a broad except dressed a programming error as an API outage). Gemini #279. Resolved when an
    exception is being matched, not at import, so importing this module needs no google-auth (unit tests stub it)."""
    import google.auth.exceptions
    return (gspread.exceptions.GSpreadException, requests.exceptions.RequestException,
            google.auth.exceptions.GoogleAuthError)

# pdfminer (pdfplumber's parsing engine) emits a "Could not get FontBBox from
# font descriptor" WARNING for every malformed font in a parsed agenda PDF —
# hundreds of lines per cycle that bury real worker output in the Actions log
# (surfaced by the 2026-06-15 speed audit). The text still extracts correctly;
# these are pure noise. Silence pdfminer to ERROR so the log stays readable.
logging.getLogger("pdfminer").setLevel(logging.ERROR)


def notify_slack(text):
    """Best-effort POST of an OPS / bug alert to Slack. DORMANT until the
    SLACK_WEBHOOK_URL env var (a GitHub Actions secret) is set — the worker runs
    byte-identically until the channel is wired up, so this is safe to ship before
    the secret exists. NEVER raises and never meaningfully blocks: a Slack outage
    must not fail or slow a worker cycle (8s cap, non-fatal on error). Reserved for
    CRITICAL ops events (breaker trips, auth failure, data-integrity anomalies) —
    routine WARN/INFO stay in the in-sheet SYSTEM_ALERT log to keep the channel
    high-signal. See docs/architecture/alerting.md."""
    url = os.environ.get("SLACK_WEBHOOK_URL")
    if not url or not text:  # no webhook, or nothing to say -> don't post an empty msg
        return
    try:
        _resp = requests.post(url, json={"text": str(text)[:3000]}, timeout=8)
        _resp.raise_for_status()  # 4xx/5xx (bad/expired webhook, rate-limit) don't raise on their own
    except Exception as e:
        # Standard #2/#4: visible, never silent — but non-fatal (it's an alert
        # channel, not data). The in-sheet alert already captured the event.
        print(f"⚠️ Slack notify failed (non-fatal): {e}")


# ── Worker-speed Stage 2: input-signature change detection (OBSERVE-ONLY) ──────
# Goal: skip the 60k-row recompute when EVERY output-affecting input is unchanged
# since the last successful cycle. This is the OBSERVE-ONLY half — it computes the
# signature, logs whether it WOULD skip, and stores it, but never actually skips.
# That validates the detector on real cycles (is it stable off-season? any false
# "changed"?) BEFORE the skip is wired (Stage 2b), so an accuracy-critical short-
# circuit is never flipped on an unproven detector. See [[ideas/future_improvements]].
#
# Bump WORKER_OUTPUT_LOGIC_VERSION on ANY change to output-affecting logic so the
# signature changes and a recompute is forced even when the inputs are byte-identical
# (otherwise a code fix wouldn't take effect until an input moved).
# 2026-07-04.1: date-aware SortTime resolver (#189) + the TimeClass column (#193) both change
# Sheet1 output — force a recompute so cached/incremental paths can't serve pre-change rows
# (Qodo #193; #189 omitted this bump, caught here).
# 2026-10-31.1: bill_tracker's DOCKET ingest now reads LIS's real `Bill_no`/`Com_no` columns, so every bill's
# `upcoming` (Bill_Tracker output) changes from [] to its scheduled meetings (assumptions_audit #152). This is the
# repo's one output-logic stamp, so it moves for a bill-pipeline output change too (owner 2026-10-31).
# 2026-12-16.1: the rollover archive quality gate (open_anti_patterns #19) reads classify_action to measure archive
# copies. Sheet1 values do NOT change; bumped because the pre-push audit (#96) cannot tell a read-only use of an
# output anchor from an output change, and a recompute costs one cycle with no extra LIS calls. Conservative, not
# a claim that output moved.
WORKER_OUTPUT_LOGIC_VERSION = "2026-12-29.1"   # actions missing from HISTORY.CSV come from Bill_Events, and LIS's action code places them; prior 2026-12-20.1


def _sha(*parts):
    """Stable SHA-256 over the parts, 0x1f-separated. Order of args matters."""
    h = hashlib.sha256()
    for p in parts:
        h.update(str(p).encode("utf-8", "replace"))
        h.update(b"\x1f")
    return h.hexdigest()


def _df_content_hash(df):
    """Fast, order-DEPENDENT content hash of a DataFrame (all columns). A row-
    reorder counts as a change → recompute, which is SAFE (slower, never wrong).
    The observe-only stage tells us whether LIS reorders its exports off-season;
    if it does, this upgrades to a sorted/canonical hash before Stage 2b skips.
    Any error returns a distinct token → treated as CHANGED → recompute (fail-safe)."""
    try:
        if df is None or not isinstance(df, pd.DataFrame) or df.empty:
            return "EMPTY"
        return hashlib.sha256(
            pd.util.hash_pandas_object(df, index=False).values.tobytes()
        ).hexdigest()
    except Exception as e:
        return f"HASHERR:{type(e).__name__}"


# ── Incremental-STM oracle: cross-bill ORDER-INVARIANCE check ──────────────────
# The incremental engine (reprocess only changed bills, reuse the rest) is correct
# IFF a bill's events depend only on that bill's rows + the shared read-only inputs,
# NOT on how bills interleave with each other. We prove that directly: run the full
# STM in date order AND in bill-grouped order on the SAME inputs; if the OUTPUT SETS
# are identical, cross-bill order doesn't matter -> per-bill decomposition is sound.
# Order-INDEPENDENT comparison (the two runs append in different orders by design).
_STM_EVENT_KEY_FIELDS = ("Date", "Time", "SortTime", "Status", "Committee", "Bill",
                         "Outcome", "AgendaOrder", "Source", "Origin",
                         "DiagnosticHint", "LegEventRoute", "RefidClass", "ScheduleClass",
                         "TimeClass")


def _stm_event_key(ev):
    """Canonical, hashable identity of an STM event dict (all output-defining fields).
    A non-dict (e.g. a malformed cache row) yields an all-empty key, never a crash."""
    if not isinstance(ev, dict):
        return tuple("" for _ in _STM_EVENT_KEY_FIELDS)
    return tuple(str(ev.get(k, "")) for k in _STM_EVENT_KEY_FIELDS)


# AgendaOrder is the ONLY non-string event field (an int: -100..999); every other field is a
# string. _stm_event_key str()-coerces all of them, so a cached key stores AgendaOrder as a
# STRING. Reconstructing a cached event for the incremental flip must restore that int type, or
# a REUSED bill's Sheet1 row would differ (str "1") from a freshly-computed one (int 1) and the
# column would go mixed-type. The shadow CANNOT catch this (it str-coerces both sides), so type
# fidelity is enforced here by construction + asserted by tools/verification/test_incremental_flip.py.
# If a new non-string field is ever added to _STM_EVENT_KEY_FIELDS, extend this AND that test.
_STM_EVENT_INT_FIELDS = ("AgendaOrder",)

def _reconstruct_stm_event(key):
    """Rebuild a full event dict from a cached _stm_event_key tuple/list, restoring int fields
    so a reused bill's row is byte-identical to a freshly-computed one. A malformed key (None /
    str / wrong length from a corrupt or older-schema cache) yields {} — the caller skips it."""
    if not isinstance(key, (list, tuple)) or len(key) != len(_STM_EVENT_KEY_FIELDS):
        return {}                              # corrupt / truncated / old-schema cache row → skip (Gemini #157)
    ev = dict(zip(_STM_EVENT_KEY_FIELDS, key))  # key validated list/tuple of exact length; no tuple() needed
    for _f in _STM_EVENT_INT_FIELDS:
        if _f in ev:                           # a truncated key may lack the field → no KeyError (Gemini #157)
            try:
                ev[_f] = int(ev[_f])
            except (ValueError, TypeError):
                pass  # leave as-is if somehow non-numeric (e.g. an I1-filled "") — matches the full run
    return ev


def _stm_outputs_equivalent(events_a, events_b):
    """True iff the two event lists are the SAME MULTISET (order-independent).
    Returns (ok, only_in_a, only_in_b) where the diffs are sorted key-lists."""
    ka = Counter(_stm_event_key(e) for e in events_a)   # Counter imported at module level
    kb = Counter(_stm_event_key(e) for e in events_b)
    only_a = sorted((ka - kb).elements())
    only_b = sorted((kb - ka).elements())
    return (not only_a and not only_b), only_a, only_b


# ── Incremental-STM engine: per-bill reuse + SHADOW differential ───────────────
# Order-invariance is PROVEN (run 27661570960: 58,294 events identical), so a bill's
# events depend only on its own HISTORY rows + the shared inputs. The engine reuses a
# bill's CACHED events from last cycle when its HISTORY hash is unchanged AND the
# shared inputs (schedule/docket/convene/committee/session) didn't move; otherwise it
# recomputes that bill. This builds the incremental result and DIFFS it against the
# full run — the shadow proof that runs every cycle before we ever flip to skipping
# the recompute. _STM_EVENT_KEY_FIELDS is the canonical event identity (above).
def _event_bill_key(ev):
    """The CleanBill the STM keyed this event on (no spaces, uppercase) — matches
    the legevent_history_hashes keys + df_past['CleanBill']."""
    if not isinstance(ev, dict):
        return ""
    return str(ev.get("Bill", "")).replace(" ", "").upper()


def _stm_incremental_shadow(full_events, current_hashes, shared_changed, prev_cache):
    """Build the incremental event set from last cycle's per-bill cache + this cycle's
    full per-bill output, and compare to full. Pure (no I/O) — the engine's core.

    full_events : flat list of THIS cycle's full-STM event dicts (its contribution).
    current_hashes : {bill -> current HISTORY hash} (reuse of legevent_history_hashes).
    shared_changed : True if the shared inputs moved since last cycle (-> no reuse).
    prev_cache : {bill -> {"hash": str, "events": [event_key_tuples]}} from last cycle.

    Returns (matches, only_in_full, only_in_incr, n_reused, n_recomputed). A reused bill
    contributes its CACHED keys; a recomputed bill contributes THIS cycle's full keys.
    If the engine is correct, a reused (unchanged) bill's cached keys equal its full keys,
    so matches==True. Any mismatch is a real divergence to investigate BEFORE the flip.

    Defensive: prev_cache is loaded from a Sheet (parsed JSON) so it may be None or hold
    malformed entries — a bad cache must degrade to "recompute", never crash (Gemini #150)."""
    full_events = full_events or []
    current_hashes = current_hashes or {}
    prev_cache = prev_cache or {}
    full_keys_by_bill = {}
    for e in full_events:
        full_keys_by_bill.setdefault(_event_bill_key(e), []).append(_stm_event_key(e))
    incr_keys, n_reused, n_recomputed = [], 0, 0
    for bill in set(full_keys_by_bill) | set(current_hashes) | set(prev_cache):
        cached = prev_cache.get(bill)
        # A malformed cache entry (events not a list — e.g. a JSON parse failure set it to
        # None) must RECOMPUTE, not reuse-as-empty: reusing it would silently drop that
        # bill's events and false-flag a divergence (Gemini #151).
        reusable = (not shared_changed) and isinstance(cached, dict) \
            and isinstance(cached.get("events"), list) \
            and current_hashes.get(bill, "\x00MISSING") == cached.get("hash")
        if reusable:
            _cev = cached.get("events")
            # JSON deserializes the cached key-tuples as LISTS (unhashable) — Counter needs
            # hashables, so coerce each to a tuple; malformed -> mismatch caught, not crash (Gemini #150).
            if isinstance(_cev, list):
                incr_keys.extend(tuple(k) if isinstance(k, list) else k for k in _cev)
            n_reused += 1
        else:
            incr_keys.extend(full_keys_by_bill.get(bill, []))
            n_recomputed += 1
    full_keys = [_stm_event_key(e) for e in full_events]
    fc, ic = Counter(full_keys), Counter(incr_keys)
    only_full = sorted((fc - ic).elements())
    only_incr = sorted((ic - fc).elements())
    return (not only_full and not only_incr), only_full, only_incr, n_reused, n_recomputed


# Per-bill event cache for the incremental engine: {bill -> (history_hash, event_keys)}.
# Persisted each shadow cycle as the ground truth for the NEXT cycle's reuse check; later
# (the flip) it's what the engine reads to reuse unchanged bills' events. Fail-safe like
# the agenda cache: any error -> empty/skip -> recompute, never a crash or a wipe.
STM_BILL_CACHE_TAB = "STM_Bill_Cache"
STM_BILL_CACHE_HEADER = ["Bill", "HistoryHash", "EventsJSON"]


_STM_CACHE_SHARED_SIG_KEY = "__SHARED_SIG__"   # special row holding the shared-input signature


def _compute_stm_shared_sig(active_session, df_docket, vote_id_set, api_schedule_map, convene_times):
    """The shared-input signature: a canonical hash of EVERYTHING that can change a bill's
    location/time EXCEPT its own HISTORY (that's the per-bill hash). If this moved since the
    last cycle, NO bill is reusable (times may have shifted) → full recompute. Canonical
    (sorted) so a dict/row reorder can't false-trip it (the #146 lesson). ONE definition,
    used by BOTH the incremental shadow AND the incremental-primary flip, so they can't drift."""
    return _sha(
        "v=" + WORKER_OUTPUT_LOGIC_VERSION,
        "sess=" + str(active_session),
        "dock=" + _df_content_hash(df_docket),
        "comm=" + _sha(json.dumps([sorted(COMMITTEE_CODE_MAP.items()), sorted(COMMITTEE_ID_TO_CODE.items())])),   # they place a row
        "vote=" + (_sha("\x1f".join(sorted(vote_id_set))) if vote_id_set else "EMPTY"),
        "sched=" + _sha("\x1f".join(
            f"{k}|{sorted((api_schedule_map.get(k) or {}).items())}" for k in sorted(api_schedule_map))),
        "conv=" + _sha("\x1f".join(
            f"{d}|{ch}|{((convene_times.get(d) or {}).get(ch) or {}).get('Time','')}"     # or {} (not ,{}):
            f"|{((convene_times.get(d) or {}).get(ch) or {}).get('SortTime','')}"          # a present-but-None
            f"|{((convene_times.get(d) or {}).get(ch) or {}).get('Name','')}"   # ch -> .get crash (Gemini #157)
            for d in sorted(convene_times) for ch in sorted(convene_times.get(d) or {}))),
    )


def _load_stm_bill_cache(sheet):
    """Load {bill -> {"hash": str, "events": [key_lists]}} + the stored shared-input sig.
    Returns (cache, ws, load_ok, prev_shared_sig). load_ok is False ONLY on a transient
    open/read failure (so persist won't wipe a tab it couldn't read — agenda-cache guard,
    Gemini #140). The shared sig is a special row (survives Sheet1's clear, unlike a state
    cell). Never raises."""
    try:
        ws = sheet.worksheet(STM_BILL_CACHE_TAB)
    except gspread.exceptions.WorksheetNotFound:
        return {}, None, True, ""        # absent (first run) -> safe to create on persist
    except Exception as e:
        print(f"⚠️ STM_Bill_Cache open failed ({e}); shadow recomputes all this cycle.")
        return {}, None, False, ""
    try:
        rows = ws.get_all_values() or []
    except Exception as e:
        print(f"⚠️ STM_Bill_Cache read failed ({e}); shadow recomputes all this cycle.")
        return {}, ws, False, ""
    cache, prev_shared_sig = {}, ""
    for r in rows[1:]:                   # skip header
        if not r or len(r) < 3 or not r[0]:
            continue
        bill = r[0].strip()
        if bill == _STM_CACHE_SHARED_SIG_KEY:
            prev_shared_sig = r[1]
            continue
        try:
            events = json.loads(r[2]) if r[2] else []
        except Exception:
            events = None                # malformed -> _stm_incremental_shadow guards it (recompute)
        cache[bill] = {"hash": r[1], "events": events}
    return cache, ws, True, prev_shared_sig   # reached here => open + read succeeded


def _persist_stm_bill_cache(sheet, ws, full_events, current_hashes, shared_sig, load_ok):
    """Rewrite the cache from THIS cycle's full output (next cycle's reuse ground truth) +
    the shared-input sig (special row). Skips on load failure (don't wipe a tab we couldn't
    read). Chunked write (the events JSON can be large). Fail-safe: a write error just means
    next shadow recomputes."""
    if not load_ok:
        print("⚠️ STM_Bill_Cache persist skipped — load failed this cycle (avoids wiping it).")
        return
    try:
        by_bill = {}
        for e in (full_events or []):
            by_bill.setdefault(_event_bill_key(e), []).append(_stm_event_key(e))   # json.dumps serializes tuples natively
        rows = [STM_BILL_CACHE_HEADER, [_STM_CACHE_SHARED_SIG_KEY, shared_sig, ""]]
        for bill in sorted(set(by_bill) | set(current_hashes or {})):
            rows.append([bill, (current_hashes or {}).get(bill, ""), json.dumps(by_bill.get(bill, []))])
        if ws is None:
            ws = sheet.add_worksheet(title=STM_BILL_CACHE_TAB,
                                     rows=max(1000, len(rows) + 100), cols=len(STM_BILL_CACHE_HEADER))
        elif len(rows) > ws.row_count:
            ws.add_rows(len(rows) - ws.row_count + 100)
        ws.clear()
        _CHUNK = 1000                    # the EventsJSON cells are large; keep each request small
        for i in range(0, len(rows), _CHUNK):
            ws.update(values=rows[i:i + _CHUNK], range_name=f"A{i + 1}")  # nosemgrep: clear-then-write -- a CACHE, chunked for size on purpose; a failed persist only means the next shadow recomputes
        print(f"🗄️ STM_Bill_Cache: persisted {len(rows) - 1} bills for next-cycle reuse.")
    except Exception as e:
        print(f"⚠️ STM_Bill_Cache persist failed ({e}); next shadow recomputes (no harm).")


# PR-C7.1b-1: the dictionary-free structural calendar-vs-ledger router.
# Single source of truth at the repo root, imported by the worker AND the
# validation tools — NO duplicated copy that can drift (the worker-vs-X-Ray
# drift class). Routes on LIS's own ReferenceType/VoteTally/Status/Governor;
# validated full-scale (943 admin / 103 meeting / 0 drift, 2026-06-01).
from structural_router import route_event as _route_event
from structural_router import validate_status_grouping as _validate_status_grouping
from structural_router import validate_governor_eventcodes as _validate_governor_eventcodes  # PR-hardening3 G-code drift
from structural_router import compute_ministerial_eventcodes as _compute_ministerial_eventcodes
from structural_router import build_admin_recovery_index as _build_admin_recovery_index
from structural_router import recover_admin_route as _recover_admin_route
from structural_router import classify_refid as _classify_refid  # PR-C8.1 structural refid identity
from structural_router import validate_refid_shapes as _validate_refid_shapes  # refid SHAPE drift monitor
from structural_router import REFID_UNKNOWN as _REFID_UNKNOWN, REFID_SHAPE_MIN_VOLUME as _REFID_SHAPE_MIN_VOLUME
from structural_router import REFID_VOTE_COMMITTEE as _REFID_VOTE_COMMITTEE, REFID_VOTE_FLOOR as _REFID_VOTE_FLOOR  # Part C: recorded-vote = meeting
from structural_router import classify_action as _classify_action  # PR-hardening1b: count unconfirmed rows (centralized in 1a)
from structural_router import normalize_refid as _normalize_refid  # float64/nan-proof refid cleanup
from structural_router import classify_schedule_type as _classify_schedule_type  # PR-C8.1b ScheduleTypeID
from structural_router import validate_schedule_types as _validate_schedule_types  # ScheduleTypeID drift monitor
from structural_router import validate_reference_types as _validate_reference_types  # ReferenceType drift monitor
from lis_session import choose_session, is_backwards, session_code as lis_session_code, session_phase, sitting_window  # audit #163: deterministic session choice
from lis_authorization import (  # LIS API gate (ban-safe) + A-1 auto-follow + S-1 single-source keys
    is_authorized_session, is_historical_authorized, normalize_session_code,
    LIS_API_KEY as API_KEY, LIS_PUBLIC_API_KEY)
# Single source of truth for the VA legislative business-hours window. Shared with
# structural_router._has_meeting_time so the ministerial detector and this
# last-resort renderer can never disagree about whether a timestamp is a real
# meeting time (the 2026-06-04 / 05:00-artifact Section-9 regression, audit #74).
from structural_router import MEETING_HOUR_MIN as _MEETING_HOUR_MIN
from structural_router import MEETING_HOUR_MAX as _MEETING_HOUR_MAX

print("🚀 Waking up Enterprise Calendar Worker (Turing State Machine v6.0)...")

SPREADSHEET_ID = "1PQDtaTTUeYv781bx4_ZiehcvbEmUt8t7jFmZYJoJGKM"
# LIS API AUTHORIZATION RULE: this API toolset (lis.virginia.gov/* + lisfiles/*) is
# authorized for the 2025 and 2026 sessions ONLY; pre-2025 data must come from
# legacylis.virginia.gov CSVs. This worker is compliant by construction — it derives
# the session code from the live Session API and operates on the ACTIVE session only,
# never an old one. Do NOT add pre-2025 session calls here. See
# docs/knowledge/lis_api_authorization.md.
# API_KEY + LIS_PUBLIC_API_KEY are now the single env-first source in lis_authorization.py (S-1) — imported
# above. Rotation = set the LIS_API_KEY / LIS_PUBLIC_API_KEY secret; no code edit, no hunting copies.
HEADERS = {"WebAPIKey": API_KEY, "Accept": "application/json"}

# PR-C3: LegislationEvent / LegislationVersion endpoints reject the legacy
# WebAPIKey with HTTP 401 — they require the SPA's public key (both public; neither
# alone covers the full API surface). See docs/knowledge/lis_api_reference.md.
LEGISLATION_EVENT_HEADERS = {
    "WebAPIKey": LIS_PUBLIC_API_KEY,
    "Accept": "application/json",
}

# PR-C7.1s (stress-test Y2): the LegislationEvent fields the structural router
# and every recovery depend on. A fetched event is canaried against this set so
# a silent LIS rename/removal raises a CRITICAL alert instead of breaking
# routing invisibly — the deepest single risk of a structural architecture
# (docs/architecture/stress_test_failure_modes Y2; assumptions_audit #73).
_EXPECTED_EVENT_KEYS = frozenset({
    "EventCode", "EventDate", "ChamberCode", "Description",
    "ReferenceType", "VoteTally", "ActorType", "Status", "CommitteeName",
    # The persist reads LegislationEventID off every raw API event (the live
    # event-identity field, per open_anti_patterns #9 — verified present on all
    # fetched events); a silent rename must trip the canary too. The reloaded-cache
    # fallback key "EventID" is intentionally NOT required (it's not the API field).
    "LegislationEventID",
})

# === INVESTIGATION WINDOW ===
# The worker's scrape/processing window is DERIVED FROM THE SESSION API each run
# (Standard #5): get_active_session_info → extract_dates reads the published
# "Session Start" event and the latest in-session event. There is NO pinned
# INVESTIGATION_START/END here anymore (it required a manual annual bump — a
# Standard #5/#8 violation). The X-Ray diagnostic (ray2.py) still imports
# investigation_config.py for its own DISPLAY viewport; that is a separate,
# non-production concern.

# === FORWARD CALENDAR (PR-FC1, design in docs/ideas/future_improvements.md) ===
# How far ahead to surface scheduled-but-not-yet-happened meetings. A timedelta
# (NOT a bare int) so `today + FORWARD_WINDOW` stays a datetime — mixing a
# `date` with the worker's tz-naive `datetime` bounds raises TypeError
# (Gemini PR-#60 finding #1).
FORWARD_WINDOW = timedelta(days=14)
# OFF-SEASON interim horizon (owner 2026-06-29). Once the GA adjourns, LIS still publishes INTERIM
# committee meetings (study commissions, special/called meetings — e.g. the 2026-06-29 S10 meeting the
# completeness tripwire caught absent from Sheet1). The regular forward window can't surface them because it
# only applies during the live session. This bounds how far past TODAY we keep surfacing those interim
# meetings off-season. Bounded (~6wk) BY DESIGN: it can never run into a far-future session, and once the
# next session becomes the active session the live-session branch takes over. Tunable.
INTERIM_FORWARD_WINDOW = timedelta(days=45)


def compute_effective_scrape_end(scrape_end, test_end_date, today,
                                 forward_window=FORWARD_WINDOW,
                                 interim_window=INTERIM_FORWARD_WINDOW,
                                 live_run=True):
    """Viewport upper bound when surfacing UPCOMING meetings (forward calendar).

    Pure function (no I/O) — unit-tested (test_compute_effective_scrape_end.py). All three datetime args
    must be tz-naive `datetime` (NOT `date`); build `today` from the ET `now` helper normalized to midnight.

    Behavior (Gemini PR-#60 findings baked in + the 2026-06-29 interim-meeting fix):
      - LIVE in-session run (scrape_end at/after ~today): extend the upper bound to `today + forward_window`,
        capped at `test_end_date` so we never emit spurious next-session dates.
      - LIVE off-season run (session adjourned → scrape_end in the past): the GA still holds INTERIM
        committee meetings LIS publishes, so extend to `today + interim_window` (bounded) to surface them
        (owner 2026-06-29). `today + interim_window` is inherently bounded (~6wk ahead), so it can't run into
        a far-future session; once the next session is active, the in-session branch above takes over. This
        is what restores the off-season calendar AND keeps the completeness tripwire green.
      - PINNED / HISTORICAL REPLAY (`live_run=False`): return scrape_end UNCHANGED, so a deliberately pinned
        window stays reproducible and the forward extension can't silently scrape the whole session
        (finding #2). Production always runs live (window derived from the Session API each cycle); this
        flag exists for replay/backfill tooling that pins a past window.

    "In-session" = scrape_end is no older than `forward_window` behind today.
    """
    if not live_run:
        return scrape_end  # pinned/historical replay — never extend (reproducibility)
    if scrape_end >= today - forward_window:
        return min(test_end_date, max(scrape_end, today + forward_window))  # live, in-session
    return max(scrape_end, today + interim_window)  # live, off-season — surface bounded interim meetings


def schedule_meeting_origin(meeting_date, now):
    """PR-FC1b (forward-calendar producer): the Origin for a Schedule-API
    committee meeting — 'scheduled_future' if the meeting is in the FUTURE
    (after today), else 'api_schedule' (past/today, the existing behavior).

    The forward calendar surfaces meetings BEFORE they happen. A future-dated
    Schedule entry is tagged 'scheduled_future' so the X-Ray can render it in an
    "Upcoming meetings" section and so it's distinguishable from a meeting that
    already occurred. The classification is re-derived every cycle against the
    current 'today', so a meeting transitions scheduled_future → api_schedule
    naturally as today advances past it; once HISTORY rows appear for that
    meeting, the reconciliation pass (Step 3) dedups them.

    SAFETY: compares dates only (a meeting at any time today is NOT future). On
    the current ADJOURNED session every meeting is in the past, so this returns
    'api_schedule' for everything — a verified no-op, same posture as PR-FC1.
    Never raises (defensive: falls back to 'api_schedule').
    """
    try:
        # Gemini fold-in (PR #80): meeting_date / now may already be a `date`
        # (no `.date()`), which would raise AttributeError → silently swallowed →
        # always "api_schedule" (future meetings never surfaced). Normalize both
        # to a date regardless of whether they're a datetime or a date.
        md = meeting_date.date() if hasattr(meeting_date, "date") else meeting_date
        nd = now.date() if hasattr(now, "date") else now
        return "scheduled_future" if md > nd else "api_schedule"
    except Exception:
        return "api_schedule"

# === STATIC FALLBACK LEXICON (used only if Committee API is unavailable) ===
# Validated against session 261 Committee API response on 2026-04-03.
# Runtime: replaced by build_committee_maps() output from live API.
_STATIC_LOCAL_LEXICON = {
    "House Appropriations": ["appropriations"],
    "House Courts of Justice": ["courts of justice"],
    "House Rules": ["rules"],
    "House Finance": ["finance"],
    "House Counties, Cities and Towns": ["counties, cities and towns"],
    "House Privileges and Elections": ["privileges and elections"],
    "House Public Safety": ["public safety"],
    "House Communications, Technology and Innovation": ["communications", "technology", "innovation"],
    "House Education": ["education"],
    "House Agriculture, Chesapeake and Natural Resources": ["agriculture", "natural resources"],
    "House General Laws": ["general laws"],
    "House Transportation": ["transportation"],
    "House Labor and Commerce": ["labor and commerce", "labor"],
    "House Health and Human Services": ["health and human services", "health"],
    "Senate Finance and Appropriations": ["finance and appropriations", "finance"],
    "Senate Courts of Justice": ["courts of justice"],
    "Senate Rules": ["rules"],
    "Senate Rehabilitation and Social Services": ["rehabilitation and social services", "rehabilitation"],
    "Senate Local Government": ["local government"],
    "Senate Privileges and Elections": ["privileges and elections"],
    "Senate Education and Health": ["education and health", "education", "health"],
    "Senate Commerce and Labor": ["commerce and labor", "commerce"],
    "Senate General Laws and Technology": ["general laws and technology", "general laws"],
    "Senate Transportation": ["transportation"],
    "Senate Agriculture, Conservation and Natural Resources": ["agriculture", "conservation", "natural resources"]
}
LOCAL_LEXICON = dict(_STATIC_LOCAL_LEXICON)  # Will be replaced at runtime by build_committee_maps()

IGNORE_WORDS = {"committee", "on", "the", "of", "and", "for", "meeting", "joint", "to", "referred", "assigned", "re-referred", "substitute", "substitutes", "placed", "with", "amendment", "amendments", "a", "an", "by", "recommendation", "recommends", "recommend", "block", "vote", "voice"}

# === NOISE FILTER CONSTANTS (Positive Identification) ===
# Enterprise standard: actions are classified as KNOWN_NOISE, KNOWN_EVENT, or UNKNOWN.
# KNOWN_NOISE is silently filtered. KNOWN_EVENT passes through.
# UNKNOWN is flagged for human review (surfaced as ❓ tag, not suppressed).
#
# Assumption: these lists cover all Virginia action types for session 261.
# How it could break: new action types introduced in future sessions.
# Runtime check: UNKNOWN actions are tagged and counted; spike = new action type.
KNOWN_NOISE_PATTERNS = [
    "impact statement", "substitute printed", "laid on speaker's table",
    "laid on clerk's desk", "reprinted",
    "engrossed by senate - committee substitute",
    "engrossed by house - committee substitute",
    "printed as engrossed", "effective -",
    "fiscal impact statement", "acts of assembly chapter",
    # Administrative / scheduling entries (not real legislative actions)
    "governor's action deadline", "action deadline",
    "scheduled", "left in",
    "blank action", "fiscal impact review",
]
# NOTE: "enrolled", "signed by", "presented", "communicated" are real legislative
# milestones (not noise) but are ADMINISTRATIVE — they don't require people in a
# room at a specific time. They stay in KNOWN_EVENT (not silently filtered) but
# are NOT in ABSOLUTE_FLOOR_VERBS. See docs/failures/assumptions_audit.md #11, #24.
KNOWN_EVENT_PATTERNS = [
    "referred to", "assigned", "reported", "passed", "failed",
    "defeated", "tabled", "continued", "incorporate", "incorporated", "incorporates",
    "committee substitute", "floor substitute", "amended",
    "recommends", "recommend", "rereferred",
    "discharged", "stricken", "reconsidered", "conferee", "conference report",
    "approved by governor", "vetoed", "governor's",
    "placed on", "block vote", "voice vote", "roll call",
    "reading dispensed", "read first", "read second", "read third",
    "agreed to", "rejected",
    "enrolled", "signed by", "presented", "communicated",
    "received", "engrossed",
    "rules suspended", "offered",
    "requested conference committee", "acceded to request",
    # Floor actions: parliamentary maneuvering, conference resolution, readings
    "insisted", "taken up", "reconsideration of", "receded",
    "reading waived", "reading of substitute waived", "reading of amendment waived",
    "reading of amendments waived", "reading of amendment not waived",
    "elected by", "election by", "elected to by",
    "emergency clause", "requested second conference committee",
    "motion for", "vote:",
    "withdrawn", "concurred",
    # Administrative milestones (preserved for Ledger, not silently filtered)
    "moved from uncontested calendar", "no further action taken",
    "unanimous consent to introduce", "introduced at the request of",
    "budget amendments available", "recommitted",
    "removed from the table",
]

# === STATIC FALLBACK COMMITTEE CODE MAP ===
# Validated against session 261 Committee API + 3,868 HISTORY.CSV referrals.
# Runtime: replaced by build_committee_maps() output from live API.
# Drift detection: if live API returns different mappings, a COMMITTEE_DRIFT alert fires.
_STATIC_COMMITTEE_CODE_MAP = {
    "H01": "House Agriculture, Chesapeake and Natural Resources",
    "H02": "House Appropriations",
    "H07": "House Counties, Cities and Towns",
    "H08": "House Courts of Justice",
    "H09": "House Education",
    "H10": "House Finance",
    "H11": "House General Laws",
    "H14": "House Labor and Commerce",
    "H15": "House Public Safety",
    "H18": "House Privileges and Elections",
    "H19": "House Transportation",
    "H20": "House Rules",
    "H21": "House Communications, Technology and Innovation",
    "H24": "House Health and Human Services",
    "S01": "Senate Agriculture, Conservation and Natural Resources",
    "S02": "Senate Commerce and Labor",
    "S04": "Senate Education and Health",
    "S05": "Senate Finance and Appropriations",
    "S07": "Senate Local Government",
    "S08": "Senate Privileges and Elections",
    "S09": "Senate Rehabilitation and Social Services",
    "S10": "Senate Rules",
    "S11": "Senate Transportation",
    "S12": "Senate General Laws and Technology",
    "S13": "Senate Courts of Justice",
}
COMMITTEE_CODE_MAP = dict(_STATIC_COMMITTEE_CODE_MAP)  # Will be replaced at runtime
COMMITTEE_ID_TO_CODE = {}   # LIS's internal CommitteeID -> "S05", from the same live list; empty until it is read

# === PARENT COMMITTEE MAP ===
# Maps CommitteeNumber -> parent CommitteeNumber (from API ParentCommitteeID).
# Used to validate subcommittee->parent fallback instead of name heuristics.
PARENT_COMMITTEE_MAP = {}  # Populated at runtime by build_committee_maps()

# === CHILDREN OF PARENT (reverse of PARENT_COMMITTEE_MAP) ===
# Maps parent CommitteeNumber -> list of child CommitteeNumbers.
# Pre-calculated to avoid O(n) scan of PARENT_COMMITTEE_MAP inside find_api_schedule_match().
CHILDREN_OF_PARENT = {}  # Populated at runtime by build_committee_maps()

# === NORMALIZED REVERSE LOOKUP (O(1) name->code) ===
# Pre-calculated after build_committee_maps() to avoid O(n) scans inside 60k-row loops.
NORM_TO_CODE = {}  # Populated at runtime by build_committee_maps()


def build_committee_maps(http_session, session_code, alert_fn=None):
    """Rebuild COMMITTEE_CODE_MAP, LOCAL_LEXICON, and PARENT_COMMITTEE_MAP from Committee API.

    Returns (code_map, lexicon, parent_map, success).
    On failure, returns static fallbacks with success=False.

    Assumption: Committee API returns all committees including subcommittees.
    How it could break: API schema changes, new fields, or endpoint moves.
    Runtime check: Drift detection compares live vs static and alerts on differences.
    """
    global COMMITTEE_CODE_MAP, LOCAL_LEXICON, PARENT_COMMITTEE_MAP, NORM_TO_CODE, CHILDREN_OF_PARENT

    url = f"https://lis.virginia.gov/Committee/api/getcommitteelistasync?sessionCode={session_code}"
    try:
        res = http_session.get(url, headers=HEADERS, timeout=10)
        if res.status_code != 200:
            print(f"⚠️ Committee API returned status {res.status_code}. Using static fallback.")
            if alert_fn:
                alert_fn(f"⚠️ Committee API returned HTTP {res.status_code}. Using static COMMITTEE_CODE_MAP.", status="WARN")
            NORM_TO_CODE = {normalize_room_key(v): k for k, v in _STATIC_COMMITTEE_CODE_MAP.items()}
            return dict(_STATIC_COMMITTEE_CODE_MAP), dict(_STATIC_LOCAL_LEXICON), {}, False

        raw = res.json()
        committees = raw.get('Committees', []) if isinstance(raw, dict) else raw
        if not isinstance(committees, list) or len(committees) == 0:
            print("⚠️ Committee API returned empty list. Using static fallback.")
            if alert_fn:
                alert_fn("⚠️ Committee API returned 0 committees. Using static COMMITTEE_CODE_MAP.", status="WARN")
            NORM_TO_CODE = {normalize_room_key(v): k for k, v in _STATIC_COMMITTEE_CODE_MAP.items()}
            return dict(_STATIC_COMMITTEE_CODE_MAP), dict(_STATIC_LOCAL_LEXICON), {}, False

        # Build code map from API
        live_code_map = {}
        live_parent_map = {}  # CommitteeNumber -> parent CommitteeNumber
        committee_id_to_number = {}  # CommitteeID -> CommitteeNumber (for parent resolution)

        for c in committees:
            code = str(c.get('CommitteeNumber', '')).strip()
            name = str(c.get('Name', '')).strip()
            chamber = str(c.get('ChamberCode', '')).strip()
            comm_id = c.get('CommitteeID')
            parent_id = c.get('ParentCommitteeID')

            if not code or not name:
                continue

            # Build full name with chamber prefix
            chamber_prefix = "House " if chamber == "H" else "Senate " if chamber == "S" else ""
            full_name = f"{chamber_prefix}{name}"
            live_code_map[code] = full_name

            if comm_id is not None:
                committee_id_to_number[comm_id] = code
                COMMITTEE_ID_TO_CODE[str(comm_id)] = code

            if parent_id is not None:
                # Store parent_id temporarily; resolve to code after all committees loaded
                live_parent_map[code] = parent_id

        # Resolve parent IDs to committee numbers
        resolved_parent_map = {}
        for child_code, parent_id in live_parent_map.items():
            parent_code = committee_id_to_number.get(parent_id)
            if parent_code:
                resolved_parent_map[child_code] = parent_code

        # Build lexicon from API names
        live_lexicon = {}
        for code, full_name in live_code_map.items():
            # Skip subcommittees for lexicon (they're matched via parent fallback)
            if code in resolved_parent_map:
                continue
            # Extract the committee name part (after "House "/"Senate ")
            parts = full_name.split(" ", 1)
            if len(parts) < 2:
                continue
            name_part = parts[1].lower()
            # Generate aliases: full name, and each comma/and-separated segment
            aliases = [name_part]
            for segment in re.split(r',\s*|\s+and\s+', name_part):
                segment = segment.strip()
                if segment and len(segment) > 3:  # Skip tiny fragments like "and"
                    aliases.append(segment)
            live_lexicon[full_name] = aliases

        # === DRIFT DETECTION ===
        # Compare live vs static to catch unexpected changes
        drift_messages = []
        for code, static_name in _STATIC_COMMITTEE_CODE_MAP.items():
            if code not in live_code_map:
                drift_messages.append(f"Static code {code} ({static_name}) missing from live API")
            elif live_code_map[code] != static_name:
                drift_messages.append(f"Code {code} name changed: '{static_name}' -> '{live_code_map[code]}'")
        for code in live_code_map:
            if code not in _STATIC_COMMITTEE_CODE_MAP and code not in resolved_parent_map:
                drift_messages.append(f"New top-level committee from API: {code} = {live_code_map[code]}")

        if drift_messages:
            drift_summary = "; ".join(drift_messages[:5])  # Cap at 5 to avoid massive alerts
            print(f"🔄 COMMITTEE_DRIFT detected: {drift_summary}")
            if alert_fn:
                alert_fn(f"🔄 COMMITTEE_DRIFT: {drift_summary}", status="WARN")

        # Apply live maps
        COMMITTEE_CODE_MAP = live_code_map
        LOCAL_LEXICON = live_lexicon
        PARENT_COMMITTEE_MAP = resolved_parent_map
        NORM_TO_CODE = {normalize_room_key(v): k for k, v in live_code_map.items()}
        # Pre-calculate reverse parent->children map for O(1) lookups in find_api_schedule_match()
        CHILDREN_OF_PARENT = {}
        for child_code, parent_code in resolved_parent_map.items():
            CHILDREN_OF_PARENT.setdefault(parent_code, []).append(child_code)

        print(f"✅ Committee maps rebuilt from API: {len(live_code_map)} codes, {len(live_lexicon)} lexicon entries, {len(resolved_parent_map)} parent relationships.")
        return live_code_map, live_lexicon, resolved_parent_map, True

    except Exception as e:
        print(f"⚠️ Committee API call failed: {e}. Using static fallback.")
        if alert_fn:
            alert_fn(f"⚠️ Committee API failed: {e}. Using static COMMITTEE_CODE_MAP.", status="WARN")
        NORM_TO_CODE = {normalize_room_key(v): k for k, v in _STATIC_COMMITTEE_CODE_MAP.items()}
        return dict(_STATIC_COMMITTEE_CODE_MAP), dict(_STATIC_LOCAL_LEXICON), {}, False

def resolve_committee_from_refid(refid):
    """Extract committee name from History_refid using structural codes.

    Returns (committee_name, source) where source is:
      - "refid_direct" for committee code refids (H14, S04)
      - "refid_vote" for vote-style refids (H14V2610034 -> H14)
      - None if refid doesn't contain a usable committee code
    """
    if not refid:
        return None, None
    refid = refid.strip()

    # Direct committee code: H14, S04, etc.
    if re.match(r'^[HS]\d{1,2}$', refid):
        name = COMMITTEE_CODE_MAP.get(refid)
        if not name:
            # Try zero-padded: S2 -> S02
            padded = refid[0] + refid[1:].zfill(2)
            name = COMMITTEE_CODE_MAP.get(padded)
        if name:
            return name, "refid_direct"

    # Vote-style refid: H14V2610034 -> H14, S2V1869 -> S2
    # Subcommittee vote refid: H14003V2610048 -> H14 (3-digit sub suffix before V)
    # The parent committee code is always 1-2 digits after H/S.
    # Subcommittees add a strictly 3-digit suffix (001-007) before the V.
    # Non-greedy \d{1,2}? ensures 1-digit parent codes (S2) aren't consumed by the
    # subcommittee suffix (S2001V → S2 + 001, not S20 + 01).
    # Regex: H/S + 1-2 digit parent (non-greedy) + optional 3-digit sub + V + digits
    vote_match = re.match(r'^([HS])(\d{1,2}?)(?:\d{3})?V\d+', refid)
    if vote_match:
        code_raw = vote_match.group(1) + vote_match.group(2)
        name = COMMITTEE_CODE_MAP.get(code_raw)
        if not name:
            padded = vote_match.group(1) + vote_match.group(2).zfill(2)
            name = COMMITTEE_CODE_MAP.get(padded)
        if name:
            return name, "refid_vote"

    return None, None

# === ACTION SCOPE VECTORS ===
ABSOLUTE_FLOOR_VERBS = ["reading dispensed", "read first", "read second", "read third", "passed senate", "passed house", "agreed to", "rejected", "rules suspended", "conference report agreed"]
# Removed from ABSOLUTE_FLOOR: "signed by", "enrolled", "engrossed", "presented",
# "received", "communicated", "conferees:" — these are administrative/clerk actions
# per HISTORY.CSV data analysis. They do not require people in a room at a specific
# time. "read second" already catches "Read second time and engrossed".
# Added: "conference report agreed" — floor vote on conference committee compromise.
DYNAMIC_VERBS = ["passed by", "reconsidered", "failed", "defeated", "laid on the table", "tabled", "continued", "strike", "stricken", "incorporate", "recommend", "recommends"]

# MEETING_VERB_TOKENS removed (PR-Part-C): the worker no longer text-matches meeting verbs ANYWHERE
# on the path. The two former uses are now structural — I4's breaker signal is LegEventRoute=="meeting"
# (PR-hardening2), and the Part C gap-recovery check uses a recorded-vote RefidClass signal
# (VOTE_COMMITTEE/VOTE_FLOOR, cache-independent). The offline triage/audit tools
# (tools/meeting_bug_triage/dump_unrecovered_meeting_outcomes.py and crossover_audit/diff_sheet1.py)
# keep their OWN verb lists — they are standalone scripts, NOT imports of this constant.


def normalize_room_key(text):
    if not text:
        return ""
    clean = str(text).lower()
    clean = re.sub(r'[^a-z0-9\s]', ' ', clean)
    for token in ["committee", "on", "for", "the", "of", "and", "subcommittee", "sub", "agenda"]:
        clean = clean.replace(token, " ")
    return " ".join(clean.split())
def derive_room_hints(outcome_text, acting_chamber_prefix):
    outcome = str(outcome_text)
    out_lower = outcome.lower()
    hints = []

    sub_match = re.search(r'sub:\s*([a-z0-9&,\-\s]+)', out_lower)
    if sub_match:
        sub_name = sub_match.group(1).strip()
        if sub_name:
            sub_title = re.sub(r'\s+', ' ', sub_name).title()
            hints.append(f"{acting_chamber_prefix}Appropriations - {sub_title} Subcommittee")
            hints.append(f"{acting_chamber_prefix}Appropriations {sub_title} Subcommittee")

    agenda_match = re.search(r'placed on\s+([a-z&,\-\s]+?)\s+agenda', out_lower)
    if agenda_match:
        agenda_name = re.sub(r'\s+', ' ', agenda_match.group(1)).strip().title()
        if agenda_name:
            hints.append(f"{acting_chamber_prefix}{agenda_name}")

    return hints

def find_api_schedule_match(api_schedule_map, date_str, event_location, outcome_text, acting_chamber_prefix):
    prefix = f"{date_str}_"
    dated_keys = [k for k in api_schedule_map.keys() if k.startswith(prefix)]
    if not dated_keys:
        return None

    def has_concrete_time(key):
        time_val = str(api_schedule_map.get(key, {}).get("Time", "")).strip().lower()
        return time_val not in ["", "time tba", "tba", "journal entry", "ledger"]

    target_norm = normalize_room_key(event_location)
    exact_matches = []
    for k in dated_keys:
        k_norm = normalize_room_key(k.split("_", 1)[1])
        if k_norm == target_norm:
            exact_matches.append(k)
    for k in exact_matches:
        if has_concrete_time(k):
            return k

    # --- Subcommittee -> parent committee fallback (both directions) ---
    # Direction 1 (child->parent): event is a subcommittee, look for parent schedule entry.
    # Direction 2 (parent->child): event is a parent committee, exact match has TBA time,
    #   look for subcommittee entries on the same date with concrete times.
    # Uses PARENT_COMMITTEE_MAP (from Committee API ParentCommitteeID) when available.
    # Falls back to normalized name prefix matching only if API parent data is unavailable.
    parent_matches = []
    child_matches = []

    # Direction 2: If exact match exists but has no concrete time, check children
    if exact_matches and not any(has_concrete_time(k) for k in exact_matches):
        # Strategy A: Structural lookup via CHILDREN_OF_PARENT (Committee API ParentCommitteeID)
        if CHILDREN_OF_PARENT:
            event_code = NORM_TO_CODE.get(target_norm)
            if event_code and event_code in CHILDREN_OF_PARENT:
                # O(1) lookup of child committees via pre-calculated reverse map
                child_codes = CHILDREN_OF_PARENT[event_code]
                # Pre-calculate normalized keys for dated entries (avoid redundant normalize_room_key calls)
                dated_norms = {k: normalize_room_key(k.split("_", 1)[1]) for k in dated_keys}
                for child_code in child_codes:
                    child_name = COMMITTEE_CODE_MAP.get(child_code, "")
                    if child_name:
                        child_norm = normalize_room_key(child_name)
                        for k in dated_keys:
                            if dated_norms[k] == child_norm and has_concrete_time(k):
                                child_matches.append(k)
        # Strategy B: Schedule-level hyphen-suffix matching.
        # Some committees (e.g., "House Courts of Justice") have Schedule API entries
        # for sub-panels ("House Courts of Justice-Civil", "-Criminal") that are NOT
        # separate committees in the Committee API. They use a hyphen or " - " suffix
        # after the parent name. These sub-panels often have concrete times when the
        # parent entry has TBA.
        # SAFETY: Only match entries whose raw name starts with the exact target name
        # followed by a hyphen or " - ", avoiding normalized prefix false positives.
        if not child_matches:
            # Iterate ALL exact matches — different raw names can normalize identically
            # (e.g., "House Courts of Justice" and "House Committee on Courts of Justice").
            # Each raw name variant may be the prefix used by sub-panel schedule entries.
            for em in exact_matches:
                raw_target = em.split("_", 1)[1]
                if not raw_target:
                    continue
                for k in dated_keys:
                    raw_k = k.split("_", 1)[1]
                    # Match "Parent-Suffix" or "Parent - Suffix" patterns only
                    if raw_k.startswith((raw_target + "-", raw_target + " -")) and has_concrete_time(k):
                        if k not in child_matches:
                            child_matches.append(k)
        # If we found children with concrete times, use the earliest by SortTime
        if child_matches:
            child_matches.sort(key=lambda k: api_schedule_map[k].get("SortTime", "23:59"))
            return child_matches[0]

    # Direction 1: event is a subcommittee, look for parent
    if not exact_matches:
        # Try structural parent lookup first (enterprise-grade: ParentCommitteeID)
        if PARENT_COMMITTEE_MAP:
            # O(1) reverse lookup via pre-calculated NORM_TO_CODE map
            event_code = NORM_TO_CODE.get(target_norm)
            if event_code and event_code in PARENT_COMMITTEE_MAP:
                parent_code = PARENT_COMMITTEE_MAP[event_code]
                parent_name = COMMITTEE_CODE_MAP.get(parent_code, "")
                if parent_name:
                    parent_norm = normalize_room_key(parent_name)
                    for k in dated_keys:
                        k_norm = normalize_room_key(k.split("_", 1)[1])
                        if k_norm == parent_norm:
                            parent_matches.append(k)
        # Fallback: name-prefix heuristic (only if no PARENT_COMMITTEE_MAP data)
        if not parent_matches and not PARENT_COMMITTEE_MAP:
            for k in dated_keys:
                k_norm = normalize_room_key(k.split("_", 1)[1])
                if k_norm and target_norm.startswith(k_norm) and target_norm != k_norm:
                    parent_matches.append(k)
        for k in parent_matches:
            if has_concrete_time(k):
                return k

    hints = derive_room_hints(outcome_text, acting_chamber_prefix)
    hint_matches = []
    for hint in hints:
        hint_norm = normalize_room_key(hint)
        for k in dated_keys:
            k_norm = normalize_room_key(k.split("_", 1)[1])
            if hint_norm and (hint_norm in k_norm or k_norm in hint_norm):
                hint_matches.append(k)
    for k in hint_matches:
        if has_concrete_time(k):
            return k

    if exact_matches:
        return exact_matches[0]
    if parent_matches:
        return parent_matches[0]
    if hint_matches:
        return hint_matches[0]

    for k in dated_keys:
        k_norm = normalize_room_key(k.split("_", 1)[1])
        if target_norm and (target_norm in k_norm or k_norm in target_norm):
            return k
    return None

def _normalize_session_code_5d(active_session):
    """PR-C3 helper: convert legacy 3-digit '261' to MVC-style '20261'.

    The Schedule / Committee / Session APIs accept either form, but the
    LegislationEvent / LegislationVersion / AdvancedLegislationSearch
    endpoints reject the 3-digit form with
    "Provided Session Code is invalid". Always convert before calling them.
    Empty / None / non-numeric inputs return "" so callers must guard.

    LIMITATION (Gemini PR-C3 review): the hardcoded "20" prefix assumes
    21st-century sessions. A legacy 3-digit "941" (1994 Regular) would
    incorrectly become "20941" — but the only path that reaches this
    helper with a 3-digit input is the OFFLINE-fallback inside
    `run_calendar_update()` (search for `ACTIVE_SESSION = "261"`) which
    fires only when `get_active_session_info()` fails. When the Session API
    succeeds, ACTIVE_SESSION already arrives in 5-digit form
    ("20261") from `Session/api/GetSessionListAsync` and this function
    is a no-op. If we ever need to look up historical (pre-2000)
    sessions, thread `session_year` from `session_data["start"].year`
    through this helper.
    """
    code = str(active_session or "").strip()
    if not code or not code.isdigit():
        return ""
    if len(code) == 5:
        return code
    if len(code) == 3:
        return f"20{code}"
    # Anything else is a format we haven't seen; surface as empty so caller
    # falls through to the existing journal_default path rather than emitting
    # a malformed API request.
    return ""


def _legislation_event_token_set(text):
    """Lowercased ≥3-letter alphabetic tokens for description matching.

    Stops emoji, punctuation, single-letter chamber prefixes ("H"/"S"),
    and small connectors ("by", "of", "to") from inflating the overlap
    score. Used by `_resolve_via_legislation_event_api` to match the
    Sheet1 outcome text against the right LegislationEvent when a bill
    has multiple events on the same date+chamber (Codex PR-C3 P1).
    """
    if not text:
        return set()
    return {w.lower() for w in re.findall(r'[A-Za-z]{3,}', text)}


def _route_for_row(bill_num, session_5d, action_date_str, outcome_text,
                   acting_chamber_code, legislation_event_cache,
                   ministerial_codes=frozenset(), admin_recovery_index=frozenset()):
    """PR-C7.1b-1: structural calendar-vs-ledger route for one Sheet1 row.

    Cache-lookup-only (NO network — same contract as the row loop's
    resolver call post-PR-C7). Finds the cached LegislationEvent for this
    (bill, date[, chamber]) with the best token overlap against the
    outcome (same matching as `_resolve_via_legislation_event_api` and the
    full-validation tool), then returns
    `structural_router.route_event(best).route` — "meeting" or "admin".

    PR-C7.1n: when that primary (exact-date) match yields no route (no event,
    no same-date candidate, or 0-overlap — typically a HISTORY-vs-LegEvent date
    drift on a reconvene/governor/conference action), fall back to
    `recover_admin_route`: look the outcome up in LIS's OWN EventType reference
    (admin_recovery_index) and route ADMIN if every EventCode LIS maps that
    description to is admin. Recovers an admin route without an exact event
    match and WITHOUT a hand-authored text pattern; asserts admin only, so it
    can never manufacture a false meeting. Never raises.
    """
    route = ""
    try:
        events = legislation_event_cache.get((bill_num, session_5d)) or []
        if events:
            date10 = str(action_date_str or "")[:10]
            cands = []
            for e in events:
                if not isinstance(e, dict):
                    continue
                if str(e.get("EventDate") or "")[:10] != date10:
                    continue
                ev_chamber = str(e.get("ChamberCode") or "").strip().upper()
                if acting_chamber_code and ev_chamber and ev_chamber != acting_chamber_code:
                    continue
                cands.append(e)
            if cands:
                otoks = _legislation_event_token_set(outcome_text)
                def _overlap(e):
                    return len(otoks & _legislation_event_token_set(str(e.get("Description") or "")))
                best = max(cands, key=_overlap)
                # PR-C7.1i: require a NON-ZERO token overlap — the same guard
                # `_find_legevent_time_in_cache` already enforces (`best_score == 0
                # -> return None`). `_route_for_row` was the ONLY matcher that
                # returned a verdict for a 0-overlap, date+chamber-only match, so an
                # administrative row inherited the route of a DIFFERENT same-date
                # action. Confirmed: SB41 "Rereferred to Finance and Appropriations"
                # (admin) picked up the route of that day's "Reported from
                # Transportation (14-Y 0-N)" (a committee vote → meeting). Zero
                # shared tokens ⇒ not this row's action.
                if _overlap(best) != 0:
                    route = _route_event(best, ministerial_codes=ministerial_codes).route
    except Exception:
        # Observability-only column — never let it break the cycle.
        route = ""
    # PR-C7.1n: EventType-reference admin recovery for an unresolved (blank) route.
    if not route:
        try:
            route = _recover_admin_route(outcome_text, admin_recovery_index)
        except Exception:
            route = ""
    return route


def _find_legevent_time_in_cache(
    events, bill_num, action_date_str, outcome_text,
    acting_chamber_code, push_alert,
):
    """PR-C7.1c review fold-in (Codex P1): pure cache-side time extraction.

    Same matching + 12-hour rendering as `_resolve_via_legislation_event_api`
    steps 3-5, but operates on an already-cached `events` list instead of
    going through the LegislationID lookup chain. This closes the regression
    Codex flagged on PR #58:

        When PR-C7's pre-iteration hydration seeds `_legislation_id_cache`
        with a negative entry for a bill that was skipped as fresh/terminal
        (because its real events are already loaded into
        `_legislation_event_cache` from the persisted `LegEvent_Events`
        tab), the resolver short-circuits at `if not legislation_id` BEFORE
        it ever reads those cached events. The floor recovery path saw
        `route_for_row == "meeting"` (which IS sourced from the populated
        event cache), but recovery then failed, regressing rescued floor
        times back to `⏱️ [NO_CONVENE_ANCHOR]` on the second cycle and
        every cycle after.

    The fix is to read the event cache directly when route says "meeting"
    — we already know events exist (the route is itself proof) and we don't
    need legislation_id to extract their times.

    Contract: same as the resolver — returns `(time_12h, sort_time_24h,
    status)` on success, `None` on any miss / parse failure / ambiguity.
    Never raises into the caller. Never makes a network call.
    """
    # Step 1: filter to events on this date + chamber.
    matching = []
    for e in events or ():
        if not isinstance(e, dict):
            continue
        edate_full = str(e.get("EventDate") or "")
        if edate_full[:10] != action_date_str:
            continue
        ev_chamber = str(e.get("ChamberCode") or "").strip().upper()
        if acting_chamber_code and ev_chamber and ev_chamber != acting_chamber_code:
            continue
        matching.append(e)
    if not matching:
        return None

    # Step 2: real-time events only (skip midnight-only date-stamps).
    real_time_events = [
        e for e in matching
        if str(e.get("EventDate") or "")[11:] not in ("", "00:00:00")
    ]
    if not real_time_events:
        return None

    # Step 3: token-overlap score; tie-break by latest EventDate.
    outcome_tokens = _legislation_event_token_set(outcome_text)
    if not outcome_tokens:
        return None
    scored = []
    for e in real_time_events:
        ev_tokens = _legislation_event_token_set(str(e.get("Description") or ""))
        score = len(outcome_tokens & ev_tokens)
        scored.append((score, e.get("EventDate") or "", e))
    scored.sort(key=lambda triple: (triple[0], triple[1]), reverse=True)
    best_score = scored[0][0]
    if best_score == 0:
        return None
    chosen = scored[0][2]

    # Step 4: parse + render to the resolver's 12-hour/24-hour format.
    edate_full = str(chosen.get("EventDate"))
    try:
        h = int(edate_full[11:13])
        m = int(edate_full[14:16])
    except (ValueError, IndexError) as exc:
        push_alert(
            f"LegEvent EventDate parse failed for {bill_num} (cache path): "
            f"{edate_full!r} ({exc})",
            status="WARN", category="DATA_ANOMALY", severity="WARN",
            dedup_key=f"legevent_cache_time_parse::{bill_num}",
        )
        return None
    if not (0 <= h <= 23 and 0 <= m <= 59):
        push_alert(
            f"LegEvent EventDate out of range for {bill_num} (cache path): "
            f"{edate_full!r} (H={h}, M={m})",
            status="WARN", category="DATA_ANOMALY", severity="WARN",
            dedup_key=f"legevent_cache_time_range::{bill_num}",
        )
        return None

    if h == 0:
        time_12h = f"12:{m:02d} AM"
    elif h < 12:
        time_12h = f"{h}:{m:02d} AM"
    elif h == 12:
        time_12h = f"12:{m:02d} PM"
    else:
        time_12h = f"{h - 12}:{m:02d} PM"
    sort_time_24h = f"{h:02d}:{m:02d}"
    return (time_12h, sort_time_24h, "")


def _plausible_meeting_time(eventdate_raw):
    """Render a LegEvent EventDate to (12h, 24h) ONLY when the clock time falls in
    plausible legislative-meeting hours [07:00–23:00]. LIS stamps non-meeting
    events with document-batch artifacts (00:00 / 04:00 / 05:00); a meeting
    actually held lands in business/evening hours. Heuristic, last-resort only —
    documented as an assumption (assumptions_audit #72): used solely to time a
    row that has NO other source, and bounded so an artifact can never leak
    through. Returns None when out of range / unparseable."""
    s = str(eventdate_raw or "")
    if "T" in s:
        t = s.split("T", 1)[1]
    elif " " in s:
        t = s.split(" ", 1)[1]
    else:
        return None
    # Parse by splitting on ":" (NOT fixed slicing t[0:2]/t[3:5]) so a
    # single-digit hour like "7:30:00" parses correctly — same method as
    # structural_router._has_meeting_time, keeping the two fully consistent
    # (Gemini PR #90 review; LIS zero-pads today, but matching the parsers
    # removes a latent divergence between the shared window's two consumers).
    _parts = t.strip().split(":")
    try:
        h = int(_parts[0])
        m = int(_parts[1])
    except (ValueError, IndexError):
        return None
    if not (_MEETING_HOUR_MIN <= h <= _MEETING_HOUR_MAX and 0 <= m <= 59):
        return None
    if h < 12:
        ampm = f"{h}:{m:02d} AM"
    elif h == 12:
        ampm = f"12:{m:02d} PM"
    else:
        ampm = f"{h - 12}:{m:02d} PM"
    return (ampm, f"{h:02d}:{m:02d}")


def _recover_time_via_legevent_committee(
    events, action_date_str, acting_chamber_code, outcome_text,
    api_schedule_map, convene_times,
    committee_modal_standing=None, adjourned_clock_by_date=None,
):
    """Standardized structural meeting-time recovery (assumptions_audit #71).

    A committee report ("Reported from Privileges and Elections") or a floor
    procedural action ("Conferees appointed by Senate", "Passed by for the day")
    is stamped date-only (midnight) in the LegislationEvent, so
    `_find_legevent_time_in_cache` (which needs a real timestamp) can't time it —
    yet the action DID happen in a meeting we already hold a time for. This
    recovers it from the matched LegEvent's OWN published structural fields,
    never a verb list:

      - `CommitteeName` present  → that committee's SCHEDULED meeting time that
        date (api_schedule_map). Critically, the LegEvent attributes the action
        to the committee it ACTUALLY happened in — so "Reported from Courts of
        Justice and rereferred to Finance" resolves to Courts of Justice's
        meeting, not the destination "Finance" (which never met).
      - no `CommitteeName` (a floor action; chamber `ActorType`) → that
        chamber's floor-session CONVENE time that date (convene_times). This
        replaces the verb-based floor recognition (ABSOLUTE_FLOOR_VERBS) with a
        structural one, so "Conferees appointed" / "Passed by for the day" — not
        in any verb list — are still timed.

    Dictionary-free, uses LIS's own event data (like the EventType reference),
    scales to 50 states. Returns (time, sort_time, status, committee_label,
    origin) or None. Never raises.
    """
    try:
        # Match the row to its event(s) on this date + chamber, best overlap.
        matching = []
        for e in events or ():
            if not isinstance(e, dict):
                continue
            if str(e.get("EventDate") or "")[:10] != action_date_str:
                continue
            ev_ch = str(e.get("ChamberCode") or "").strip().upper()
            if acting_chamber_code and ev_ch and ev_ch != acting_chamber_code:
                continue
            matching.append(e)
        if not matching:
            return None
        otoks = _legislation_event_token_set(outcome_text)
        if not otoks:
            return None
        # Gemini fold-in (PR #81): score each candidate once, not twice
        # (once in max(), once in the re-check).
        scored = [(len(otoks & _legislation_event_token_set(str(e.get("Description") or ""))), e) for e in matching]
        best_score, best = max(scored, key=lambda t: t[0])
        if best_score == 0:
            return None  # coincidental same-date event, not this row's action
        # CommitteeName "?" = the matched event predates the persisted column
        # (pre-PR-C7.1p cache row): we don't yet know if it's a committee or a
        # floor action, so REFUSE to recover rather than mis-time a committee
        # report as a floor convene (the SJ209 regression). The real value
        # back-fills on the bill's next API fetch. None/"" = a known floor
        # action (LIS returns no committee); a name = a committee action.
        cn = best.get("CommitteeName", "?")
        if cn == "?":
            return None
        cmte = str(cn or "").strip()
        chamber = {"S": "Senate", "H": "House"}.get(acting_chamber_code, "")
        if cmte:
            # Committee action → that committee's scheduled meeting time.
            target = normalize_room_key(f"{chamber} {cmte}".strip())
            for k, v in api_schedule_map.items():
                if not k.startswith(f"{action_date_str}_"):
                    continue
                if normalize_room_key(k.split("_", 1)[1]) == target and not _is_non_concrete_time(v.get("Time", "")):
                    return (v.get("Time"), v.get("SortTime"), v.get("Status", "Scheduled"),
                            k.split("_", 1)[1], "api_schedule")
            # Committee not scheduled with a concrete time (e.g. a subcommittee
            # LIS published with an empty time). Last resort: the matched event's
            # OWN timestamp — but only when it's a plausible meeting time.
            _ts = _plausible_meeting_time(best.get("EventDate"))
            if _ts:
                return (_ts[0], _ts[1], "Scheduled", f"{chamber} {cmte}".strip(), "legislation_event")
            # LAST RESORT (FLAGGED, owner-approved): no per-meeting schedule entry
            # and no usable event timestamp — but the committee demonstrably MET
            # (this report event carries its vote) and publishes a MODAL standing
            # schedule pattern all session. Derive the time from that pattern
            # anchored to the date's published "[chamber] adjourned" clock, and
            # tag it "derived_standing" so the UI flags it as ASSUMED (the time is
            # the committee's own recurring published time, not a per-meeting fact).
            # Bounded: fires only when a strong modal pattern AND the anchor exist;
            # else stays timeless. assumptions_audit #76.
            _d = _derive_standing_committee_time(
                target, f"{chamber} {cmte}".strip(), acting_chamber_code,
                action_date_str, committee_modal_standing or {}, adjourned_clock_by_date or {})
            if _d:
                return _d
            return None
        if chamber:
            # Floor action → the chamber's floor-session convene time, else the
            # event's own plausible timestamp.
            anchor = convene_times.get(action_date_str, {}).get(chamber)
            if anchor and not _is_non_concrete_time(anchor.get("Time", "")):
                return (anchor.get("Time"), anchor.get("SortTime"), "Scheduled",
                        anchor.get("Name", f"{chamber} Floor"), "convene_anchor")
            _ts = _plausible_meeting_time(best.get("EventDate"))
            if _ts:
                return (_ts[0], _ts[1], "Scheduled", f"{chamber} Floor", "legislation_event")
        return None
    except Exception:
        return None


def _build_standing_schedule_maps(schedules, start_date, end_date):
    """Derive two maps from the Schedule API for the FLAGGED last-resort time
    derivation (assumptions_audit #76 — owner-approved):

      committee_modal_standing: {normalize_room_key(committee): (pattern, n, chamber)}
        Each committee's DOMINANT published ScheduleTime within the active
        window, kept ONLY when it's a genuine STANDING pattern (the plurality AND
        >= MIN_STANDING_SAMPLES occurrences). This is the committee's OWN
        recurring published time, derived from LIS data — no dictionary, scales
        to 50 states.
      adjourned_clock_by_date: {date: {"Senate"/"House": "HH:MM"}}
        The published "[chamber] adjourned" concrete clock per date.

    Used ONLY when a committee demonstrably met (a LegEvent report carrying a
    vote) but published NO per-meeting schedule entry that date: fill the gap
    from its standing pattern anchored to that date's adjourned clock, flagged
    derived. Never raises."""
    from collections import Counter, defaultdict
    MIN_STANDING_SAMPLES = 3
    _rel = ("after", "upon")
    patt = defaultdict(Counter)
    adjourned = defaultdict(dict)
    try:
        # ISO "YYYY-MM-DD" sorts lexically == chronologically, so compare the
        # date STRING against pre-formatted bounds — no per-entry pd.to_datetime
        # (Gemini PR #96 perf review). Malformed/out-of-range dates fall outside
        # [_start_s, _end_s] and are skipped.
        _start_s = start_date.strftime('%Y-%m-%d') if hasattr(start_date, 'strftime') else str(start_date)[:10]
        _end_s = end_date.strftime('%Y-%m-%d') if hasattr(end_date, 'strftime') else str(end_date)[:10]
        for m in schedules or ():
            owner = re.sub(r'\s+', ' ', str(m.get('OwnerName') or '')).strip()
            t = str(m.get('ScheduleTime') or '').strip()
            d = str(m.get('ScheduleDate') or '')[:10]
            if not (owner and t and d) or not (_start_s <= d <= _end_s):
                continue
            ol = owner.lower()
            # Published "[chamber] adjourned" concrete clock marker.
            if "adjourn" in ol and not any(x in t.lower() for x in _rel) and not _is_non_concrete_time(t):
                ch = "Senate" if "senate" in ol else ("House" if "house" in ol else None)
                if ch:
                    try:
                        adjourned[d][ch] = datetime.strptime(t.upper().replace('.', ''), '%I:%M %p').strftime('%H:%M')
                    except Exception:
                        pass
                continue
            # Committee standing pattern — exclude floor/caucus/marker rows.
            if any(x in ol for x in ("convenes", "adjourn", "recess", "caucus",
                                     "session", "floor", "chamber", "press")):
                continue
            patt[normalize_room_key(owner)][t] += 1
    except Exception:
        return {}, {}
    modal = {}
    for cm, c in patt.items():
        top, n = c.most_common(1)[0]
        total = sum(c.values())
        # Require a STRONG standing pattern: enough samples (MIN_STANDING_SAMPLES)
        # AND a clear MAJORITY of the committee's entries (n*2 >= total, i.e. ≥50%).
        # A committee whose schedule genuinely varies (no dominant time) yields no
        # modal — the derivation then declines rather than assert a minority time.
        # Edge-case audit (#76): drops Senate Finance & Appropriations' 30-33%
        # "modals" while keeping P&E's 75% "15 min after the Senate adjourns".
        if n >= MIN_STANDING_SAMPLES and n * 2 >= total:
            ch = "Senate" if "senate" in top.lower() else ("House" if "house" in top.lower() else None)
            modal[cm] = (top, n, ch)
    return modal, {k: dict(v) for k, v in adjourned.items()}


def _derive_standing_committee_time(committee_norm, committee_label, chamber_code,
                                    date, committee_modal_standing, adjourned_clock_by_date):
    """FLAGGED last-resort time derivation (assumptions_audit #76, owner-approved).

    A committee with a strong MODAL standing schedule pattern met on a date for
    which LIS published no per-meeting entry. Derive the time from that pattern:
    a relative pattern ("15 minutes after the Senate adjourns") anchors to the
    date's published adjourned clock + offset; a concrete recurring pattern
    ("8:00 AM") is used directly. Returns (time12, sort24, status, label,
    "derived_standing") — the `derived_standing` origin is the UI's signal to
    flag the time as ASSUMED. None when nothing derivable. Never raises."""
    try:
        info = committee_modal_standing.get(committee_norm)
        if not info:
            return None
        pattern, _n, anchor_chamber = info
        pl = pattern.lower()
        if any(x in pl for x in ("after", "upon")):
            # Only the chamber-FLOOR adjournment is safe to anchor. Decline any
            # non-adjournment relative ("after recess", "upon completion of …")
            # AND any pattern that adjourns a DIFFERENT body — "adjournment of the
            # Senate Finance Committee", "upon adjournment of Commerce and Labor",
            # "of X Subcommittee" — since that body's end time isn't resolvable
            # from published data; anchoring it to the chamber floor would be
            # wrong. Edge-case audit #76 + Gemini #99: an ALLOWLIST on the
            # adjourning body (must be exactly the chamber) is more robust than a
            # blocklist of "committee"/"subcommittee" — it also catches committees
            # named WITHOUT the word "committee" (e.g. "Commerce and Labor").
            if "adjourn" not in pl or "recess" in pl:
                return None
            # Hyphen IS in the class (Gemini #100): committee names are often
            # hyphenated ("Senate - Finance", "Senate-Finance"); without it the
            # capture would stop at the hyphen, yield "senate", and be wrongly
            # allowed. The class still stops at "(" so a trailing "(View Meeting)"
            # annotation on a genuine chamber pattern doesn't break the match.
            # The adjourning body must be a CHAMBER, incl. VA's formal names
            # ("House of Delegates"/"Senate of Virginia") so we don't falsely
            # reject "adjournment of the House of Delegates" (Gemini #100 r2).
            # Capture the body up to any "(" annotation, then reduce it to its
            # ALPHA WORDS only — immune to ANY separator or trailing punctuation
            # (space, hyphen, comma, period, semicolon, newline). This ends the
            # separator/trailing-char class definitively (Gemini #100 r1 hyphen,
            # r3 comma, r4 trailing-punct) instead of a fragile strip() set: a
            # committee ("senate finance committee", "senate - finance" → "senate
            # finance") collapses to a multi-word string that is NOT in the
            # chamber allowlist, so only a true chamber-floor body matches.
            # (Mirrors the convene detector's chamber lists; G3 lifts both into
            # one per-state config.)
            _CHAMBER_FLOOR_NAMES = ("senate", "house", "senate of virginia", "house of delegates")
            _of = re.search(r'adjourn\w*\s+of\s+(?:the\s+)?([^()]+)', pl)
            if _of and " ".join(re.findall(r'[a-z]+', _of.group(1))) not in _CHAMBER_FLOOR_NAMES:
                return None
            ch = anchor_chamber or ("Senate" if chamber_code == "S" else "House")
            base24 = adjourned_clock_by_date.get(date, {}).get(ch)
            if not base24:
                return None
            t = datetime.strptime(base24, '%H:%M') + timedelta(minutes=_parse_relative_offset_minutes(pattern))
        else:
            try:
                t = datetime.strptime(pattern.upper().replace('.', ''), '%I:%M %p')
            except Exception:
                return None
        # Business-hours guard (edge-case audit #76): a late adjournment + offset
        # can wrap past midnight (observed: 12:29 AM on the reconvened session)
        # and a stray concrete pattern can be pre-dawn — both implausible for a
        # real committee meeting. Bound to the shared [MIN, MAX] window (same
        # window as _has_meeting_time / _plausible_meeting_time); else timeless.
        if not (_MEETING_HOUR_MIN <= t.hour <= _MEETING_HOUR_MAX):
            return None
        # 12h display via strftime (Gemini PR #96). lstrip('0') drops the leading
        # zero of %I ("05:34 PM" -> "5:34 PM"; "12:00 PM" unaffected) — cross-
        # platform, unlike the %-I glibc extension.
        ampm = t.strftime('%I:%M %p').lstrip('0')
        return (ampm, t.strftime('%H:%M'), "Scheduled (derived)", committee_label, "derived_standing")
    except Exception:
        return None


def _resolve_via_legislation_event_api(
    http_session, bill_num, action_date_str, outcome_text,
    session_code_5d, acting_chamber_code,
    legislation_id_cache, legislation_event_cache, push_alert,
):
    """PR-C3: secondary time source via LIS LegislationEvent API.

    Triggered when `find_api_schedule_match()` returned no concrete time —
    the Class-1 bug pattern is meetings (e.g. House Privileges and Elections
    on 2026-02-12) where the Schedule API has zero entries for the parent
    committee but HISTORY shows the bill action. The LegislationEvent API
    publishes minute-precision `EventDate` for each action even when the
    Schedule API is silent. Verified against HB111/505/972/609 on Feb 12 →
    21:02:00 / 21:02:00 / 21:03:00 / 09:24:00 respectively.

    Two-step lookup: bill number → LegislationID (cached per cycle) →
    event history filtered to `action_date_str`.

    Returns (Time, SortTime, Status) tuple if recovery succeeds; None on
    miss, parse failure, network error, or API gap. Every failure path
    emits a categorized `push_alert` per CLAUDE.md Standard #4 — never
    raises into the caller.
    """
    if not session_code_5d:
        return None

    # Step 1: LegislationID lookup (cached for the cycle — IDs are stable
    # within a session).
    cache_key = (bill_num, session_code_5d)
    legislation_id = legislation_id_cache.get(cache_key)
    if legislation_id is None:
        try:
            r = http_session.get(
                "https://lis.virginia.gov/LegislationVersion/api/GetLegislationVersionbyBillNumberAsync",
                headers=LEGISLATION_EVENT_HEADERS,
                params={"billNumber": bill_num, "sessionCode": session_code_5d},
                timeout=10,
            )
        except Exception as e:
            push_alert(
                f"LegislationVersion lookup raised for {bill_num}: {type(e).__name__}: {e}",
                status="WARN", category="API_FAILURE", severity="WARN",
                dedup_key=f"legislation_version_exc::{bill_num}",
            )
            legislation_id_cache[cache_key] = ""  # negative-cache to avoid retry storms this cycle
            return None
        if r.status_code != 200:
            push_alert(
                f"LegislationVersion lookup failed for {bill_num}: HTTP {r.status_code}",
                status="WARN", category="API_FAILURE", severity="WARN",
                dedup_key=f"legislation_version_http::{bill_num}::{r.status_code}",
            )
            legislation_id_cache[cache_key] = ""
            return None
        try:
            raw_json = r.json()
        except Exception as e:
            push_alert(
                f"LegislationVersion JSON parse failed for {bill_num}: {e}",
                status="WARN", category="DATA_ANOMALY", severity="WARN",
                dedup_key=f"legislation_version_parse::{bill_num}",
            )
            legislation_id_cache[cache_key] = ""
            return None
        # Defensive: API contract says dict, but assert before .get() so a
        # contract change surfaces as a categorized alert, not an
        # AttributeError (Gemini PR-C3 review).
        if not isinstance(raw_json, dict):
            push_alert(
                f"LegislationVersion returned non-dict JSON for {bill_num}: "
                f"{type(raw_json).__name__}",
                status="WARN", category="DATA_ANOMALY", severity="WARN",
                dedup_key=f"legislation_version_shape::{bill_num}",
            )
            legislation_id_cache[cache_key] = ""
            return None
        versions = raw_json.get("LegislationsVersion") or []
        first = versions[0] if versions else None
        legislation_id = first.get("LegislationID") if isinstance(first, dict) else None
        legislation_id_cache[cache_key] = legislation_id or ""

    if not legislation_id:
        return None

    # Step 2: event history. PR-C3.1: cache the response per (bill,
    # session) — the endpoint returns the bill's whole history in one
    # shot, so subsequent journal_default rows for the same bill must
    # NOT re-fetch. `[]` means "fetched and negative" (either truly
    # empty or the fetch failed); either way, do not retry this cycle.
    cache_key = (bill_num, session_code_5d)
    if cache_key in legislation_event_cache:
        events = legislation_event_cache[cache_key]
    else:
        try:
            r = http_session.get(
                "https://lis.virginia.gov/LegislationEvent/api/GetPublicLegislationEventHistoryListAsync",
                headers=LEGISLATION_EVENT_HEADERS,
                params={"legislationID": legislation_id, "sessionCode": session_code_5d},
                timeout=10,
            )
        except Exception as e:
            push_alert(
                f"LegislationEvent fetch raised for {bill_num} (LID={legislation_id}): {type(e).__name__}: {e}",
                status="WARN", category="API_FAILURE", severity="WARN",
                dedup_key=f"legislation_event_exc::{bill_num}",
            )
            legislation_event_cache[cache_key] = []
            return None
        if r.status_code != 200:
            push_alert(
                f"LegislationEvent fetch failed for {bill_num} (LID={legislation_id}): HTTP {r.status_code}",
                status="WARN", category="API_FAILURE", severity="WARN",
                dedup_key=f"legislation_event_http::{bill_num}::{r.status_code}",
            )
            legislation_event_cache[cache_key] = []
            return None
        try:
            raw_json = r.json()
        except Exception as e:
            push_alert(
                f"LegislationEvent JSON parse failed for {bill_num}: {e}",
                status="WARN", category="DATA_ANOMALY", severity="WARN",
                dedup_key=f"legislation_event_parse::{bill_num}",
            )
            legislation_event_cache[cache_key] = []
            return None
        if not isinstance(raw_json, dict):
            push_alert(
                f"LegislationEvent returned non-dict JSON for {bill_num}: "
                f"{type(raw_json).__name__}",
                status="WARN", category="DATA_ANOMALY", severity="WARN",
                dedup_key=f"legislation_event_shape::{bill_num}",
            )
            legislation_event_cache[cache_key] = []
            return None
        events = raw_json.get("LegislationEvents") or []
        legislation_event_cache[cache_key] = events
        # PR-C7.1s (stress-test Y2): LIS field-rename canary. The structural
        # router + every recovery key off specific event fields; a silent
        # rename/removal upstream would break routing with NO error. Assert the
        # expected keys exist on a fetched event and alert on drift — the one
        # canary the structural architecture lacked (assumptions_audit #73).
        if events and isinstance(events[0], dict):
            _missing_keys = _EXPECTED_EVENT_KEYS - set(events[0].keys())
            if _missing_keys:
                push_alert(
                    f"LIS LegislationEvent SCHEMA DRIFT: expected keys {sorted(_missing_keys)} absent from "
                    f"the API response (bill {bill_num}). Structural routing/recovery depends on them — "
                    f"verify the LIS API contract before trusting this cycle's classifications.",
                    status="CRITICAL", category="DATA_ANOMALY", severity="CRITICAL",
                    dedup_key="legevent_schema_drift",
                )

    # Step 3: filter to events on the action date AND the acting chamber
    # (House actions should not borrow Senate-side timestamps).
    matching = []
    for e in events:
        edate_full = str(e.get("EventDate") or "")
        if edate_full[:10] != action_date_str:
            continue
        # Chamber filter: tolerate empty ChamberCode in the response (some
        # joint-action events lack it), but reject explicit cross-chamber.
        ev_chamber = str(e.get("ChamberCode") or "").strip().upper()
        if acting_chamber_code and ev_chamber and ev_chamber != acting_chamber_code:
            continue
        matching.append(e)
    if not matching:
        return None

    # Prefer events with a real wall-clock time (skip midnight-only
    # date-stamps, which encode date-only "filed" actions). Among real-time
    # events, MATCH the right action — Codex PR-C3 P1 flagged that a bill
    # may have multiple events in the same chamber on the same date (e.g.
    # HB1 on 2026-03-03 had a Senate "Constitutional reading dispensed"
    # at 13:44 and a "Passed by for the day" at 13:45). Picking the latest
    # would mis-time the earlier action. Score each candidate by token
    # overlap between the Sheet1 outcome text and the event Description;
    # tie-break by latest EventDate so the most recent rendering of the
    # same logical action wins. Score=0 (no token overlap) is treated as
    # NO confident match → return None and fall through to the existing
    # journal_default path; that row carries a visible [NO_SCHEDULE_MATCH]
    # marker + the diagnostic_hint so the human can see what we did and didn't
    # have (routed to Ledger, counted in unsourced_journal — no per-row alert).
    real_time_events = [
        e for e in matching
        if str(e.get("EventDate") or "")[11:] not in ("", "00:00:00")
    ]
    if not real_time_events:
        return None
    outcome_tokens = _legislation_event_token_set(outcome_text)
    if not outcome_tokens:
        # No outcome to match against — abstain rather than guess. The
        # existing journal_default path marks the row [NO_SCHEDULE_MATCH] +
        # carries a diagnostic_hint + counts unsourced_journal, so the row
        # is still visible (no per-row alert — a routine deferral, Standard #8).
        return None
    scored = []
    for e in real_time_events:
        ev_tokens = _legislation_event_token_set(str(e.get("Description") or ""))
        score = len(outcome_tokens & ev_tokens)
        scored.append((score, e.get("EventDate") or "", e))
    # Sort: highest score first, latest EventDate as tie-break.
    scored.sort(key=lambda triple: (triple[0], triple[1]), reverse=True)
    best_score = scored[0][0]
    if best_score == 0:
        # No token overlap with any candidate — refuse to assign a time.
        # This is the safety net Codex P1 was concerned about.
        return None
    chosen = scored[0][2]

    edate_full = str(chosen.get("EventDate"))
    try:
        h = int(edate_full[11:13])
        m = int(edate_full[14:16])
    except (ValueError, IndexError) as e:
        push_alert(
            f"LegislationEvent EventDate parse failed for {bill_num}: "
            f"{edate_full!r} ({e})",
            status="WARN", category="DATA_ANOMALY", severity="WARN",
            dedup_key=f"legislation_event_time_parse::{bill_num}",
        )
        return None
    if not (0 <= h <= 23 and 0 <= m <= 59):
        push_alert(
            f"LegislationEvent EventDate out of range for {bill_num}: "
            f"{edate_full!r} (H={h}, M={m})",
            status="WARN", category="DATA_ANOMALY", severity="WARN",
            dedup_key=f"legislation_event_time_range::{bill_num}",
        )
        return None

    # 12-hour wall-clock string consistent with Schedule API ScheduleTime.
    if h == 0:
        time_12h = f"12:{m:02d} AM"
    elif h < 12:
        time_12h = f"{h}:{m:02d} AM"
    elif h == 12:
        time_12h = f"12:{m:02d} PM"
    else:
        time_12h = f"{h - 12}:{m:02d} PM"
    sort_time_24h = f"{h:02d}:{m:02d}"
    # LegislationEvent doesn't carry a cancellation flag on the public
    # history endpoint — leave Status empty so downstream Status logic
    # behaves identically to a clean api_schedule resolution.
    return (time_12h, sort_time_24h, "")


# ============================================================================
# PR-C7: LegEvent persistent cache (cross-cycle, live-ready)
# ============================================================================
# Owner-mandated structural pivot from text-pattern-driven LegEvent gating
# (PR-C3.1's MEETING_VERB_TOKENS) to structural-data-driven recovery: every
# journal_default row gets a chance at LegEvent recovery, gated only by a
# cross-cycle persistent cache. The cache uses HISTORY.CSV mutation as the
# refresh signal (live-readiness primitive — bill mutates → next cycle
# refetches), with a 6-hour TTL safety net for LegEvent-leads-HISTORY drift,
# and a terminal-bill short-circuit for bills that cannot mutate further.
#
# Tab schema (mirrors API_Cache pattern):
#
#   LegEvent_Bills — per-(bill, session) metadata, one row per bill.
#     Bill, Session, LastHistoryHash, FetchedAtUTC, LatestEventType,
#     LatestEventDate, IsTerminal
#
#   LegEvent_Events — per-event records, one row per event.
#     Bill, Session, EventID, EventDate, ChamberCode, Description
#
# Refresh queue priority (owner mandate: explicit, not organic):
#   Tier A — uncached bills (no cache row exists yet)        ← drains first
#   Tier B — hash-changed (cache exists, HISTORY mutated)    ← drains second
#   Tier C — TTL-expired (cache exists, hash unchanged, >6h) ← drains last
#   Cap:     LEGEVENT_FETCHES_PER_CYCLE per cycle (500 conservative)
#
# Sizing audit (PR-C6.4): cold-start = 2,002 bills → 4 cycles to full
# hydration at 500/cycle. Steady-state warm cycle = 50-200 fetches (well
# under cap). See docs/ideas/future_improvements.md → "Structural
# classifier as source of truth" for the design rationale.

LEGEVENT_BILLS_TAB = "LegEvent_Bills"
LEGEVENT_EVENTS_TAB = "LegEvent_Events"
LEGEVENT_BILLS_HEADER = [
    "Bill", "Session", "LastHistoryHash", "FetchedAtUTC",
    "LatestEventType", "LatestEventDate", "IsTerminal",
]
LEGEVENT_EVENTS_HEADER = [
    "Bill", "Session", "EventID", "EventDate", "ChamberCode", "Description", "EventCode",
    "ReferenceType", "VoteTally", "ActorType", "Status", "CommitteeName",
]
# PR-C7.1p: CommitteeName persisted so the structural time-recovery
# (_recover_time_via_legevent_committee) can distinguish a COMMITTEE action
# (CommitteeName present → committee meeting time) from a FLOOR action (LIS
# returns None → "" → convene time). A cache row written BEFORE this column
# existed reloads as the sentinel "?" (UNKNOWN) — the recovery refuses to act on
# "?" so it never mis-times a committee report as a floor action while the cache
# back-fills the real value on each bill's next API fetch. assumptions_audit #71.
# PR-C7.0.6: EventCode is the structural action code (e.g. H4020, S5100,
# G7050) the X-Ray classifier will consume in PR-C7.1b to replace
# substring text matching. Added to the persisted schema here so the
# cache is warm with EventCode before C7.1b ships. EventCode is OPTIONAL
# on READ (see _load_legevent_cache) — old persisted rows predate it and
# default to "" until the next persist backfills them; treating it as a
# required column would raise on the one-cycle header transition and wipe
# the whole events cache. The original six columns remain required.
#
# CRITICAL (Codex P2 review, applied to EventCode AND the PR-C7.1b-1
# structural fields below): every NEW column is APPENDED AFTER the legacy
# columns, never inserted among them. The write-then-clear-trailing
# persist can leave a partial mix of new-width and stale-old-width rows
# under the new header after a transient Sheets failure. Appending keeps
# every legacy column at its original index, so a stale narrower row
# reads correctly (legacy fields intact, new columns absent → "" via the
# bounds guard). Inserting mid-schema would shift later columns and
# silently corrupt stale rows on the next load. See assumptions_audit #56.
#
# PR-C7.1b-1: ReferenceType / VoteTally / ActorType / Status are LIS's own
# structural classification fields, persisted here so the cross-cycle
# cache carries everything structural_router.route_event() needs (it
# routes calendar-vs-ledger from these, replacing substring text matching
# in PR-C7.1b-2). All OPTIONAL on read (same backfill semantics as
# EventCode). Appended after EventCode, in header order.
LEGEVENT_EVENTS_REQUIRED_COLS = [
    "Bill", "Session", "EventID", "EventDate", "ChamberCode", "Description",
]
LEGEVENT_TTL_SECONDS = 6 * 3600       # owner-mandated 6h TTL safety net
LEGEVENT_FETCHES_PER_CYCLE = 500      # owner-mandated 500 cap; raise w/ telemetry
# G2 (scalability_audit): derived_standing is the FLAGGED last-resort assumed-time
# path; it should be rare (1 in the 2026 session). A spike means over-derivation
# (a modal-map/matching bug) that would LOWER meeting_unsourced and look falsely
# healthy — alert above this absolute floor. Loose because a 2027 cold start may
# briefly derive a handful before the cache warms; tune with telemetry.
DERIVED_STANDING_ALERT_MAX = 25
# PR-C7.1e: Google Sheets hard cap is 10M cells/workbook. Keep a safety
# ceiling below it so cache-tab creation/growth alerts loudly rather than
# tripping the raw API error (which froze Sheet1 in PR-C6). Shared by tab
# creation (_get_or_create_legevent_tabs) and growth (_persist's
# _ensure_row_capacity) so BOTH paths respect the same budget (Codex P2,
# PR #61: creation must be budget-aware too, not just growth).
LEGEVENT_WORKBOOK_CELL_CEILING = 9_500_000


def _workbook_cell_headroom(spreadsheet, col_count):
    """Rows of `col_count` width that can still be added under the ceiling.

    Returns an int (>=0) or None if the workbook can't be measured (in which
    case callers fall through to an unguarded attempt — the raw API error is
    still caught downstream). Sums allocated cells across all worksheets,
    which is what Google counts against the 10M cap.
    """
    try:
        total_cells = sum(w.row_count * w.col_count
                          for w in spreadsheet.worksheets())
    except Exception:
        return None
    return max(0, (LEGEVENT_WORKBOOK_CELL_CEILING - total_cells) // max(1, col_count))


# Two columns only the rows taken from the per-bill list have (HISTORY.CSV has neither): LIS's action code, and where the
# action sent the bill ("H02" on to a committee, "sub" = to a subcommittee of the committee in the code, or blank).
ACTION_CODE_COL, SENT_TO_COL, POINTS_AT_COL = "EventCode", "SentTo", "PointsAt"
# What LIS says an action points at, where that alone makes it paperwork (structural_router rules 2 and 3), never a meeting. Not "Subcommittee": 2 of
# 549 such actions carry a recorded vote (2026-12-29), so those wait for LIS's full record; of 1,764 of these three kinds, none does.
PAPERWORK_KINDS = ("Committee", "LegislationText", "LegislationFile")


def _route_from_own_fields(action_code, points_at):
    """The router's verdict from the action's own LIS fields, for a bill whose full record is not fetched yet (500 a run). "" when they don't settle
    it. Without it a rush of new bills reads as rows LIS gave no class."""
    if not isinstance(points_at, str) or points_at not in PAPERWORK_KINDS:
        return ""
    return _route_event({"EventCode": action_code, "ReferenceType": points_at}).route


def committee_of_action_code(code):
    """The committee LIS's action code names ("S0594" = Senate committee 05), or None when it names none we know. The
    evidence, and what breaks it, is beside bill_tracker._committee_of_action_code."""
    m = re.fullmatch(r"([HS]\d\d)\d\d", str(code or ""))
    return COMMITTEE_CODE_MAP.get(m.group(1)) if m else None


def _place_key(refid, action_code, sent_to, points_at=""):
    """Everything that decides which committee an action is shown in, for the per-bill fingerprint: LIS correcting any one of them alone must count
    as a change. A row with no action code (LIS's own history file) keeps the bare refid, as before."""
    code = str(action_code or "")
    if not re.fullmatch(r"[A-Z]\w+", code):     # blank, or pandas' "nan"
        return refid
    to, kind = ("" if pd.isna(v) else str(v or "") for v in (sent_to, points_at))
    return f"{refid}|{code}|{to}|{kind}"


def _event_date(text):
    """A LIS history date ("1/30/2026", or "2026-01-30") -> date, or None when unreadable."""
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})|(\d{4})-(\d\d)-(\d\d)", str(text).strip())
    if not m:
        return None
    month, day, year = (m[1], m[2], m[3]) if m[1] else (m[5], m[6], m[4])
    try:
        return date(int(year), int(month), int(day))
    except ValueError:          # a day that does not exist; the caller counts every None
        return None


# The actions the last fill added: (bill, event). Kept here and never in the table's `attrs`: pandas copies attrs again for every row it reads,
# so a run's time grew with the square of the actions (2,269 of them: 73 s for work that takes 0.6 s; hours by February). Found 2026-12-30.
FILLED_EVENTS = []


def fill_history_from_bill_events(df_past, grid, session_code):
    """Add the actions LIS's HISTORY.CSV is missing. Returns (frame, rows_added, unreadable_cache_rows).

    WHY: LIS stopped updating HISTORY.CSV on 2026-07-30 in every session (assumptions_audit #181). The bill job already
    reads the missing actions from LIS's per-bill event list and keeps them in the `Bill_Events` tab; without them the
    calendar would show meetings and no bill actions at all from the first day of the 2027 session. Costs no request
    to LIS. If the file starts moving again its rows win and these fall away (strictly newer only).

    ASSUMES the bill job is running: when it is not, its own Health reading and heartbeat say so."""
    FILLED_EVENTS.clear()
    cache, unreadable = bill_events_fill.load_cache(grid, session_code)
    if df_past.empty:
        df_past = pd.DataFrame(columns=["Bill_id", "History_date", "History_description", "History_refid"])
    cols = list(df_past.columns)
    bill_col = next((c for c in cols if 'bill' in c.lower()), None)
    date_col = next((c for c in cols if 'date' in c.lower()), None)
    desc_col = next((c for c in cols if 'desc' in c.lower() or 'action' in c.lower()), None)
    refid_col = next((c for c in cols if 'ref' in c.lower()), None)
    if not (bill_col and date_col and desc_col):
        raise ValueError(f"HISTORY.CSV columns not recognised: {cols[:8]}")
    newest = {}
    for bill, when in zip(df_past[bill_col], df_past[date_col]):
        bill, day = str(bill).replace(' ', '').upper(), _event_date(when)
        if day is not None and (bill not in newest or day > newest[bill]):
            newest[bill] = day
    rows = bill_events_fill.rows_newer_than(cache, newest, _event_date)
    if not rows:
        return df_past, 0, unreadable
    added = pd.DataFrame([{bill_col: b, date_col: d, desc_col: t, ACTION_CODE_COL: e.get("event_code", ""),
                           SENT_TO_COL: "sub" if str(e.get("to")).startswith("Subcommittee:") else
                           bill_events_fill.onward_code(e, lambda n: COMMITTEE_ID_TO_CODE.get(n, "")),
                           POINTS_AT_COL: str(e.get("to") or "").partition(":")[0],
                           **({refid_col: r} if refid_col else {})}
                          for b, d, t, r, e in rows], columns=[*cols, ACTION_CODE_COL, SENT_TO_COL, POINTS_AT_COL])
    out = pd.concat([df_past, added], ignore_index=True) if len(df_past) else added
    FILLED_EVENTS.extend((b, e) for b, _d, _t, _r, e in rows)
    return out, len(rows), unreadable


FLOOR_LOOKBACK_DAYS, FLOOR_GRACE_DAYS = 10, 2


def floor_days_without_actions(met, acted, today, convenes, last_day):
    """The recent days a chamber met on the floor and the calendar has no action by it: [(date, "House")], and how many chamber-days
    were judged. `met` and `acted` hold (date, "House"/"Senate"). ONE such day is a failure, whatever the cause: a frozen file
    (HISTORY.CSV, July to December 2026, rang nothing), a dead job, a changed date format, one chamber's list missing.
    MEASURED: 65 chamber-days in 2025 (fewest actions 90) and 91 in 2026 (fewest 14), none without. Days under FLOOR_GRACE_DAYS old
    are left out, because the nightly file has not held them yet. Only the followed session's own sitting days count
    (`convenes` to `last_day`): a special session's actions are kept under its own code (the one empty day of 2026, April 23).
    CAN'T SEE a day whose list is thin but not empty: bills_behind_the_bill_page and Health's history_behind_lis compare bill by bill."""
    if convenes is None:
        return [], 0
    judged = {(d, c) for d, c in met if FLOOR_GRACE_DAYS <= (today - d).days <= FLOOR_LOOKBACK_DAYS
              and d >= convenes and (last_day is None or d <= last_day)}
    return sorted(judged - set(acted)), len(judged)


def bills_behind_the_bill_page(df_past, header, bills, last_actions, session_code):
    """(bills whose newest action on our own bill page is newer than any on the calendar, bills compared). The page is written from
    LIS's nightly bills file and per-bill lists by the bill job, and Health checks IT against LIS, so together nothing LIS has dated can be
    missing here unseen, whichever step lost it (a bill too long to save, an unreadable row, an empty tab). Raises when the page
    can't be compared: another session's, or its columns moved."""
    payload = next((v for v in (_json_dict(c) for c in header) if "universe_count" in v), {})
    if payload.get("session_code") != session_code:
        raise ValueError(f"the bill page holds session {payload.get('session_code') or 'unknown'}, the calendar {session_code}")
    if len(header) < 11 or header[0] != "Bill" or header[10] != "Last Action":
        raise ValueError(f"the bill page's columns moved: {header[:11]}")
    bill_col = next(c for c in df_past.columns if 'bill' in c.lower())
    date_col = next(c for c in df_past.columns if 'date' in c.lower())
    newest = {}
    for bill, when in zip(df_past[bill_col], df_past[date_col]):
        bill, day = str(bill).replace(' ', '').upper(), _event_date(when)
        if day is not None and day > newest.get(bill, datetime.min.date()):
            newest[bill] = day
    dated = {b: _event_date(d) for b, d in zip(bills, last_actions) if b and str(d).strip()}
    unread = sorted(b for b, d in dated.items() if d is None)
    if unread:
        raise ValueError(f"{len(unread)} date(s) on the bill page can't be read (e.g. {unread[:3]})")
    if not dated:
        raise ValueError("the bill page has no dated bill")
    return sorted(b for b, d in dated.items() if newest.get(b, datetime.min.date()) < d), len(dated)


def _json_dict(text):
    try:
        v = json.loads(text)
    except (TypeError, ValueError):
        return {}
    return v if isinstance(v, dict) else {}


def read_missing_actions(sheet, df_file, session_code, wait=time.sleep):
    """HISTORY.CSV plus the actions it lacks, checked against the bill page. Returns (frame, rows_added, unreadable, behind, compared).
    The bill job writes the page and then the actions, seconds apart, so a bill that looks behind is read once more after a minute."""
    page = sheet.worksheet("Bill_Tracker")
    top, names, dates = sheets_retry.call_with_retry(lambda: page.batch_get(["A1:AZ1", "A2:A", "K2:K"]), label="Bill_Tracker read")
    header, bills = (top[0] if top else []), [r[0] if r else "" for r in names]
    last = [r[0] if r else "" for r in dates] + [""] * len(bills)    # Sheets leaves off blank cells at the end
    for last_try in (False, True):
        grid = sheets_retry.call_with_retry(sheet.worksheet(bill_events_fill.EVENTS_TAB).get_all_values, label="Bill_Events read")
        df, filled, bad = fill_history_from_bill_events(df_file, grid, session_code)
        behind, compared = bills_behind_the_bill_page(df, header, bills, last, session_code)
        if not behind or last_try:
            return df, filled, bad, behind, compared
        wait(60)


def bills_on_the_files_last_day(df_file, age_min, now_utc):
    """Bills whose newest row in a FROZEN history file is dated the day the file was last written, or later. The file is written in the
    evening, so later actions of that day may be missing, and a comparison by date can't see it. [] while the file is alive (the next
    night's copy completes the day). None on 2026-12-29: its last action is 2026-03-11 and it stopped on 2026-07-29."""
    if df_file.empty or age_min < feed_liveness.STALE_AFTER.total_seconds() / 60:
        return []
    written = (now_utc - timedelta(minutes=age_min)).astimezone(ZoneInfo("America/New_York")).date()
    bill_col = next(c for c in df_file.columns if 'bill' in c.lower())
    date_col = next(c for c in df_file.columns if 'date' in c.lower())
    return sorted({str(b).replace(' ', '').upper() for b, w in zip(df_file[bill_col], df_file[date_col])
                   if (_event_date(w) or written - timedelta(days=1)) >= written})


AGENDA_LOOKBACK_DAYS, AGENDA_MIN_BILLS, AGENDA_MIN_SHARE = 14, 20, 0.9


def meetings_we_did_not_list(voted, docket_memory, today):
    """Past committee meetings that voted on bills none of which we had listed for that day, and each chamber's share.
    `voted` = {(date text, committee name): {bills with a recorded committee vote}}. Returns (unlisted, {chamber: (listed, voted)}).

    WHY: LIS's docket file covers the Senate only; House agendas come from the House's own pages. In 2026 we found bills on 1 of
    341 of those pages and nothing said so: 0 of 1,701 House committee votes had been listed ahead, 2,281 of 2,303 Senate ones had."""
    unlisted, share = [], {}
    for (day, committee), bills in sorted(voted.items()):
        d = _event_date(day)
        if d is None or not 0 < (today - d).days <= AGENDA_LOOKBACK_DAYS:
            continue
        rooms = docket_memory.get(day, {})
        listed = {b for b in bills if any(committee.lower() == str(c).strip().lower() for c in rooms.get(b, []))}
        chamber = committee.split(" ")[0]
        a, n = share.get(chamber, (0, 0))
        share[chamber] = (a + len(listed), n + len(bills))
        if not listed:
            unlisted.append((day, committee, len(bills)))
    return unlisted, share


def _hash_history_rows_for_bill(rows: list[tuple]) -> str:
    """Stable SHA256 hash of HISTORY rows for one bill.

    Input: list of (date_str, outcome_text, refid_str) tuples. Sorted before
    hashing so row order in the source CSV doesn't matter. The hash is
    compared against `LastHistoryHash` in the cached LegEvent_Bills row to
    detect mutation since the last successful fetch.
    """
    import hashlib
    items = sorted(f"{d}\x00{o}\x00{r}" for d, o, r in rows)
    payload = "\x01".join(items)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _get_or_create_legevent_tabs(sheet, push_alert):
    """Idempotent creation of LegEvent_Bills + LegEvent_Events tabs.

    Returns (bills_ws, events_ws). Either may be None if creation failed —
    callers MUST handle that and degrade gracefully (fall back to the
    PR-C3.1 per-cycle cache only).

    Initial row capacity. **PR-C7.1e recalibration:** the original sizing
    (Gemini PR-C7 high review) used PR-C6.4's cold-start audit — 2,002
    bills, 25,000 events-tab rows (~12 events/bill). Both inputs were
    wrong: reality is 3,645 candidate bills × ~23.5 LegislationEvents per
    bill ≈ 85,700 event rows. The audit measured HISTORY rows per bill
    (~7), NOT the LegislationEvent API's full per-bill event history
    (~23.5). The 25,000-row tab truncated at the first ~1,063 bills
    (alphabetically HB1..HB577); `update(range_name="A{N}")` raises
    "exceeds grid limits" when N > allocated rows, the chunked persist
    caught it into a Bug_Logs alert, and every bill after the cutoff
    persisted ZERO events — silently defeating PR-C7.1b/c routing for 71%
    of bills. See [[failures/assumptions_audit]] #62.
    Two-part fix: (1) realistic initial allocation below; (2) `_persist`
    now grows the grid to fit the data BEFORE writing (dynamic
    `_ensure_row_capacity`, workbook-cell-cap guarded), so a future
    session that outgrows even this allocation expands instead of
    truncating. Sheets cells: 6,000 × 7 + 120,000 × 11 = 1,362,000 — well
    under the 10M workbook cap (the guard enforces this at runtime).
    """
    sizing = {
        LEGEVENT_BILLS_TAB:  (6_000, LEGEVENT_BILLS_HEADER),
        LEGEVENT_EVENTS_TAB: (120_000, LEGEVENT_EVENTS_HEADER),
    }

    def _open_or_create(tab_name):
        rows_init, header = sizing[tab_name]
        try:
            ws = sheet.worksheet(tab_name)
            # PR-C7.0.6 / PR-C7.1b-1: a tab created under an older
            # (narrower) header must be widened BEFORE persist writes the
            # new column count, or `update` with a wider-than-grid range
            # raises "exceeds grid limits". LegEvent_Events grew 6→7
            # (EventCode) →11 (ReferenceType/VoteTally/ActorType/Status).
            # Expand columns up to len(header) if the grid is narrower.
            # Idempotent: a tab already wide enough is left untouched.
            # Additive only — never shrinks (which would delete data).
            try:
                _old_cols = ws.col_count
                if _old_cols < len(header):
                    ws.add_cols(len(header) - _old_cols)
                    print(f"📝 Widened {tab_name} to {len(header)} cols (was {_old_cols}).")
            except Exception as _resize_err:
                push_alert(
                    f"Failed to widen {tab_name} to {len(header)} cols: {_resize_err}. "
                    f"Persist may fail this cycle; falls back to PR-C3.1 behavior.",
                    status="WARN", category="API_FAILURE", severity="WARN",
                    dedup_key=f"legevent_tab_widen::{tab_name}",
                )
            # PR-C7.1e: grow an existing under-allocated tab up to the
            # current initial-row target (symmetric with the col-widening
            # above). The old LegEvent_Events tab was created at 25,000
            # rows; this lifts it to the realistic allocation in ONE step
            # so persist doesn't have to grow it incrementally over ~6
            # cycles. Additive only — never shrinks (would delete data).
            # The persist path's _ensure_row_capacity still handles any
            # need BEYOND this (with the workbook cell-budget guard).
            try:
                _old_rows = ws.row_count
                if _old_rows < rows_init:
                    # Codex P2 (PR #61): clamp the one-step lift to the
                    # workbook cell budget so growing a near-cap workbook
                    # can't trip the 10M cap. _ensure_row_capacity in the
                    # persist path grows further on demand (and alerts) if
                    # the data genuinely needs more than fits here.
                    _headroom = _workbook_cell_headroom(sheet, len(header))
                    _target_rows = (rows_init if _headroom is None
                                    else min(rows_init, _old_rows + _headroom))
                    if _target_rows > _old_rows:
                        ws.add_rows(_target_rows - _old_rows)
                        print(f"📈 Grew {tab_name} to {_target_rows:,} rows (was {_old_rows:,}).")
            except Exception as _grow_err:
                push_alert(
                    f"Failed to grow {tab_name} toward {rows_init:,} rows: {_grow_err}. "
                    f"Persist's _ensure_row_capacity will retry on demand.",
                    status="WARN", category="API_FAILURE", severity="WARN",
                    dedup_key=f"legevent_tab_grow::{tab_name}",
                )
            return ws
        except gspread.exceptions.WorksheetNotFound:
            try:
                # Codex P2 (PR #61): clamp the initial allocation to the
                # workbook cell budget. Creating a 120k-row tab in a near-cap
                # workbook would fail `add_worksheet` (exceeds 10M) and return
                # None, disabling the LegEvent cache ENTIRELY — worse than the
                # old 25k that would have fit. Instead create a smaller tab
                # (header + whatever fits) and let the guarded persist grow it.
                _headroom = _workbook_cell_headroom(sheet, len(header))
                _create_rows = (rows_init if _headroom is None
                                else max(2, min(rows_init, _headroom)))
                ws = sheet.add_worksheet(title=tab_name, rows=_create_rows, cols=len(header))
                ws.update(values=[header], range_name="A1")
                print(f"📝 Created {tab_name} tab ({_create_rows:,} rows × {len(header)} cols) with header.")
                return ws
            except Exception as e:
                push_alert(
                    f"Failed to create {tab_name}: {e}. PR-C7 persistent cache disabled this cycle.",
                    status="WARN", category="API_FAILURE", severity="WARN",
                    dedup_key=f"legevent_tab_create::{tab_name}",
                )
                return None
        except Exception as e:
            push_alert(
                f"Failed to open {tab_name}: {e}. PR-C7 persistent cache disabled this cycle.",
                status="WARN", category="API_FAILURE", severity="WARN",
                dedup_key=f"legevent_tab_open::{tab_name}",
            )
            return None

    return (_open_or_create(LEGEVENT_BILLS_TAB), _open_or_create(LEGEVENT_EVENTS_TAB))


# Per-cycle heal telemetry (cleared at the top of _load_legevent_cache). `sentinel` = stringified-null heals
# ("None"/"null"/"nan" → ""), the drift canary; `cells_seen` = the denominator. See _clean_legevent_cell.
#
# SCOPE (monitored assumption, Gemini review PR #211): the canary is evaluated over the LOAD path only, and
# that is complete for what it measures. A stringified-null SENTINEL can only originate from a PERSISTED cell
# that once held the literal string "None" (an old pre-heal cache row) — i.e. the load path. The fresh-API
# path receives JSON `null` → Python `None`, which `_clean_legevent_cell` collapses via its `v is None`
# branch WITHOUT counting a sentinel (that would be routine null-handling, not drift). So the fresh path
# cannot produce a stringified sentinel; there is nothing on it for the canary to miss. (If LIS ever literally
# sent the JSON string "None" on the fresh path — a near-impossible repr artifact — it would heal on persist
# and vanish as ""; that residual gap is accepted, not silently unknown.)
_LEGEVENT_HEAL = {"sentinel": 0, "cells_seen": 0}


def _clean_legevent_cell(v):
    """Normalize a nullable LIS structural field to a clean string.

    The LIS API returns JSON null (Python ``None``) for an absent ChamberCode /
    ReferenceType / ActorType / Status / EventCode. A naive ``str(None)`` yields
    the literal string ``"None"``. That sentinel is *truthy*, and the failure is
    silent and asymmetric:

      - Fresh-from-API events keep real ``None`` — the chamber filter's
        ``e.get("ChamberCode") or ""`` correctly collapses it to "" (None is
        falsy), so they route fine.
      - Cache-RELOADED events carry the persisted string ``"None"`` (truthy), so
        the same filter computes ``ev_chamber="NONE"`` and EXCLUDES the event
        as a non-matching chamber → ``_route_for_row`` finds no candidate →
        blank route. This silently starved every cache-loaded Governor event
        (ChamberCode null) of its route — the Section-9 governor-blank bug.
        See assumptions_audit #66.

    Collapsing ``None`` and the stringified null sentinels to "" makes
    cache-loaded and fresh-API events route IDENTICALLY. Never apply to
    Description (free text may legitimately contain the word "None"); VoteTally
    is guarded separately on persist (list/dict coercion).

    Telemetry (2026-07-10): the STRINGIFIED-sentinel heal ("None"/"null"/"nan" → "") is counted in
    ``_LEGEVENT_HEAL``. A real ``None`` → "" is routine null-handling (governor events legitimately null
    ChamberCode on every cycle) and is NOT the anomaly, so it is not counted — only ``cells_seen`` is, as the
    denominator (Standard #7). The stringified sentinel should be near-ZERO in steady state: fresh API sends
    real null, persist writes "". A non-zero, rising count is a canary — an upstream schema change that began
    stringifying nulls, or a bulk load of pre-heal cache rows. Surfaced by ``_load_legevent_cache``.
    """
    _LEGEVENT_HEAL["cells_seen"] += 1
    if v is None:
        return ""
    s = str(v).strip()
    if s.lower() in ("none", "null", "nan"):
        _LEGEVENT_HEAL["sentinel"] += 1
        return ""
    return s


def _load_legevent_cache(bills_ws, events_ws, push_alert, active_session=None):
    # PR-C7.1s (stress-test fix): the cache is keyed by (bill, session) and is
    # re-persisted in full each cycle. Without pruning, a NEW session (2027)
    # would load the prior session's ~65k events AND hydrate its own ~65k →
    # ~130k rows > the LEGEVENT_EVENTS_TAB cap → silent truncation (the #62 bug,
    # recurring annually). Loading ONLY the active session drops stale-session
    # rows so the next persist clears them (the tab self-prunes on session
    # rollover). active_session=None keeps every session (back-compat / tests).
    """Load cross-cycle cache from sheet into in-memory dicts.

    Returns (bills_meta, events_cache):
      bills_meta:    {(bill, session_5d): {LastHistoryHash, FetchedAtUTC,
                                            LatestEventType, LatestEventDate,
                                            IsTerminal}}
      events_cache:  {(bill, session_5d): [event_dict, ...]} — same shape
                     `_resolve_via_legislation_event_api` expects.

    Cache load failure on either tab returns ({}, {}) and emits a
    categorized alert. Worker proceeds with empty cache (cold-start).
    """
    bills_meta: dict = {}
    events_cache: dict = {}
    _LEGEVENT_HEAL["sentinel"] = 0   # per-cycle: reset before this cycle's load-path heals are tallied
    _LEGEVENT_HEAL["cells_seen"] = 0
    if bills_ws is None or events_ws is None:
        return bills_meta, events_cache

    # PR-C6.3.1 lesson: get_all_records() rejects worksheets with duplicate
    # empty header cells. Use get_all_values() + manual indexing.
    try:
        bills_values = bills_ws.get_all_values()
    except Exception as e:
        push_alert(
            f"Failed to read {LEGEVENT_BILLS_TAB}: {e}. Treating cache as empty (cold-start).",
            status="WARN", category="API_FAILURE", severity="WARN",
            dedup_key="legevent_bills_read_fail",
        )
        return bills_meta, events_cache

    if len(bills_values) > 1:
        bh = bills_values[0]
        try:
            bi = {col: bh.index(col) for col in LEGEVENT_BILLS_HEADER}
        except ValueError:
            push_alert(
                f"{LEGEVENT_BILLS_TAB} header missing required cols. Got {bh!r}; "
                f"expected {LEGEVENT_BILLS_HEADER!r}. Treating cache as empty.",
                status="WARN", category="DATA_ANOMALY", severity="WARN",
                dedup_key="legevent_bills_header",
            )
            return {}, {}
        for row in bills_values[1:]:
            row_len = len(row)
            bill = (row[bi["Bill"]] if bi["Bill"] < row_len else "").strip()
            session = (row[bi["Session"]] if bi["Session"] < row_len else "").strip()
            if not bill or not session:
                continue
            if active_session and session != active_session:
                continue  # PR-C7.1s: drop stale-session rows (tab self-prunes)
            bills_meta[(bill, session)] = {
                "LastHistoryHash": row[bi["LastHistoryHash"]] if bi["LastHistoryHash"] < row_len else "",
                "FetchedAtUTC":    row[bi["FetchedAtUTC"]] if bi["FetchedAtUTC"] < row_len else "",
                "LatestEventType": row[bi["LatestEventType"]] if bi["LatestEventType"] < row_len else "",
                "LatestEventDate": row[bi["LatestEventDate"]] if bi["LatestEventDate"] < row_len else "",
                "IsTerminal":      (row[bi["IsTerminal"]] if bi["IsTerminal"] < row_len else "").upper() == "TRUE",
            }

    try:
        events_values = events_ws.get_all_values()
    except Exception as e:
        push_alert(
            f"Failed to read {LEGEVENT_EVENTS_TAB}: {e}. Treating events cache as empty.",
            status="WARN", category="API_FAILURE", severity="WARN",
            dedup_key="legevent_events_read_fail",
        )
        return bills_meta, events_cache

    if len(events_values) > 1:
        eh = events_values[0]
        # Strict check only the ORIGINAL required columns. EventCode
        # (PR-C7.0.6) is optional on read — old persisted rows predate it.
        try:
            ei = {col: eh.index(col) for col in LEGEVENT_EVENTS_REQUIRED_COLS}
        except ValueError:
            push_alert(
                f"{LEGEVENT_EVENTS_TAB} header missing required cols. Got {eh!r}; "
                f"expected at least {LEGEVENT_EVENTS_REQUIRED_COLS!r}. Treating events cache as empty.",
                status="WARN", category="DATA_ANOMALY", severity="WARN",
                dedup_key="legevent_events_header",
            )
            return bills_meta, {}
        # Optional columns: index, or -1 if the persisted tab predates them.
        # EventCode (PR-C7.0.6) + the PR-C7.1b-1 structural fields are all
        # optional on read — old rows default to "" until the next persist
        # backfills them (same one-cycle-transition safety as EventCode).
        def _opt(col):
            return eh.index(col) if col in eh else -1
        ei_eventcode = _opt("EventCode")
        ei_reftype = _opt("ReferenceType")
        ei_votetally = _opt("VoteTally")
        ei_actortype = _opt("ActorType")
        ei_status = _opt("Status")
        ei_committee = _opt("CommitteeName")

        def _cell(row, row_len, idx):
            return row[idx] if 0 <= idx < row_len else ""
        for row in events_values[1:]:
            row_len = len(row)
            bill = (row[ei["Bill"]] if ei["Bill"] < row_len else "").strip()
            session = (row[ei["Session"]] if ei["Session"] < row_len else "").strip()
            if not bill or not session:
                continue
            if active_session and session != active_session:
                continue  # PR-C7.1s: drop stale-session events (tab self-prunes)
            # Normalize nullable structural fields: a persisted literal "None"
            # (from a prior str(None) on a null API field) is truthy and would
            # silently mis-route cache-loaded events — see _clean_legevent_cell
            # / assumptions_audit #66. Description/EventID/EventDate are NOT
            # normalized (free text / IDs / timestamps never carry null
            # sentinels we must collapse).
            events_cache.setdefault((bill, session), []).append({
                "EventID":     row[ei["EventID"]] if ei["EventID"] < row_len else "",
                "EventDate":   row[ei["EventDate"]] if ei["EventDate"] < row_len else "",
                "EventCode":   _clean_legevent_cell(_cell(row, row_len, ei_eventcode)),
                "ChamberCode": _clean_legevent_cell(row[ei["ChamberCode"]] if ei["ChamberCode"] < row_len else ""),
                "Description": row[ei["Description"]] if ei["Description"] < row_len else "",
                "ReferenceType": _clean_legevent_cell(_cell(row, row_len, ei_reftype)),
                "VoteTally":     _cell(row, row_len, ei_votetally),
                "ActorType":     _clean_legevent_cell(_cell(row, row_len, ei_actortype)),
                "Status":        _clean_legevent_cell(_cell(row, row_len, ei_status)),
                # PR-C7.1p: "?" when the column predates this field (pre-column
                # cache row) so the structural recovery treats it as UNKNOWN and
                # won't mis-time a committee report as a floor action; a real ""
                # (floor) only comes from a row written WITH the column.
                # Gemini fold-in (PR #82 CRITICAL): gate on the index being in
                # THIS ROW's bounds (0 <= ei < row_len), not just present in the
                # header (ei >= 0). A legacy short row in a mixed-width tab has
                # the header column but no cell — it must read "?" (unknown), not
                # "" (which the helper returns for an out-of-range index and which
                # the recovery would treat as a real floor action).
                "CommitteeName": (_clean_legevent_cell(row[ei_committee]) if (0 <= ei_committee < row_len) else "?"),
            })

    # Surface the silent heal (scalability_audit latent debt): a stringified-null flood means either an
    # upstream schema change or a bulk migration of pre-heal cache rows — either way a human should see it.
    # Near-zero is healthy; the denominator (cells_seen) keeps it honest (Standard #7). Threshold is a small
    # absolute floor AND a 1% share so a handful of legacy rows during a one-time migration doesn't cry wolf,
    # but a systematic flood does. INFO, not WARN: it's an observability signal, not a data-integrity break.
    _healed, _seen = _LEGEVENT_HEAL["sentinel"], _LEGEVENT_HEAL["cells_seen"]
    if _healed >= 100 and _seen and _healed >= 0.01 * _seen:
        push_alert(
            f"_clean_legevent_cell healed {_healed} stringified-null cells "
            f"({_healed / _seen:.1%} of {_seen} structural cells loaded). Expected ~0 in steady state — "
            f"check for an upstream LIS schema change or a large pre-heal cache still migrating.",
            status="INFO", category="DATA_ANOMALY", severity="INFO",
            dedup_key="legevent_sentinel_heal_flood",
        )

    return bills_meta, events_cache


def _build_legevent_refresh_queue(
    candidate_bills, current_hashes, bills_meta, session_5d,
    now_utc, fetch_cap, ttl_seconds, events_cache=None,
):
    """Build the refresh queue with explicit Tier A → B → C priority.

    Owner mandate: Tier A (uncached bills, no cache row exists yet) MUST
    drain before Tier B (hash-changed) and Tier C (TTL-expired). An
    organic blend would risk starving uncached bills during cold-start
    while TTL-expirations consume the budget.

    PR-C7.1h: "uncached" means **no cached EVENTS**, not merely "no
    bills_meta row." A bill that was truncated out of `LegEvent_Events`
    (the PR-C7.1e cap bug) keeps its `bills_meta` row — `FetchedAtUTC` is
    set — but has ZERO cached events. The old `cached is None` test
    classified it as Tier B/C and, because it has metadata, it would even
    be skipped as "fresh." Meanwhile the already-cached early-alphabet
    bills perpetually TTL-expire and re-qualify, so the 500/cycle budget
    re-fetched the SAME ~1,063 bills every cron cycle and the truncation
    victims were STARVED forever (observed: cache pinned at exactly
    1,063/3,645 bills across many cycles; `tiers A/B/C=0/0/2645`). Gating
    Tier A on "no cached events" makes the truncation victims (and the
    genuine 2027 cold-start, and any future re-truncation) drain FIRST and
    self-heal via the ordinary cron — no Backfill Burst required.

    `events_cache` is the in-memory `(bill, session) -> [event,...]` map AS
    OF queue-build time (reloaded from the tab; the negative-cache `[]`
    seeding happens later, so absent/empty here == genuinely no events).

    Returns (queue, tier_counts) where:
      queue:        list of bills (capped at fetch_cap), drained in
                    Tier A → B → C order
      tier_counts:  dict for telemetry
    """
    from datetime import timezone

    events_cache = events_cache or {}
    tier_a: list = []  # uncached (no cached events)
    tier_b: list = []  # hash-changed
    tier_c: list = []  # TTL-expired
    skipped_terminal = 0  # retained as a telemetry slot (always 0 since terminal-skip removed 2026-07-10)
    skipped_fresh = 0
    schema_backfill = 0  # PR-C7.1v: bills re-queued to migrate a "?" structural column

    for bill in sorted(candidate_bills):  # sort for deterministic order
        cached = bills_meta.get((bill, session_5d))
        current_hash = current_hashes.get(bill, "")
        # PR-C7.1h: no metadata OR no cached events ⇒ Tier A (drains first).
        # `events_cache.get(...)` is None/[] for a truncation victim.
        has_events = bool(events_cache.get((bill, session_5d)))
        if cached is None or not has_events:
            tier_a.append(bill)
            continue
        # PR-C7.1v: schema-incomplete cache migration (assumptions_audit #75).
        # A bill whose cached events predate the CommitteeName column carry the
        # "?" sentinel; the structural time-recovery REFUSES "?" (it can't tell a
        # committee action from a floor one), so the row is stuck at
        # NO_SCHEDULE_MATCH FOREVER even though its meeting time exists (HB438's
        # report sibling is 8:00 AM; HB246's 4/22 convene is 12:00 PM; HB447's is
        # 10:00 AM). Such a bill is otherwise skipped (the case MEASURED here: 500
        # bills / 12,793 events) by the TTL "fresh" gate, because persist bumps
        # FetchedAtUTC without a re-fetch, so the "?" rows look perpetually fresh
        # and never re-qualify. Detect the incomplete column DIRECTLY and re-queue
        # ONCE, BEFORE the TTL skip, so it migrates regardless. Bounded (only "?" rows),
        # deterministic (one fetch each), self-clearing (a real API fetch writes
        # the value). The recovery was verified correct on fresh API data — the
        # ONLY gap was the unmigrated cache.
        if any(_e.get("CommitteeName", "?") == "?"
               for _e in (events_cache.get((bill, session_5d)) or [])):
            tier_b.append(bill)
            schema_backfill += 1
            continue
        # (terminal-skip removed 2026-07-10 — see _hydrate_legevent_cache's IsTerminal note; a bill that
        #  can't mutate is already caught by the hash-unchanged + TTL-fresh gates below, no text guess.)
        if cached.get("LastHistoryHash") != current_hash:
            tier_b.append(bill)
            continue
        # Hash unchanged AND non-terminal — check TTL
        fetched_at = cached.get("FetchedAtUTC", "")
        try:
            fa = datetime.fromisoformat(fetched_at.replace("Z", "+00:00"))
            if fa.tzinfo is None:
                fa = fa.replace(tzinfo=timezone.utc)
            age = (now_utc - fa).total_seconds()
        except (ValueError, AttributeError):
            age = float("inf")  # unparseable timestamp → treat as expired
        if age > ttl_seconds:
            tier_c.append(bill)
        else:
            skipped_fresh += 1

    full = tier_a + tier_b + tier_c
    queue = full[:fetch_cap]
    queued_overflow = max(0, len(full) - fetch_cap)

    return queue, {
        "tier_a": len(tier_a),
        "tier_b": len(tier_b),
        "tier_c": len(tier_c),
        "skipped_terminal": skipped_terminal,
        "skipped_fresh": skipped_fresh,
        "schema_backfill": schema_backfill,
        "queue_size": len(queue),
        "queued_overflow": queued_overflow,
    }


def _hydrate_legevent_cache(
    refresh_queue, http_session, session_5d, current_hashes,
    legislation_id_cache, legislation_event_cache, bills_meta,
    push_alert, now_utc,
):
    """Fetch each queued bill's LegEvent history and update both caches.

    Reuses _resolve_via_legislation_event_api's existing fetch + negative-
    cache logic by calling it with a synthetic action_date_str (any date —
    we only care about populating the per-bill events cache). The function
    is idempotent against `legislation_event_cache` membership: if the key
    is already present, it returns from cache without re-fetching.

    For each bill, after fetch:
      - Populate `legislation_event_cache[(bill, session)]` (already done
        by the resolver; we just observe the side-effect)
      - Update `bills_meta[(bill, session)]` with new metadata (hash,
        FetchedAtUTC, LatestEventType, LatestEventDate, IsTerminal)

    Returns int — number of fetches actually performed (may be < queue
    length if any bills hit cached-already short-circuit).
    """
    fetches = 0
    for bill in refresh_queue:
        cache_key = (bill, session_5d)
        # Force re-fetch for this cycle: drop any prior cache entry so the
        # resolver's "if cache_key in cache" short-circuit doesn't apply.
        # This is the cross-cycle refresh semantic.
        legislation_event_cache.pop(cache_key, None)

        # Use the resolver as the fetch primitive. We pass a sentinel date
        # ("0000-00-00") that will never match any event; the resolver
        # will populate the per-bill cache as a side effect even though
        # it returns None for the synthetic match.
        _resolve_via_legislation_event_api(
            http_session=http_session,
            bill_num=bill,
            action_date_str="0000-00-00",
            outcome_text="",  # empty token set → returns None defensively
            session_code_5d=session_5d,
            acting_chamber_code="",
            legislation_id_cache=legislation_id_cache,
            legislation_event_cache=legislation_event_cache,
            push_alert=push_alert,
        )
        fetches += 1

        # Update bills_meta from whatever events the cache now contains
        events = legislation_event_cache.get(cache_key) or []
        if events:
            # Latest event = max EventDate
            latest = max(events, key=lambda e: str(e.get("EventDate") or ""))
            latest_desc = str(latest.get("Description") or "")
            latest_date = str(latest.get("EventDate") or "")[:10]
        else:
            latest_desc = ""
            latest_date = ""

        bills_meta[cache_key] = {
            "LastHistoryHash": current_hashes.get(bill, ""),
            "FetchedAtUTC":    now_utc.isoformat().replace("+00:00", "Z"),
            "LatestEventType": latest_desc[:200],  # truncate against runaway descriptions
            "LatestEventDate": latest_date,
            # IsTerminal is retained in the persisted schema (dropping a stored column is a migration) but
            # is now ALWAYS False. The terminal-skip optimization was removed 2026-07-10: it was TEXT-based
            # (fail-unsafe — a mislabeled-terminal bill silently stops updating, a lobbyist accuracy loss),
            # its pattern list had stayed empty since PR-C7 so it never once fired, and the TTL-fresh +
            # hash-unchanged gates already skip steady-state bills. If a fetch-budget need ever appears,
            # rebuild it STRUCTURALLY (a terminal-EventCode set + a drift alert). See assumptions_audit #103.
            "IsTerminal":      False,
        }
    return fetches


def _persist_legevent_cache(
    bills_meta, events_cache, bills_ws, events_ws, push_alert,
):
    """Write the in-memory caches back to the sheet at end of cycle.

    Writes the FULL caches each time (not deltas) — simpler, idempotent,
    and avoids drift between memory and sheet.

    Gemini PR-C7 medium review: write-then-clear-trailing pattern instead
    of clear-then-write. Clear-then-write leaves the sheet temporarily
    empty during the chunked write; if the worker crashes or the network
    fails mid-way, the persistent cache is destroyed. Write-first means
    a mid-write failure leaves OLD data intact for rows beyond the
    in-flight chunk, which is recoverable (next cycle re-persists). The
    trailing clear at the end removes any old rows beyond the new
    dataset's tail (preventing stale data from masquerading as fresh).

    Failures emit categorized alerts but never raise into the caller.
    Next cycle re-hydrates whatever the sheet doesn't have.
    """
    if bills_ws is None or events_ws is None:
        return

    CHUNK_SIZE = 5000
    ROW_GROWTH_BUFFER = 5_000  # grow past the exact need so we don't resize every cycle

    def _ensure_row_capacity(ws, needed_rows, tab_name, dedup_key):
        """Grow the worksheet grid to hold `needed_rows` BEFORE writing.

        PR-C7.1e: `ws.update(range_name="A{N}")` raises "exceeds grid
        limits" when N > the worksheet's allocated row count — it does NOT
        auto-expand. The old code relied on a fixed 25,000-row allocation
        and silently truncated everything past it (the chunked write
        raised mid-loop, got caught, and later bills persisted nothing).
        This grows the grid on demand, guarded by the workbook 10M-cell
        cap. Returns the number of rows we can safely write: == needed_rows
        on success, or a smaller cap-limited count with a CRITICAL alert so
        truncation is NEVER silent (Standard #2 / #4).
        """
        current = ws.row_count
        if needed_rows <= current:
            return needed_rows
        # MINIMUM growth = just enough to fit the data; DESIRED adds a buffer
        # so we don't resize every cycle.
        min_add = needed_rows - current
        desired_add = min_add + ROW_GROWTH_BUFFER
        add = desired_add
        headroom_rows = _workbook_cell_headroom(ws.spreadsheet, ws.col_count)
        if headroom_rows is not None:
            # Gemini HIGH (PR #61): gate the CRITICAL alert + truncation on the
            # MINIMUM need, not the buffered target. A buffer that would push
            # past the ceiling is NOT data loss — only the data itself failing
            # to fit is. Alerting on the buffer is false operational noise.
            if min_add > headroom_rows:
                # The data genuinely doesn't fit under the cell ceiling.
                writable = current + headroom_rows
                push_alert(
                    f"{tab_name} needs {needed_rows:,} rows but the workbook cell "
                    f"budget only allows {writable:,} (ceiling "
                    f"{LEGEVENT_WORKBOOK_CELL_CEILING:,} cells). Persisting "
                    f"{writable:,}; {max(0, needed_rows - writable):,} rows dropped "
                    f"this cycle — cache routing will be INCOMPLETE. ACTION: prune "
                    f"Schedule_Witness (L3b audit) or trim LegEvent retention.",
                    status="ALERT", category="DATA_ANOMALY", severity="CRITICAL",
                    dedup_key=f"{dedup_key}_cell_budget",
                )
                if headroom_rows > 0:
                    try:
                        ws.add_rows(headroom_rows)
                    except Exception:
                        return current
                return writable
            # Data fits; cap the buffered growth to the available headroom
            # (no alert — nothing dropped, we just grow a little less).
            add = min(desired_add, headroom_rows)
        try:
            ws.add_rows(add)
            print(f"📈 Grew {tab_name} grid {current:,} → {current + add:,} rows "
                  f"(data needs {needed_rows:,}).")
        except Exception as e:
            push_alert(
                f"Failed to grow {tab_name} by {add:,} rows: {e}. Persist "
                f"truncates at {current:,} this cycle; next cycle retries.",
                status="WARN", category="API_FAILURE", severity="WARN",
                dedup_key=f"{dedup_key}_row_grow",
            )
            return current
        return needed_rows

    def _write_then_clear_trailing(ws, rows, tab_name, dedup_key):
        new_count = len(rows)
        if new_count == 0:
            return
        last_col_letter = chr(ord("A") + len(rows[0]) - 1)

        # PR-C7.1e: ensure the grid can hold every row BEFORE writing.
        # Without this the chunked write below raises "exceeds grid limits"
        # the moment a chunk crosses the allocated row count, truncating
        # the cache to whatever fit (the bug that blanked 71% of routes).
        writable = _ensure_row_capacity(ws, new_count, tab_name, dedup_key)
        if writable < new_count:
            # Budget-capped: write only what fits (alert already fired in
            # _ensure_row_capacity). Better a partial, visible cache than a
            # raw API crash that freezes the whole Sheet1 write.
            rows = rows[:writable]
            new_count = writable
            if new_count == 0:
                return

        # Step 1: write new rows row-by-row (chunked). Old rows beyond the
        # new range are untouched — so a mid-write failure leaves the
        # sheet with NEW data in rows 1..k and OLD data in rows k+1..N,
        # which is strictly better than the empty window of clear-first.
        try:
            for i in range(0, new_count, CHUNK_SIZE):
                chunk = rows[i:i + CHUNK_SIZE]
                ws.update(values=chunk, range_name=f"A{i + 1}")
        except Exception as e:
            push_alert(
                f"Failed to persist {tab_name} (write phase): {e}. "
                f"Sheet may have a mix of old + new data; next cycle re-persists.",
                status="WARN", category="API_FAILURE", severity="WARN",
                dedup_key=f"{dedup_key}_write",
            )
            return

        # Step 2: clear trailing rows that contained old data.
        # ws.row_count is the worksheet's allocated row count; anything
        # beyond new_count is stale. batch_clear is idempotent and
        # cheap — it just empties cells.
        try:
            allocated_rows = ws.row_count
            if allocated_rows > new_count:
                trailing_range = f"A{new_count + 1}:{last_col_letter}{allocated_rows}"
                ws.batch_clear([trailing_range])
        except Exception as e:
            push_alert(
                f"Failed to clear trailing rows of {tab_name}: {e}. "
                f"Sheet may contain stale rows beyond row {new_count}; "
                f"reader logic should ignore rows with empty Bill/Session.",
                status="INFO", category="API_FAILURE", severity="INFO",
                dedup_key=f"{dedup_key}_trailing_clear",
            )

    # Bills tab: header + one row per (bill, session)
    bills_rows = [LEGEVENT_BILLS_HEADER]
    for (bill, session), meta in sorted(bills_meta.items()):
        bills_rows.append([
            bill, session,
            str(meta.get("LastHistoryHash", "")),
            str(meta.get("FetchedAtUTC", "")),
            str(meta.get("LatestEventType", "")),
            str(meta.get("LatestEventDate", "")),
            "TRUE" if meta.get("IsTerminal") else "FALSE",
        ])
    _write_then_clear_trailing(
        bills_ws, bills_rows, LEGEVENT_BILLS_TAB, "legevent_bills_persist_fail",
    )

    # Events tab: header + one row per event.
    # Column order MUST match LEGEVENT_EVENTS_HEADER. New columns are
    # APPENDED (EventCode then the PR-C7.1b-1 structural fields) so a
    # partial-write mix of old-narrower and new-wider rows stays readable
    # (assumptions_audit #56 / Codex P2):
    #   Bill, Session, EventID, EventDate, ChamberCode, Description,
    #   EventCode, ReferenceType, VoteTally, ActorType, Status
    # Event dicts arrive in TWO shapes:
    #   - fresh from hydration = raw LIS API events → key "LegislationEventID"
    #     (numeric); structural fields present as-is
    #   - reloaded from the persisted tab → key "EventID"; structural fields
    #     reconstructed by _load_legevent_cache (default "" on old rows)
    # Read the ID from whichever key is present (closes open_anti_patterns
    # #9). VoteTally may be a non-string (list/dict) from the raw API —
    # coerce defensively and cap length.
    events_rows = [LEGEVENT_EVENTS_HEADER]
    for (bill, session), events in sorted(events_cache.items()):
        for e in events:
            _vt = e.get("VoteTally")
            _vt_str = "" if _vt in (None, "", [], {}) else str(_vt)
            # Nullable structural fields go through _clean_legevent_cell so a
            # JSON-null API value persists as "" (not the truthy string "None"
            # that str(None) would yield) — assumptions_audit #66. EventDate is
            # cleaned too (a "None" timestamp would defeat _has_real_time's
            # 'T'-presence check messily). Description is left raw.
            events_rows.append([
                bill, session,
                str(e.get("LegislationEventID") or e.get("EventID") or ""),
                _clean_legevent_cell(e.get("EventDate")),
                _clean_legevent_cell(e.get("ChamberCode")),
                str(e.get("Description", ""))[:1000],  # cap per-cell length
                _clean_legevent_cell(e.get("EventCode")),
                _clean_legevent_cell(e.get("ReferenceType")),
                _vt_str[:200],
                _clean_legevent_cell(e.get("ActorType")),
                _clean_legevent_cell(e.get("Status")),
                # PR-C7.1p: CommitteeName. A fresh API event has the key (a name,
                # or None for a floor action → "" after cleaning). An event still
                # in the pre-column cache lacks the key → the "?" default
                # persists "unknown" so the recovery won't mis-time it.
                _clean_legevent_cell(e.get("CommitteeName", "?")),
            ])
    _write_then_clear_trailing(
        events_ws, events_rows, LEGEVENT_EVENTS_TAB, "legevent_events_persist_fail",
    )


# === END PR-C7 helper block ================================================


# ── LIS-safety guardrail #4: hard request ceiling (runaway guard) ──
# A counting HTTP adapter (_CountingHTTPAdapter) tallies every request the shared session
# makes — in send(), before urllib3's retry loop; if a SINGLE cycle ever exceeds
# LIS_REQUEST_CAP we ABORT rather than keep hammering LIS. The cap sits far
# above the worst HEALTHY cycle (even a cold-cache LegEvent hydration is a few thousand
# requests, and the Backfill Burst batches per process), so it trips only on a genuine
# runaway (e.g. an infinite loop), never on normal operation (Pre-Push Audit #14
# calibration). Scope note: gspread/Sheets use their own session (not counted); blob fetches
# via safe_fetch_csv are bare-requests + bounded (attempts<=3). See docs/knowledge/lis_api_safety.md.
try:
    LIS_REQUEST_CAP = max(0, int(os.environ.get("LIS_REQUEST_CAP", "15000")))  # 0 disables
except (ValueError, TypeError):
    LIS_REQUEST_CAP = 15000  # malformed env var must never crash the worker (Gemini #155/#156)
lis_request_count = {"n": 0}
_lis_count_lock = threading.Lock()  # the increment is read-modify-write (not atomic) — guard it so a
                                    # future concurrent use of the session can't lose counts (Gemini #156)

class LisRequestCapExceeded(BaseException):
    """A single cycle exceeded LIS_REQUEST_CAP. Inherits BaseException so it bypasses the
    worker's `except Exception` blocks and aborts cleanly to __main__ (never locally swallowed)."""

class _CountingHTTPAdapter(HTTPAdapter):
    """Counts every LOGICAL upstream request in send() — BEFORE urllib3's internal retry loop —
    so a call that exhausts its retries and RAISES is still counted (Codex #156 P1: a Requests
    `response` hook fires only on a returned response, so a 429/5xx loop that exhausts retries
    would count zero and the cap could never trip). One increment per logical request; aborts
    the cycle the moment the per-cycle cap is passed (without making the over-cap request)."""
    def send(self, request, *args, **kwargs):  # *args: full LSP compatibility with HTTPAdapter.send
        with _lis_count_lock:
            lis_request_count["n"] += 1
            _n = lis_request_count["n"]
        if LIS_REQUEST_CAP and _n > LIS_REQUEST_CAP:
            raise LisRequestCapExceeded(
                f"{_n} session requests in one cycle exceeds the cap of "
                f"{LIS_REQUEST_CAP} — aborting to protect the LIS API (likely a runaway loop).")
        return super().send(request, *args, **kwargs)

def get_armored_session():
    session = requests.Session()
    session.headers.update({'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0 Safari/537.36'})
    retries = Retry(total=4, backoff_factor=2, status_forcelist=[429, 500, 502, 503, 504])
    adapter = _CountingHTTPAdapter(max_retries=retries)  # guardrail #4: count (in send) + cap
    session.mount('http://', adapter)
    session.mount('https://', adapter)
    return session

# The last session choice (lis_session.choose_session), read by callers for their alerts: the return shape of
# get_active_session_info stays (data, online, auth_failed) because bill_tracker unpacks it too.
LAST_SESSION_CHOICE = {}


def read_sheet_session_floor():
    """The session the live Sheet1 already holds (Sheet1!V1), or "" when it cannot be read. Used as the floor
    the session choice may not move below (audit #163). Its own lightweight client, like the X1 halt path,
    because this runs before the worker's main sheet handle opens. A failed read returns "" and SAYS so; the
    rollover block's backstop (lis_session.is_backwards) still refuses a backwards switch on that cycle."""
    creds = os.environ.get("GCP_CREDENTIALS")
    if not creds:
        print("⚠️ Session floor: no GCP_CREDENTIALS, so Sheet1!V1 was not read; session choice runs without a floor.")
        return ""
    try:
        gc = sheets_retry.authorize(Credentials.from_service_account_info(
            json.loads(creds), scopes=["https://www.googleapis.com/auth/spreadsheets"]))
        return (gc.open_by_key(SPREADSHEET_ID).worksheet("Sheet1").acell(SHEET_SESSION_CELL).value or "").strip()
    except _tick_gate_io_errors() + (ValueError,) as _floor_err:   # Sheets/network/auth, or a malformed key JSON
        # (anything else is a bug and fails loudly — Gemini #284, case law #105)
        print(f"⚠️ Session floor: could not read Sheet1!{SHEET_SESSION_CELL} ({type(_floor_err).__name__}: "
              f"{_floor_err}); session choice runs without a floor this cycle (rollover backstop still applies).")
        return ""


def session_has_bills(http_session, code):
    """Does LIS list a bill in session `code`? True / False (an empty list, or LIS's own "no such session"), None = no clear
    answer. Asked only when the choice would leave the published session, so a quiet day makes no extra request."""
    try:
        res = http_session.get(_SESSION_PROBE_URL, headers=HEADERS, params={"sessionCode": code}, timeout=15)
        body = res.json()
    except (requests.exceptions.RequestException, ValueError) as e:
        print(f"⚠️ [API_FAILURE] session {code}: LIS's bill list could not be read ({type(e).__name__}: {e})")
        return None
    if res.status_code == 400 and isinstance(body, dict) and body.get("ResourceNotFound"):
        return False                      # measured 2026-12-28 on a session that does not exist yet (20281)
    if res.status_code != 200:
        print(f"⚠️ [API_FAILURE] session {code}: LIS's bill list answered HTTP {res.status_code}")
        return None
    bills = body.get("Legislations") if isinstance(body, dict) else body
    return len(bills) > 0 if isinstance(bills, list) else None


def session_problems(choice):
    """What LIS says about sessions that we did not follow and that a person must see: [(category, words)]. Pure. "No bills yet" is
    LIS's own answer and stays apart (`waiting`): session_gate.verdict fails it from the day after the session convenes."""
    out = []
    if choice["too_early"]:
        out.append(("DATA_ANOMALY", f"LIS flags session(s) that cannot have begun yet: {', '.join(choice['too_early'])}"))
    if choice["unread"]:
        out.append(("API_FAILURE", choice["unread"]))
    if choice["also_open"]:
        out.append(("DATA_ANOMALY", f"LIS also has session(s) {', '.join(choice['also_open'])} open; the site shows one session at a time and "
                                    f"keeps the regular one until its bills are finished ({choice['regular_ends']}), so any bills there are not shown"))
    return out


def follow_session(http_session, sessions, floor_code, now):
    """choose_session, plus the proof a NEW session needs before anything is replaced: it holds a bill. Without that proof the
    published session goes on being read, so the site keeps updating while LIS is early, wrong or silent (#24)."""
    without: list = []
    empty: list = []
    unread: list = []
    while True:
        choice = choose_session(sessions, floor_code=floor_code, current_year=now.year, today=now.date(), without=without)
        code = lis_session_code(choice["session"]) if choice["session"] else ""
        if choice["too_early"] and not without:
            print(f"⚠️ [DATA_ANOMALY] LIS flags session(s) that cannot have begun yet: {', '.join(choice['too_early'])}; not followed")
        choice["waiting"], choice["unread"] = "; ".join(empty), "; ".join(unread)
        if not (floor_code and code) or code == lis_session_code({"SessionCode": floor_code}) or choice["held_back_from"]:
            return choice
        found = session_has_bills(http_session, code)
        if found:
            return choice
        said = f"LIS points to session {code}, which " + ("lists no bills yet" if found is False else "could not be checked")
        print(f"⚠️ [{'TIMING_LAG' if found is False else 'API_FAILURE'}] {said}; still reading {floor_code}")
        without.append(code)
        (empty if found is False else unread).append(said)


def get_active_session_info(http_session, floor_code=None):
    """`floor_code`: the session the live sheet holds; the choice never moves below it. None = read it from
    Sheet1!V1 here (both the calendar worker and bill_tracker call this, and both write the same workbook)."""
    print("📡 Pinging Master API for Session Intelligence...")
    LAST_SESSION_CHOICE.clear()
    # auth_failed distinguishes a 401/403 (the WebAPIKey was rotated/revoked — a
    # PERMANENT failure needing a human to update the key) from a transient outage
    # (recovers next cycle). The caller raises a distinct CRITICAL on the former so a
    # key rotation can't hide inside the every-cycle "OFFLINE" noise.
    auth_failed = False
    try:
        res = http_session.get("https://lis.virginia.gov/Session/api/GetSessionListAsync", headers=HEADERS, timeout=10)
        auth_failed = res.status_code in (401, 403)
        if res.status_code == 200:
            raw_json = res.json()
            sessions = raw_json.get('Sessions', []) if isinstance(raw_json, dict) else raw_json
            if not isinstance(sessions, list) or len(sessions) == 0: return None, False, auth_failed

            tz = pytz.timezone('America/New_York')
            now = datetime.now(tz).replace(tzinfo=None)

            def extract_dates(session_obj):
                # Window DERIVED from the Session API (Standard #5), made robust to
                # the flaky-subset SessionEvents bug (#75): the old `min(events)`
                # jumped to late March when the API returned a PARTIAL event list,
                # silently shrinking the window and dropping crossover week. Anchor
                # the START instead to the STABLE `SessionYear` field — Nov 1 of the
                # year BEFORE the session (before prefiling begins). END = the latest published session event (Adjournment/
                # Reconvene); the caller extends it to >= today for a live session.
                # This captures everything the old min/max did (and is a superset,
                # so it can never silently shrink) with NO hardcoded year.
                try:
                    syear = int(session_obj.get('SessionYear'))
                except (TypeError, ValueError):
                    syear = now.year
                start = datetime(syear - 1, 11, 1)
                ev = []
                # `or []` — a JSON "SessionEvents": null would make .get(...,[])
                # return None and the loop raise TypeError (Gemini #109).
                for e in (session_obj.get('SessionEvents') or []):
                    d = e.get('ActualDate') or e.get('ProjectedDate')
                    if not d:
                        continue
                    try:
                        dt = pd.to_datetime(d)
                    except (ValueError, TypeError):
                        print(f"⚠️ Session date parsing failed for: {d}")
                        continue
                    if pd.isna(dt):   # pd.to_datetime returns NaT (not raise) on some bad input; guard BEFORE .replace (Gemini #109)
                        continue
                    ev.append(dt.replace(tzinfo=None))
                end = max(ev) if ev else datetime(syear, 7, 1)
                # Plausibility: end after start and within ~2y (malformed feed guard).
                if not (start < end < start + timedelta(days=730)):
                    print(f"⚠️ Implausible session window {start}..{end}; using year-anchored fallback.")
                    end = datetime(syear, 7, 1)
                return start, end, sitting_window(session_obj.get('SessionYear'), session_obj.get('SessionType'),
                                                  [d.date() for d in ev])

            # Deterministic choice (audit #163): the NEWEST flagged session, never below the sheet's session.
            # The old "first flagged row in list order" switched 20261 → 20251 → 20261 on 2026-12-09/11.
            if floor_code is None:
                floor_code = read_sheet_session_floor()
            choice = follow_session(http_session, sessions, floor_code, now)
            LAST_SESSION_CHOICE.update(choice, floor=floor_code or "")
            print(f"📡 Session choice: {choice['reason']} (LIS flags: {', '.join(choice['flagged']) or 'none'}; "
                  f"sheet holds: {floor_code or 'unknown'}"
                  + (f"; {choice['skipped']} row(s) without a usable SessionCode skipped" if choice['skipped'] else "")
                  + ")")
            s = choice["session"]
            if s is not None:
                start, end, (convenes, last_day) = extract_dates(s)
                return {"code": lis_session_code(s), "start": start, "end": end + timedelta(days=14),
                        "is_active": bool(s.get('IsActive')), "convenes": convenes, "last_day": last_day,
                        "held_back_from": choice["held_back_from"], "waiting": choice["waiting"],
                        "problems": session_problems(choice)}, True, False
            if choice["held_back_from"]:
                # LIS points only at an OLDER session and the sheet's own session is not listed: no session we
                # may follow. Report it as "online but underivable" — the caller's CRITICAL names the reason.
                return None, True, False
    except Exception as e:
        print(f"⚠️ Session API parsing failed: {e}")
    return None, False, auth_failed

# ── LIS-safety guardrail #1: conditional blob fetch (don't re-download unchanged blobs) ──
# Azure honors If-None-Match → 304 (verified 2026-06-17: the 4.7 MB HISTORY.CSV returns 304
# with a zero-byte body when the ETag matches). We persist each blob's bytes + ETag across
# runs in `.lis_blob_cache/` (restored by the GitHub Actions cache) and send If-None-Match.
# A 304 means Azure GUARANTEES byte-identity, so reusing the cached copy is exactly correct —
# pure upstream-load reduction, zero accuracy change. ANY uncertainty (cache disabled/missing,
# length mismatch, unreadable, marker-check fail) falls back to a full unconditional GET. See
# docs/knowledge/lis_api_safety.md.
_BLOB_CACHE_DIR = os.environ.get("LIS_BLOB_CACHE_DIR", ".lis_blob_cache")
_BLOB_CACHE_ENABLED = os.environ.get("LIS_BLOB_CACHE", "1") == "1"  # kill switch: LIS_BLOB_CACHE=0
blob_cache_stats = {"reuse_304": 0, "download_200": 0}
# Source-feed freshness: the blob's server-declared Last-Modified per URL. The bill data is
# bulk re-derived from HISTORY.CSV every cycle, so a SINGLE bill can never be "stale" vs LIS
# (we ARE LIS's last-action by construction) — the real blind spot is the SOURCE BLOB itself
# stalling: if LIS stops refreshing HISTORY.CSV, every bill goes stale together even while our
# cycle clock stays green. Azure returns Last-Modified on BOTH 200 and 304 (RFC 7232), so this
# is populated even on a cold-start cache hit. A side-channel dict (like blob_cache_stats), so
# it never leaks into the event schema / Schedule_Witness whitelist.
_blob_last_modified = {}

def _blob_cache_paths(url):
    key = hashlib.sha256(url.encode("utf-8")).hexdigest()[:24]
    return (os.path.join(_BLOB_CACHE_DIR, key + ".bin"),
            os.path.join(_BLOB_CACHE_DIR, key + ".json"))

def _read_blob_cache(url):
    """Return (etag, body_bytes) iff a COMPLETE, length-verified cache entry exists, else
    (None, None). A missing/partial/length-mismatched entry reads as no-cache (→ full GET)."""
    if not _BLOB_CACHE_ENABLED:
        return None, None
    try:
        bin_path, meta_path = _blob_cache_paths(url)
        if not (os.path.exists(bin_path) and os.path.exists(meta_path)):
            return None, None
        with open(meta_path, "r") as f:
            meta = json.load(f)
        if not isinstance(meta, dict):        # valid JSON but not an object (Gemini #153 r2) → miss
            return None, None
        etag = meta.get("etag")
        length = meta.get("length")
        if not etag or "stamp" not in meta:   # an entry saved before the file's own date was kept: one full download learns it
            return None, None
        with open(bin_path, "rb") as f:
            body = f.read()
        if length is not None and len(body) != int(length):  # integrity: bytes match recorded length
            return None, None
        return etag, body
    except Exception as e:
        print(f"⚠️ blob cache unreadable for {url} ({type(e).__name__}: {e}); downloading it in full")
        return None, None  # any cache fault → behave as a miss (fail-safe)

def _cached_stamp(url):
    """The file's own date, saved with its bytes. An unchanged answer (304) leaves the date out, so without this a file that stopped
    moving read "can't be judged", never "old": the one case the freshness check is for (audit #231). Same bytes, same date."""
    try:
        with open(_blob_cache_paths(url)[1], "r") as f:
            return json.load(f).get("stamp")
    except (OSError, ValueError, AttributeError) as e:
        print(f"⚠️ [DATA_ANOMALY] no saved date for {url} ({type(e).__name__}); its freshness reads as unknown this run")
        return None

def _write_blob_cache(url, etag, body, stamp=None):
    """Persist bytes + ETag. Bytes first (temp+fsync+rename), meta LAST, so a present meta
    implies complete bytes. Best-effort: a write failure never breaks the fetch."""
    if not (_BLOB_CACHE_ENABLED and etag):
        return
    bin_path, meta_path = _blob_cache_paths(url)   # computed OUTSIDE the try so the except can
    bin_tmp, meta_tmp = bin_path + ".tmp", meta_path + ".tmp"   # always clean up its temp files
    try:
        os.makedirs(_BLOB_CACHE_DIR, exist_ok=True)
        with open(bin_tmp, "wb") as f:
            f.write(body)
            f.flush()
            os.fsync(f.fileno())
        # Remove the OLD meta before swapping in the new bytes (Gemini #153 r3): if the meta
        # write then fails, we're left with new bytes + NO meta = a clean miss, never new bytes
        # paired with a stale ETag. _read also length-checks, but this removes the window entirely.
        try:
            os.remove(meta_path)
        except FileNotFoundError:
            pass
        os.replace(bin_tmp, bin_path)
        with open(meta_tmp, "w") as f:         # meta write is atomic too (Gemini #153): a partial
            json.dump({"etag": etag, "length": len(body), "stamp": stamp}, f)   # meta reads as a miss anyway, but
            f.flush()                          # temp+replace avoids leaving a corrupt meta on disk
            os.fsync(f.fileno())
        os.replace(meta_tmp, meta_path)
    except Exception as _e:
        print(f"⚠️ blob cache write skipped for {url}: {_e}")
        for _t in (bin_tmp, meta_tmp):         # remove orphaned temp files on failure (Gemini #153 r2)
            try:
                if os.path.exists(_t):
                    os.remove(_t)
            except Exception:
                pass

def safe_fetch_csv(url, attempts=3, markers=(b'BillNumber', b'HistoryDate', b'Committee')):
    """Fetch a LIS blob CSV (HISTORY.CSV / DOCKET.CSV) with completeness guards.

    Reliability fix (assumptions_audit #68): the previous version did a single
    bare `requests.get(timeout=10)` and `pd.read_csv` of whatever bytes came
    back. A TRUNCATED download (multi-MB HISTORY.CSV cut off mid-stream — likely
    on the old 10s timeout) still parses cleanly as a SILENTLY-PARTIAL
    DataFrame; the worker then wrote a partial Sheet1 (the 2026-06-03 incident:
    HISTORY came back with only the recent tail → the calendar lost the entire
    crossover week, and `df_past.empty` was False so no alert fired). Same
    failure class as the #62 cache truncation: partial data that looks valid.

    Guards now:
      1. Retry up to `attempts` times (the bare get had none).
      2. timeout 60s (was 10) — HISTORY.CSV is several MB.
      3. COMPLETENESS: reject when the received body is shorter than the
         server-declared Content-Length, and retry. A complete body is required
         before we trust the parse. On exhaustion return an EMPTY frame, which
         the caller treats as a hard fetch failure (CRITICAL alert + the
         Sheet1-write is gated so last-known-good is preserved, not collapsed).

    LIS-safety guardrail #1 (2026-06-17): sends If-None-Match with the cached ETag; on
    304 Azure GUARANTEES byte-identity, so we reuse the cached bytes and skip the multi-MB
    transfer. The reused bytes still pass the SAME completeness/marker checks as a fresh
    download, so a corrupt/stale cache can never yield bad data — any failure drops the cache
    and falls back to a full unconditional GET. The parsed DataFrame is identical to a fresh
    download; this only cuts upstream bytes, never accuracy. See lis_api_safety.md.
    """
    last_err = None
    cached_etag, cached_body = _read_blob_cache(url)
    for attempt in range(1, attempts + 1):
        from_cache = False                     # reset per attempt so the except below reflects THIS try
        try:
            res = requests.get(url, timeout=60,
                               headers={"If-None-Match": cached_etag} if cached_etag else {})
            # Source-feed freshness: hold the server's Last-Modified as a LOCAL for now (200 OR 304 —
            # a 304 still carries it per RFC 7232). It is committed to _blob_last_modified ONLY after the
            # body passes the completeness + CSV-marker checks below, so a non-CSV / error 200 that
            # happens to carry the header can never publish a false-fresh blob age (CodeRabbit #181).
            _lm = res.headers.get("Last-Modified")
            if res.status_code == 304 and cached_body is not None:
                body, from_cache = cached_body, True
                _lm = _lm or _cached_stamp(url)
            elif res.status_code == 200:
                body, from_cache = res.content, False
                # Completeness check: a short body == truncated download.
                declared = res.headers.get("Content-Length")
                if declared is not None:
                    try:
                        declared_n = int(declared)
                        if len(body) < declared_n:
                            last_err = f"truncated body {len(body)}/{declared_n} bytes"
                            print(f"⚠️ CSV truncated for {url}: {last_err} (attempt {attempt}/{attempts})")
                            continue
                    except (ValueError, TypeError):
                        pass  # unparseable header — fall through to content checks
            else:
                # 304 with no usable cache (we only send If-None-Match when we HAVE the bytes,
                # so this is a corrupt-cache edge) or any non-200: drop the cache and retry
                # UNCONDITIONALLY — fail-safe is always a full download.
                cached_etag, cached_body = None, None
                last_err = f"HTTP {res.status_code}"
                continue
            # Marker check applies to BOTH fresh AND reused bytes — a junk cache falls back.
            # `markers` is per-schema: the default fits HISTORY/DOCKET/BILLS; Sponsors.csv / Summaries.csv use
            # UPPER_SNAKE headers (BILL_NUMBER, SUM_BILNO) and pass their own, or a valid 200 reads as "not a
            # CSV" and returns empty every cycle (Codex #239/#240).
            if not any(m in body for m in markers):
                if from_cache:
                    cached_etag, cached_body = None, None  # cached body is junk → unconditional retry
                    last_err = "cached body failed CSV marker check"
                    continue
                # 200 but not a recognizable CSV (e.g., an error page) — empty.
                return pd.DataFrame()
            # Body is now a VALIDATED CSV (passed completeness + marker). Safe to commit the freshness
            # reading; a failed/non-CSV response returned empty above without ever reaching here, so it
            # can't publish a false-fresh blob age (CodeRabbit #181).
            if _lm:
                _blob_last_modified[url] = _lm
            # dtype=str + keep_default_na=False: zero-trust against pandas type-inference (the #1
            # refid fragility — see normalize_refid). Float-inferring a numeric refid column drops
            # LEADING ZEROS and appends ".0", which would truncate a len>=7 vote-id to len<=6 and
            # route it as a document instead of surfacing it (a hidden meeting — Gemini #115).
            # keep_default_na=False makes empty cells "" (not float NaN), so no "nan"-string can
            # leak into a downstream string op (Gemini #115 round 4). HISTORY/DOCKET are all
            # identifier/text/date columns (no arithmetic; every isna/notna in the worker is on
            # PARSED values — to_datetime("")==NaT just like NaN — never a raw column), so all-string
            # is safe and correct. Verified zero regression: identical RefidClass over 65,367 rows.
            df = pd.read_csv(io.StringIO(body.decode('iso-8859-1')), dtype=str, keep_default_na=False)
            if from_cache:
                blob_cache_stats["reuse_304"] += 1
                print(f"♻️  blob cache HIT — 304, reused {len(body)//1024} KB (no re-download): {url}")
            else:
                blob_cache_stats["download_200"] += 1
                _write_blob_cache(url, res.headers.get("ETag"), body, _lm)
            return df.rename(columns=lambda x: x.strip())
        except Exception as e:
            if from_cache:                     # decode/parse blew up on the CACHED body (Gemini #153 r3):
                cached_etag, cached_body = None, None  # drop it so the retry downloads fresh, not 304-loops
            last_err = str(e)
            print(f"⚠️ CSV fetch failed for {url}: {e} (attempt {attempt}/{attempts})")
    print(f"⚠️ CSV fetch exhausted {attempts} attempts for {url}: {last_err}")
    return pd.DataFrame()

def generate_date_variants(dt):
    m = str(dt.month); d = str(dt.day); y = str(dt.year)
    m_pad = f"{dt.month:02d}"; d_pad = f"{dt.day:02d}"; y_short = y[-2:]
    month_full = dt.strftime('%B'); month_short = dt.strftime('%b')
    return [
        f"{m_pad}/{d_pad}/{y}", f"{m}/{d}/{y}", f"{m_pad}/{d_pad}/{y_short}", f"{m}/{d}/{y_short}",
        f"{month_full} {d}", f"{month_short} {d}", f"{month_full} {d_pad}", f"{month_short} {d_pad}"
    ]

def _parse_relative_offset_minutes(text):
    """Minutes offset from a relative-time phrase published by LIS:
    "15 minutes after …" → 15, "30 Minutes after …" → 30, "2 hours after …"
    → 120, "Upon adjournment …" → 0. assumptions_audit #70."""
    t = str(text).lower()
    m = re.search(r'(\d+)\s*min', t)
    if m:
        return int(m.group(1))
    # Fractional hours BEFORE the integer-hour parse: LIS publishes "1/2 hour after
    # adjournment of the House" (and "half an hour", and the single-char forms
    # ½/¼/¾ per the LIS docs), which the bare `(\d+)\s*hour` regex mis-reads as
    # "2 hours" (grabbing the 2 in 1/2) → +120 instead of +30, over-delaying the
    # committee's whole subcommittee chain by 90 min (2026-01-21 House Appropriations
    # chain, calendar_chain_ordering §8; unicode forms folded in per Qodo #189).
    # Mixed fraction "1 1/2 hours" / "2½ hours" = N*60 + 30 — checked BEFORE the plain
    # half-hour case, which would otherwise match the "1/2"/"½" substring and silently
    # drop the leading whole hours (Gemini #189).
    mixed = re.search(r'(\d+)\s*(?:1\s*/\s*2|½)\s*hour', t)
    if mixed:
        return int(mixed.group(1)) * 60 + 30
    if re.search(r'(?:1\s*/\s*2|½)\s*hour|half\s*(?:an?\s*)?hour', t):
        return 30
    if re.search(r'(?:1\s*/\s*4|¼)\s*hour|quarter\s*(?:of\s*an?\s*)?hour', t):
        return 15
    if re.search(r'(?:3\s*/\s*4|¾)\s*hour', t):
        return 45
    h = re.search(r'(\d+)\s*hour', t)
    if h:
        return int(h.group(1)) * 60
    return 0


# A schedule row is RELATIVE-timed when LIS expresses its time as a dependency on
# another event ("(immediately) upon/after/following …", or a bare "recess") rather
# than a clock. This is the SINGLE canonical relative-time detector: parse_24h_time,
# _resolve_one_day's concrete-vs-relative gate, and resolve_node's branch all consult
# it, so the three can never diverge (pre-push audit #7). Structural SUPERSET of the
# old fixed 4-marker list (["upon adjournment","minutes after","hour after","recess"])
# so nothing that list matched regresses, while also catching "immediately after",
# plural "hours after", "1/2 after adjournment", "following the …" it silently missed
# (leaving those chains at the 23:59 end-of-day sentinel). Trigger word, not an
# exhaustive phrase list, so no maintenance as LIS varies the offset prose.
# calendar_chain_ordering §3.1/§8.
def _is_relative_time_text(text):
    return bool(re.search(r'\b(?:immediately\s+)?(?:upon|after|following)\b|\brecess\b', str(text), re.I))

def parse_24h_time(raw_time, parent_time_24h=None):
    time_val = raw_time.strip().replace('.', '').upper()
    # Relative branch consistent with _is_relative_time_text (Qodo #189): "following …"
    # / "recess" strings resolve via the parent+offset path, not fall through to clock
    # parsing (→ 23:59). The offset for a bare "following"/"upon" is 0 (at that event).
    if _is_relative_time_text(time_val):
        if parent_time_24h and parent_time_24h not in ("06:00", "23:59"):
            try:
                pt = datetime.strptime(parent_time_24h, '%H:%M')
                # PR-C7.1o: add the ACTUAL published offset ("15 minutes after")
                # to the ACTUAL basis (the parent is now the chamber's published
                # "adjourned" clock time — see build_time_graph), not a flat
                # +1 minute on the convene time (which placed Senate committees
                # ~2-7h too early). assumptions_audit #70.
                return (pt + timedelta(minutes=_parse_relative_offset_minutes(time_val))).strftime('%H:%M')
            except Exception:
                return "06:00"
        return "06:00"
    # Normalize loose LIS time formats before strptime (edge_case_registry B1,
    # found by the multi-session replay): insert a space before AM/PM
    # ("8:30AM" -> "8:30 AM") and add ":00" to a colon-less hour ("8AM" ->
    # "8:00 AM"). Without this, real entries like "8am" (Senate General Laws) and
    # "8:30AM" (Senate Education & Health) fell to the 23:59 sentinel and
    # mis-sorted the meeting to end-of-day — invisible to Section 9 (it HAS a
    # time; only the SORT was wrong, same blind spot as #79).
    _t = re.sub(r'(\d)\s*(AM|PM)\b', r'\1 \2', time_val)
    _t = re.sub(r'^(\d{1,2})\s+(AM|PM)$', r'\1:00 \2', _t)
    try:
        return datetime.strptime(_t, '%I:%M %p').strftime('%H:%M')
    except Exception:
        return "23:59"

# Which §9 anchor rung placed each relative row, so a NEW LIS phrasing surfaces as a METRIC instead of
# silently rotting back to the 23:59/06:00 sentinel (Standard #4). Reset per build_time_graph() run and
# folded into SYSTEM_METRICS; `anchor_unresolved` is the one to watch — a rise means LIS said something
# structurally new. calendar_chain_ordering §9.
# LIS's self-reference phrasings: the phrase points at the node's OWN parent, not at a proper body.
# Compiled once — `resolve_node` runs per meeting per day.
_SELF_REF_RE = re.compile(r"\b(?:full|the)\s+committee\b", re.I)

ANCHOR_RUNG_COUNTS = {}


def _resolve_one_day(day_rows):
    """Resolve the relative-time graph for ONE day's schedule rows → {name_lower: "HH:MM"}.

    Per-day because the "after X" dependency is always intra-day: "immediately after
    the House Appropriations Committee" means that committee's meeting THAT day. So the
    "house adjourned"/"house convenes" markers and every committee node are the day's
    OWN, instead of the old date-blind name-key that collapsed a committee's 27 dated
    meetings to one value ([[calendar_chain_ordering]] §8, assumptions_audit #95)."""
    def _is_concrete(v):
        # A value that carries its OWN clock (parses to a real time, and is not itself
        # a relative dependency — same canonical detector the resolver uses).
        return v is not None and parse_24h_time(v) != "23:59" and not _is_relative_time_text(v)

    raw_times = {}
    for m in day_rows:
        name = re.sub(r'\s+', ' ', str(m.get('OwnerName', '')).strip()).lower()
        t_val = str(m.get('ScheduleTime', '')).strip()
        desc = re.sub(r'<[^>]+>', '', str(m.get('Description', ''))).strip()
        stitched = f"{t_val} {desc}".lower().strip()
        # PREFER the row's own CONCRETE published clock — honor LIS's published time
        # exactly, never re-derive it from prose. A single day can carry BOTH a concrete
        # entry AND a relative entry for the SAME committee name (a placeholder + the
        # real time, or two listings); a concrete clock must WIN regardless of arrival
        # order, or a later relative row would clobber the published time (the caller's
        # own dedup already keeps concrete over TBA — this mirrors it). Only when no
        # concrete clock exists for the name do we keep the dependency prose for the
        # resolver to follow. calendar_chain_ordering §3.1/§8.
        if _is_concrete(t_val):
            raw_times[name] = t_val                 # concrete always wins
        elif not _is_concrete(raw_times.get(name)):
            # A stored concrete clock is KEPT (never clobbered by weaker prose); only a
            # non-concrete-or-absent slot may be filled — relative prose over empty,
            # else the first non-concrete value. No bare skip: the concrete-present case
            # simply falls through with the better value already stored.
            if _is_relative_time_text(stitched):
                raw_times[name] = stitched          # relative beats empty
            elif name not in raw_times:
                raw_times[name] = t_val             # empty / TBA (first non-concrete wins)

    # Synthetic lookup ALIASES of the convene node — "…after the House" must find a node named "the house".
    # They are extra KEYS onto one meeting, not extra meetings, so §9 telemetry must never count them (a
    # single unplaceable convene row otherwise reports as three).
    _alias_keys = set()
    for k, v in list(raw_times.items()):
        if "house convenes" in k or "house chamber" in k:
            raw_times["house"] = v; raw_times["the house"] = v; _alias_keys |= {"house", "the house"}
        if "senate convenes" in k or "senate chamber" in k:
            raw_times["senate"] = v; raw_times["the senate"] = v; _alias_keys |= {"senate", "the senate"}

    # The day's committee-name VOCABULARY — every token appearing in some schedule node
    # this day. A relative phrase's reference is filtered down to its intersection with
    # this set, so any token that is NOT part of a real committee name — LIS UI captions
    # ("(Agenda)", "Committee Info") and any FUTURE caption LIS adds ("livestream", …) —
    # is dropped STRUCTURALLY, with no hand-curated denylist to silently rot when LIS
    # drifts (Standard #1/#8 — grounded against the authoritative runtime node set, not a
    # static constant; CodeRabbit #189).
    day_vocab = set()
    for p in raw_times:
        day_vocab |= set(normalize_room_key(p).split())

    resolved_times = {}
    _counted = set()   # (rung, node) already tallied — the canary counts MEETINGS, not resolve_node calls

    def _bump(rung, name_key):
        # §9 telemetry. Two things would otherwise inflate it above the real meeting count: the synthetic
        # convene aliases above, and the fact that a REFUSED node is never memoized into resolved_times, so
        # every later resolve_node() re-walks it. A numerator that outruns its denominator is precisely the
        # metric Standard #7 forbids — the canary has to mean "unplaceable meetings", or it means nothing.
        if name_key in _alias_keys or (rung, name_key) in _counted:
            return
        _counted.add((rung, name_key))
        ANCHOR_RUNG_COUNTS[rung] = ANCHOR_RUNG_COUNTS.get(rung, 0) + 1
    def _adjourned_key(chamber):
        # The published "[chamber] adjourned" session marker whose ScheduleTime
        # is a concrete clock time (e.g. OwnerName "Senate adjourned" → "5:19 PM").
        # Excludes any node whose value is itself relative OR a non-concrete
        # placeholder ("Time TBA"/empty) — Gemini fold-in (PR #79): a TBA adjourned
        # marker would otherwise be picked and parse to "23:59", a wrong anchor.
        return next((k for k, v in raw_times.items()
                     if chamber in k and "adjourn" in k
                     and not any(x in str(v).lower() for x in ["after", "upon", "minute", "hour", "recess"])
                     and not _is_non_concrete_time(v)), None)
    def _recess_key(chamber):
        # Twin of _adjourned_key for the published "[chamber] recessed until …" marker, whose
        # ScheduleTime IS a concrete clock ("2:10 PM"). Same concreteness guard so a relative/TBA
        # marker is never used as an anchor. A day can publish SEVERAL recesses; take the EARLIEST
        # concrete one — "upon recess" means the first recess, and picking by dict order would be
        # arbitrary. calendar_chain_ordering §9c.
        cands = [(parse_24h_time(v), k) for k, v in raw_times.items()
                 if chamber in k and "recess" in k
                 and not _is_relative_time_text(v) and not _is_non_concrete_time(v)]
        cands = [(t, k) for t, k in cands if t != "23:59"]
        return min(cands)[1] if cands else None

    def _own_chamber(self_key):
        # The meeting's OWN chamber, read off its structural name prefix. Used ONLY when the phrase names
        # NO body ("30 minutes after adjournment") — LIS omits the chamber because a Senate
        # committee's "adjournment" can only mean the Senate's. calendar_chain_ordering §9c.
        n = normalize_room_key(self_key)
        if n.startswith("senate"): return "senate"
        if n.startswith("house"): return "house"
        return None

    def _parent_of(self_key):
        # A "Parent - Sub" node carries its own parent IN ITS NAME ("senate general laws and
        # technology-housing"). Split on the first hyphen separator; accept the parent only if it is
        # a real node THIS day — never invent an anchor. calendar_chain_ordering §9b.
        head = re.split(r'\s*-\s*', self_key, maxsplit=1)[0].strip()
        return head if head and head != self_key and head in raw_times else None

    # Dependency-GRAMMAR words stripped from a phrase's REFERENCE tokens (they describe the timing
    # relationship, not the committee). Monitored assumption (CodeRabbit, PR #211): these are stripped from
    # the reference but NOT from node names, so a hypothetical future VA committee whose distinctive token IS
    # one of these ("…the Recess Committee") could lose that token from the reference and mis-anchor without
    # `anchor_unresolved` catching it. No such VA committee exists today (the words are procedural, not
    # subject-matter); revisit if the committee list ever adopts one. Standard #1 accepts this as documented.
    _GRAMMAR = {"adjournment", "adjourned", "session", "recess", "meeting"}

    def _reference_of(rl):
        # The raw text of the body a relative phrase points at ("…after <THIS>"), minus LIS's trailing
        # "(Agenda)/(View Meeting)" boilerplate.
        m = re.search(r'(?:immediately\s+)?(?:upon|after|following)\s+(?:the\s+)?(.*)$', rl, re.I)
        return re.sub(r'\(.*', '', m.group(1) if m else rl)

    def _ref_token_list(rl):
        # The committee-distinctive tokens of the body named in a relative phrase, KEEPING multiplicity.
        # Intersected with day_vocab so LIS UI-caption noise ("Committee Info", and any FUTURE caption) is
        # dropped STRUCTURALLY, with no hand-curated denylist to rot (CodeRabbit #189). The explicit strip
        # removes dependency-GRAMMAR words that are also node tokens ("adjourned"/"recess"/…) — they
        # describe the timing relationship, not the committee.
        return [t for t in normalize_room_key(_reference_of(rl)).split()
                if t in day_vocab and t not in _GRAMMAR]

    def _ref_tokens(rl):
        return set(_ref_token_list(rl))

    def _names_a_body(rl):
        # Does the phrase point at SOME body at all? Deliberately NOT intersected with day_vocab: a
        # committee we don't recognise ("after the Committee on Nothing At All") still NAMES one, and must
        # therefore never fall through to the chamber-floor rung — that would silently mis-anchor it to a
        # clock hours away. Only a phrase naming nothing ("30 minutes after adjournment") may use rung 7.
        # "full" is excluded so the self-reference "full committee" is handled by rung 6, not counted here.
        return bool(set(normalize_room_key(_reference_of(rl)).split()) - _GRAMMAR - {"full"})

    def _committee_parent(self_key, rl):
        # §3.2/§8 — resolve a COMMITTEE named in the relative phrase to that committee's
        # node THIS day: "…adjournment of the House Appropriations Committee" → the
        # "house appropriations" node, so a subcommittee anchors to its PARENT committee
        # instead of the chamber FLOOR (the mis-anchor that sorted subcommittees before
        # their parent). normalize_room_key strips filler ("committee/of/the/and") so
        # the short reference's tokens are contained in the full node's tokens; pick the
        # node that COVERS the reference, most-specific first. Returns None for a BARE
        # chamber reference ("adjournment of the House" — no committee-distinctive token)
        # so those still fall through to the floor-adjourned anchor below.
        #
        # §9d — containment is on the MULTISET, and an unresolved tie REFUSES. The old code compared
        # token SETS and broke ties alphabetically. Both were wrong, and measurably so (209 live matches,
        # 2 mis-anchored):
        #   · SET containment collapses the repetition LIS uses to name a subcommittee — "House
        #     Agriculture, Chesapeake and Natural Resources AGRICULTURE Subcommittee" has the same token
        #     SET as its own parent committee, so the child was indistinguishable from the parent.
        #     As a MULTISET, "agriculture ×2" fits only the subcommittee.
        #   · ALPHABETICAL tie-break is a coin flip wearing a determinism costume: "Subcommittee #2"
        #     (tokens: {2}) matched House Public Safety's Subcommittee #2 exactly as well as the referring
        #     committee's own. It picked correctly only because "labor" sorts before "public". A bare
        #     ordinal is a SELF-LINEAGE reference — scope it to the node's own committee, and if that
        #     still leaves two candidates, refuse. Standard #3: honest-absent beats plausible-wrong.
        ref_list = _ref_token_list(rl)
        if not (set(ref_list) - {"house", "senate", "joint"}):
            return None
        ref_mult = Counter(ref_list)
        cands = []
        for p in raw_times:
            if p == self_key:
                continue
            p_mult = Counter(normalize_room_key(p).split())
            if p_mult and all(p_mult[t] >= n for t, n in ref_mult.items()):
                cands.append((sum(p_mult.values()) - sum(ref_mult.values()), p))
        if not cands:
            return None
        best_extra = min(e for e, _ in cands)
        tied = [p for e, p in cands if e == best_extra]
        if len(tied) > 1:
            lineage = re.split(r'\s*-\s*', self_key, maxsplit=1)[0].strip()
            # Compare the candidate's parent HEAD exactly (same convention as _sibling_overlap below) —
            # a bare prefix test would let "house rules and judiciary - sub 2" pass as "house rules"
            # lineage (Gemini #215; unreachable in VA's committee names today, but the exact form costs
            # nothing and the failure mode was mis-anchor, not refusal).
            same_lineage = [p for p in tied
                            if re.split(r'\s*-\s*', p, maxsplit=1)[0].strip() == lineage]
            tied = same_lineage if len(same_lineage) == 1 else tied
        return tied[0] if len(tied) == 1 else None

    def _sibling_overlap(self_key, ref_tokens):
        # §9a2 — the strict subset match above fails when LIS's reference carries a token the node
        # does NOT have: "…after GENERAL Government and Capital Outlay Subcommittee" vs the real node
        # "House Appropriations - Government and Capital Outlay". Fall back to best TOKEN OVERLAP,
        # scoped to this node's SIBLINGS (same parent prefix), requiring ≥2 shared distinctive tokens
        # AND a strictly unique winner — a tie REFUSES rather than guesses (Standard #3).
        if not ref_tokens:
            return None
        parent = re.split(r'\s*-\s*', self_key, maxsplit=1)[0].strip()
        scored = []
        for p in raw_times:
            # Skip self AND the parent itself: the parent's hyphen-less key is its own head, so it
            # scores as a "sibling" and can tie against (or outscore) the real sibling. The parent is
            # never this rung's answer — a phrase naming the parent resolves on the named-body or
            # self-reference rungs above (Gemini #215).
            if p == self_key or p == parent:
                continue
            # A sibling shares this node's EXACT parent — compare the parent HEAD, not a prefix, so
            # "House Rules" doesn't pull in "House Rules and Judiciary" as a false sibling (Gemini medium).
            if re.split(r'\s*-\s*', p, maxsplit=1)[0].strip() != parent:
                continue
            ov = len(ref_tokens & set(normalize_room_key(p).split()))
            if ov >= 2:
                scored.append((-ov, p))
        if not scored:
            return None
        scored.sort()
        if len(scored) > 1 and scored[0][0] == scored[1][0]:
            return None      # ambiguous overlap → stay unresolved (honest) rather than mis-anchor
        return scored[0][1]
    def resolve_node(name_key, visited=None):
        if visited is None: visited = set()
        if name_key in resolved_times: return resolved_times[name_key]
        if name_key in visited: return "06:00"

        visited.add(name_key)
        raw_str = raw_times.get(name_key, "")
        if not raw_str: return "23:59"

        # Relative-detection broadened to the structural trigger (superset of the old
        # inline 4-marker list — every node the old gate entered still enters).
        if _is_relative_time_text(raw_str):
            # Collapse embedded newlines (LIS descriptions are multi-line: "…Committee\n
            # Subcommittee Info\n(Agenda)") so the ref-extraction regex (anchored on $)
            # and every substring check below are line-safe — otherwise the capture
            # fails and the row mis-anchors to the chamber floor (calendar_chain_ordering §8).
            rl = re.sub(r'\s+', ' ', raw_str.lower())
            # (1) a COMMITTEE named in the phrase → that committee's node this day
            #     (fixes the mis-anchor: subcommittee → parent committee, not floor).
            found_parent = _committee_parent(name_key, rl)
            # (2) a BARE chamber "after adjournment of the House" → the PUBLISHED
            #     "[chamber] adjourned" floor clock. Checked before the generic
            #     substring match, which would otherwise grab the bare convene node and
            #     place the meeting ~2-7h too early (assumptions_audit #70).
            if not found_parent and "adjourn" in rl:
                chamber = "senate" if "senate" in rl else ("house" if "house" in rl else None)
                if chamber:
                    found_parent = _adjourned_key(chamber)
            if not found_parent:
                found_parent = next((p for p in raw_times if len(p) > 5 and p in rl), None)
            if not found_parent:
                # No adjourned marker published that day → fall back to convene
                # (the pre-PR-C7.1o behavior) rather than guess.
                if "senate adjourns" in rl or "adjournment of the senate" in rl: found_parent = "senate convenes"
                elif "house adjourns" in rl or "adjournment of the house" in rl: found_parent = "house convenes"
                elif "recess" in rl and "house" in rl: found_parent = next((k for k, v in raw_times.items() if "recess" in v.lower() and "house" in k.lower()), None)
                elif "recess" in rl and "senate" in rl: found_parent = next((k for k, v in raw_times.items() if "recess" in v.lower() and "senate" in k.lower()), None)

            # ── §9 ANCHOR LADDER: the residual 19 unplaceables all share ONE root — the anchor is
            # IMPLICIT, and every rung above needs an explicitly-named body. These three rungs read the
            # anchor off STRUCTURE (the day's node set, the "Parent - Sub" name lineage, the node's own
            # chamber) — no phrase list to rot. STRICTLY ADDITIVE: each fires only when every rung above
            # returned None, so an already-resolved row can never move (the Section-9 safety gate holds
            # by construction, not by a diff). Refusal is always an option: unmatched stays unresolved.
            if not found_parent:
                # (5) SIBLING near-miss: the reference carries a token the node lacks ("GENERAL
                #     Government and Capital Outlay" vs the node "Government and Capital Outlay").
                found_parent = _sibling_overlap(name_key, _ref_tokens(rl))
                if found_parent: _bump("anchor_sibling", name_key)
            if not found_parent and _SELF_REF_RE.search(rl):
                # (6) SELF-REFERENCE: "upon adjournment of full committee" names no proper body — the
                #     parent is already encoded in this node's own "Parent - Sub" name.
                found_parent = _parent_of(name_key)
                if found_parent: _bump("anchor_parent", name_key)
            if (not found_parent and ("adjourn" in rl or "recess" in rl)
                    and not _SELF_REF_RE.search(rl) and not _names_a_body(rl)):
                # (7) NO BODY NAMED ("30 minutes after adjournment", "Upon Recess") → this meeting's OWN
                #     chamber's published floor marker, choosing adjourned-vs-recessed by the phrase's own
                #     verb. No cross-verb fallback: if the verb's marker wasn't published, stay unresolved
                #     rather than substitute a recess for an adjournment (they are different events).
                #     The two guards are load-bearing, not defensive: a phrase that DOES name a body
                #     ("of full committee", "after the Committee on X") has already had its rung try and
                #     fail. Falling through to the floor would anchor it to a clock HOURS away — the
                #     mis-anchor class of assumptions_audit #70. Only a phrase naming nothing may land here.
                ch = _own_chamber(name_key)
                if ch:
                    found_parent = _recess_key(ch) if ("recess" in rl and "adjourn" not in rl) else _adjourned_key(ch)
                    if found_parent: _bump("anchor_chamber", name_key)
            if not found_parent:
                _bump("anchor_unresolved", name_key)

            if found_parent:
                parent_time = resolve_node(found_parent, visited)
                res = parse_24h_time(raw_str, parent_time)
                # Chain epsilon (§3.3): an "immediately/upon" child computes to its
                # parent's EXACT time (offset 0), tying it with the parent AND any
                # siblings — which then fall to the alphabetical secondary sort and can
                # invert a real chain ("commerce subcommittee immediately after the
                # Transportation subcommittee" must sort AFTER it). Nudge a zero-offset
                # child one minute past its resolved parent so a transitive A→B→C chain
                # stays strictly ordered. Ordering only — the DISPLAYED time is LIS's
                # verbatim string, untouched. Skipped when the parent is unresolved
                # (06:00/23:59 sentinels) so a nudge can't manufacture a false position.
                # No try/except: res is always parse_24h_time output (a valid "%H:%M" or
                # a sentinel already excluded), so strptime cannot raise here (Qodo #189).
                if res == parent_time and res not in ("06:00", "23:59"):
                    nudged = (datetime.strptime(res, '%H:%M') + timedelta(minutes=1)).strftime('%H:%M')
                    # Never let the +1 land on the 23:59 UNRESOLVED sentinel (a 23:58 tie
                    # would otherwise read as "unresolved" downstream) — keep the tie
                    # instead in that 1-in-a-million late-night case (CodeRabbit #189).
                    res = nudged if nudged != "23:59" else res
                resolved_times[name_key] = res
                return res
            return "06:00"

        res = parse_24h_time(raw_str)
        resolved_times[name_key] = res
        return res

    for name in raw_times: resolve_node(name)
    return resolved_times

def build_time_graph(schedules):
    """Resolve schedule SortTimes per DAY → {(date_str, name_lower): "HH:MM"}.

    Date-aware (calendar_chain_ordering §8, assumptions_audit #95): each day's
    convene/adjourn/committee nodes resolve against THAT day's graph, so a committee
    meeting on many dates gets a per-date SortTime instead of one name-keyed value
    colliding across all 443 dates. The caller keys the lookup by (date_str, name)
    with the SAME whitespace-collapsed lower-casing used here. Rows with an unparseable
    ScheduleDate are skipped — the caller drops them from the write window too."""
    ANCHOR_RUNG_COUNTS.clear()   # per-run telemetry: which §9 rung placed each relative row
    by_date = defaultdict(list)
    for m in schedules:
        d = pd.to_datetime(m.get('ScheduleDate', ''), errors='coerce')
        if pd.isna(d):
            continue
        by_date[d.strftime('%Y-%m-%d')].append(m)
    resolved = {}
    for date_str, day_rows in by_date.items():
        for name, t in _resolve_one_day(day_rows).items():
            resolved[(date_str, name)] = t
    return resolved

def extract_rogue_agenda(url, session, target_date_dt=None, depth=0):
    # Returns (bills, is_corrupt, fetch_ok). fetch_ok is True ONLY when a parse
    # branch completed cleanly, so the caller can safely cache the result. A
    # non-200, a depth give-up, or any exception returns fetch_ok=False — so an
    # empty list produced by a TRANSIENT failure is never frozen into the agenda
    # cache as a real "0 bills" answer (that would be a silent accuracy loss).
    if depth > 1: return [], False, False
    found_bills = set()
    fetch_ok = False
    regex_pattern = r'\b([HS][BJR]\s*\d+)'
    if url.startswith('/'): url = f"https://lis.virginia.gov{url}"

    try:
        time.sleep(0.25)
        res = session.get(url, timeout=15)
        if res.status_code != 200: return [], False, False

        if '.pdf' in url.lower() or b'%PDF' in res.content[:5]:
            temp_pdf_path = None
            try:
                with tempfile.NamedTemporaryFile(delete=False, suffix='.pdf') as temp_pdf:
                    temp_pdf.write(res.content)
                    temp_pdf_path = temp_pdf.name
                with pdfplumber.open(temp_pdf_path) as pdf:
                    for page in pdf.pages:
                        text = page.extract_text()
                        if text: found_bills.update([m.upper() for m in re.findall(regex_pattern, text.replace(" ", ""))])
                fetch_ok = True  # PDF parsed cleanly -> result (incl. empty) is authoritative
            except Exception as e:
                print(f"⚠️ Agenda PDF parse failed for {url}: {e}")
                return [], True, False
            finally:
                # delete=False temp file must be cleaned on EVERY path — success,
                # parse-exception, even the early return above — or it leaks to
                # disk across PDFs in a run (Gemini #140 r2).
                if temp_pdf_path and os.path.exists(temp_pdf_path):
                    os.remove(temp_pdf_path)
        else:
            soup = BeautifulSoup(res.text, 'html.parser')
            target_href = None
            if target_date_dt:
                date_matrix = generate_date_variants(target_date_dt)
                for row in soup.find_all(['tr', 'li', 'div', 'p']): 
                    if any(variant in row.get_text() for variant in date_matrix):
                        link = row.find('a', string=re.compile(r'Agenda|Docket', re.I)) or row.find('a', href=re.compile(r'\.pdf$', re.I))
                        if link: target_href = link.get('href'); break
            if not target_href:
                agenda_links = soup.find_all('a', href=re.compile(r'\.pdf$', re.I)) or soup.find_all('a', string=re.compile(r'Agenda|Docket', re.I))
                if agenda_links: target_href = agenda_links[0].get('href')
                    
            if target_href: return extract_rogue_agenda(urllib.parse.urljoin(url, target_href), session, target_date_dt, depth + 1)

            for script in soup.find_all('script'):
                if script.string and any(x in script.string for x in ['HB', 'SB', 'HJ', 'SJ']):
                    found_bills.update([m.upper() for m in re.findall(regex_pattern, script.string.replace(" ", ""))])

            found_bills.update([m.upper() for m in re.findall(regex_pattern, soup.get_text(separator=' ').replace(" ", ""))])
            fetch_ok = True  # HTML parsed cleanly
    except Exception as e:
        print(f"⚠️ Agenda extraction failed for {url}: {e}")
        # fetch_ok stays False -> caller won't cache; bills found so far still flow this cycle
    return sorted(list(found_bills)), False, fetch_ok


# ── Meeting + agenda link extraction (docs/ideas/meeting_agenda_links) ─────────────────────────────
# LIS buries the agenda-PDF and the livestream links inside the Schedule API's `Description` HTML, as anchors
# whose LABEL is the only thing distinguishing "(Agenda)" from "(View Meeting)" from "(Registration)". The
# Description HTML is MALFORMED (unbalanced parens, anchors nested inside anchor text — measured 2026-07-10),
# so we parse with BeautifulSoup, never a regex over the raw string. Structural, no hand-curated URL rules.
_LINK_AGENDA_RE  = re.compile(r"\bagenda\b|\bdocket\b", re.I)
_LINK_MEETING_RE = re.compile(
    r"\b(?:view\s+meeting|livestream|live\s+stream|watch\w*|video|stream\w*)\b", re.I)  # incl. watching/streaming
    # (CodeRabbit); \b-wrapped so "preVIEW MEETING"/"downSTREAM" can't false-positive (Gemini #214)
# KNOWN supporting labels we deliberately DON'T surface (committee homepages, materials, signup, notices).
# Broad word-patterns, not an exact list to rot; the typo "Subommittee" (LIS's own, ×17) is covered by
# `sub\w*mittee`. A label matching NONE of agenda/meeting/benign is reported as drift (Standard #1).
_LINK_BENIGN_RE  = re.compile(
    r"\binfo\b|materials|registration|\bnotice\b|bulletin|direction|\bmap\b|comment|zoom|access|"
    r"sub\w*mittee|committee", re.I)


def _extract_meeting_links(raw_desc):
    """(agenda_url, meeting_url, unknown_labels) parsed from a Schedule `Description`'s anchors, by LABEL.

    - agenda_url : the first anchor labelled like an agenda/docket. A combined "(Agenda and View Meeting)"
                   fills BOTH roles (one href, two labels).
    - meeting_url: the first anchor labelled like a livestream/"View Meeting".
    - unknown_labels: labels matching NEITHER agenda/meeting NOR a known-benign supporting label — the drift
                   canary. If LIS introduces a NEW agenda/meeting label we don't recognise, it surfaces here
                   instead of a link silently going missing.

    A FUTURE meeting typically has the livestream link but no agenda yet (agendas post shortly before) — that
    is the honest ("", meeting_url) result, and the caller/front-end renders "agenda not posted yet", never a
    dead link. Pure: no network. Never raises."""
    if not raw_desc or "<a" not in raw_desc.lower():
        return "", "", []
    try:
        soup = BeautifulSoup(raw_desc, "html.parser")
    except Exception:
        return "", "", []
    agenda = meeting = ""
    unknown = []
    for a in soup.find_all("a"):
        href = (a.get("href") or "").strip()
        if not href:
            continue
        label = re.sub(r"\s+", " ", a.get_text(" ", strip=True)).strip().lower().strip("() ")
        if not re.match(r"https?://", href, re.I):
            # Non-absolute href (root-relative / mailto / javascript). Measured 2026-07-12: 0 of 3,042 live
            # anchors — every LIS link is absolute today. A relative href written to the sheet would resolve
            # against the SPA's own domain (a broken link), and prefixing a guessed base domain is exactly the
            # hardcoded-value rot Standard #1 forbids. So: never surface it as a link; report it through the
            # drift canary instead, so if LIS ever starts publishing relative links a human sees it (Gemini #214).
            unknown.append(f"non-absolute href: {label or href[:40]}")
            continue
        is_agenda = bool(_LINK_AGENDA_RE.search(label))
        is_meeting = bool(_LINK_MEETING_RE.search(label))
        if is_agenda and not agenda:
            agenda = href
        if is_meeting and not meeting:
            meeting = href
        if not is_agenda and not is_meeting and not _LINK_BENIGN_RE.search(label):
            unknown.append(label)
    return agenda, meeting, unknown


# Committee-homepage labels that extract_rogue_agenda can MINE for the date's agenda (the ~194 legitimate
# "rogue-nav" cases where VA committees self-host their dockets — House/Senate Appropriations). Distinct from
# the DISPLAY benign set: for the FETCH these ARE a valid fallback target. "registration"/"materials"/"notice"
# deliberately absent — a webinar signup or a budget-hearing bulletin is never a bill docket.
_LINK_ROGUE_NAV_RE = re.compile(r"\binfo\b|sub\w*mittee|committee", re.I)


def _agenda_fetch_target(raw_desc):
    """The URL to FETCH for agenda bill-extraction (feeds extract_rogue_agenda), chosen by anchor LABEL —
    NOT the old first-href heuristic that grabbed a livestream/registration page ~89×/cycle and regexed bill
    numbers out of it (open_anti_patterns #13; measured 298 old targets on a video/registration host).

    Priority, by label:
      1. a real **agenda/docket** anchor → the direct target (a `.PDF` blob or an agenda page). Best; take it.
      2. else a **committee-/subcommittee-info** homepage → the rogue-nav fallback; extract_rogue_agenda mines
         it for the target date's agenda (the ~194 self-hosted-docket cases). Keep scanning for a direct
         agenda first — a real agenda anchor always wins over a homepage.
      3. else "" — a livestream / registration / public-hearing-notice page is NEVER a bill source.

    Pure (no network), never raises. Mirrors _extract_meeting_links' parser so DISPLAY and FETCH agree on
    what an "agenda" anchor is."""
    if not raw_desc or "<a" not in raw_desc.lower():
        return ""
    try:
        soup = BeautifulSoup(raw_desc, "html.parser")
    except Exception:
        return ""
    rogue = ""
    for a in soup.find_all("a"):
        href = (a.get("href") or "").strip()
        if not href or not href.lower().startswith(("http://", "https://")):
            continue    # skip empty + non-absolute (behaviourally == the DISPLAY guard; startswith on the
                        # per-anchor hot loop avoids re-running the regex engine — Gemini #217)
        label = re.sub(r"\s+", " ", a.get_text(" ", strip=True)).strip().lower().strip("() ")
        if _LINK_AGENDA_RE.search(label):
            return href                                  # direct agenda/docket — best target, take immediately
        if not rogue and not _LINK_MEETING_RE.search(label) and _LINK_ROGUE_NAV_RE.search(label):
            rogue = href                                 # remember a committee homepage; a direct agenda beats it
    return rogue


# ── Agenda-parse cache (speed audit, 2026-06-15) ──────────────────────────────
# extract_rogue_agenda fetches + PDF-parses a committee's agenda every cycle. For
# a meeting that already happened the docket is IMMUTABLE, yet the worker re-
# fetched + re-parsed the ENTIRE adjourned-session agenda set every cycle — the
# dominant off-season cost (the pdfminer FontBBox flood the speed audit surfaced).
# This caches url -> bills for SETTLED (past) meetings so they skip the fetch+
# parse entirely. PURE SPEEDUP: a miss, an absent/stale tab, or ANY cache error
# falls straight through to a fresh parse — never an accuracy loss. Recent/future
# meetings (within AGENDA_CACHE_SETTLE_DAYS of today) are ALWAYS re-parsed because
# their docket can still change. The tab is date-keyed in column A and pruned to
# AGENDA_CACHE_RETENTION_DAYS on load so it stays bounded across sessions
# (registered in tools/verification/sustainability_audit.py RETENTION_DAYS).
AGENDA_CACHE_TAB = "Agenda_Cache"
AGENDA_CACHE_HEADER = ["MeetingDate", "URL", "Bills"]
AGENDA_CACHE_SETTLE_DAYS = 2       # a meeting older than this is settled -> cacheable
AGENDA_CACHE_RETENTION_DAYS = 540  # ~1.5y: last full session + margin; older agendas never fall in a scrape window


def _load_agenda_cache(sheet, now):
    """Load url -> (meeting_date_str, [bills]) for settled meetings, dropping rows
    older than the retention horizon. Returns (cache, worksheet_or_None, pruned,
    load_ok). Never raises: any failure yields an empty cache so the worker parses
    fresh. load_ok is False ONLY on a transient open/read FAILURE (tab may hold
    rows we couldn't read) — persist must then NOT rewrite, or it would wipe the
    whole cache with this cycle's handful of new rows (Gemini #140 CRITICAL). A
    genuinely-absent tab (WorksheetNotFound) is load_ok=True: creating it is safe.
    load_ok is a SEPARATE boolean, NOT encoded into the ws slot — failure must not
    masquerade as a value a success can produce (this PR's own lesson, audit #15)."""
    try:
        ws = sheet.worksheet(AGENDA_CACHE_TAB)
    except gspread.exceptions.WorksheetNotFound:
        return {}, None, False, True   # absent (first run) -> safe to create on persist
    except Exception as e:
        print(f"⚠️ Agenda_Cache open failed ({e}); all agendas parse fresh this cycle.")
        return {}, None, False, False  # unknown tab state -> DO NOT persist (no wipe)
    horizon = (now - timedelta(days=AGENDA_CACHE_RETENTION_DAYS)).strftime("%Y-%m-%d")
    cache, pruned = {}, False
    try:
        rows = ws.get_all_values() or []   # guard: empty sheet can yield falsy/None
    except Exception as e:
        print(f"⚠️ Agenda_Cache read failed ({e}); all agendas parse fresh this cycle.")
        return {}, ws, False, False  # tab may hold unread rows -> DO NOT persist (no wipe)
    for r in rows[1:]:  # skip header
        if not r or len(r) < 2 or not r[1]:
            continue  # blank/short trailing grid row in OUR OWN cache (not an LIS
                      # source miss): a dropped cache row simply re-parses fresh
        mdate, url = (r[0] or "").strip(), r[1].strip()
        bills = [b for b in (r[2].split(",") if len(r) > 2 and r[2] else []) if b]
        if mdate and mdate < horizon:
            pruned = True  # too old to ever be queried again -> drop (rewrite on persist)
            continue
        cache[url] = (mdate, bills)
    return cache, ws, pruned, True


def _persist_agenda_cache(sheet, ws, cache, dirty, load_ok):
    """Rewrite the agenda cache tab from the (already-pruned) in-memory dict when
    it changed this cycle. Fail-safe: a write failure just means the affected
    agendas re-parse next cycle — no accuracy loss. Rows are sorted oldest-first
    so column A stays monotonic for the sustainability_audit retention check.
    SKIPS the rewrite when the load failed transiently (load_ok=False): the dict
    holds only this cycle's new rows, so clearing+rewriting would destroy the
    entire existing cache (Gemini #140 CRITICAL). It re-tries cleanly next cycle."""
    if not load_ok:
        print("⚠️ Agenda_Cache persist skipped — load failed earlier this cycle; "
              "rewriting now would wipe the existing tab (Gemini #140). Retries next cycle.")
        return
    if not dirty:
        return
    try:
        rows = [AGENDA_CACHE_HEADER]
        for url, (mdate, bills) in sorted(cache.items(), key=lambda kv: (kv[1][0], kv[0])):
            rows.append([mdate, url, ",".join(bills)])
        if ws is None:
            ws = sheet.add_worksheet(title=AGENDA_CACHE_TAB,
                                     rows=max(2000, len(rows) + 100),
                                     cols=len(AGENDA_CACHE_HEADER))
        elif len(rows) > ws.row_count:
            # Sheets update() does NOT auto-extend the grid; grow it first.
            ws.add_rows(len(rows) - ws.row_count + 100)
        sheet_replace.replace_tab(ws, rows)   # ONE request (audit #179)
        print(f"🗄️ Agenda_Cache: persisted {len(rows) - 1} settled agendas (skip re-parse next cycle).")
    except Exception as e:
        print(f"⚠️ Agenda_Cache persist failed ({e}); affected agendas re-parse next cycle (no data loss).")


def _is_non_concrete_time(value):
    """Check if a time value is a non-concrete placeholder (TBA, empty, etc.)."""
    t = str(value or "").strip().lower()
    return t in {"", "time tba", "tba", "journal entry", "ledger", "none", "nan"}


# PR-C2 Part B (Gemini round 2, concern #1):
# The Schedule API documents only OwnerName / ScheduleDate / ScheduleTime /
# Description / IsCancelled (see docs/knowledge/lis_api_reference.md). The
# room/location field is NOT documented. Empirically, LIS has used the keys
# "Location", "Room", and "RoomDescription" across different payload shapes.
# We try them in that order and return the first non-empty value, reporting
# which key fired so we can track whichever one LIS is currently using.
# Returning "" (not None) keeps the value JSON-serializable and lexically
# comparable against cache entries that default to empty string.
_LOCATION_KEY_ORDER = ("Location", "Room", "RoomDescription")


def _extract_meeting_location(meeting):
    """Return (location_str, key_fired) for a Schedule API meeting dict.

    Tries the documented-alias fallback chain and returns the first non-empty
    value, stripped. Returns ("", None) when none of the keys resolve.
    """
    if not isinstance(meeting, dict):
        return "", None
    for key in _LOCATION_KEY_ORDER:
        raw = meeting.get(key)
        if raw is None:
            continue
        val = str(raw).strip()
        if val:
            return val, key
    return "", None


# === SESSION ROLLOVER ARCHIVE ===
# The live Sheet1 must correspond to the active session — the THIRD of the three that
# must agree: the live LIS session code, the session used for API calls
# (ACTIVE_SESSION), and the session the sheet holds (Sheet1!V1). When V1 differs from
# ACTIVE_SESSION a NEW session has begun, so the worker archives the COMPLETED
# session's Sheet1 to the separate archive workbook BEFORE this cycle overwrites it.
# Non-destructive (a copy) — the live write proceeds normally regardless, so a
# mis-fire can never lose live data. V1 advances only on a successful overwrite.
SESSION_ARCHIVE_ID = "1AA-dCUDAPvq59Hv01DqteEquBJ1kkqI0QR5ECd10QeA"   # VA · Archive
OPS_WORKBOOK_ID = "1X7wa4brFROP9Bn81Esf4z3zjlxTZvpKeUdPWpyBkD3c"       # VA · Ops (A-2 Part 2 shard target)
SHEET_SESSION_CELL = "V1"  # far-right row-1 state cell; re-written each cycle like Y2/Y3


def _snapshot_dim_mismatch(src_rows, src_cols, arch_rows, arch_cols):
    """Pure (unit-tested): return a human description if the archived grid dimensions differ from the
    source, else ''. `copy_to` duplicates the FULL grid, so any inequality signals a partial/failed
    snapshot — the confirm-before-advance check below turns that into a raised, retried cycle rather than
    a silently-truncated archive we advance the session marker over. See session_rollover_test.py."""
    if int(src_rows) != int(arch_rows) or int(src_cols) != int(arch_cols):
        return f"archived grid {arch_rows}x{arch_cols} != live {src_rows}x{src_cols}"
    return ""


def _verify_archived_snapshot(archive, target, source_ws):
    """CONFIRM-BEFORE-ADVANCE (A-2): verify the archived snapshot landed intact — tab findable by its
    canonical name, same grid dimensions, same header row — BEFORE the caller advances the session marker.
    This is the same confirm-before-destroy ethic `archive.py migrate-c7` uses before deleting from live.
    Returns the verified archived row_count; RAISES on any mismatch so the caller fails the cycle and Sheet1
    (still the completed session) is preserved for a retry — never advancing V1 over a bad/partial archive.
    Kept in sync with tools/session_archive/archive.py `_verify_copy`."""
    try:
        arch_ws = archive.worksheet(target)   # by canonical name → catches a rename batch_update that didn't land
    except gspread.exceptions.WorksheetNotFound as _e:
        raise RuntimeError(f"archived tab '{target}' not found after copy — the delete-then-rename "
                           f"batch_update did not land; NOT advancing the session marker") from _e
    _mismatch = _snapshot_dim_mismatch(source_ws.row_count, source_ws.col_count,
                                       arch_ws.row_count, arch_ws.col_count)
    if _mismatch:
        raise RuntimeError(f"snapshot '{target}' {_mismatch} — looks partial; NOT advancing the marker")
    if (source_ws.row_values(1) or []) != (arch_ws.row_values(1) or []):   # `or []`: gspread None-safe (Gemini #202)
        raise RuntimeError(f"snapshot '{target}' header row differs from the live sheet — content "
                           f"mismatch; NOT advancing the session marker")
    return int(arch_ws.row_count)


# ── ARCHIVE QUALITY GATE (open_anti_patterns #19, 2026-12-16) ──────────────────────────────────────────────────────
# A rollover used to REPLACE any existing Session_<code> tab with live Sheet1, checking size but never quality. On
# 2026-12-15 that swapped the Dec 9 copy of Session_20261 (5 unconfirmed rows) for a mid-refill sheet (5,419): both
# 38,123 rows, so "verified" passed. The gate measures both copies by the SAME rule as the cycle's "Unconfirmed
# (surfaced) rows" count and only replaces when the live sheet is at least as good; otherwise it saves the live sheet
# BESIDE the existing copy as Session_<code>_<YYYYMMDD> and the caller alerts. Nothing is ever lost either way.
_ARCHIVE_QUALITY_COLS = ("Outcome", "LegEventRoute", "RefidClass", "ScheduleClass", "Source")


def _unconfirmed_from_columns(cols):
    """Pure (unit-tested): (unconfirmed, rows) from the five _ARCHIVE_QUALITY_COLS columns' values (rows below the
    header), by the cycle's own rule: SYSTEM rows excluded, structural_router.classify_action. A row blank in all
    five is grid padding, not data. Columns may be ragged (Sheets drops trailing blanks), so they are padded."""
    n = max((len(c) for c in cols), default=0)
    padded = [list(c) + [""] * (n - len(c)) for c in cols]
    unconfirmed = rows = 0
    for row in zip(*padded):
        # None -> "" first: str(None) is the truthy text "None" (Gemini #295). Values otherwise go to
        # classify_action unchanged, so this stays the same rule as the cycle's count.
        o, r, rc, sc, src = ("" if v is None else v for v in row)
        if str(src).strip().upper() == "SYSTEM" or not any(str(v).strip() for v in (o, r, rc, sc, src)):
            continue
        rows += 1
        if _classify_action(o, r, rc, sc) == "unconfirmed":
            unconfirmed += 1
    return unconfirmed, rows


def _archive_replace_decision(new_q, old_q):
    """Pure (unit-tested): may the live sheet (new_q) REPLACE the existing archived copy (old_q)? Each is
    (unconfirmed, rows), or None when that copy cannot be measured. Returns (replace, reason).
    A RATE, not a count (Gemini on #294): a larger, better sheet may hold more unconfirmed rows. Cross-multiplied so
    there is no float and no zero division. Fewer rows never replaces (a shrunk copy loses history)."""
    if old_q is None:
        return True, "no measurable existing copy"
    if new_q is None:
        return False, "the live sheet cannot be measured but the existing copy can"
    (nu, nr), (ou, orows) = new_q, old_q
    if nr < orows:
        return False, f"the live sheet has fewer rows ({nr:,} vs {orows:,})"
    if nu * orows > ou * nr:
        return False, f"the live sheet has a higher unconfirmed rate ({nu:,} of {nr:,} vs {ou:,} of {orows:,})"
    return True, f"as good or better ({nu:,} of {nr:,} unconfirmed vs {ou:,} of {orows:,})"


def _sheet_quality(ws):
    """(unconfirmed, rows) for a published calendar tab, from ONE batch_get of its five quality columns; None when
    the tab lacks one of them (an older schema: not comparable). Sheets I/O errors propagate to the caller."""
    header = ws.row_values(1) or []
    if not all(c in header for c in _ARCHIVE_QUALITY_COLS):
        return None
    letters = [re.sub(r"\d", "", gspread.utils.rowcol_to_a1(1, header.index(c) + 1)) for c in _ARCHIVE_QUALITY_COLS]
    got = ws.batch_get([f"{col}2:{col}" for col in letters])
    return _unconfirmed_from_columns([[(row[0] if row else "") for row in vr] for vr in got])


def _open_book_by_key(sheet, key):
    """Open ANOTHER workbook by key using an existing Spreadsheet's authenticated transport — gspread
    version-safe. gspread 6.x removed the authorized Client from `Spreadsheet.client`: that attribute is now
    the `HTTPClient` transport, which has NO `open_by_key` (it lives on `gspread.Client`). So the old
    `sheet.client.open_by_key(key)` raised `'HTTPClient' object has no attribute 'open_by_key'` EVERY cycle
    once the witness grew enough to trigger a shard — a daily CRITICAL, and the witness could never actually
    move (assumptions_audit #104). gspread 6.x's own `Client.open_by_key` is literally
    `Spreadsheet(self.http_client, {"id": key})`, so we reconstruct the Spreadsheet on the SAME transport.
    Kept version-safe: gspread <6 exposes a Client here (has `open_by_key`); gspread ≥6 exposes the HTTPClient
    (reconstruct). No version pin either way."""
    client = getattr(sheet, "client", None)
    if hasattr(client, "open_by_key"):
        return client.open_by_key(key)                     # gspread <6: sheet.client is the authorized Client
    return gspread.Spreadsheet(client, {"id": key})        # gspread ≥6: mirror Client.open_by_key exactly


def _archive_capacity_check(archive, source_ws):
    """(fits, human_message, low_headroom) for putting `source_ws` into `archive`.

    Delegates the arithmetic to tools/session_archive/capacity.py rather than restating it — a second copy
    of a threshold is how `pages/ray2.py` and `calendar_xray.py` drift (pre-push audit point 4), and this
    number decides whether an archive happens at all.

    RETURNS the low-headroom signal instead of alerting: `push_system_alert` is a NESTED function inside the
    main cycle, so it does not exist at module scope. Calling it here raises NameError — and this path runs
    once per SESSION ROLLOVER, so that would have sat undetected for months before failing at the worst
    possible moment. Exactly audit #105's shape; caught by the pyflakes gate (point 17).
    """
    import sys as _sys
    import os as _os
    _cap_dir = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "tools", "session_archive")
    if _cap_dir not in _sys.path:
        _sys.path.insert(0, _cap_dir)
    import capacity as _capacity

    used = _capacity.workbook_cells((w.row_count, w.col_count) for w in archive.worksheets())
    incoming = _capacity.cells(source_ws.row_count, source_ws.col_count)
    msg = _capacity.describe(used, incoming)
    if _capacity.should_roll(used, incoming):
        return False, msg, True
    # One session of headroom is ~6 months of lead time — the difference between a planned rollover and an
    # outage at session open.
    return True, msg, _capacity.headroom_sessions(used, incoming) <= 1


def _archive_completed_session(sheet, worksheet, old_code):
    """Snapshot the live Sheet1 (`worksheet`, already fetched by the caller) into the
    archive workbook as ``Session_<old_code>``, replacing an existing snapshot of that
    session ONLY when the live sheet is at least as good (the quality gate above; otherwise it is saved
    beside it as ``Session_<old_code>_<YYYYMMDD>``). Returns ``(target_tab_name, verified_row_count,
    capacity_warning, kept_note)``: the warning is "" unless the archive is down to its last session of room;
    kept_note is "" unless the gate kept the existing copy (the caller alerts). Raises on
    failure OR on a failed post-copy verification (the caller decides whether to advance
    the marker — it does NOT advance on a raise).

    copy_to + a single atomic batch_update (delete-old-then-rename by raw sheetId): no
    full worksheet-list fetch, and no reliance on the gspread Worksheet constructor /
    get_worksheet_by_id typing (version-robust). Then CONFIRM-BEFORE-ADVANCE via
    _verify_archived_snapshot (A-2). Canonical standalone tool, kept in sync:
    tools/session_archive/archive.py — EXCEPT the quality gate, which is the automatic path's alone (a person
    running `snapshot-session` chooses to replace; that is also how a better copy is restored by hand)."""
    archive = _open_book_by_key(sheet, SESSION_ARCHIVE_ID)
    target = f"Session_{old_code}"

    # CAPACITY PRE-CHECK (2026-07-31). The archive workbook has its own 10M-cell cap and holds 8 sessions
    # of this size (tools/session_archive/capacity.py has the measured arithmetic). Virginia runs ~2
    # sessions a year, so this workbook fills around 2030 — and the failure mode is already on record from
    # 2026-04-28: APIError [400] "would increase the number of cells above the limit of 10000000", thrown
    # at the write AFTER the whole pipeline ran.
    #
    # Checking BEFORE the copy makes that failure survivable. Raising here means the caller does not
    # advance the session marker, so the completed session stays un-overwritten and can be archived once a
    # human (or `archive.py snapshot-session`, which CAN roll to a new workbook) makes room. Writing into a
    # workbook that cannot hold it would fail mid-copy and leave a partial snapshot.
    try:
        _cap_ok, _cap_msg, _cap_low = _archive_capacity_check(archive, worksheet)
    except Exception as _cap_err:
        # A capacity check that cannot RUN must not block archiving — the copy still verifies itself, and a
        # blocked archive is worse than an unchecked one. But it must be visible, so the warning rides back
        # to the caller (which owns the alert channel) rather than being printed and forgotten.
        _cap_ok, _cap_msg, _cap_low = True, f"capacity pre-check unavailable ({_cap_err})", True
    if not _cap_ok:
        raise RuntimeError(
            f"Archive workbook cannot fit session {old_code}: {_cap_msg}. REFUSING to copy — a partial "
            f"snapshot would be worse than none, and the session marker is not advanced, so nothing is "
            f"lost. Run `archive.py snapshot-session` (it rolls to a new archive workbook), or create the "
            f"next archive manually and add an Archive_Registry row for it.")
    print(f"📏 Archive capacity: {_cap_msg}")

    try:
        old_ws = archive.worksheet(target)
    except gspread.exceptions.WorksheetNotFound:
        old_ws = None
    # QUALITY GATE (open_anti_patterns #19): an existing copy is replaced only by a sheet at least as good.
    kept_note = ""
    if old_ws is not None:
        try:
            replace, why = _archive_replace_decision(_sheet_quality(worksheet), _sheet_quality(old_ws))
        except _tick_gate_io_errors() as _q_err:
            # A copy we could not judge is never destroyed: fail toward keeping data (the live sheet goes beside it).
            replace, why = False, f"the quality comparison could not be read ({type(_q_err).__name__}: {_q_err})"
        print(f"🔎 Archive quality gate for '{target}': {'REPLACE' if replace else 'KEEP the existing copy'} — {why}")
        if not replace:
            existing_name, target = target, f"{target}_{datetime.now(timezone.utc):%Y%m%d}"
            kept_note = f"kept the existing '{existing_name}' because {why}; saved this sheet beside it as '{target}'"
            try:
                old_ws = archive.worksheet(target)   # a same-day retry replaces only its own beside copy
            except gspread.exceptions.WorksheetNotFound:
                old_ws = None
    props = worksheet.copy_to(SESSION_ARCHIVE_ID)
    requests = []
    if old_ws is not None:
        requests.append({"deleteSheet": {"sheetId": int(old_ws.id)}})
    requests.append({"updateSheetProperties": {
        "properties": {"sheetId": int(props["sheetId"]), "title": target},
        "fields": "title"}})
    archive.batch_update({"requests": requests})
    verified_rows = _verify_archived_snapshot(archive, target, worksheet)   # raises if the snapshot is bad
    return target, verified_rows, (_cap_msg if _cap_low else ""), kept_note


# ── A-2 Part 2 · zero-touch witness shard (Standard #8: the system moves its own data, never pings a human) ──
# Once VA·Live crosses the shard line, the worker RELOCATES the big internal Schedule_Witness log to the
# VA·Ops workbook itself — no `archive.py` command to run, no WITNESS_WORKBOOK env var to set. Location is
# DERIVED from where the tab actually is (VA·Live vs VA·Ops), NOT a state-cell flag: the earlier Sheet1!AD1
# flag sat one column past Sheet1's 29-column grid and 400'd every cycle (audit #99). Fail-CLOSED: copy →
# VERIFY (dims + header) → delete-from-live, in that order, so any failure leaves the original untouched in
# VA·Live (same confirm-before-destroy ethic as the session archive). WITNESS_WORKBOOK=ops = manual override.
WITNESS_SHARD_THRESHOLD_CELLS = 6_000_000   # matches tools/verification/sustainability_audit.SHARD_THRESHOLD_CELLS


def _workbook_total_cells(spreadsheet):
    """Total allocated cells across every tab (what Google counts against the 10M cap), or None if the
    workbook can't be measured. Same sum as _workbook_cell_headroom; factored out so the shard trigger can
    read the absolute total directly (pure enough to unit-test with a fake spreadsheet)."""
    try:
        return sum(int(w.row_count) * int(w.col_count) for w in spreadsheet.worksheets())
    except Exception:
        return None


def _verify_sharded_tab(dest_book, target, source_ws):
    """Confirm-before-DESTROY twin of _verify_archived_snapshot, for the witness shard: the copy in VA·Ops
    must be findable by its canonical name, same grid dims, same header row, BEFORE the original is deleted
    from VA·Live. Returns the verified row_count; RAISES on any mismatch so the caller never deletes over a
    partial/failed copy. Reuses _snapshot_dim_mismatch (already unit-tested)."""
    try:
        dws = dest_book.worksheet(target)
    except gspread.exceptions.WorksheetNotFound as _e:
        raise RuntimeError(f"sharded tab '{target}' not found in VA·Ops after copy — the delete-then-rename "
                           f"batch_update did not land; NOT deleting from VA·Live") from _e
    _mismatch = _snapshot_dim_mismatch(source_ws.row_count, source_ws.col_count, dws.row_count, dws.col_count)
    if _mismatch:
        raise RuntimeError(f"shard '{target}' {_mismatch} — looks partial; NOT deleting from VA·Live")
    if (source_ws.row_values(1) or []) != (dws.row_values(1) or []):   # `or []`: gspread None-safe (Gemini #202)
        raise RuntimeError(f"shard '{target}' header row differs from VA·Live — content mismatch; NOT deleting")
    return int(dws.row_count)


def _autoshard_witness_if_full(sheet, tab_name, threshold_cells=WITNESS_SHARD_THRESHOLD_CELLS):
    """When VA·Live crosses `threshold_cells`, relocate `tab_name` (Schedule_Witness) to VA·Ops so the live
    workbook stays lean — automatically and safely. Returns (location, did_shard, reclaimed_cells):
      - location  : "ops" (witness now lives in VA·Ops) | "live" (unchanged — not full yet, or unmeasurable).
      - did_shard : True ONLY on the cycle the relocation actually completes (caller emits the single FYI).
    Location is DERIVED from where the tab actually is — NO state-cell flag (the old Sheet1!AD1 flag was one
    column past the 29-col grid and 400'd every cycle, audit #99). This is also why reconciliation can't
    strand: the move deletes the big tab (dropping `total` below threshold), so we check WHERE the tab is
    before we check whether the book is full (audit #98 / pre-push #11) — a sharded witness is simply "absent
    from VA·Live, present in VA·Ops", read back from reality each cycle. Fail-CLOSED: the ONLY paths that raise
    are BEFORE any delete (open VA·Ops / copy / verify), so a raise leaves the original intact in VA·Live."""
    # Where is the witness RIGHT NOW?
    try:
        src = sheet.worksheet(tab_name)
    except gspread.exceptions.WorksheetNotFound:
        src = None

    if src is None:
        # Not in VA·Live. Already sharded if it's in VA·Ops; otherwise it hasn't been created anywhere yet.
        ops = _open_book_by_key(sheet, OPS_WORKBOOK_ID)
        try:
            ops.worksheet(tab_name)
            return "ops", False, 0                        # already in VA·Ops — sharded, nothing to do, no FYI
        except gspread.exceptions.WorksheetNotFound:
            total = _workbook_total_cells(sheet)
            if total is not None and total >= threshold_cells:
                return "ops", True, 0                     # full + no tab anywhere → future writes go to VA·Ops
            return "live", False, 0                        # not full, not created yet → born in VA·Live

    # Witness is in VA·Live. Move it ONLY when the workbook is actually full.
    total = _workbook_total_cells(sheet)
    if total is None or total < threshold_cells:
        return "live", False, 0                          # unmeasurable or still lean — stays in VA·Live
    ops = _open_book_by_key(sheet, OPS_WORKBOOK_ID)      # raises → caller CRITICAL, witness untouched in VA·Live
    reclaimed = int(src.row_count) * int(src.col_count)
    try:
        old_id = ops.worksheet(tab_name).id              # replace any stale same-named tab in VA·Ops (idempotent)
    except gspread.exceptions.WorksheetNotFound:
        old_id = None
    props = src.copy_to(OPS_WORKBOOK_ID)
    requests = []
    if old_id is not None:
        requests.append({"deleteSheet": {"sheetId": int(old_id)}})
    requests.append({"updateSheetProperties": {
        "properties": {"sheetId": int(props["sheetId"]), "title": tab_name}, "fields": "title"}})
    ops.batch_update({"requests": requests})
    _verify_sharded_tab(ops, tab_name, src)              # RAISES unless the copy is confirmed intact (pre-delete)
    sheet.batch_update({"requests": [{"deleteSheet": {"sheetId": int(src.id)}}]})  # only NOW reclaim VA·Live
    return "ops", True, reclaimed                        # next cycle reads "absent from Live, present in Ops"


def run_sequential_turing_machine(df_past, *,
        bill_locations,
        last_seen_date,
        api_schedule_map,
        docket_memory,
        convene_times,
        _append_event,
        push_system_alert,
        source_miss_counts,
        _admin_recovery_index,
        _ministerial_codes,
        _vote_id_set,
        _refid_fanout,
        committee_modal_standing,
        adjourned_clock_by_date,
        _floor_miss_dates,
        desc_col,
        refid_col,
        _session_code_5d,
        _legislation_event_cache,
        _legislation_id_cache,
        _build_diagnostic_hint,
        _classify_refid,
        _normalize_refid,
        http_session,
        _floor_hit,
        _floor_miss):
    for _, row in df_past.iterrows():
        source_miss_counts["total_processed"] += 1
        # Tracks whether committee was resolved via Memory Anchor fallback
        # (rather than refid or lexicon). Drives the orthogonal
        # unsourced_anchor tag counter (which overlaps denominator buckets
        # intentionally — see docs/failures/gemini_review_patterns.md #31).
        anchor_applied = False
        # PR-B: populated for NO_SCHEDULE_MATCH / NO_CONVENE_ANCHOR rows
        # so X-Ray §9 can show *why* the miss happened without hand-
        # chasing through worker logs. Empty string for sourced rows.
        diagnostic_hint = ""
        bill_num = row['CleanBill']
        outcome_text = str(row[desc_col]).strip()
        outcome_lower = outcome_text.lower()
        date_str = row['ParsedDate'].strftime('%Y-%m-%d')

        # PR-C5.1: Malformed-row guard. HISTORY.CSV occasionally contains
        # rows whose History_description is just the chamber prefix ("S "
        # or "H ") with no verb attached, often paired with an empty
        # History_refid. Verified case: SB584 on 2026-02-10 carries three
        # rows — two real ("Senate committee offered" + "Failed to report
        # …") and one malformed ("S " with empty refid). The malformed
        # row has no action to classify, so it falls through KNOWN_NOISE
        # / KNOWN_EVENT into the UNKNOWN_ACTION tag path at line ~2477.
        # Pre-PR-C5 it landed in Sheet1 as Section 9 unclassified; post
        # PR-C5 the [memory anchor: admin] pattern routes it to
        # administrative, but Section 5's UNKNOWN_ACTION counter still
        # ticked at 1. Adding a NOISE pattern would be unsafe ("s "
        # substring-matches every "S Foo" Senate row). The right fix is
        # structural: detect the empty-after-strip case here, emit a
        # categorized DATA_ANOMALY alert (Zero-Trust visibility), and
        # drop. Bucketed under dropped_noise because these are upstream
        # data anomalies with no actionable content; the alert (not the
        # bucket label) carries the diagnostic distinction.
        # Gemini/Codex PR-C5.1 review (high/P1): outcome_text is already
        # `.strip()`-ed at the top of this block, so a raw HISTORY value
        # of "S " / "H " arrives here as "S" / "H" — startswith("S ") /
        # startswith("H ") with the trailing space then returns False
        # and the malformed row would NOT be dropped. The elif branch
        # catches the post-strip bare-prefix case explicitly.
        _outcome_remainder = outcome_text
        if _outcome_remainder.startswith(('H ', 'S ')):
            _outcome_remainder = _outcome_remainder[2:].strip()
        elif _outcome_remainder in ('H', 'S'):
            _outcome_remainder = ""
        if not _outcome_remainder:
            # A blank upstream row (LIS published a HISTORY row with no action text, just the chamber
            # prefix). We refuse to fabricate an action from it — but this is a routine UPSTREAM defect, so
            # count it and let the caller emit ONE benign summary post-loop, instead of N per-row WARNs that
            # pile up on the Health tab and read as scary (owner 2026-07-07). A genuinely novel malformation
            # (non-empty-but-unparseable) is a different path and still alerts.
            source_miss_counts["malformed_empty_history"] += 1
            source_miss_counts["dropped_noise"] += 1
            continue

        if outcome_text.startswith('H '): acting_chamber_prefix = "House "
        elif outcome_text.startswith('S '): acting_chamber_prefix = "Senate "
        else: acting_chamber_prefix = "House " if bill_num.startswith('H') else "Senate "

        if bill_num not in bill_locations: bill_locations[bill_num] = acting_chamber_prefix + "Floor"

        # --- MORNING RECONCILIATION ---
        if bill_num not in last_seen_date or last_seen_date[bill_num] != date_str:
            last_seen_date[bill_num] = date_str
            if date_str in docket_memory and bill_num in docket_memory[date_str]:
                scheduled_rooms = docket_memory[date_str][bill_num]
                for room in scheduled_rooms:
                    if acting_chamber_prefix.lower() in room.lower() or "joint" in room.lower():
                        bill_locations[bill_num] = room # Proactive Docket Heal
                        break

        # --- ACTION SCOPE: ABSOLUTES ---
        is_exec = any(ev in outcome_lower for ev in ["approved by governor", "vetoed by governor", "governor's substitute", "governor's recommendation", "governor:"]) and not (outcome_text.startswith('H ') or outcome_text.startswith('S '))
        is_absolute_floor = any(f in outcome_lower for f in ABSOLUTE_FLOOR_VERBS)
        # "conferee" alone (appointing names) = administrative, no time needed.
        # "conference report agreed" = floor vote, caught by is_absolute_floor above.
        is_conf = ("conferee" in outcome_lower or "conference report" in outcome_lower) and not is_absolute_floor

        if is_exec:
            event_location = "Executive Action"
            bill_locations[bill_num] = "Executive Action"
        elif is_absolute_floor:
            event_location = acting_chamber_prefix + "Floor"
            bill_locations[bill_num] = event_location # Force heal memory
        elif is_conf:
            event_location = "Conference Committee"
            bill_locations[bill_num] = "Conference Committee"
        else:
            # --- ACTION SCOPE: DYNAMIC & EXPLICIT ROOM MATCH ---
            committee_search_prefix = "Joint " if "joint" in outcome_lower or ("house" in outcome_lower and "senate" in outcome_lower) else acting_chamber_prefix

            # PHASE 1: Structural resolution via History_refid (primary key lookup)
            refid_committee = None
            if refid_col:
                raw_refid = str(row.get(refid_col, '')).strip()
                refid_committee, refid_source = resolve_committee_from_refid(raw_refid)
            # A row from the per-bill list carries LIS's action code, which names the committee even where the refid is
            # blank ("Assigned HAPP sub") or wrong. Without it such a row falls back to where the bill was last seen.
            coded_committee = committee_of_action_code(row.get(ACTION_CODE_COL))
            refid_committee = coded_committee or refid_committee
            sent_to = str(row.get(SENT_TO_COL) or "") if coded_committee else ""

            # PHASE 2: Text-based resolution via LOCAL_LEXICON (fallback)
            lexicon_committee = None
            for api_name, aliases in LOCAL_LEXICON.items():
                if api_name.startswith(committee_search_prefix) and any(alias and alias in outcome_lower for alias in aliases):
                    lexicon_committee = api_name; break

            # Determine action type
            is_referral = any(x in outcome_lower for x in ["referred", "assigned"]) and not any(x in outcome_lower for x in ["fail", "defeat", "strike"])
            is_report = any(x in outcome_lower for x in ["reported", "discharged"]) and not any(x in outcome_lower for x in ["fail", "defeat"])
            is_rerefer = is_report and ("rereferred" in outcome_lower or ("referred" in outcome_lower and "reported" in outcome_lower))
            destination_committee = None  # Used for rerefer: where the bill goes next

            # PHASE 3: Select the correct committee for each role
            # For "reported from X and rereferred to Y":
            #   - refid encodes X (the committee that voted/met)
            #   - lexicon may match X or Y depending on alias iteration order
            #   - We need: event_location = X (for time lookup), destination = Y (for state update)
            if is_report and refid_committee:
                # Refid is authoritative for the ACTING committee (where the vote happened)
                acting_committee = refid_committee
                # If also a rerefer, try to find the destination from text
                destination_committee = None
                if is_rerefer:
                    # Find destination after the LAST "referred to" in the full text.
                    # Previous logic split on "referred" which removed the word itself,
                    # making the regex unable to match. Fix: use rfind on the full string.
                    _ref_idx = outcome_text.lower().rfind('referred to')
                    _dest_search = outcome_text[_ref_idx:] if _ref_idx >= 0 else ''
                    dest_match = re.search(r'referred to\s+(?:Committee (?:on|for)\s+)?([A-Z][A-Za-z,\s&\-]+?)(?:\s*\(|\s*[;.]|\s*$)', _dest_search, re.IGNORECASE)
                    if dest_match:
                        dest_name_raw = dest_match.group(1).strip().rstrip(',').strip()
                        # Look up destination in LOCAL_LEXICON
                        for api_name, aliases in LOCAL_LEXICON.items():
                            if api_name.startswith(committee_search_prefix) and any(alias and alias in dest_name_raw.lower() for alias in aliases):
                                destination_committee = api_name; break
                matched_committee = acting_committee
            elif is_referral and not is_report:
                # Pure referral: refid = destination committee code, lexicon also finds destination
                matched_committee = refid_committee if refid_committee else lexicon_committee
            else:
                # All other actions: prefer refid, fall back to lexicon
                matched_committee = refid_committee if refid_committee else lexicon_committee

            if matched_committee:
                # === DOUBLE-ENTRY MISMATCH DETECTION (Categorized) ===
                # Instead of suppressing mismatches, categorize them by root cause.
                # Categories: PARENT_CHILD (INFO), TIMING_LAG (INFO), COMMITTEE_DRIFT (WARN)
                memory_room = bill_locations[bill_num]
                if "Floor" not in memory_room and matched_committee != memory_room and not is_referral:
                    mem_norm = normalize_room_key(memory_room)
                    match_norm = normalize_room_key(matched_committee)

                    # Category 1: PARENT_CHILD — subcommittee action within parent committee
                    # Validated via PARENT_COMMITTEE_MAP when available, name prefix fallback otherwise
                    is_parent_child = False
                    if PARENT_COMMITTEE_MAP:
                        # O(1) reverse lookup via pre-calculated NORM_TO_CODE map
                        mem_code = NORM_TO_CODE.get(mem_norm)
                        match_code = NORM_TO_CODE.get(match_norm)
                        if mem_code and match_code:
                            is_parent_child = (PARENT_COMMITTEE_MAP.get(mem_code) == match_code or
                                               PARENT_COMMITTEE_MAP.get(match_code) == mem_code)
                    if not is_parent_child:
                        # Fallback: name prefix (still valid for unregistered subcommittees)
                        is_parent_child = mem_norm.startswith(match_norm) or match_norm.startswith(mem_norm)

                    # Category 2: TIMING_LAG — agenda placement before referral records
                    is_timing_lag = "placed on" in outcome_lower and "agenda" in outcome_lower

                    # Route by category
                    if is_parent_child:
                        outcome_text = f"ℹ️ [PARENT_CHILD: Memory={memory_room}] " + outcome_text
                    elif is_timing_lag:
                        outcome_text = f"ℹ️ [TIMING_LAG: Memory={memory_room}] " + outcome_text
                    else:
                        outcome_text = f"⚠️ [COMMITTEE_DRIFT: Origin State was {memory_room}] " + outcome_text

                if sent_to == "sub":     # assigned to a subcommittee of the committee LIS's code names
                    event_location = bill_locations[bill_num] = coded_committee
                elif sent_to in COMMITTEE_CODE_MAP:   # acted here, and LIS says which committee has the bill now
                    event_location = coded_committee
                    bill_locations[bill_num] = COMMITTEE_CODE_MAP[sent_to]
                elif is_referral and "from" not in outcome_lower:
                    # Floor to Committee Referral
                    event_location = bill_locations[bill_num]
                    bill_locations[bill_num] = matched_committee # Update target
                elif is_report:
                    event_location = matched_committee # Distributed Checkpoint Heal (now refid-verified)
                    if is_rerefer and destination_committee:
                        bill_locations[bill_num] = destination_committee # Bill goes to new committee
                    else:
                        bill_locations[bill_num] = acting_chamber_prefix + "Floor"
                else:
                    event_location = matched_committee
                    bill_locations[bill_num] = matched_committee
            else:
                # Dynamic Nameless (Memory Anchor)
                event_location = bill_locations[bill_num]
                is_dynamic_verb = any(v in outcome_lower for v in DYNAMIC_VERBS)
                # Previously only dynamic verbs were tagged, leaving admin Memory-Anchor
                # rows indistinguishable from cleanly-resolved rows downstream
                # (silent source-miss — see docs/state/open_anti_patterns.md item #3).
                # Tag both paths with distinct markers so X-Ray can tell them apart.
                anchor_applied = "Floor" not in event_location
                if anchor_applied:
                    anchor_tag = "⚙️ [Memory Anchor]" if is_dynamic_verb else "📝 [Memory Anchor: admin]"
                    outcome_text = f"{anchor_tag} " + outcome_text
                # unsourced_anchor is incremented after time-resolution
                # (orthogonal tag counter). See
                # docs/failures/gemini_review_patterns.md #31.

                # Advance state if it was a nameless report (rare but possible)
                if any(x in outcome_lower for x in ["reported", "discharged"]) and not any(x in outcome_lower for x in ["fail"]):
                    bill_locations[bill_num] = acting_chamber_prefix + "Floor"

        # === NOISE FILTER (Positive Identification — see module-level constants) ===
        is_known_noise = any(n in outcome_lower for n in KNOWN_NOISE_PATTERNS)
        is_known_event = any(e in outcome_lower for e in KNOWN_EVENT_PATTERNS)

        if is_known_noise and not is_known_event:
            source_miss_counts["dropped_noise"] += 1
            continue  # Confirmed noise, safe to filter
        if not is_known_noise and not is_known_event:
            # UNKNOWN action type — flag but don't suppress
            outcome_text = f"❓ [UNKNOWN_ACTION] " + outcome_text

        # --- UI RENDERING & FUZZY MATCH ---
        event_location = event_location.strip()
        time_val = "Journal Entry"
        sort_time_24h = "23:59"
        status = ""
        # Origin tracks how time_val was resolved. Required by
        # docs/workflow/source_miss_visibility.md so downstream (X-Ray
        # Section 0) can filter silent defaults from concrete sources.
        origin = "journal_default"

        matched_api_key = find_api_schedule_match(
            api_schedule_map=api_schedule_map,
            date_str=date_str,
            event_location=event_location,
            outcome_text=outcome_text,
            acting_chamber_prefix=acting_chamber_prefix,
        )

        if matched_api_key:
            time_val = api_schedule_map[matched_api_key]["Time"]
            sort_time_24h = api_schedule_map[matched_api_key]["SortTime"]
            status = api_schedule_map[matched_api_key]["Status"]
            origin = "api_schedule"
            source_miss_counts["sourced_api"] += 1
            # Adopt parent committee's canonical name when a subcommittee
            # matched via parent fallback (e.g. "Courts of Justice-Civil" -> "Courts of Justice")
            matched_name = matched_api_key.split("_", 1)[1]
            if normalize_room_key(matched_name) != normalize_room_key(event_location):
                event_location = matched_name
            # PR-C7.1q: the matched committee meeting has NO concrete time
            # (LIS published it as "Time TBA"/empty). The row's text-based
            # committee attribution may be wrong — try the LegEvent's
            # AUTHORITATIVE CommitteeName: it may reveal a FLOOR action
            # mis-filed under a committee (→ convene time) or carry a real
            # timestamp. Only fires on a TBA row, only when CommitteeName is
            # known (not "?"), and only ADOPTS a concrete result — so it can
            # never make a TBA row worse. assumptions_audit #72.
            if _is_non_concrete_time(time_val):
                _ctx = _recover_time_via_legevent_committee(
                    _legislation_event_cache.get((bill_num, _session_code_5d)) or [],
                    date_str, acting_chamber_prefix.strip()[:1].upper(),
                    outcome_text, api_schedule_map, convene_times,
                    committee_modal_standing, adjourned_clock_by_date,
                )
                if _ctx is not None:
                    time_val, sort_time_24h, status, event_location, origin = _ctx
                    source_miss_counts["legevent_context_recovered"] += 1

        if "Floor" in event_location:
            anchor = convene_times.get(date_str, {}).get(acting_chamber_prefix.strip())
            if anchor:
                time_val, sort_time_24h, event_location = anchor["Time"], anchor["SortTime"], anchor["Name"]
                _floor_hit += 1
                # Origin/metric parity: if the row was already counted as
                # api_schedule, move it to sourced_convene so the row's
                # Origin field and the SYSTEM_METRICS counters agree.
                # See docs/failures/gemini_review_patterns.md #32.
                if origin == "api_schedule":
                    source_miss_counts["sourced_api"] -= 1
                source_miss_counts["sourced_convene"] += 1
                origin = "convene_anchor"
            else:
                _floor_miss += 1
                _floor_miss_dates[f"{date_str}_{acting_chamber_prefix.strip()}"] += 1
                if origin == "journal_default":
                    # PR-C7.1c: floor_miss → LegEvent time recovery.
                    # Closes the ~103 genuine-meeting residue
                    # PR-C7.1d measured (real floor votes — "conference
                    # report agreed", "read third time" — whose convene
                    # anchor was missing and which the journal_default
                    # LegEvent block below SKIPS because that gate is
                    # `origin == "journal_default"` and origin is about
                    # to become "floor_miss").
                    #
                    # SAFETY: gated on the structural router's verdict.
                    # The danger this gate defends against: H5601/S5601
                    # "Bill text as passed Senate (HB###ER)" rows match
                    # ABSOLUTE_FLOOR_VERBS ("passed senate") → forced
                    # to Floor → convene_anchor miss → would land here.
                    # Their LegislationEvent has a 4 AM document-batch
                    # timestamp, NOT a meeting time. Recovering them
                    # would write a wrong time on an admin row.
                    #
                    # The structural router routes those to "admin"
                    # via LIS's own ReferenceType (LegislationText) —
                    # cache-lookup, no network. We require route ==
                    # "meeting" (not just != "admin") so blank-route
                    # rows ALSO stay unrecovered: route unknown means
                    # the TTL backfill hasn't reached this bill yet
                    # or the bill has no LegEvent — either way, safer
                    # to leave NO_CONVENE_ANCHOR than to recover with
                    # a possibly-wrong time. Next cycle the cache
                    # populates and the route becomes "meeting" and
                    # the row recovers.
                    #
                    # HANG SAFETY: cache-lookup-only. The PR-C7
                    # pre-iteration hydration seeds the cache (real
                    # events OR negative cache via the Codex P1 fix)
                    # for every candidate bill in `legevent_candidate_bills`,
                    # which includes floor_miss bills. The resolver
                    # below short-circuits via the existing PR-C3.1
                    # negative-cache check — no network fetch from
                    # the row loop. The PR-C3 hang root cause cannot
                    # recur.
                    _floor_route = _route_for_row(
                        bill_num=bill_num,
                        session_5d=_session_code_5d,
                        action_date_str=date_str,
                        outcome_text=outcome_text,
                        acting_chamber_code=acting_chamber_prefix.strip()[:1].upper(),
                        legislation_event_cache=_legislation_event_cache,
                        ministerial_codes=_ministerial_codes,
                        admin_recovery_index=_admin_recovery_index,
                    )
                    _floor_recovered = None
                    if _floor_route == "meeting":
                        # PR-C7.1c review fold-in (Codex P1): pull time
                        # directly from the event cache, bypassing
                        # `_resolve_via_legislation_event_api`'s
                        # `LegislationID` gate. The route="meeting"
                        # verdict is ITSELF proof that the event cache
                        # has hydrated events for this bill (the route
                        # is computed from those events). The original
                        # resolver call regressed here whenever PR-C7's
                        # negative-cache seeding had set
                        # `_legislation_id_cache[(bill,session)] = ""`
                        # for a bill that was loaded from the persisted
                        # `LegEvent_Events` tab but not queued for
                        # rehydration this cycle (fresh / terminal).
                        # The new helper reads `_legislation_event_cache`
                        # directly with identical matching semantics —
                        # cache-only, no network, no `LegislationID`
                        # dependency — so recovery stays stable across
                        # cycles.
                        _cached_events = _legislation_event_cache.get(
                            (bill_num, _session_code_5d)
                        ) or []
                        _floor_recovered = _find_legevent_time_in_cache(
                            events=_cached_events,
                            bill_num=bill_num,
                            action_date_str=date_str,
                            outcome_text=outcome_text,
                            acting_chamber_code=acting_chamber_prefix.strip()[:1].upper(),
                            push_alert=push_system_alert,
                        )
                    if _floor_recovered is not None:
                        time_val, sort_time_24h, status = _floor_recovered
                        origin = "legislation_event"
                        source_miss_counts["sourced_legislation_event"] += 1
                        source_miss_counts["legislation_event_recovered"] += 1
                        source_miss_counts["legevent_floor_recovered"] += 1
                        # Back out the convene-gap counters so the
                        # post-loop report reflects only UNRECOVERED
                        # floor misses.
                        #
                        # PR-C7.1c review fold-in (Codex P2 + Gemini
                        # medium): decrement the per-combo Counter
                        # instead of `set.discard`. `discard` removed
                        # the combo entry entirely even when OTHER
                        # rows on the same date/chamber were still
                        # unrecovered, hiding them from the CONVENE
                        # GAP report. Decrementing the counter and
                        # only deleting the key when it drops to zero
                        # preserves the multiplicity Codex flagged.
                        _floor_miss -= 1
                        _combo_key = f"{date_str}_{acting_chamber_prefix.strip()}"
                        _floor_miss_dates[_combo_key] -= 1
                        if _floor_miss_dates[_combo_key] <= 0:
                            del _floor_miss_dates[_combo_key]
                    elif _floor_route == "executive":
                        # PR-C8.4b-1: an ACTION-REQUIRED governor action (veto "received" /
                        # recommendation) that ALSO tripped the floor-verb gate. It is NOT a
                        # floor-meeting miss — route_event matched it to a G79xx/G72xx/G73xx
                        # event, so it must surface on the Governor CALENDAR exactly like the
                        # main resolver's executive branch, NOT be tagged floor_miss → Ledger
                        # (which left route=="executive" rows physically in the ledger — a
                        # route/placement inconsistency caught by the post-merge worker run).
                        # Mirrors the main branch: executive_default origin, "🏛️ Governor"
                        # label, timeless flag, denominator bucket legevent_executive_placed.
                        source_miss_counts["legevent_executive_placed"] += 1
                        origin = "executive_default"
                        time_val = "🏛️ [GOVERNOR ACTION]"
                        sort_time_24h = "23:59"
                        event_location = "🏛️ Governor"
                        # This row is NOT a floor-meeting miss, so back out the convene-gap
                        # counters incremented at the top of the floor block (exactly as the
                        # recovery branch above does) — otherwise the post-loop CONVENE GAP
                        # report over-counts misses by these executive rows (Gemini #117).
                        _floor_miss -= 1
                        _combo_key = f"{date_str}_{acting_chamber_prefix.strip()}"
                        _floor_miss_dates[_combo_key] -= 1
                        if _floor_miss_dates[_combo_key] <= 0:
                            del _floor_miss_dates[_combo_key]
                    else:
                        # Concrete source miss: floor action with no convene anchor.
                        # Tag the row so it cannot masquerade as a clean row downstream.
                        time_val = "⏱️ [NO_CONVENE_ANCHOR]"
                        origin = "floor_miss"
                        source_miss_counts["floor_anchor_miss"] += 1
                        diagnostic_hint = _build_diagnostic_hint(
                            date_str, event_location, acting_chamber_prefix
                        )

        # PR-C3: LegislationEvent API as secondary time source. Fires
        # when (a) the Schedule API didn't yield a concrete time and
        # (b) the row is not a Floor action (Floor goes through
        # convene_anchor / floor_miss).
        #
        # PR-C7 (2026-05-03): the MEETING_VERB_TOKENS gate that PR-C3.1
        # added is REMOVED. The pre-iteration hydration phase has
        # already populated `_legislation_event_cache` for every
        # candidate bill in the queue (Tier A → B → C, capped at
        # LEGEVENT_FETCHES_PER_CYCLE). The resolver below is now a
        # cache-lookup-only operation for hydrated bills — no network
        # fetch, no rate-limit risk. For bills whose hydration was
        # deferred (overflow → next cycle), the cache key is absent
        # and the resolver short-circuits via its negative-cache logic.
        # The PR-C3 hang root cause (uncapped fetches in the row loop)
        # cannot recur because the row loop never fetches.
        #
        # Reason for dropping the verb gate: per the PR-C6.4 sizing
        # audit and PR-C6.3 verb dump, MEETING_VERB_TOKENS gated only
        # 0.1% of journal_default rows. The gate was effectively off
        # while creating the false expectation that LegEvent recovery
        # was happening for "all the bills it should." The structural
        # pivot (live-ready cache + drop gate) is the architecturally
        # correct fix: data-driven, not text-driven (CLAUDE.md #3).
        if origin == "journal_default":
            source_miss_counts["legislation_event_attempted"] += 1
            cache_key_pr_c7 = (bill_num, _session_code_5d)
            # Hits = cache has a non-empty events list (hydrated bill).
            # Misses = cache has empty list ([]) — either seeded for
            # overflow this cycle (PR-C7 negative cache) or fetched
            # empty in a prior cycle. Either way, the row loop will
            # NOT trigger a network fetch — the resolver short-
            # circuits via the existing PR-C3.1 cache check.
            if cache_key_pr_c7 in _legislation_event_cache and _legislation_event_cache[cache_key_pr_c7]:
                source_miss_counts["legevent_cache_hits"] += 1
            else:
                source_miss_counts["legevent_cache_misses"] += 1

            # PR-C7.1c review fold-in EXTENSION (Codex P1, journal_default
            # path): same negative-cache regression as the floor path.
            # When a bill's events were loaded from the persisted
            # `LegEvent_Events` tab (fresh/terminal — not queued for
            # rehydration this cycle), `_legislation_event_cache` has
            # real events but `_legislation_id_cache[(bill,session)]`
            # was seeded "" by the overflow handler at ~line 3205.
            # `_resolve_via_legislation_event_api()` short-circuits at
            # `if not legislation_id` BEFORE reading those cached
            # events, so journal_default recovery has been silently
            # FAILING for every fresh/terminal bill since PR-C7
            # (the dominant steady-state case, weeks of underrecovery).
            #
            # Mirror the floor fix: check the structural route; when
            # route=="meeting" (which is itself proof the event cache
            # is populated — the route was computed from it), use the
            # cache-direct helper. Otherwise fall through to the full
            # resolver (handles route="" cases where the cache may not
            # be populated and we WANT the LegislationID lookup chain).
            _le_result = None
            _row_route = _route_for_row(
                bill_num=bill_num,
                session_5d=_session_code_5d,
                action_date_str=date_str,
                outcome_text=outcome_text,
                acting_chamber_code=acting_chamber_prefix.strip()[:1].upper(),
                legislation_event_cache=_legislation_event_cache,
                ministerial_codes=_ministerial_codes,
                admin_recovery_index=_admin_recovery_index,
            )
            if _row_route == "meeting":
                _row_cached_events = _legislation_event_cache.get(
                    (bill_num, _session_code_5d)
                ) or []
                _le_result = _find_legevent_time_in_cache(
                    events=_row_cached_events,
                    bill_num=bill_num,
                    action_date_str=date_str,
                    outcome_text=outcome_text,
                    acting_chamber_code=acting_chamber_prefix.strip()[:1].upper(),
                    push_alert=push_system_alert,
                )
            if _le_result is None and _row_route == "admin":
                # PR-C7.1g (+ #66 review fold-in): route=="admin" means
                # LIS's own structural fields (ReferenceType / VoteTally /
                # Status) classify this action as administrative — it
                # belongs in Ledger Updates with NO meeting time. Don't run
                # the resolver, which would attach a ~4 AM document-batch
                # timestamp (e.g. on a "Bill text as passed" / "Governor's
                # Recommendation" event) — a structurally-WRONG time on the
                # lobbyist surface (Standard #3).
                #
                # Route the row to its OWN terminal origin "admin_default"
                # (NOT journal_default) so it does NOT fall into the
                # journal_default source-miss block below — that block counts
                # unsourced_journal (and once fired a per-row TIMING_LAG WARN,
                # dropped 2026-07-03 as a routine deferral flood — Standard #8).
                # admin_default keeps this row OUT of unsourced_journal entirely,
                # since it is STRUCTURALLY administrative (not merely unmatched) —
                # the distinction the counter should preserve (Gemini HIGH #66).
                # admin_default still collapses into 📋 Ledger Updates
                # (added to the collapse mask) and carries the visible
                # NO_SCHEDULE_MATCH marker (not the old silent "Journal
                # Entry"). It is NOT a concrete source (I3 ok) and NOT in
                # the unsourced-meeting set (I4 won't count it).
                #
                # Back out the top-of-block legislation_event_attempted
                # increment: a deliberate non-attempt is not a failed
                # attempt, so attempted−recovered stays the honest LIS
                # source-gap signal the X-Ray reads (Codex P2 #66).
                #
                # Timing note: while the LegEvent cache is still
                # re-hydrating (PR-C7.1e), most routes are "" (blank), NOT
                # "admin" — blank rows still hit the resolver below. This
                # gate only bites once a bill's events are cached AND
                # structurally admin, so it is correct-by-construction the
                # moment the cache fills.
                source_miss_counts["legevent_admin_skipped"] += 1
                source_miss_counts["legislation_event_attempted"] -= 1
                origin = "admin_default"
                time_val = "⏱️ [NO_SCHEDULE_MATCH]"
            elif _le_result is None and _row_route == "executive":
                # PR-C8.4b: an ACTION-REQUIRED governor action (veto G79xx / recommendation
                # G72xx/G73xx). Like the admin branch, this is a deliberate NON-attempt at time
                # resolution — there is no convened meeting, so the resolver would only stamp a
                # structurally-wrong ~4 AM document time (Standard #3). UNLIKE admin, it must
                # SURFACE ON THE CALENDAR, never the ledger: burying a veto/recommendation is the
                # catastrophic silent failure (owner decision 2026-06-11). executive_default is
                # deliberately NOT in the journal/Ledger collapse mask below, so it keeps a
                # "🏛️ Governor" committee label and renders on the calendar day, time-less.
                # classify_action maps route=="executive" -> the "executive" class, which is a
                # distinct (non-meeting) class and is therefore EXCLUDED from Section 9.
                # legevent_executive_placed mirrors legevent_admin_skipped: it is the DENOMINATOR
                # bucket for executive_default rows (timeless-by-design, no other bucket counts
                # them). The route-distribution counter legevent_route_executive is incremented
                # SEPARATELY in the route-counter block below (mirroring legevent_route_admin) —
                # do NOT increment it here too, or the route count double-counts.
                source_miss_counts["legevent_executive_placed"] += 1
                source_miss_counts["legislation_event_attempted"] -= 1  # deliberate non-attempt (mirror admin)
                origin = "executive_default"
                time_val = "🏛️ [GOVERNOR ACTION]"
                sort_time_24h = "23:59"
                event_location = "🏛️ Governor"
            elif _le_result is None:
                # Cache-direct didn't recover (route == "" with no cached
                # events, OR route == "meeting" but the cache helper
                # couldn't match — zero token overlap / midnight-only /
                # etc). Fall back to the full resolver, which preserves
                # today's journal_default behavior on every non-admin path
                # (and the LegislationID lookup chain for blank routes
                # where the cache may not be populated).
                _le_result = _resolve_via_legislation_event_api(
                    http_session=http_session,
                    bill_num=bill_num,
                    action_date_str=date_str,
                    outcome_text=outcome_text,
                    session_code_5d=_session_code_5d,
                    acting_chamber_code=acting_chamber_prefix.strip()[:1].upper(),
                    legislation_id_cache=_legislation_id_cache,
                    legislation_event_cache=_legislation_event_cache,
                    push_alert=push_system_alert,
                )
            if _le_result is not None:
                time_val, sort_time_24h, status = _le_result
                origin = "legislation_event"
                source_miss_counts["sourced_legislation_event"] += 1
                source_miss_counts["legislation_event_recovered"] += 1

        # PR-C7.1p: STRUCTURAL meeting-time recovery — the final fallback
        # before NO_SCHEDULE_MATCH. A committee report / floor procedural
        # action is stamped date-only in the LegEvent (so the timestamp
        # recovery above can't time it) yet DID happen in a meeting we hold a
        # time for. Recover it from the matched LegEvent's OWN CommitteeName
        # (→ that committee's scheduled meeting time) or, for a floor action
        # with no committee, the chamber's convene time. Dictionary-free
        # (no verb list). Gated on origin still being journal_default, so it
        # can ONLY add a time to an otherwise-timeless row — never alter an
        # existing resolution. See assumptions_audit #71.
        if origin == "journal_default":
            _ctx = _recover_time_via_legevent_committee(
                _legislation_event_cache.get((bill_num, _session_code_5d)) or [],
                date_str, acting_chamber_prefix.strip()[:1].upper(),
                outcome_text, api_schedule_map, convene_times,
                committee_modal_standing, adjourned_clock_by_date,
            )
            if _ctx is not None:
                time_val, sort_time_24h, status, event_location, origin = _ctx
                source_miss_counts["legevent_context_recovered"] += 1
                if origin == "api_schedule":
                    source_miss_counts["sourced_api"] += 1
                elif origin == "convene_anchor":
                    source_miss_counts["sourced_convene"] += 1
                elif origin == "derived_standing":
                    # FLAGGED assumed time (committee's modal standing pattern).
                    source_miss_counts["derived_standing"] += 1

        if origin == "journal_default":
            # No API match, no convene anchor, AND LegislationEvent
            # had nothing — the historic silent "Journal Entry" default
            # that PR#22's post-mortem flagged. Replace with a visible
            # marker and count it.
            time_val = "⏱️ [NO_SCHEDULE_MATCH]"
            source_miss_counts["unsourced_journal"] += 1
            diagnostic_hint = _build_diagnostic_hint(
                date_str, event_location, acting_chamber_prefix
            )
            # NO per-row WARN alert. A no-schedule-match deferral to Ledger is a
            # ROUTINE disposition, not an anomaly (Standard #8 — notify on genuine
            # anomalies, not "X happened"): the ONLY genuine anomaly here is a MEETING
            # action without a time, which I4 / meeting_unsourced tracks SEPARATELY. A
            # per-(date,committee,bill) alert never collapses across bills, so a full
            # re-derive floods the operator feed with hundreds of benign WARNs (the exact
            # flood the sibling admin_default path already suppresses, Gemini #66). The
            # row stays fully VISIBLE and non-silent — the [NO_SCHEDULE_MATCH] marker +
            # diagnostic_hint on the row + the unsourced_journal counter (trended on the
            # Health tab) carry the source-gap signal; the aggregate is a gauge, not 471
            # notifications. (Owner 2026-07-03: the Health alert feed read as alarming.)

        # Orthogonal tag counter: fires on every row where the Memory
        # Anchor committee fallback was applied, regardless of how the
        # time ultimately resolved. Intentionally overlaps with the
        # denominator buckets — see docs/failures/gemini_review_patterns.md #31.
        if anchor_applied:
            source_miss_counts["unsourced_anchor"] += 1

        # PR-C7.1b-1: record the structural router's calendar-vs-ledger
        # verdict for this row (cache-lookup-only, no network). This is
        # OBSERVABILITY ONLY — it does NOT change `Origin`, `Committee`,
        # or where the row lands; the X-Ray still classifies via text
        # until PR-C7.1b-2 consumes this column. Lets us verify the
        # route populates correctly in Sheet1 before touching the UI.
        legevent_route = _route_for_row(
            bill_num=bill_num,
            session_5d=_session_code_5d,
            action_date_str=date_str,
            outcome_text=outcome_text,
            acting_chamber_code=acting_chamber_prefix.strip()[:1].upper(),
            legislation_event_cache=_legislation_event_cache,
            ministerial_codes=_ministerial_codes,
            admin_recovery_index=_admin_recovery_index,
        ) or _route_from_own_fields(row.get(ACTION_CODE_COL), row.get(POINTS_AT_COL))
        if legevent_route == "meeting":
            source_miss_counts["legevent_route_meeting"] += 1
        elif legevent_route == "admin":
            source_miss_counts["legevent_route_admin"] += 1
        elif legevent_route == "executive":   # PR-C8.4b: action-required governor action
            source_miss_counts["legevent_route_executive"] += 1
        else:
            source_miss_counts["legevent_route_blank"] += 1

        # PR-C8.1 (SHADOW): structural refid identity for this row — telemetry ONLY,
        # consumes no description text and does NOT change routing/placement (Standard #3).
        _row_refid = _normalize_refid(row.get(refid_col, "")) if refid_col else ""  # float64/nan-proof
        _row_fanout = _refid_fanout.get((_row_refid, date_str), 0) if _row_refid.isdigit() else 0
        _refid_class = _classify_refid(_row_refid, fanout=_row_fanout,
                                       in_vote_csv=(_row_refid in _vote_id_set))
        source_miss_counts["refidclass_" + _refid_class.lower()] += 1

        _append_event({
            "RefidClass": _refid_class,
            "Date": date_str,
            "Time": time_val,
            "SortTime": sort_time_24h,
            "Status": status,
            "Committee": event_location,
            "Bill": bill_num,
            "Outcome": outcome_text,
            "AgendaOrder": 999,
            "Source": "CSV",
            "Origin": origin,
            "DiagnosticHint": diagnostic_hint,
            "LegEventRoute": legevent_route,
        })

    # Caller-initialised SCALAR accumulators: ints don't propagate back through the
    # call the way the mutable dicts/Counters do, so return them for the post-loop
    # reporting in run_calendar_update (Gemini #147 CRITICAL — the two use-before-
    # assign accumulators my first extraction's loaded-minus-stored proof wrongly
    # cleared because a `+=` both loads AND stores).
    return _floor_hit, _floor_miss


# A-1: bills-list DATA endpoint used to PROBE-verify authorization for a newly-active session (a 200 +
# non-empty body proves the WebAPIKey is authorized for that session's data; a 401/403 proves it is not).
_SESSION_PROBE_URL = "https://lis.virginia.gov/Legislation/api/getlegislationsessionlistasync"
# State cell holding the last probe-verified auto-followed session, e.g. "verified:20271". Distinct from V1
# (the sheet-session marker) — this records "we PROVED the key works for this new session", so the probe
# fires ONCE per new session, not every cycle. Sheet1 is a 26-col grid; S is col 19 (well within it).
SESSION_PROBE_CELL = "S2"


def session_follow_gate(active_code, http_session, worksheet=None):
    """A-1 (zero-touch, ban-safe): decide whether the LIVE worker may proceed for the Session-API-declared
    active session `active_code`. Returns (proceed: bool, halt_reason: str | None).

    Policy (docs/audits/fable_2026-07/autonomy_upgrades.md A-1):
      • Historical-authorized session (frozen 20251/20261) → proceed, no probe (already human-vetted).
      • Kill switch `AUTO_SESSION_FOLLOW=0` → do NOT follow; halt on any non-historical session (reverts to
        the old manual annual checkpoint; owner control preserved).
      • A NEW active session → probe ONCE (result cached in Sheet1!S2): one bills-list GET for that session;
        HTTP 200 + non-empty ⇒ verified → proceed + emit a one-time FYI (not action-required); 401/403 ⇒
        the key is genuinely unauthorized → HALT (the only remaining halt — a real anomaly, Standard #8);
        any other outcome (timeout/5xx/empty) ⇒ inconclusive → halt THIS cycle only, retry next cycle (do
        NOT cache, so a transient blip never sticks us).

    Ban-safe because it only ever probes the session LIS ITSELF declares active, exactly once, and stops the
    instant LIS refuses the key. Self-contained: uses its own lightweight gspread client for the S2 cell when
    no `worksheet` is supplied (mirrors the X1 halt path), so it works before the worker's main handle opens.
    Never raises — any internal error returns a conservative halt.
    """
    code = normalize_session_code(active_code)
    # 1. Frozen historical set → always fine, no probe.
    if is_historical_authorized(code):
        return True, None
    # 2. Kill switch → revert to the old halt-on-new-session checkpoint.
    if os.environ.get("AUTO_SESSION_FOLLOW", "1") == "0":
        return False, (f"AUTO_SESSION_FOLLOW=0 (kill switch): refusing to auto-follow new session {code}. "
                       f"Add it to lis_authorization.LIS_HISTORICAL_AUTHORIZED or unset the kill switch.")

    # Helper: read/write the S2 probe-cache cell, tolerating a missing main handle.
    def _probe_cell():
        if worksheet is not None:
            return worksheet
        creds = os.environ.get("GCP_CREDENTIALS")
        if not creds:
            return None
        gc = sheets_retry.authorize(Credentials.from_service_account_info(
            json.loads(creds), scopes=["https://www.googleapis.com/auth/spreadsheets"]))
        return gc.open_by_key(SPREADSHEET_ID).worksheet("Sheet1")

    try:
        ws = _probe_cell()
    except Exception as _cell_err:
        # Can't reach the cache — do NOT blindly proceed to a new session; halt this cycle (safe).
        return False, f"could not read the S2 probe cache ({type(_cell_err).__name__}: {_cell_err}); halting this cycle."

    # 3. Already probe-verified this session? Then proceed silently.
    already = ""
    if ws is not None:
        try:
            already = (ws.acell(SESSION_PROBE_CELL).value or "").strip()
        except Exception as _read_err:
            print(f"⚠️ A-1: couldn't read {SESSION_PROBE_CELL} ({_read_err}); will re-probe.")
    if already == f"verified:{code}":
        return True, None

    # 4. Probe the bills-list DATA endpoint for the new session (ONE request).
    print(f"🔎 A-1: new active session {code} (not historical) — probe-verifying the API key for it…")
    try:
        resp = http_session.get(_SESSION_PROBE_URL, headers=HEADERS, params={"sessionCode": code}, timeout=15)
    except Exception as _probe_err:
        return False, (f"probe request for session {code} failed ({type(_probe_err).__name__}: {_probe_err}) "
                       f"— inconclusive; halting this cycle, will retry next cycle.")
    if resp.status_code in (401, 403):
        return False, (f"🛑 LIS refused the API key for session {code} (HTTP {resp.status_code}). The key is "
                       f"NOT authorized for this session — halting to avoid a ban. This is the genuine "
                       f"'terms changed / key not carried forward' anomaly (Standard #8): review the portal.")
    if resp.status_code != 200:
        return False, (f"probe for session {code} returned HTTP {resp.status_code} — inconclusive; halting "
                       f"this cycle, will retry next cycle.")
    # 200 — confirm a non-empty body (an authorized-but-empty session would be odd; treat empty as inconclusive).
    try:
        body = resp.json()
        _bills = body.get("Legislations", body) if isinstance(body, dict) else body   # an empty list inside is empty too
        nonempty = bool(_bills)
    except ValueError as e:   # not JSON (requests raises a ValueError)
        print(f"⚠️ [API_FAILURE] the session probe's answer is not JSON ({e}); judged by whether it holds any text")
        nonempty = bool((resp.text or "").strip())
    if not nonempty:
        return False, (f"probe for session {code} returned 200 but an EMPTY body — inconclusive; halting this "
                       f"cycle, will retry next cycle.")

    # Verified. Cache it (so the probe fires once) and emit the one-time FYI.
    if ws is not None:
        try:
            ws.update_acell(SESSION_PROBE_CELL, f"verified:{code}")
        except Exception as _w_err:
            print(f"⚠️ A-1: couldn't persist {SESSION_PROBE_CELL}=verified:{code} ({_w_err}) — will re-probe next cycle (still safe).")
    _fyi = (f"ℹ️ Auto-followed LIS into session {code} (Session API declared it active; API-key probe "
            f"returned HTTP 200 with data). NO ACTION NEEDED — the workbook rolls over automatically (A-2). "
            f"Portal terms: re-review lis.virginia.gov/developers wording at your convenience "
            f"(docs/knowledge/lis_api_authorization.md). Kill switch: AUTO_SESSION_FOLLOW=0.")
    print(_fyi)
    notify_slack(_fyi)   # notify_slack catches + logs its own failures (no bare except:pass — CodeRabbit)
    return True, None


def _quiet_window_overlap_minutes(start_utc, end_utc, quiet_start_hour=23, quiet_end_hour=6, step_min=5):
    """Minutes of the interval [start_utc, end_utc] that fall inside the daily ET quiet window
    (default 11pm–6am ET, midnight-spanning). Used to compute the ACTIVE-HOURS portion of a cycle gap so a
    normal overnight self-throttle / quiet-hours skip (guardrail #5) is NOT mistaken for a missed-cycle
    outage — the gap detector's WARN used to fire every morning on the benign overnight span (owner report,
    2026-07-07). Walks the interval in small ET steps so it's DST-correct without hand-rolling boundary math
    (a multi-day gap is only a few hundred cheap steps). Pure except the tz lookup; unit-tested."""
    if end_utc <= start_utc or step_min <= 0:   # step_min<=0 would loop forever (Gemini #206)
        return 0.0
    et = pytz.timezone("America/New_York")
    total = 0.0
    step = timedelta(minutes=step_min)
    t = start_utc
    while t < end_utc:
        h = t.astimezone(et).hour
        if quiet_start_hour > quiet_end_hour:   # midnight-spanning window (the 23→6 default)
            in_quiet = (h >= quiet_start_hour) or (h < quiet_end_hour)
        else:                                   # within-day window (start < end) — don't invert (Gemini #206)
            in_quiet = quiet_start_hour <= h < quiet_end_hour
        if in_quiet:
            total += min(float(step_min), (end_utc - t).total_seconds() / 60.0)
        t += step
    return total


# Cycle-gap thresholds — MODULE-LEVEL so health_gap_test.py imports the SAME values (no drift; CodeRabbit
# #206). Compared against the ACTIVE-HOURS gap (raw minus the overnight-quiet overlap above), so a normal
# overnight self-throttle / quiet-hours skip reads ~0 excess and never alerts, while a real DAYTIME outage
# still fires. The cron is `*/15` self-throttling to ~3h off-season (EMPTY tier), so ~180 min is the expected
# off-season interval; thresholds are pure active-hours multiples (the quiet window is already subtracted).
SCHEDULE_CADENCE_MINUTES = 180             # expected off-season (EMPTY-tier) interval
QUIET_WINDOW_MINUTES = 7 * 60              # 11pm-6am ET overnight skip (informational)
GAP_WARN_MINUTES = SCHEDULE_CADENCE_MINUTES * 2       # 360 active min = ~2 missed daytime cycles
GAP_CRITICAL_MINUTES = SCHEDULE_CADENCE_MINUTES * 4   # 720 active min = ~4
GAP_STALE_DAYS = 30                        # cursor too old to trust for recovery
GAP_RECONCILIATION_MAX_DAYS = 7            # hard cap for Part C re-poll window


def run_calendar_update():
    with _lis_count_lock:
        lis_request_count["n"] = 0  # guardrail #4: reset the per-cycle request count at CYCLE start
    http_session = get_armored_session()  # (not in the factory — robust if more sessions get created; Gemini #156)
    # Phase timing (operational visibility + the speed-audit profile). Prints elapsed per
    # phase with real perf_counter() deltas (so it survives GitHub's buffered-stdout flush,
    # unlike log timestamps). Read the "⏱️ PHASE" lines to see where a ~20-min cycle goes.
    _phase_t0 = time.perf_counter()  # monotonic, immune to clock adjustments (Gemini #139)
    _phase_last = _phase_t0
    def _phase(label):
        nonlocal _phase_last
        _now = time.perf_counter()
        print(f"⏱️ PHASE {label}: {_now - _phase_last:.1f}s  (cumulative {_now - _phase_t0:.1f}s)")
        _phase_last = _now
    
    session_data, api_is_online, _session_auth_failed = get_active_session_info(http_session)

    tz = pytz.timezone('America/New_York')
    now = datetime.now(tz).replace(tzinfo=None)

    # Session-active flag for the sentinel's staleness gate (Gemini SRE C). Standard #1:
    # the LIS Session API's IsActive does NOT flip to False at sine die — it stays True
    # through the post-session interim (observed 2026-06-15: session 20261 still
    # IsActive=True ~6 weeks after its last action on 2026-05-05). IsActive alone
    # therefore over-reports "actively meeting", and the sentinel's freshness gate
    # false-fired the entire interim (newest action 29 business days old, S1=ACTIVE).
    # Gate it on the scheduled window too: ACTIVE only while LIS says active AND we are
    # at/before the session end (already +14d-buffered for the reconvened/veto session
    # in get_active_session_info). S1 must stay SCHEDULE-derived, never data-derived —
    # otherwise the very gate that reads it could never catch a frozen pipeline that
    # preserves last-known-good. See [[failures/assumptions_audit]] #90.
    _session_end = session_data.get("end") if session_data else None
    # 2026-12-26 (#204): "active" must also mean SITTING. LIS flags a session from prefiling in November, so the gate
    # failed over Christmas, and would have failed again each spring after the reconvened session. session_phase
    # narrows it to convening → last sitting day, from LIS's own session dates; anything unknown stays ACTIVE (strict).
    _session_phase = session_phase(
        now.date(), bool(session_data and session_data.get("is_active")),
        _session_end.date() if _session_end is not None else None,
        (session_data or {}).get("convenes"), (session_data or {}).get("last_day"))
    print(f"📅 Session phase: {_session_phase} (convenes {(session_data or {}).get('convenes') or 'unknown'}, "
          f"last sitting day {(session_data or {}).get('last_day') or 'unknown'})")
    alert_rows = []
    _alert_dedup_keys = set()

    # Source-miss visibility counters (see docs/workflow/source_miss_visibility.md).
    #
    # DENOMINATOR BUCKETS (mutually exclusive — sum to total_processed):
    #   sourced_api, sourced_convene, unsourced_journal, floor_anchor_miss, dropped_noise.
    #   Every HISTORY.CSV row enumerated lands in exactly one of these.
    #
    # ORTHOGONAL TAG COUNTERS (overlap with the denominator buckets — do NOT add
    # to the sum):
    #   unsourced_anchor — rows whose committee came from Memory Anchor fallback.
    #     Their time may still have been resolved via API or convene anchor, so
    #     these overlap with sourced_api / sourced_convene / unsourced_journal.
    #   dropped_ephemeral — rows removed by the post-loop ephemeral filter.
    #     These are a subset of (unsourced_journal ∪ floor_anchor_miss).
    #
    # X-Ray Section 0 renders the denominator buckets as the primary metric
    # and the tag counters below as side-metrics. See
    # docs/failures/gemini_review_patterns.md #31 / #32.
    source_miss_counts = {
        # Denominator buckets
        "total_processed": 0,       # actions visited in the main loop
        "sourced_api": 0,           # concrete API-schedule match (and no floor-anchor override)
        "sourced_convene": 0,       # floor action resolved via convene anchor
        "derived_standing": 0,      # FLAGGED assumed time from committee's modal standing schedule (#76)
        "sourced_legislation_event": 0,  # PR-C3: time recovered via LegislationEvent API fallback
        "unsourced_journal": 0,     # no schedule, no anchor, no LegislationEvent recovery, non-floor -> NO_SCHEDULE_MATCH
        "floor_anchor_miss": 0,     # Floor action with no convene anchor hit -> NO_CONVENE_ANCHOR
        "dropped_noise": 0,         # positive-noise filter drops (continue at noise filter)
        "malformed_empty_history": 0,  # blank upstream HISTORY rows (empty desc after chamber prefix) — benign; ONE summary alert post-loop, not N per-row WARNs (owner 2026-07-07)
        # Orthogonal tag counters (overlap with the above)
        "unsourced_anchor": 0,      # Memory Anchor committee fallback applied
        "dropped_ephemeral": 0,     # Post-loop ephemeral filter drops (subset of unsourced_*)
        # === ABC row-conservation terms (2026-07-31) ===
        # Registered here so the keys ALWAYS exist: if a cycle dies before the balance block, they publish
        # as 0 alongside rows_final=0, which reads as "nothing was written" — not as "all rows accounted
        # for". A key that only appears on success would make its own absence look like health.
        "dropped_placeholder_dup": 0,  # "No agenda listed." placeholder rows removed as duplicates
        "dropped_key_dup": 0,          # (Date,Committee,Bill) dedup drops
        "dropped_out_of_window": 0,    # rows outside the investigation viewport
        # === HISTORY.CSV window accounting (audit #172) ===
        # The date-window filter below dropped history rows with no counter, so "0 rows processed" could not be
        # told apart from "the source has nothing in this session window" (2026-12-15: the 20271 file held the
        # carried-over bills' 2026 history, every row dated before Nov 1 -> 0 processed, and the accuracy
        # sentinel read that as a router collapse). Conservation, checkable by any reader:
        #     history_rows_file == before + after + undated + in_window
        # `history_window_counted` is a separate presence flag (pre-push #15): 0/0/0 from a cycle that never
        # reached the filter must not read as "the file was empty".
        "history_window_counted": False,
        "history_rows_file": 0,        # HISTORY.CSV rows plus history_rows_filled, before the window
        "calendar_actions_behind": -1, # bills whose newest action on the bill page the calendar lacks; -1 = not judged, and an alert says why
        "calendar_actions_compared": 0,
        "calendar_floor_days_silent": 0,   # recent days a chamber met with no action by it; 0 = healthy
        "calendar_floor_days_judged": 0,   # ... out of this many
        "history_last_day_unproven": 0,    # bills whose newest action is as new as a frozen HISTORY.CSV itself
        "bills_place_unknown": 0,      # bills whose place now is unknown: a committee number we don't know, or a referral with no target
        "meetings_unlisted": -1,       # recent committee meetings whose bills we never listed ahead
        "history_rows_filled": 0,      # actions HISTORY.CSV lacks, added from Bill_Events; -1 = could not be read
        "history_rows_before_window": 0,
        "history_rows_after_window": 0,
        "history_rows_undated": 0,     # HistoryDate unparseable: dropped by the filter, now counted + alerted
        "history_rows_in_window": 0,   # the filter's OWN output -- not total_processed, which in the incremental
                                       # path counts only changed bills' rows (Codex on #304)
        "history_newest_date": "",     # newest parseable HistoryDate in the file (YYYY-MM-DD), any window
        "rows_final": 0,               # rows actually written to Sheet1
        "balance_residual": 0,         # rows_in - rows_final - accounted drops; MUST be 0
        # Stamped so a READER can tell "this sheet predates the counters" from "a current worker ran and
        # failed to count". Without it, both look identical (a missing key) and the only safe reading is
        # to fail — which would mean a guaranteed-red gate for the whole migration window.
        "worker_version": WORKER_OUTPUT_LOGIC_VERSION,
        # PR-C1: write-time chokepoint telemetry (see _append_event below)
        "invariant_violations": 0,  # Rows that failed I1/I2/I3 at append time
        "meeting_unsourced": 0,     # Meeting-verb outcome with Origin in {journal_default, floor_miss}
        # NB (PR-hardening1b-1): the unconfirmed-row count is NOT a source_miss_counts key — it can
        # only be computed over final_df (post ephemeral-filter + dedup), which is built AFTER the
        # SYSTEM_METRICS JSON is serialized, so a key here would publish a stale 0. It's a local
        # (`_unconfirmed`) computed late and consumed by the Y3 spike alert; ray2 publishes the
        # 'unconfirmed' count from the sheet, and Y3 records the ratcheted value.
        # PR-C1 review-fix (Gemini): orthogonal-tag counter that is the true
        # denominator for the circuit breaker's violation-rate threshold. It
        # counts ONLY rows that actually reached _append_event (so ~system
        # rows + bill rows), which is the universe where invariants COULD
        # have been violated. Using the pipeline-level total_processed here
        # would be wrong because total_processed also counts rows that died
        # before append (noise drops, etc.), inflating the denominator and
        # making the rate threshold less sensitive. Kept orthogonal so
        # existing denominator-bucket math (sourced_api + sourced_convene +
        # ... = total_processed) stays intact.
        "rows_appended": 0,
        # PR-C2 Part B (Gemini review): witness observability.
        #   witness_location_backfills — count of CHANGED deltas suppressed
        #     because the ONLY field that changed was Location going empty
        #     → populated. These are the expected one-time migration burst
        #     after Location was introduced as a tracked field; surface the
        #     count so the burst is visible but quiet.
        #   witness_rows — size-of-tab read (first-column length, incl.
        #     header) captured after the append so the canary threshold
        #     and the L3b prune lag are observable.
        "witness_location_backfills": 0,
        "witness_rows": -1,
        # PR-C3 telemetry: orthogonal counters for the LegislationEvent
        # fallback. `legislation_event_attempted` increments every time we
        # call the fallback (i.e. find_api_schedule_match returned no
        # concrete time AND the row isn't a Floor action). `..._recovered`
        # is the subset that actually returned a usable time. The delta
        # (attempted - recovered) is the row count we still cannot source
        # from any API (true Class-1 unrecoverable). Independent of the
        # `sourced_legislation_event` denominator bucket so the bucket
        # math (sum = total_processed) stays clean.
        "legislation_event_attempted": 0,
        "legislation_event_recovered": 0,
        # PR-C7 telemetry: cross-cycle persistent LegEvent cache. These are
        # ORTHOGONAL to the denominator buckets (don't change bucket math).
        # Bank-grade visibility per CLAUDE.md Standard #4: every cache
        # decision is observable in SYSTEM_METRICS.
        "legevent_cache_loaded_bills":  0,  # bills meta loaded from sheet
        "legevent_cache_loaded_events": 0,  # events loaded from sheet
        "legevent_tier_a_uncached":     0,  # uncached bills (cold-start surface)
        "legevent_tier_b_hash_changed": 0,  # cache exists, HISTORY mutated
        "legevent_tier_c_ttl_expired":  0,  # cache exists, hash same, > TTL
        "legevent_skipped_terminal":    0,  # bills short-circuited (terminal)
        "legevent_skipped_fresh":       0,  # bills skipped (cache fresh)
        "legevent_fetched_this_cycle":  0,  # actual fetches performed
        "legevent_hydration_queued":    0,  # bills needing fetch but over cap
        "legevent_cache_hits":          0,  # row-level: cache has events for this bill
        "legevent_cache_misses":        0,  # row-level: cache has empty list (seeded or fetched-empty)
        "legevent_overflow_no_fetch":   0,  # cycle-level: bills seeded with negative cache
                                            # to suppress row-loop network fetches (Codex P1
                                            # + Gemini critical review fix)
        # PR-C7.1b-1 observability: distribution of the structural router's
        # LegEventRoute verdict across HISTORY-derived rows. Surfaced in the
        # metrics line so the calendar-vs-ledger split (the validated
        # 943-admin / 103-meeting collapse) is visible in the WORKER LOG —
        # no Sheet access needed. "blank" = router had no cached event for
        # the row yet (TTL backfill incomplete); should fall over cycles.
        "legevent_route_meeting": 0,
        "legevent_route_admin":   0,
        "legevent_route_executive": 0,   # PR-C8.4b: action-required governor action -> calendar
        "legevent_route_blank":   0,
        # PR-C8.1: distribution of the structural refid-class (classify_refid) across
        # HISTORY-derived rows. Now LIVE on the lobbyist path: classify_action routes
        # BATCH_NOTICE/COMMITTEE_REF (C8.2) and SINGLETON_DOC (C8.4a) -> administrative;
        # VOTE_UNMATCHED/UNKNOWN/EMPTY SURFACE (unconfirmed). This counter is the native-side
        # telemetry of that distribution.
        "refidclass_vote_committee": 0,
        "refidclass_vote_floor":    0,
        "refidclass_batch_notice":  0,
        "refidclass_singleton_doc": 0,
        "refidclass_committee_ref": 0,
        "refidclass_vote_unmatched": 0,   # PR-C8.4a: len>=7 vote-id-shaped refid NOT in VOTE.CSV (anomaly -> surface)
        "refidclass_document":      0,    # PR-C8.4c: bill-version document refid (\d+[A-Z]) -> admin
        "refidclass_unknown_refid": 0,
        "refidclass_empty":         0,
        # PR-C7.1l: count of runtime-derived ministerial EventCodes (event
        # types that never carry a vote or a real meeting time → ledger).
        "legevent_ministerial_eventtypes": 0,
        # PR-C7.1n: count of LIS EventType-reference descriptions that recover an
        # admin route for date-drift-blank rows (governor/conference/reconvene).
        "legevent_admin_recovery_descs": 0,
        # PR-C7.1c: floor_miss → LegEvent time recovery. Counts rows that
        # would have been tagged ⏱️ [NO_CONVENE_ANCHOR] (floor action,
        # convene anchor missing) but were rescued by LegEvent because the
        # structural router confirmed they're real meetings (route ==
        # "meeting"). Admin-routed floor-text rows (H5601/S5601 "Bill text
        # as passed") are NOT rescued — those have document-batch times,
        # not meeting times. Closes the ~103 genuine-meeting residue
        # PR-C7.1d measured.
        "legevent_floor_recovered": 0,
        # PR-C7.1p: timeless meeting rows recovered via the LegEvent's own
        # CommitteeName (→ committee schedule time) or chamber ActorType
        # (→ convene time) — the structural join, no verb list.
        "legevent_context_recovered": 0,
        # PR-C7.1g: journal_default rows whose structural route is "admin"
        # and which we therefore did NOT attempt to time-recover (skipping
        # the fallback resolver so an admin action doesn't get a wrong
        # document-batch timestamp). They land in Ledger Updates, correctly
        # timeless. Visible here so the "we chose not to recover" decision
        # isn't silent (Standard #4).
        "legevent_admin_skipped": 0,
        # PR-C8.4b: DENOMINATOR bucket for executive_default rows (action-required governor
        # actions — veto/recommendation — placed on the calendar, timeless by design). Mirrors
        # legevent_admin_skipped: no sourced_*/unsourced_* bucket counts these, so it must be in
        # the denominator sum or the X-Ray's "Denominator drift" check trips (Gemini #116).
        "legevent_executive_placed": 0,
        # PR-C7.1j: secondary split-action rows that inherited their meeting's
        # time+committee from a same-(Bill,Date) resolved sibling.
        "sibling_inherited": 0,
        # PR #184 (off-season interim window): COMMITTEE Schedule meetings dropped because they fall BEYOND
        # the effective scrape window's upper bound. This is the runtime check that validates the
        # INTERIM_FORWARD_WINDOW horizon isn't too short (Standard #1): a non-zero count means a committee
        # meeting was past the horizon — a potential hidden meeting — and a WARN fires alongside, so the
        # window drop is never silent (pre-push audit #9 / Standard #4).
        "schedule_beyond_window": 0,
        # Health-observability: drift-canary GREEN-STATE. The five upstream-vocabulary
        # canaries (status grouping / governor codes / refid shapes / schedule types /
        # reference types) already ALERT on drift, but they emit nothing when clean — so
        # the Health tab cannot distinguish "actively checked, all clear" from "the canary
        # itself never ran." Record each one's outcome so the operator sees the watchers
        # are ALIVE, not just silent. Encoding (sentinel-safe per CLAUDE.md audit #15):
        #   -1 = couldn't determine this cycle (not run / errored / upstream fetch failed)
        #    0 = ran, ZERO drift (the all-clear)
        #    N = ran, N novel value(s) — drift (the existing alert also fired)
        # -1 is never a legitimate drift count (counts are ≥0), so it is a collision-free
        # "absent" sentinel; the front-end renders -1 as "?" (unknown), never false-green.
        "canary_status_grouping":     -1,
        "canary_governor_eventcodes": -1,
        "canary_refid_shape":         -1,
        "canary_scheduletype":        -1,
        "canary_referencetype":       -1,
        # Source-feed freshness: age (MINUTES) of the HISTORY.CSV blob = now - its Last-Modified.
        # The honest answer to "is a bill going stale?" in a bulk-re-derive architecture: bills go
        # stale together when the SOURCE blob stalls, which the cycle clock can't see. -1 = unknown
        # (no Last-Modified this cycle) — sentinel-safe (an age is never negative), never false-fresh.
        "history_blob_age_min":       -1,
        "vote_blob_age_min":          -1,  # unknown until this run reads the source stamp
    }

    def push_system_alert(message, status="ALERT", category=None, severity=None, dedup_key=None):
        """Append a row to alert_rows for Bug_Logs/Sheet1 surfacing.

        category: one of TIMING_LAG, PARENT_CHILD, COMMITTEE_DRIFT, API_FAILURE,
                  DATA_ANOMALY, UNKNOWN (CLAUDE.md Standard #4).
        severity: INFO, WARN, CRITICAL.
        dedup_key: optional stable key; duplicate keys are dropped so a repeated
                   miss doesn't flood alert_rows. Use None to allow every call.
        """
        if dedup_key is not None:
            if dedup_key in _alert_dedup_keys:
                return
            _alert_dedup_keys.add(dedup_key)
        tagged = message
        if category or severity:
            sev = (severity or "WARN").upper()
            cat = (category or "UNKNOWN").upper()
            tagged = f"[{sev}:{cat}] {message}"
        alert_rows.append({
            "Date": now.strftime("%Y-%m-%d"),
            "Time": now.strftime("%I:%M %p"),
            "SortTime": now.strftime("%H:%M"),
            "Status": status,
            "Committee": "System Status",
            "Bill": "SYSTEM_ALERT",
            "Outcome": tagged,
            "AgendaOrder": -99,
            "Source": "SYSTEM",
            "Origin": "system_alert",
            "DiagnosticHint": "",
        })
        # Mirror CRITICAL ops alerts to Slack (dormant until SLACK_WEBHOOK_URL is
        # set). CRITICAL-only BY DESIGN — WARN/INFO stay in the in-sheet log so the
        # channel carries only "stop and look" events (breaker trip, auth failure,
        # I1–I3 data anomalies). We are past the dedup gate above, so a repeated
        # CRITICAL with the same dedup_key won't double-post within a cycle.
        if (severity or "").upper() == "CRITICAL":
            notify_slack(f"🚨 *VA · Calendar · Update* [{(category or 'UNKNOWN').upper()}]\n{message}")

    # PR-C1: single chokepoint for every master_events.append in this run.
    # All 5 append sites route through here so write-time invariants fire in
    # ONE place, and the mass-violation circuit breaker downstream has a
    # concrete counter to watch. Closes over master_events, source_miss_counts,
    # push_system_alert from the enclosing scope — no args needed at call
    # sites, so the diff at each call site is just a function-name swap.
    #
    # Invariants (violations tag + alert, do NOT drop the row — visibility
    # beats silence; the circuit breaker watches the rate):
    #   I1 schema        — all 11 required columns present
    #   I2 origin_enum   — Origin in VALID_ORIGINS
    #   I3 time/origin   — concrete-source Origins cannot carry a [NO_*] Time
    #   I4 meeting_verb  — telemetry only: outcome carries a meeting verb
    #                      AND Origin is unsourced → increment
    #                      meeting_unsourced (what the breaker watches).
    _VALID_ORIGINS = {
        "api_schedule", "convene_anchor", "journal_default",
        "floor_miss", "system_alert", "system_metrics",
        # PR-C3: secondary time source via LegislationEvent API. Used when
        # the Schedule API has no concrete-time entry for the parent
        # committee (Class-1 bug class). Treated as a CONCRETE source for
        # I3 below.
        "legislation_event",
        # PR-C7.1g (#66 fold-in): journal_default rows the structural router
        # classifies as administrative (route=="admin") whose resolver we
        # deliberately skip (no wrong document-batch time). NOT a concrete
        # source (I3 exempt) and NOT an unsourced meeting miss (I4 exempt) —
        # a timeless admin row that collapses into 📋 Ledger Updates.
        "admin_default",
        # PR-C8.4b: an action-required governor action (veto / recommendation) routed
        # "executive" by route_event. Like admin_default it carries no concrete meeting time
        # (I3-exempt: not in the I3 origin set) and is not an unsourced-meeting miss (I4-exempt:
        # not in _UNSOURCED_ORIGINS_FOR_METRICS). UNLIKE admin_default it does NOT join the
        # Ledger collapse mask — it SURFACES on the calendar under a "🏛️ Governor" label.
        "executive_default",
        # PR-FC1 (forward calendar): a Schedule-API meeting that hasn't
        # happened yet (meeting_date > today). Carries a real scheduled Time
        # (not a [NO_*] tag) so it is NOT I3-exempt-only; registered here so
        # the row-generation increment (PR-FC1b) can emit it without tripping
        # the I2 origin-enum invariant. No producer yet — registration only.
        "scheduled_future",
        # PR-C7.1j: a timeless meeting-routed row (a secondary split-action
        # like "Rereferred to Y") that inherited its meeting's Time/Committee
        # from a same-(Bill, Date) resolved sibling. Carries a REAL time, so
        # it IS a concrete source for I3 (cannot carry a [NO_*] Time) and does
        # NOT collapse into Ledger Updates.
        "sibling_meeting",
        # #76 (Section-9=0): the FLAGGED last-resort derived time (SJ209 → 5:34 PM,
        # a committee's modal standing pattern + the published adjournment), surfaced
        # in the X-Ray's "DERIVED / ASSUMED" block — never hidden, never a hard fact.
        # It carries a REAL (assumed) clock time, never a [NO_*] tag, so it does not
        # violate I3. It was emitted in production (origin counter `derived_standing=1`)
        # but never registered here, so the single SJ209 row tripped a FALSE I2 every
        # cycle (the persistent invariant_violations=1). Registering it = 0.
        "derived_standing",
    }
    _REQUIRED_KEYS = {
        "Date", "Time", "SortTime", "Status", "Committee", "Bill",
        "Outcome", "AgendaOrder", "Source", "Origin", "DiagnosticHint",
    }
    _UNSOURCED_ORIGINS_FOR_METRICS = {"journal_default", "floor_miss"}

    # PR-C8.1b (SHADOW): (date_committee) -> ScheduleTypeID, built from the raw Schedule API
    # after the fetch below; lets _append_event stamp the structural ScheduleClass on
    # api_schedule rows without an API_Cache schema migration. Bound here so the closure
    # captures it; empty until populated (early non-schedule appends see "" -> SCHED_OTHER).
    _schedule_typeid_by_key = {}
    # EVERY live ScheduleTypeID seen on the raw Schedule API this cycle (not just the keyed-map values,
    # which are last-wins per (date,committee) and drop non-committee entries) — the drift monitor's
    # input, so a new id on ANY entry is caught (CodeRabbit #180).
    _live_schedule_type_ids = set()
    # §7.2 (calendar_chain_ordering): (date_committee) -> structural TIME CLASS for the meeting —
    # "concrete" (LIS published its own clock) | "relative_resolved" (prose dependency the date-aware
    # resolver anchored to a real clock) | "relative_unresolved" (prose dependency whose anchor could
    # NOT be resolved — the front end surfaces these to the TOP of the day + highlights them, instead
    # of a silently-wrong end-of-day position) | "" (TBA / no published time). Same keyed-map +
    # _append_event stamping pattern as ScheduleClass (PR-C8.1b) — no API_Cache migration.
    _time_class_by_key = {}

    def _append_event(event):
        """PR-C1 write-time chokepoint. See comment block above for invariants."""
        bill_id = event.get("Bill", "?")
        date_id = event.get("Date", "?")

        # PR-C7.1b-1: LegEventRoute is an ADDITIVE, observability-only
        # column carrying the structural router's calendar-vs-ledger
        # verdict ("meeting"/"admin"/"") for this row. NOT in
        # _REQUIRED_KEYS (so a caller that doesn't set it doesn't trip the
        # I1 schema-violation counter); defaulted here so every row has
        # the column. This PR ONLY records the route — it does NOT change
        # row placement; the X-Ray still classifies via text until
        # PR-C7.1b-2 consumes this column. Lets us prove the route
        # populates correctly in Sheet1 before touching the UI.
        event.setdefault("LegEventRoute", "")
        # PR-C8.1 (SHADOW): additive refid-class column; defaulted so every row has it.
        event.setdefault("RefidClass", "")
        # PR-C8.1b (SHADOW): additive schedule-class column. For api_schedule-origin rows,
        # derive the structural class from the Schedule API's ScheduleTypeID (LIS's own
        # integer typing — NO prose), looked up by the row's (date, committee) key. Other
        # rows get "" (their class comes from LegEventRoute/RefidClass).
        if "ScheduleClass" not in event:
            if event.get("Origin") in ("api_schedule", "scheduled_future"):
                # normalize_room_key on BOTH sides makes the join phrasing-invariant (Gemini #112 HIGH)
                _lookup_key = f"{event.get('Date', '')}_{normalize_room_key(event.get('Committee', ''))}"
                _sc = _classify_schedule_type(_schedule_typeid_by_key.get(_lookup_key, ""))
                # source_miss_counts is a plain dict (not Counter), and these keys are NOT
                # pre-initialized (unlike refidclass_*) — .get() avoids a KeyError crash.
                _key = "scheduleclass_" + _sc.lower()
                source_miss_counts[_key] = source_miss_counts.get(_key, 0) + 1
                event["ScheduleClass"] = _sc
            else:
                event["ScheduleClass"] = ""
        # §7.2: additive TimeClass column (concrete | relative_resolved | relative_unresolved | "").
        # Stamped for schedule-sourced rows by the same (date, normalized-committee) join ScheduleClass
        # uses; other rows get "" (their time provenance is already carried by Origin). NOT in
        # _REQUIRED_KEYS — additive, display-only; the front end sorts relative_unresolved meetings to
        # the top of the day + highlights them (owner 2026-06-30, calendar_chain_ordering §7.2).
        if "TimeClass" not in event:
            if event.get("Origin") in ("api_schedule", "scheduled_future"):
                _tc_lookup = f"{event.get('Date', '')}_{normalize_room_key(event.get('Committee', ''))}"
                event["TimeClass"] = _time_class_by_key.get(_tc_lookup, "")
            else:
                event["TimeClass"] = ""

        # I1: schema completeness. Fill missing keys with "" so downstream
        # pandas/serialization stays happy, but count + alert so the gap is
        # never silent.
        missing = _REQUIRED_KEYS - set(event.keys())
        if missing:
            for k in missing:
                event[k] = ""
            source_miss_counts["invariant_violations"] += 1
            push_system_alert(
                f"I1 schema violation on append: missing {sorted(missing)}; "
                f"bill={bill_id} date={date_id}",
                status="CRITICAL",
                category="DATA_ANOMALY",
                severity="CRITICAL",
                dedup_key=f"I1::{bill_id}::{date_id}",
            )

        # I2: Origin must be in the declared enum. An unrecognized value
        # means a code path set Origin to something the pipeline doesn't
        # know how to handle downstream (Ledger collapse, viewport exempt,
        # X-Ray Section 0). Tag + alert; do not rewrite.
        origin = event.get("Origin", "")
        if origin not in _VALID_ORIGINS:
            source_miss_counts["invariant_violations"] += 1
            push_system_alert(
                f"I2 origin enum violation: Origin='{origin}' not in "
                f"{sorted(_VALID_ORIGINS)}; bill={bill_id} date={date_id}",
                status="CRITICAL",
                category="DATA_ANOMALY",
                severity="CRITICAL",
                dedup_key=f"I2::{origin}::{bill_id}",
            )

        # I3: time/origin parity. If we claimed a concrete source
        # (api_schedule / convene_anchor) the Time cannot be a [NO_*] tag —
        # that combination means the matcher's return value got lost
        # somewhere on the way to the append. Catch it at write time.
        # derived_standing carries a REAL (assumed) clock time (#76), never a [NO_*] tag — so it's a
        # concrete-time source too; included here to ENFORCE that (CodeRabbit on #176), catching a
        # regression where the derived time goes missing, not just registering the origin for I2 above.
        # Normalize the RAW Time before the check \u2014 str(None)/str(pd.NA) -> "None"/"<NA>" are non-empty,
        # which would disguise a concrete-origin row that LOST its time and let it skip this guard
        # (CodeRabbit on #176). A missing/empty time on a concrete origin is itself an I3 violation.
        raw_time = event.get("Time", "")
        time_val = "" if pd.isna(raw_time) else str(raw_time).strip()
        if origin in {"api_schedule", "convene_anchor", "legislation_event", "sibling_meeting", "derived_standing"} and (not time_val or time_val.startswith("\u23f1\ufe0f [NO_")):
            source_miss_counts["invariant_violations"] += 1
            push_system_alert(
                f"I3 time/origin parity violation: Origin='{origin}' but "
                f"Time='{time_val}'; bill={bill_id} date={date_id}",
                status="CRITICAL",
                category="DATA_ANOMALY",
                severity="CRITICAL",
                dedup_key=f"I3::{origin}::{bill_id}::{date_id}",
            )

        # I4: meeting-unsourced telemetry — the circuit breaker's Section-9-regression signal.
        # PR-hardening2: now STRUCTURAL. The Section-9-bug shape is "the router classified this row
        # a meeting (LegEventRoute == 'meeting') but the worker could not source a time for it
        # (origin in the unsourced set)". This replaces the VA-English MEETING_VERB_TOKENS proxy
        # (Standard #3/#6 — no prose, scales to 50 states) and is a STRICTER detector: it watches
        # the router's own structural verdict, not a hand-listed verb, so it catches a timeless
        # meeting whatever its wording. Steady state = 0 (Section 9 = 0), so the Y2 delta-breaker
        # becomes a true Section-9-regression detector. (Blank-route rows during cold-start
        # hydration aren't counted — but the breaker watches the DELTA, and a hydration transient
        # is not a regression; the route is set once the cache is warm.)
        # event["LegEventRoute"] is guaranteed present (setdefault above) and already a normalized
        # route_event verdict ("meeting"/"admin"/"executive"/""), so compare it directly — same as
        # the route-counter block. No redundant str/strip/lower on this per-row hot path (Gemini #119).
        if origin in _UNSOURCED_ORIGINS_FOR_METRICS and event.get("LegEventRoute") == "meeting":
            source_miss_counts["meeting_unsourced"] += 1

        # NB: unconfirmed_rows is counted AFTER the loop over the FINAL written rows (final_df),
        # NOT here — _append_event is PRE the ephemeral-filter + dedup, so a per-row count here
        # over-counts by rows that get dropped before the sheet write (PR-hardening1b-1).

        # Breaker denominator (PR-C1 review-fix, Gemini). Count AFTER the
        # invariant checks so rows_appended tracks the chokepoint's actual
        # throughput, including rows that tripped an invariant (they still
        # append — visibility beats silence). rate = violations / appended
        # is then the true "what fraction of chokepoint rows failed", not
        # "what fraction of pipeline entries failed".
        source_miss_counts["rows_appended"] += 1
        master_events.append(event)

    if not session_data:
        print("🚨 CRITICAL: Failed to retrieve active session. Proceeding in OFFLINE mode.")
        if _session_auth_failed:
            # A 401/403 on the gateway = the WebAPIKey was rotated/revoked. This will
            # NOT self-heal — every cycle stays offline-degraded until a human updates
            # API_KEY / LIS_PUBLIC_API_KEY. Distinct CRITICAL so it can't hide inside
            # the transient-outage OFFLINE noise (fallback-liveness, audit #52).
            push_system_alert(
                "🔑 LIS API AUTH FAILURE (HTTP 401/403): the WebAPIKey was likely rotated/revoked. "
                "The worker is running OFFLINE-DEGRADED and will NOT recover until API_KEY / "
                "LIS_PUBLIC_API_KEY are updated in calendar_worker.py. Re-source the public key from "
                "the LIS SPA bundle (handleTitle.js).",
                status="CRITICAL", category="API_FAILURE", severity="CRITICAL",
                dedup_key="lis_api_auth_failure",
            )
        elif api_is_online and LAST_SESSION_CHOICE.get("held_back_from"):
            # Online, but LIS points only at a session OLDER than the sheet's and the sheet's own session is not
            # listed (audit #163). Not an outage: say what LIS said. The year-derived fallback below still runs,
            # and the rollover backstop refuses it too if it is older than the sheet.
            push_system_alert(
                f"🧭 VA session choice refused to move backwards: LIS flags only {LAST_SESSION_CHOICE['held_back_from']} "
                f"but the live sheet holds {LAST_SESSION_CHOICE.get('floor') or '?'}, which the Session API no longer "
                f"lists. Running on the year-derived fallback session. {LAST_SESSION_CHOICE.get('reason', '')}",
                status="CRITICAL", category="DATA_ANOMALY", severity="CRITICAL",
                dedup_key="session_choice_backwards_unlisted")
        else:
            push_system_alert("🚨 LIS Session API unavailable. Running in OFFLINE mode; schedule times may be stale from API_Cache.", status="OFFLINE")
        # Last-resort fallback ONLY when the Session API is unreachable (so the
        # session code/dates genuinely can't be derived). Anchor the window to the
        # CURRENT year — not a hardcoded 2026 — so a future-year offline cycle
        # still has a sane window. (ACTIVE_SESSION can't be derived offline; "261"
        # is the documented degraded default — blob_code will then read 2026 data.)
        # Even the offline session code is now YEAR-derived (VA regular-session
        # code = "20"+YY+"1"), not a hardcoded 2026 "261" — so an offline 2027
        # cycle reads 2027's blob, not stale 2026 data. (A special-session-only
        # period would still need the API; offline is a degraded last resort.)
        # And use the ET `now` (defined above), not datetime.now() — the rest of
        # the worker is ET-tz-naive; datetime.now() would be the runner's UTC and
        # skew the window by hours / a DST hour. (Gemini #109)
        ACTIVE_SESSION = f"20{now.year % 100:02d}1"
        # Match the online window logic (Nov 1 of the prior year → captures prefiles)
        # so offline degrades consistently, not to a narrower Jan-1 start. (Gemini #109)
        test_start_date = datetime(now.year - 1, 11, 1)
        test_end_date = now + timedelta(days=14)
    else:
        ACTIVE_SESSION = session_data["code"]
        test_start_date = session_data["start"]
        test_end_date = session_data["end"]
        if session_data.get("held_back_from"):
            # LIS flagged only an OLDER session than the one the live sheet holds. Following it would archive the
            # live sheet under the older name and empty the LegEvent cache (2026-12-09/11, audit #163). Held on
            # the sheet's session; CRITICAL because LIS's flags moved in a way no session lifecycle explains.
            push_system_alert(
                f"🧭 VA session choice held on {ACTIVE_SESSION}: LIS flags only {session_data['held_back_from']}, "
                f"which is OLDER than the session the live sheet holds. Not following it backwards (it would archive "
                f"Sheet1 and drop the LegEvent cache). Check the LIS Session API flags; this clears itself when LIS "
                f"flags {ACTIVE_SESSION} or a newer session again.",
                status="CRITICAL", category="DATA_ANOMALY", severity="CRITICAL",
                dedup_key=f"session_choice_held::{session_data['held_back_from']}->{ACTIVE_SESSION}")

        # These leave the published session running and clear by themselves (session_gate.py, open_anti_patterns #24).
        if session_data.get("waiting"):
            push_system_alert(f"🧭 {session_data['waiting']}. Still reading {ACTIVE_SESSION}.",
                              status="WARN", category="TIMING_LAG", severity="WARN", dedup_key="session_waiting")
        for _cat, _words in session_data.get("problems") or []:
            push_system_alert(f"🧭 {_words}. Still reading {ACTIVE_SESSION}.",
                              status="WARN", category=_cat, severity="WARN", dedup_key=f"session_problem::{_words}")

    # LIS API AUTHORIZATION GATE (ban-safe — docs/knowledge/lis_api_authorization.md).
    # MUST run before the first LIS data call (build_committee_maps just below) so an
    # unauthorized session never touches the API/blob — that risks a ban. NOTE:
    # push_system_alert only BUFFERS to alert_rows, which is flushed AFTER the sheet
    # opens (~L2955); because we return early here, we persist the halt DIRECTLY to
    # Sheet1!X1 (the cell the circuit breaker uses), so it is never silently lost
    # (Gemini #110 CRITICAL). Last-known-good Sheet1 data is otherwise preserved.
    # A-1 (2026-07-05): instead of a hard halt on any non-{20251,20261} session, auto-FOLLOW the session LIS
    # declares active — but only after a one-time API-key probe verifies it (session_follow_gate). Historical
    # sessions stay frozen; the probe halts iff LIS actually refuses the key. `http_session` was already used
    # for get_active_session_info above, so this reuses it (no new session).
    # OFFLINE GUARD (CodeRabbit): when session_data is falsy, ACTIVE_SESSION is a YEAR-DERIVED fallback, NOT a
    # session LIS declared active — so we must NOT auto-follow it (that would probe a session LIS never
    # confirmed). A historical fallback still proceeds (reads its cached blob); a non-historical one halts
    # until the Session API comes back and actually declares it active.
    if not session_data and not is_historical_authorized(ACTIVE_SESSION):
        _proceed, _halt_reason = (False,
            "Session API is unavailable, so the year-derived fallback session was NOT LIS-declared active; "
            "refusing to auto-follow until the Session API confirms it.")
    else:
        _proceed, _halt_reason = session_follow_gate(ACTIVE_SESSION, http_session)
    if not _proceed:
        _halt = (f"🛑 LIS AUTHORIZATION HALT {now:%Y-%m-%d %H:%M}: active session {ACTIVE_SESSION} — "
                 f"{_halt_reason} Skipped ALL LIS calls this cycle to avoid an API ban; last-known-good "
                 f"Sheet1 preserved.")
        print(_halt)
        try:
            _creds = os.environ.get("GCP_CREDENTIALS")
            if _creds:
                _gc = sheets_retry.authorize(Credentials.from_service_account_info(
                    json.loads(_creds), scopes=["https://www.googleapis.com/auth/spreadsheets"]))
                _gc.open_by_key(SPREADSHEET_ID).worksheet("Sheet1").update_acell("X1", _halt[:4500])
        except Exception as _e:
            print(f"   (could not persist halt alert to Sheet1!X1: {_e})")
        return

    # PR-C3 per-cycle state for LegislationEvent fallback. The 5-digit
    # session code is required by the new MVC endpoints (LegislationEvent
    # rejects the legacy 3-digit form). The cache is per-cycle because
    # LegislationID values are stable within a session and we don't want
    # to re-pay the bill-number → ID hop for every action of the same
    # bill. Keys are (bill_num, session_code_5d); a cached "" means
    # "looked up and not found" (negative cache to suppress retry storms
    # this cycle).
    _session_code_5d = _normalize_session_code_5d(ACTIVE_SESSION)
    _legislation_id_cache = {}
    # PR-C3.1: per-cycle response cache for the LegislationEvent fetch.
    # The endpoint returns the bill's FULL event history in one shot, so a
    # single fetch covers every action_date for that bill. Without this
    # cache, every journal_default row in HISTORY.CSV (thousands across the
    # full session window) re-fetched the same payload — that combined
    # with the urllib3 Retry(total=4, backoff_factor=2) on 429s caused the
    # Apr 25 worker hang. Negative cache (`[]`) suppresses re-attempt on
    # a same-cycle failure; categorized alert already fired on the miss.
    _legislation_event_cache = {}

    # === DYNAMIC COMMITTEE MAPS (Enterprise: rebuilt from API each run) ===
    build_committee_maps(http_session, ACTIVE_SESSION, alert_fn=push_system_alert)

    # Scrape/processing window = the session window DERIVED FROM THE SESSION API
    # at runtime (Standard #5: "date ranges — derived from LIS APIs at runtime").
    # `test_start_date`/`test_end_date` come from the SessionEvents "Session Start"
    # event → latest in-session event +14d (get_active_session_info). This replaces
    # the previously-pinned INVESTIGATION_START/END, which (a) required a manual
    # annual config bump — a Standard #5/#8 violation the owner correctly flagged —
    # and (b) was a #75-era workaround for the old `min(events)`-grabs-the-prefile-
    # date flakiness, now fixed at the SOURCE in extract_dates. So a new 2027
    # session auto-derives its own window with NO human action and NO stale-config
    # WARN. INVESTIGATION_* survives ONLY as the offline last-resort fallback (set
    # above, now-anchored) for a fully-unreachable Session API.
    scrape_start = test_start_date
    scrape_end = test_end_date
    # PR-FC1 (forward calendar): upper bound that extends ahead by FORWARD_WINDOW
    # ONLY on a live run. No-op once a session has adjourned (scrape_end, now the
    # derived session-end +14d, is in the past → compute_effective_scrape_end
    # returns it unchanged). `now` is the tz-naive ET datetime from the top of this
    # function; normalize to midnight so the window is whole-day.
    _today_naive = now.replace(hour=0, minute=0, second=0, microsecond=0)
    effective_scrape_end = compute_effective_scrape_end(
        scrape_end, test_end_date, _today_naive
    )

    print("🔐 Authenticating with Google Cloud...")
    creds_json = os.environ.get("GCP_CREDENTIALS")
    if not creds_json: sys.exit(1)
        
    gc = sheets_retry.authorize(Credentials.from_service_account_info(json.loads(creds_json), scopes=["https://www.googleapis.com/auth/spreadsheets"]))
    # PR-C7.1s (stress-test fix): retry the workbook open. A transient Google
    # Sheets 503 here fails the ENTIRE cycle (observed 2026-06-04) — the cron
    # recovers next run, but a short backoff avoids the gap and the false alarm.
    sheet = None
    for _open_attempt in range(1, 5):
        try:
            sheet = gc.open_by_key(SPREADSHEET_ID)
            break
        except Exception as _open_err:
            if _open_attempt == 4:
                raise
            print(f"⚠️ Sheets open failed ({_open_err}); retry {_open_attempt}/3 after backoff.")
            time.sleep(2 ** _open_attempt)
    worksheet = sheet.worksheet("Sheet1")
    
    try:
        if api_is_online: worksheet.update_acell("Z1", "ONLINE")
        else: worksheet.update_acell("Z1", "OFFLINE")
    except Exception as e:
        print(f"⚠️ Failed to write API status flag to Sheet1!Z1: {e}")

    # PR-C1: read the last-successful-cycle timestamp from Sheet1!Y1.
    # PR-C2 Part A consumes this as the "since" cursor for gap detection.
    # PR-C2 Part C consumes `_gap_window_start_utc` (derived below) to bound
    # HISTORY-vs-witness reconciliation. Written to Y1 at the end of a
    # successful Sheet1 write. Read is INFO-only on failure because a
    # missing state cell on first run is expected; a permission / API
    # error is logged so it can be triaged.
    last_successful_cycle_end_utc = None
    try:
        _raw_y1 = worksheet.acell("Y1").value
        last_successful_cycle_end_utc = (_raw_y1 or "").strip() or None
        if last_successful_cycle_end_utc:
            print(f"🕒 Last successful cycle ended: {last_successful_cycle_end_utc} (state cell Y1)")
        else:
            print("🕒 State cell Y1 is empty — this is normal on first run after PR-C1 deploys.")
    except Exception as _state_read_err:
        push_system_alert(
            f"Could not read state cell Sheet1!Y1 (last_successful_cycle_end_utc): {_state_read_err}",
            status="INFO",
            category="API_FAILURE",
            severity="INFO",
            dedup_key="state_cell_y1_read_fail",
        )

    # PR-C7.0.4: read last-known-good meeting_unsourced count from Sheet1!Y2.
    # The PR-C1 mass-violation circuit breaker originally tripped on an
    # absolute threshold of 50 (against a crossover-week baseline of ~9).
    # Post-PR-C7 the steady-state floor is ~150 (the residue of X-Ray
    # classifier false positives that LegEvent cannot recover — the real
    # fix is PR-C7.1's structural classifier rewrite). The old absolute
    # threshold trips every cycle in steady state, freezing Sheet1
    # indefinitely (3+ days observed). The delta-vs-last-known-good
    # breaker below uses Y2 as the rolling baseline so:
    #   - steady state passes (delta = 0)
    #   - real regressions (delta > 25) still trip
    #   - PR-C7.1 improvements ratchet Y2 down automatically on each
    #     successful cycle
    # Catastrophic absolute floor (500) preserved as backstop for
    # pathological spikes.
    #
    # Codex P2 review fix: track baseline PRESENCE separately from the
    # numeric value. Encoding "no baseline" as `value == 0` collides
    # with the legitimate post-PR-C7.1 scenario where the classifier
    # fix drives meeting_unsourced to 0 — Y2 then writes "0", and a
    # subsequent regression from 0 → 26..500 would silently bypass the
    # delta breaker because activation was keyed on `value > 0`.
    # `y2_baseline_present` is True ONLY on successful read + non-empty
    # value + successful int parse. All failure modes degrade to
    # `present=False` (delta-check inactive, catastrophic floor still
    # applies) — safe degradation, no over-permissive fallback.
    last_known_good_meeting_unsourced = 0
    y2_baseline_present = False
    try:
        _raw_y2 = worksheet.acell("Y2").value
        _y2_str = (_raw_y2 or "").strip()
        if _y2_str:
            last_known_good_meeting_unsourced = int(_y2_str)
            y2_baseline_present = True
            print(f"🕒 Last known good meeting_unsourced: {last_known_good_meeting_unsourced} (state cell Y2)")
        else:
            print("🕒 State cell Y2 is empty — this is normal on first run after PR-C7.0.4 deploys.")
    except ValueError as _y2_parse_err:
        push_system_alert(
            f"Sheet1!Y2 has malformed integer value {_raw_y2!r}: {_y2_parse_err}. "
            f"Falling back to baseline-absent; breaker delta-check inactive this cycle.",
            status="WARN",
            category="DATA_ANOMALY",
            severity="WARN",
            dedup_key="state_cell_y2_malformed",
        )
    except Exception as _y2_read_err:
        push_system_alert(
            f"Could not read state cell Sheet1!Y2 (last_known_good_meeting_unsourced): {_y2_read_err}",
            status="INFO",
            category="API_FAILURE",
            severity="INFO",
            dedup_key="state_cell_y2_read_fail",
        )

    # PR-hardening1b: read last-known-good UNCONFIRMED count from Sheet1!Y3 — the rolling baseline
    # for the unconfirmed spike alert (mirrors the Y2 meeting_unsourced breaker, audit #53: prefer
    # delta-vs-rolling-baseline over an absolute budget). Presence is tracked SEPARATELY from the
    # value (audit #15 sentinel-value collision): a legitimate "0" baseline must not read as
    # "no baseline". All failure modes -> present=False (delta alert inactive one cycle), never an
    # over-permissive fallback. NOTE: a spike here ALERTS (new LIS structure to classify); it does
    # NOT trip the breaker — 'unconfirmed' rows are SAFE-surfaced (visible+flagged), not bad data,
    # so halting the whole sheet would withhold good rows for a fail-safe lane.
    last_known_good_unconfirmed = 0
    y3_baseline_present = False
    try:
        _raw_y3 = worksheet.acell("Y3").value
        _y3_str = (_raw_y3 or "").strip()
        if _y3_str:
            last_known_good_unconfirmed = int(_y3_str)
            y3_baseline_present = True
            print(f"🕒 Last known good unconfirmed: {last_known_good_unconfirmed} (state cell Y3)")
        else:
            print("🕒 State cell Y3 is empty — normal on first run after PR-hardening1b deploys.")
    except ValueError as _y3_parse_err:
        push_system_alert(
            f"Sheet1!Y3 has malformed integer value {_raw_y3!r}: {_y3_parse_err}. "
            f"Falling back to baseline-absent; unconfirmed delta-alert inactive this cycle.",
            status="WARN", category="DATA_ANOMALY", severity="WARN",
            dedup_key="state_cell_y3_malformed",
        )
    except Exception as _y3_read_err:
        push_system_alert(
            f"Could not read state cell Sheet1!Y3 (last_known_good_unconfirmed): {_y3_read_err}",
            status="INFO", category="API_FAILURE", severity="INFO",
            dedup_key="state_cell_y3_read_fail",
        )

    # Consecutive breaker-trip counter (Sheet1!T1) for escalation (Gemini SRE A). It
    # SURVIVES a trip cycle (the trip path skips the whole-sheet replace) and is reset to 0 on a
    # successful overwrite, so it counts trips-in-a-row since the last healthy write.
    _consec_trips_prev = 0
    try:
        _raw_t1 = worksheet.acell("T1").value
        if _raw_t1 and str(_raw_t1).strip().isdigit():
            _consec_trips_prev = int(str(_raw_t1).strip())
    except Exception:
        _consec_trips_prev = 0

    # PR (auto-rollover): the live Sheet1 must correspond to the active session. V1 holds
    # the session the sheet currently represents; when it differs from ACTIVE_SESSION a
    # NEW session has started. The rollover archive is a PRECONDITION for overwriting
    # Sheet1: if we cannot read V1, cannot archive a detected rollover, or cannot advance
    # V1, we FAIL THE CYCLE (raise) so Sheet1 — still holding the completed session — is
    # NEVER cleared/overwritten before that session is safely archived. (Gemini #133
    # CRITICAL: a continue-on-failure path would overwrite Sheet1 with the NEW session
    # and then, on the retry, copy THAT new data into Session_<old> — corrupting the
    # archive and losing the old session. Raising preserves last-known-good; the next
    # scheduled run retries with Sheet1 still intact.)
    try:
        _sheet_session = (worksheet.acell(SHEET_SESSION_CELL).value or "").strip()
    except Exception as _ss_read_err:
        print(f"🛑 Could not read sheet-session marker Sheet1!{SHEET_SESSION_CELL}: {_ss_read_err}. "
              f"Failing the cycle so Sheet1 is not overwritten before a possible rollover is archived.")
        raise
    if _sheet_session and is_backwards(ACTIVE_SESSION, _sheet_session, datetime.now(pytz.timezone("America/New_York")).date()):
        # Backstop (audit #163): the session choice never moves below Sheet1!V1, but a cycle whose early V1 read
        # failed, or the offline year-derived fallback, could still land on an older session. Never archive the
        # live sheet under a NEWER session's name to overwrite it with an OLDER one: fail the cycle, keep Sheet1.
        _bw = (f"🛑 Refusing a BACKWARDS session switch {_sheet_session} → {ACTIVE_SESSION}: the live sheet holds a "
               f"newer session. Sheet1 kept as is; failing this cycle (audit #163).")
        print(_bw)
        try:
            worksheet.update_acell("X1", _bw[:4500])   # alert_rows are not flushed on a raise; X1 is (like the halt path)
        except _tick_gate_io_errors() as _bw_x1_err:   # Sheets I/O only; the RuntimeError below still fails the cycle
            print(f"   (could not persist the refusal to Sheet1!X1: {_bw_x1_err})")
        raise RuntimeError(_bw)
    if _sheet_session and _sheet_session != ACTIVE_SESSION:
        try:
            _archived_to, _archived_rows, _cap_warn, _kept_note = _archive_completed_session(sheet, worksheet, _sheet_session)
            if _kept_note:
                # The quality gate kept a better existing copy (open_anti_patterns #19). Both copies are in the
                # archive, so nothing is lost and the rollover proceeds; a human picks which to keep.
                push_system_alert(
                    f"Session archive: {_kept_note}. Both copies are in the archive workbook — compare them and "
                    f"delete the one you do not want (the canonical name is the one the archive tools read).",
                    status="WARN", category="DATA_ANOMALY", severity="WARN",
                    dedup_key=f"archive_kept_better::{_sheet_session}")
            if _cap_warn:
                # Emitted HERE because push_system_alert is nested in this function and does not exist at
                # module scope — the archive helpers return the signal rather than reaching for it.
                push_system_alert(
                    f"Archive workbook is nearly full — {_cap_warn}. The NEXT session will not fit. Roll "
                    f"to a new archive workbook before then (`archive.py snapshot-session` does this "
                    f"automatically, creating and registering the next book in the chain).",
                    status="WARN", category="DATA_ANOMALY", severity="WARN",
                    dedup_key="archive_capacity_low")
        except Exception as _arch_err:
            print(f"🛑 Session-rollover archive of {_sheet_session} FAILED: {_arch_err}. Failing the "
                  f"cycle so Sheet1 (still the completed session) is not overwritten; retried next cycle.")
            raise
        # Advance V1 to the active session IMMEDIATELY — before any overwrite touches
        # Sheet1 — so a later failure can never re-archive the new session's data over
        # Session_<old>. (the whole-sheet replace blanks V1; it is re-asserted at cycle end.)
        try:
            worksheet.update_acell(SHEET_SESSION_CELL, ACTIVE_SESSION)
        except Exception as _ss_set_err:
            print(f"🛑 Archived {_sheet_session} but could not advance Sheet1!{SHEET_SESSION_CELL}: "
                  f"{_ss_set_err}. Failing the cycle so Sheet1 is not overwritten while the marker "
                  f"still reads the old session.")
            raise
        # FYI, not action-required (A-2 / Standard #8: the system rolled over autonomously and informs).
        # This is a routine once-a-session lifecycle event — surface it as an INFO SYSTEM_ALERT (Slack +
        # Health chip), the same posture as the A-1 auto-follow FYI, so operators SEE the rollover happened
        # (and that the archive was VERIFIED) without any step to perform.
        push_system_alert(
            f"📦 Session rollover {_sheet_session} → {ACTIVE_SESSION}: archived the completed session to "
            f"'{_archived_to}' ({_archived_rows:,} rows, snapshot verified) in the archive workbook; "
            f"live Sheet1 now re-derives for {ACTIVE_SESSION}. No action needed.",
            # A SUCCESSFUL lifecycle event, not a failure — category UNKNOWN (not API_FAILURE) so it doesn't
            # pollute API-failure health views; severity INFO keeps it a non-alarming FYI (CodeRabbit #202).
            status="INFO", category="UNKNOWN", severity="INFO",
            dedup_key=f"session_rollover::{_sheet_session}->{ACTIVE_SESSION}")
        print(f"📦 Session rollover {_sheet_session} → {ACTIVE_SESSION}: "
              f"archived the completed session to '{_archived_to}' ({_archived_rows:,} rows verified).")

    # Review-fix (Codex P2): carry-forward read for Sheet1!W1. If the
    # previous cycle tripped the mass-violation circuit breaker, it left a
    # JSON trip record in W1 (because its in-memory alert_rows died with
    # the process). Surface it here as a first-class SYSTEM_ALERT row on
    # THIS cycle so any monitor watching Bug_Logs / SYSTEM_ALERT rows sees
    # the trip — just delayed by one cycle. W1 is then cleared on THIS
    # cycle's successful overwrite so we don't double-report. Read is
    # INFO-only on failure; a missing cell is the common case (W1 empty
    # means previous cycle was healthy).
    #
    # PR-C2 Part A: _breaker_carryforward_detected flag is consumed by the
    # gap-classification block below to label `gap_cause = breaker_carryforward`
    # when the gap was caused by a trip (vs. a genuine outage).
    _breaker_carryforward_detected = False
    _breaker_carryforward_trip_utc = None
    try:
        _raw_w1 = worksheet.acell("W1").value
        _raw_w1 = (_raw_w1 or "").strip()
        if _raw_w1:
            try:
                _prev = json.loads(_raw_w1)
                _breaker_carryforward_detected = True
                _breaker_carryforward_trip_utc = _prev.get('trip_utc')
                push_system_alert(
                    f"Previous cycle tripped circuit breaker at {_prev.get('trip_utc', '?')} — "
                    f"invariant_violations={_prev.get('invariant_violations', '?')} "
                    f"meeting_unsourced={_prev.get('meeting_unsourced', '?')} "
                    f"rows_appended={_prev.get('rows_appended', '?')} "
                    f"violation_rate={_prev.get('violation_rate', '?')}. "
                    f"Sheet1 overwrite was skipped; data you saw in the previous window was "
                    f"last-known-good from an earlier cycle.",
                    status="CRITICAL",
                    category="DATA_ANOMALY",
                    severity="CRITICAL",
                    dedup_key=f"breaker_carryforward::{_prev.get('trip_utc', 'unknown')}",
                )
            except (ValueError, json.JSONDecodeError) as _w1_parse_err:
                # W1 had non-JSON content — surface anyway so the operator can
                # eyeball it rather than silently lose the signal.
                push_system_alert(
                    f"Sheet1!W1 contained non-JSON content (possible manual edit or "
                    f"partial write): {_raw_w1[:200]}",
                    status="WARN",
                    category="DATA_ANOMALY",
                    severity="WARN",
                    dedup_key="w1_parse_fail",
                )
    except Exception as _w1_read_err:
        push_system_alert(
            f"Could not read state cell Sheet1!W1 (breaker carry-forward): {_w1_read_err}",
            status="INFO",
            category="API_FAILURE",
            severity="INFO",
            dedup_key="state_cell_w1_read_fail",
        )

    # Stage-2 (observe-only): read the PREVIOUS cycle's input signature from AB1
    # BEFORE the whole-sheet replace blanks it, so the recompute path can log whether this cycle's
    # inputs match. Read failure → empty → treated as CHANGED (observe-only here).
    _prev_input_signature = ""
    try:
        # AB1 is column 28; on a pre-widen grid (<28 cols, e.g. first run after this
        # deploy) reading it would APIError. The success block widens to 28 on the
        # first successful cycle, so just skip the read until then (Gemini #146) —
        # an absent prev-signature correctly reads as CHANGED (observe-only).
        if worksheet.col_count >= 28:
            _prev_input_signature = (worksheet.acell("AB1").value or "").strip()
    except Exception as _sig_read_err:
        print(f"⚠️ Could not read Sheet1!AB1 prev input-signature ({_sig_read_err}); treated as CHANGED.")

    # ================================================================
    # PR-C2 Part A: Y1 gap detection + classification
    # ================================================================
    # PR-C1 wrote Y1 (last_successful_cycle_end_utc) but didn't consume it.
    # This block closes that loop: compute how far behind we are vs. the
    # last known-good cycle, classify the cause, and emit WARN/CRITICAL
    # alerts. The classification is fed to SYSTEM_METRICS (source_miss_counts)
    # for X-Ray Section 0 cycle-health telemetry, and `_gap_window_start_utc`
    # is used by Part C to bound the HISTORY-vs-witness reconciliation.
    #
    # ALL gap math uses REAL UTC (datetime.now(timezone.utc)). The naive-ET
    # `now` variable 150 lines up would introduce a 4-5 hour DST-dependent
    # offset and cause false alarms twice a year (see PR-C1 Codex P1 fix).
    #
    # gap_cause values (string; one-of):
    #   first_run            Y1 empty — fresh deploy or cleared by operator
    #   future_cursor        Y1 > now — clock skew or manual edit, WARN
    #   stale_cursor         Y1 older than GAP_STALE_DAYS — CRITICAL
    #   malformed_cursor     Y1 parse failed — WARN, recovery disabled this cycle
    #   breaker_carryforward W1 populated — previous cycle was suppressed by
    #                         the mass-violation circuit breaker (PR-C1)
    #   outage               valid cursor, gap past WARN threshold, no breaker
    #   normal               valid cursor, gap within WARN threshold
    #
    # NOTE (future consideration): the CRITICAL alert on stale_cursor (>7 days
    # for Part C reconciliation, >30 days for stale detection) is currently
    # routed through the existing push_system_alert → Bug_Logs path. Owner may
    # later route these through a separate dashboard / push channel. See
    # docs/ideas/future_improvements.md (PR-C2 7-day alert routing).
    # Gap thresholds (GAP_WARN_MINUTES / GAP_CRITICAL_MINUTES / SCHEDULE_CADENCE_MINUTES / QUIET_WINDOW_MINUTES
    # / GAP_STALE_DAYS / GAP_RECONCILIATION_MAX_DAYS) are MODULE-LEVEL (defined next to
    # _quiet_window_overlap_minutes) so health_gap_test.py imports the SAME constants — single source, no
    # drift (CodeRabbit #206). They are compared against the ACTIVE-HOURS gap (raw minus quiet overlap).

    _cycle_start_utc = datetime.now(timezone.utc)
    gap_minutes = None              # None when unknown (first_run / malformed)
    gap_cause = None
    _gap_window_start_utc = None    # Set ONLY when cursor is usable for Part C

    if not last_successful_cycle_end_utc:
        gap_cause = "first_run"
        print("🕒 Gap detection: first_run (Y1 empty — fresh deploy or cleared).")
    else:
        _y1_parsed = None
        try:
            _y1_parsed = datetime.strptime(
                last_successful_cycle_end_utc, "%Y-%m-%dT%H:%M:%SZ"
            ).replace(tzinfo=timezone.utc)
        except (ValueError, TypeError) as _y1_parse_err:
            gap_cause = "malformed_cursor"
            push_system_alert(
                f"Sheet1!Y1 has malformed timestamp {last_successful_cycle_end_utc!r} "
                f"({_y1_parse_err}). Treating as empty; PR-C2 gap-recovery disabled this "
                f"cycle. Next successful Sheet1 overwrite will re-anchor the cursor.",
                status="WARN",
                category="DATA_ANOMALY",
                severity="WARN",
                dedup_key=f"y1_malformed::{last_successful_cycle_end_utc}",
            )

        if _y1_parsed is not None:
            _delta_seconds = (_cycle_start_utc - _y1_parsed).total_seconds()
            if _delta_seconds < 0:
                gap_cause = "future_cursor"
                gap_minutes = round(_delta_seconds / 60.0, 2)
                push_system_alert(
                    f"Sheet1!Y1 timestamp {last_successful_cycle_end_utc} is in the future "
                    f"relative to cycle start {_cycle_start_utc.strftime('%Y-%m-%dT%H:%M:%SZ')} "
                    f"(delta={gap_minutes} min). Possible clock skew or manual edit. "
                    f"Gap-recovery disabled this cycle.",
                    status="WARN",
                    category="DATA_ANOMALY",
                    severity="WARN",
                    dedup_key=f"y1_future::{last_successful_cycle_end_utc}",
                )
            elif _delta_seconds > GAP_STALE_DAYS * 86400:
                gap_cause = "stale_cursor"
                gap_minutes = round(_delta_seconds / 60.0, 2)
                push_system_alert(
                    f"Sheet1!Y1 cursor is {gap_minutes:.0f} min old "
                    f"(>{GAP_STALE_DAYS} days). Worker has been offline for an extended "
                    f"period; reconciliation window exceeds safe bounds. Manual review "
                    f"required before trusting recovery output.",
                    status="CRITICAL",
                    category="DATA_ANOMALY",
                    severity="CRITICAL",
                    dedup_key=f"y1_stale::{_cycle_start_utc.strftime('%Y-%m-%d')}",
                )
            else:
                gap_minutes = round(_delta_seconds / 60.0, 2)
                _gap_window_start_utc = _y1_parsed  # usable anchor for Part C
                # ACTIVE-hours gap = raw gap MINUS its overnight-quiet overlap, so the benign nightly skip
                # (and any self-throttle inside quiet hours) doesn't count toward "missed cycle" (owner 2026-07-07).
                _quiet_overlap_min = _quiet_window_overlap_minutes(_y1_parsed, _cycle_start_utc)
                _active_gap_min = max(0.0, gap_minutes - _quiet_overlap_min)
                # The alarm limits follow VA's speed switch (cadence_profiles.json): a daily run 24 h after the
                # last one is on time, not an outage (audit #175, owner 2026-12-17).
                _gap_speed = cadence.profile_for("VA")
                _gap_warn_min, _gap_crit_min = cadence.gap_alert_minutes(_gap_speed, GAP_WARN_MINUTES,
                                                                         GAP_CRITICAL_MINUTES)
                if _breaker_carryforward_detected:
                    gap_cause = "breaker_carryforward"
                    # Carry-forward alert already fired in the W1 block above;
                    # do not double-alert here. Part C still evaluates this
                    # cycle for reconciliation because the gap is real.
                    print(
                        f"🕒 Gap detection: breaker_carryforward — gap={gap_minutes:.1f} min "
                        f"(trip_utc={_breaker_carryforward_trip_utc})"
                    )
                elif _active_gap_min >= _gap_crit_min:
                    gap_cause = "outage"
                    push_system_alert(
                        f"Cycle gap is {gap_minutes:.1f} min ({_active_gap_min:.0f} min in ACTIVE hours, "
                        f">{_gap_crit_min:.0f} at the {_gap_speed} speed) since last successful overwrite at "
                        f"{last_successful_cycle_end_utc} — a real DAYTIME outage, not the nightly quiet skip. "
                        f"PR-C2 Part C will attempt reconciliation if gap ≤ {GAP_RECONCILIATION_MAX_DAYS} days.",
                        status="CRITICAL",
                        category="API_FAILURE",
                        severity="CRITICAL",
                        dedup_key=f"gap_critical::{_cycle_start_utc.strftime('%Y-%m-%d %H')}",
                    )
                elif _active_gap_min >= _gap_warn_min:
                    gap_cause = "outage"
                    push_system_alert(
                        f"Cycle gap is {gap_minutes:.1f} min ({_active_gap_min:.0f} min in ACTIVE hours, "
                        f">{_gap_warn_min:.0f} at the {_gap_speed} speed) — a scheduled run was missed since "
                        f"{last_successful_cycle_end_utc}.",
                        status="WARN",
                        category="API_FAILURE",
                        severity="WARN",
                        dedup_key=f"gap_warn::{_cycle_start_utc.strftime('%Y-%m-%d %H')}",
                    )
                elif _active_gap_min >= GAP_WARN_MINUTES:
                    # Past the fast-speed limits but on time for this state's slower speed switch: no alert. gap_cause
                    # stays "outage" so the Part C blind-window reconciliation (Sheets-only, no LIS) still checks
                    # the gap exactly as before -- only the alarm follows the speed (audit #175).
                    gap_cause = "outage"
                    print(f"🕒 Gap {_active_gap_min:.0f} active min is on schedule for the {_gap_speed} speed "
                          f"(WARN at {_gap_warn_min:.0f}) — no alert")
                else:
                    gap_cause = "normal"
                print(
                    f"🕒 Gap detection: cause={gap_cause}, gap_minutes={gap_minutes}, "
                    f"cursor={last_successful_cycle_end_utc}"
                )

    # Feed into SYSTEM_METRICS so X-Ray Section 0 (future renderer) can
    # visualize per-cycle health. gap_minutes uses -1 as the "not applicable"
    # sentinel (JSON-safe, distinguishable from any real gap value which is
    # always >= 0 or None-sentinel at first_run).
    source_miss_counts["gap_minutes"] = gap_minutes if gap_minutes is not None else -1
    source_miss_counts["gap_cause"] = gap_cause or "unknown"

    print("🗄️ Pulling historical schedule from API_Cache...")
    api_schedule_map = {}
    convene_times = {}
    # FLAGGED last-resort derivation maps (assumptions_audit #76). Initialized
    # here (like api_schedule_map) so they always exist even on an offline cycle;
    # populated from the live Schedule API below.
    committee_modal_standing = {}
    adjourned_clock_by_date = {}
    cache_sheet = None
    cache_records = []  # Must be initialized before try block to avoid NameError on failure
    try:
        cache_sheet = sheet.worksheet("API_Cache")
        cache_records = cache_sheet.get_all_records()

        # PR-C2 Part B: one-time header migration so the Location column
        # written by new_cache_entries is actually readable by future
        # get_all_records() calls. Without this, column F receives data
        # but row 1 has only 5 labels, so every subsequent cycle reads
        # Location as "" and the migration burst guard has to fire forever.
        # Writing "Location" into F1 is idempotent and cheap.
        try:
            _cache_header = cache_sheet.row_values(1)
            if "Location" not in _cache_header:
                cache_sheet.update(values=[["Location"]], range_name="F1")
                print("🗄️ API_Cache: migrated header to include Location (PR-C2).")
        except Exception as _mig_err:
            # Do not block the cycle on header migration — the witness
            # migration burst guard will keep deltas quiet if this fails;
            # surface once so the stuck state is visible.
            push_system_alert(
                f"API_Cache header migration skipped: {_mig_err}. "
                f"Location delta detection will be suppressed by the "
                f"migration burst guard until header is repaired manually.",
                status="INFO", category="API_FAILURE", severity="INFO",
                dedup_key="cache_header_migration_fail",
            )

        for r in cache_records:
            d = str(r.get("Date", ""))
            c = str(r.get("Committee", ""))
            k = f"{d}_{c}"
            api_schedule_map[k] = {
                "Time": str(r.get("Time", "")),
                "SortTime": str(r.get("SortTime", "")),
                "Status": str(r.get("Status", "")),
                # PR-C2 Part B: Location is a new column in API_Cache. Pre-migration
                # rows won't have it (get_all_records returns "" for missing keys),
                # which is exactly what the migration burst guard below expects.
                "Location": str(r.get("Location", "")),
            }
            
            c_lower = re.sub(r'\s+', ' ', c).lower()
            _is_house_convene = any(h in c_lower for h in ["house convenes", "house chamber", "house session", "house floor", "house of delegates"])
            _is_senate_convene = any(s in c_lower for s in ["senate convenes", "senate chamber", "senate session", "senate floor", "senate of virginia"])
            if _is_house_convene or _is_senate_convene:
                chamber = "House" if _is_house_convene else "Senate"
                if d not in convene_times: convene_times[d] = {}
                if chamber not in convene_times[d]:  # Don't overwrite with stale cache if live data exists
                    convene_times[d][chamber] = {"Time": str(r.get("Time", "")), "SortTime": str(r.get("SortTime", "")), "Name": c}
    except Exception as e:
        # Do NOT swallow silently: downstream historic-time resolution depends on
        # API_Cache. If it fails, downstream misses must be attributable to this.
        print(f"⚠️ Cache tab empty or unreadable. ({e})")
        push_system_alert(
            f"API_Cache read failed: {e}. Historic schedule times will be missing this run.",
            status="WARN",
            category="API_FAILURE",
            severity="WARN",
            dedup_key="cache_read_failure",
        )

    blob_code = f"20{ACTIVE_SESSION}" if len(ACTIVE_SESSION) == 3 else ACTIVE_SESSION
    master_events = []
    docket_memory = {}

    # Stage-1 speedup: prefetch the two big Azure blobs CONCURRENTLY here, at the
    # top of the fetch section, so the multi-MB HISTORY.CSV download overlaps ALL of
    # phase 1 (committee maps, API_Cache read, the Schedule API + 3,310-row loop).
    # By the time phase 2 calls _history_future.result() the download is already
    # done, so its latency is hidden. safe_fetch_csv uses its OWN requests.get (not
    # the shared http_session), so running it in a thread is safe — same bytes, same
    # completeness guards, zero accuracy change. Errors stay inside safe_fetch_csv
    # (it returns an empty frame, never raises), so .result() preserves the existing
    # empty-frame handling at each call site.
    _blob_pool = ThreadPoolExecutor(max_workers=2)
    _docket_future = _blob_pool.submit(safe_fetch_csv, f"https://lis.blob.core.windows.net/lisfiles/{blob_code}/DOCKET.CSV")
    _history_future = _blob_pool.submit(safe_fetch_csv, f"https://lis.blob.core.windows.net/lisfiles/{blob_code}/HISTORY.CSV")

    print("📡 Downloading Official DOCKET.CSV...")
    df_docket = _docket_future.result()
    if not df_docket.empty:
        df_docket.columns = df_docket.columns.str.strip().str.lower().str.replace(' ', '_')
        bill_col = next((c for c in df_docket.columns if 'bill' in c), None)
        date_col = next((c for c in df_docket.columns if 'date' in c), None)
        comm_col = next((c for c in df_docket.columns if 'comm' in c or 'des' in c), None)
        
        if bill_col and date_col and comm_col:
            for _, row in df_docket.iterrows():
                b_num = str(row[bill_col]).replace(" ", "").upper()
                m_date = pd.to_datetime(row[date_col], errors='coerce')
                c_name = str(row[comm_col]).strip()
                if pd.notna(m_date) and b_num and c_name and c_name.lower() != 'nan':
                    date_str = m_date.strftime('%Y-%m-%d')
                    if date_str not in docket_memory: docket_memory[date_str] = {}
                    if b_num not in docket_memory[date_str]: docket_memory[date_str][b_num] = []
                    docket_memory[date_str][b_num].append(c_name)

    # Speed audit: load the settled-agenda parse cache (prunes itself to the
    # retention horizon on load). _agenda_cache_dirty starts True only if the load
    # pruned an aged-out row, so the persist rewrites the trimmed tab this cycle.
    agenda_parse_cache, _agenda_cache_ws, _agenda_cache_dirty, _agenda_cache_load_ok = _load_agenda_cache(sheet, now)
    _agenda_cache_hits = 0

    new_cache_entries = []

    # ================================================================
    # PR-C2 Part B: Schedule_Witness change-feed — constants & snapshot
    # ================================================================
    # These constants are hoisted ABOVE the live loop so the delta
    # computation inside the loop can reference WITNESS_DELTA_FIELDS (the
    # strict whitelist). Moving them below would reintroduce a NameError
    # the moment any delta is computed.
    #
    # WITNESS_DELTA_FIELDS (Gemini review, concerns #1 + round-2 #1):
    # **STRICT WHITELIST** — any field added here becomes a delta trigger
    # and WILL appear in witness rows. NEVER add volatile LIS metadata
    # (last_modified, cache ETags, opaque IDs, computed sort helpers) or
    # the change-feed will explode into junk. The bar is: "does a change
    # to this field represent a real-world schedule delta a legislative
    # tracker cares about?" Time / SortTime / Status / Location = yes.
    # Everything else = no.
    WITNESS_TAB_NAME = "Schedule_Witness"
    WITNESS_RETENTION_DAYS = 90
    WITNESS_CANARY_ROW_THRESHOLD = 500_000
    WITNESS_DELTA_FIELDS = ("Time", "SortTime", "Status", "Location")
    WITNESS_HEADER = [
        "seen_at_utc", "run_id", "event_type", "meeting_date", "committee",
        "time", "sort_time", "status", "location",
        "prev_time", "prev_sort_time", "prev_status", "prev_location",
    ]

    # Capture the state of api_schedule_map BEFORE the live loop runs.
    # This is the "what we knew last cycle" reference for delta computation
    # below. Deep-copy the inner dicts so the post-pass best_times promotion
    # (which mutates entries in-place) can't corrupt our snapshot.
    #
    # Deltas are computed at the END of the live loop (pre-best_times, so the
    # witness captures raw LIS signal rather than our post-processing) into
    # `_witness_deltas`, then written to the Schedule_Witness tab after the
    # live try/except block so the write path is independent of live-API
    # exceptions. Write is also NOT gated by the circuit breaker — the
    # witness log exists precisely to survive cycle failures.
    _pre_live_schedule_snapshot = {k: dict(v) for k, v in api_schedule_map.items()}
    _witness_deltas = []  # list of dicts; written after live try/except
    _witness_run_id = os.environ.get("GITHUB_RUN_ID", "local")
    _witness_seen_at_utc = _cycle_start_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
    # Meeting/agenda DISPLAY links, populated in the schedule loop and consumed by the final_df post-pass.
    # Initialised HERE (above the api_is_online gate) so the post-pass never NameErrors when the API is offline.
    _meeting_links = {}
    _link_unknown_labels = set()

    if api_is_online:
        print("📡 Downloading Live API Schedule & Agendas...")
        try:
            sched_res = http_session.get("https://lis.virginia.gov/Schedule/api/getschedulelistasync", headers=HEADERS, params={"sessionCode": ACTIVE_SESSION}, timeout=10)
            if sched_res.status_code == 200:
                schedules = sched_res.json().get('Schedules', []) if isinstance(sched_res.json(), dict) else sched_res.json()
                resolved_parent_map = build_time_graph(schedules)
                # §9 rung telemetry → SYSTEM_METRICS (calendar_chain_ordering §9, Standard #4): which anchor
                # rung placed each relative meeting. `anchor_unresolved` is the standing drift canary — a rise
                # above its steady state (1: the cross-session 2025-02-22 refusal) means LIS coined a phrasing
                # the ladder can't place, surfacing as a METRIC instead of a silent 23:59. The #211 merge
                # documented this fold but never implemented it (doc/code gap closed on the re-merge).
                for _rung in ("anchor_sibling", "anchor_parent", "anchor_chamber", "anchor_unresolved"):
                    source_miss_counts[_rung] = ANCHOR_RUNG_COUNTS.get(_rung, 0)
                # FLAGGED last-resort derivation maps (assumptions_audit #76):
                # each committee's modal standing schedule pattern + per-date
                # adjourned clocks, used only when a committee met but published
                # no per-meeting entry (e.g. SJ209's 3/10 P&E meeting).
                committee_modal_standing, adjourned_clock_by_date = _build_standing_schedule_maps(
                    schedules, test_start_date, test_end_date)

                for meeting in schedules:
                    meeting_date = pd.to_datetime(meeting.get('ScheduleDate', '1970-01-01'), errors='coerce')
                    # Upper bound is effective_scrape_end (NOT test_end_date) so OFF-SEASON interim meetings
                    # past the session end are kept and surfaced (owner 2026-06-29). In-season this is a
                    # NO-OP — effective_scrape_end == test_end_date while the session is live — so it only
                    # widens off-season. Mirrors the final in_window write-gate (the two upper bounds must agree
                    # or a kept meeting gets re-dropped).
                    if not (pd.notna(meeting_date) and test_start_date <= meeting_date <= effective_scrape_end):
                        # NON-SILENT drop (pre-push audit #9 / Standard #4). A COMMITTEE meeting BEYOND the
                        # upper bound is a potential HIDDEN interim meeting — the runtime validation that the
                        # 45d INTERIM_FORWARD_WINDOW horizon isn't too short (Standard #1). Count it + raise a
                        # deduped WARN so it surfaces here, not only when the weekly completeness tripwire fails.
                        # (Pre-window drops — old meetings before the session start — are expected, not counted.)
                        if pd.notna(meeting_date) and meeting_date > effective_scrape_end:
                            source_miss_counts["schedule_beyond_window"] = source_miss_counts.get("schedule_beyond_window", 0) + 1
                            if str(meeting.get('ScheduleType', '')).strip() == "Committee":
                                push_system_alert(
                                    f"Committee meeting {meeting_date:%Y-%m-%d} is beyond the scrape window "
                                    f"(upper bound {effective_scrape_end:%Y-%m-%d}) — a potential hidden interim "
                                    f"meeting. If real, raise INTERIM_FORWARD_WINDOW (currently "
                                    f"{INTERIM_FORWARD_WINDOW.days}d).",
                                    status="WARN", category="DATA_ANOMALY", severity="WARN",
                                    dedup_key=f"schedule_beyond_window::{meeting_date:%Y-%m-%d}",
                                )
                        continue
                    date_str = meeting_date.strftime('%Y-%m-%d')
                    raw_owner_name = str(meeting.get('OwnerName', '')).strip()
                    # Normalize whitespace: "House  Convenes" -> "house convenes"
                    owner_lower = re.sub(r'\s+', ' ', raw_owner_name).lower()
                    is_cancelled = meeting.get('IsCancelled', False)
                    status = "CANCELLED" if is_cancelled else ""
                    
                    raw_time = str(meeting.get('ScheduleTime', '')).strip()
                    raw_desc = str(meeting.get('Description', ''))
                    clean_desc = re.sub(r'<[^>]+>', '', raw_desc).strip()

                    # PR-C2 Part B (Gemini round 2, concern #1): room moves are
                    # frequent during GA session; witness MUST capture them. Field
                    # name is undocumented — try the alias chain. The first-fire
                    # key is recorded only on the first hit per cycle so we can
                    # tell whether LIS has migrated schemas without spamming logs.
                    location_val, _loc_key_fired = _extract_meeting_location(meeting)
                    
                    # Bill-extraction FETCH target — chosen by anchor LABEL (open_anti_patterns #13, resolved).
                    # The old `first href when the desc mentions agenda|docket|info` heuristic pointed at a
                    # livestream/registration page on ~298 rows and regexed bill numbers out of it (wrong-page
                    # bills + wasted off-site fetches). _agenda_fetch_target takes the real agenda/docket anchor,
                    # falling back to a committee homepage for the self-hosted-docket cases, never a video/notice.
                    # Measured 2026-07-12: 82 rows retarget video/homepage→the real agenda PDF, 15 stop fetching a
                    # registration/notice page, 0 real committee agendas lost. Empty string ⇒ no fetch below.
                    agenda_url = _agenda_fetch_target(raw_desc) or None

                    # Date-aware lookup (calendar_chain_ordering §8): build_time_graph now
                    # keys by (date, name) so a committee's SortTime is resolved within THIS
                    # day's graph, not a name-only value collided across all its dates.
                    # owner_lower + date_str here match build_time_graph's own normalization.
                    sort_time_24h = resolved_parent_map.get((date_str, owner_lower), "23:59")
                    time_val = raw_time
                    dynamic_markers = ["upon adjournment", "minutes after", "hour after", "recess"]
                    stitched_text = f"{raw_time} {clean_desc}"
                    if any(m in stitched_text.lower() for m in dynamic_markers):
                        for part in stitched_text.split(';'):
                            if any(m in part.lower() for m in dynamic_markers):
                                time_val = part.strip(); break
                                
                    if not time_val: time_val = "Time TBA"
                    
                    if "joint" in owner_lower or ("house" in owner_lower and "senate" in owner_lower): chamber_prefix = "Joint "
                    elif "house" in owner_lower: chamber_prefix = "House "
                    elif "senate" in owner_lower: chamber_prefix = "Senate "
                    else: chamber_prefix = ""

                    normalized_name = re.sub(r'\s+', ' ', raw_owner_name).strip()
                    sub_regex = re.compile(r'\bsubcommittee\b|\bsub-committee\b|\bsub\.\b|\bsub #\b')
                    is_explicit_sub = bool(sub_regex.search(owner_lower))

                    if not is_explicit_sub:
                        for api_name, aliases in LOCAL_LEXICON.items():
                            if api_name.startswith(chamber_prefix) and any(alias in owner_lower for alias in aliases):
                                original_words = set(re.findall(r'\b\w+\b', owner_lower))
                                lexicon_words = set(re.findall(r'\b\w+\b', api_name.lower()))
                                leftovers = original_words - lexicon_words - IGNORE_WORDS
                                if not leftovers: normalized_name = api_name; break

                    map_key = f"{date_str}_{normalized_name.strip()}"

                    # DISPLAY links for the calendar card (docs/ideas/meeting_agenda_links): the agenda PDF +
                    # the livestream, classified by anchor LABEL (BeautifulSoup, not the first-href heuristic
                    # above — that one is kept ONLY as the bill-extraction FETCH target and mis-picks a
                    # video/registration page ~89× live; a separate follow-up). A future meeting often has the
                    # livestream but no agenda yet → agenda_display is "" and the card says "not posted yet".
                    # PLACEMENT IS LOAD-BEARING (audit #105): this block MUST sit AFTER normalized_name's
                    # final (post-LOCAL_LEXICON) binding above — the key must match the Committee value the
                    # skeleton rows carry, AND an earlier placement referenced normalized_name before
                    # assignment (UnboundLocalError on the first meeting), which the schedule-loop except
                    # mislabeled as an LIS API failure and killed the whole loop → meeting_unsourced 0→66,
                    # three reverted merges (#211/#212). pyflakes in prepush_audit.py now gates this class.
                    agenda_display, meeting_display, _link_unknown = _extract_meeting_links(raw_desc)
                    # KEEP the LATEST non-empty link per (date, committee): LIS can publish several Schedule
                    # rows for one meeting, and a later EMPTY row must not clobber links an earlier row found
                    # (CodeRabbit MAJOR on #211; mirrors the "don't overwrite a concrete time with a
                    # non-concrete one" guard on api_schedule_map). Between two NON-empty links the later row
                    # deliberately wins — LIS re-publishes a meeting's row when its agenda is revised, and the
                    # fresher link is the correct one (Gemini #214 flagged comment/code disagreement; the CODE
                    # was right, the comment said "first" — fixed the comment, kept the semantics).
                    _mk = (date_str, normalized_name.strip())
                    _prev_a, _prev_m = _meeting_links.get(_mk, ("", ""))
                    _meeting_links[_mk] = (agenda_display or _prev_a, meeting_display or _prev_m)
                    if _link_unknown:
                        _link_unknown_labels.update(_link_unknown)

                    # PR-C8.1b (SHADOW): record this entry's structural ScheduleTypeID so
                    # _append_event can stamp ScheduleClass on the matching row (no API_Cache
                    # migration). Same (date_committee) key the row will look up.
                    _stid_val = meeting.get("ScheduleTypeID")   # don't stringify None -> "None"
                    _stid_raw = str(_stid_val).strip() if _stid_val is not None else ""
                    if _stid_raw:
                        _live_schedule_type_ids.add(_stid_raw)   # drift-monitor input — every entry, keyed or not
                        # Key by the NORMALIZED committee so the _append_event lookup matches
                        # regardless of the row's raw committee phrasing — normalize_room_key
                        # collapses "House Committee on Courts of Justice" == "House Courts of
                        # Justice" (Gemini #112 HIGH). map_key (api_schedule_map) is untouched.
                        _schedule_typeid_by_key[f"{date_str}_{normalize_room_key(normalized_name)}"] = _stid_raw
                    # §7.2: derive this meeting's structural TIME CLASS from what the resolver just did.
                    # "concrete" = the published ScheduleTime is its own clock (parses, no relative words);
                    # relative prose classifies by whether the date-aware resolver produced a real clock
                    # (sort_time_24h off the 06:00/23:59 sentinels) — resolved vs UNRESOLVED (the honest
                    # "we cannot place this" flag the front end surfaces); "" = TBA/no published time.
                    # HEURISTIC (Standard #1):
                    #   ASSUMES the resolver's 06:00/23:59 outputs are only ever its unresolved SENTINELS
                    #   for RELATIVE rows (a genuinely 6:00 AM / 11:59 PM relative-resolved meeting would
                    #   misread as unresolved — no such meeting exists in any observed session; a CONCRETE
                    #   6:00 AM row is unaffected, it classifies on its own clock before this branch).
                    #   BREAKS if the resolver changes its sentinel values, or if a real relative chain
                    #   legitimately resolves to exactly 06:00/23:59.
                    #   RUNTIME CHECK: the timeclass_* counters below (with timeclass_total as the
                    #   denominator) are trended on the Health tab — a JUMP in relative_unresolved against
                    #   a steady total is the misclassification/regression signal (steady ≈ 22/3480).
                    if parse_24h_time(raw_time) != "23:59" and not _is_relative_time_text(raw_time):
                        _tclass = "concrete"
                    elif _is_relative_time_text(f"{raw_time} {clean_desc}"):
                        _tclass = "relative_resolved" if sort_time_24h not in ("06:00", "23:59") else "relative_unresolved"
                    else:
                        _tclass = ""
                    _tc_key = f"{date_str}_{normalize_room_key(normalized_name)}"
                    # concrete WINS across same-(date,name) entries — mirrors the api_schedule_map dedup
                    # just below, so the class always describes the time the row actually shows.
                    if _tclass == "concrete" or _time_class_by_key.get(_tc_key) != "concrete":
                        _time_class_by_key[_tc_key] = _tclass
                    # Don't overwrite a concrete time with a non-concrete one.
                    # Multiple Schedule API entries per date+committee exist; keep the best time.
                    existing_entry = api_schedule_map.get(map_key)
                    if existing_entry and not _is_non_concrete_time(existing_entry.get("Time", "")) and _is_non_concrete_time(time_val):
                        pass  # Keep existing concrete time, skip this TBA/empty overwrite
                    else:
                        api_schedule_map[map_key] = {
                            "Time": time_val,
                            "SortTime": sort_time_24h,
                            "Status": status,
                            "Location": location_val,
                        }
                    
                    # Capture convene times from any floor-session-like Schedule API entry.
                    # Primary: "House Convenes", "House Chamber" (canonical LIS names)
                    # Expanded: "House Session", "House Floor Period", "House of Delegates"
                    # Only set if not already set for this date (first match wins = most specific)
                    _is_house_floor = any(h in owner_lower for h in [
                        "house convenes", "house chamber", "house session",
                        "house floor", "house of delegates",
                    ])
                    _is_senate_floor = any(s in owner_lower for s in [
                        "senate convenes", "senate chamber", "senate session",
                        "senate floor", "senate of virginia",
                    ])
                    if _is_house_floor:
                        if date_str not in convene_times: convene_times[date_str] = {}
                        # Live API ALWAYS overwrites cache — cache is fallback, not primary
                        convene_times[date_str]["House"] = {"Time": time_val, "SortTime": sort_time_24h, "Name": normalized_name.strip()}
                    elif _is_senate_floor:
                        if date_str not in convene_times: convene_times[date_str] = {}
                        convene_times[date_str]["Senate"] = {"Time": time_val, "SortTime": sort_time_24h, "Name": normalized_name.strip()}
                    
                    if meeting_date <= now:
                        # PR-C2 Part B: Location is column 6. Pre-migration cache
                        # rows lack this column; compaction block below pads on
                        # first read so get_all_records returns "" rather than
                        # KeyError.
                        new_cache_entries.append([date_str, normalized_name.strip(), time_val, sort_time_24h, status, location_val])
                    
                    if any(k in owner_lower for k in ["caucus", "session", "floor", "convenes", "adjourned"]):
                        _append_event({"Date": date_str, "Time": time_val, "SortTime": sort_time_24h, "Status": status, "Committee": normalized_name.strip() if normalized_name else "Chamber Event", "Bill": clean_desc, "Outcome": "", "AgendaOrder": -1, "Source": "API", "Origin": "api_schedule", "DiagnosticHint": ""})
                        continue
                    
                    has_docket = False
                    combined_bills = set()
                    dlq_flag = ""
                    
                    if agenda_url and not is_cancelled and (scrape_start <= meeting_date <= effective_scrape_end):
                        # Speed audit: a meeting older than the settle window is
                        # immutable -> serve its bills from Agenda_Cache and skip
                        # the fetch+PDF-parse. Recent/future meetings ALWAYS re-
                        # parse (docket can still change). Cache only an
                        # AUTHORITATIVE read (fetch_ok) of a settled meeting — a
                        # transient empty result must never be frozen as real.
                        _agenda_settled = meeting_date.date() < (now.date() - timedelta(days=AGENDA_CACHE_SETTLE_DAYS))
                        _cached = agenda_parse_cache.get(agenda_url) if _agenda_settled else None
                        if _cached is not None:
                            extracted_bills, is_corrupt = _cached[1], False
                            _agenda_cache_hits += 1
                        else:
                            extracted_bills, is_corrupt, _fetch_ok = extract_rogue_agenda(agenda_url, http_session, meeting_date)
                            if _agenda_settled and _fetch_ok:
                                agenda_parse_cache[agenda_url] = (meeting_date.strftime("%Y-%m-%d"), extracted_bills)
                                _agenda_cache_dirty = True
                        combined_bills.update(extracted_bills)
                        if is_corrupt: dlq_flag = "⚠️ [Agenda unreadable - Manual check required]"
                    
                    if date_str in docket_memory:
                        for b_num, comm_list in docket_memory[date_str].items():
                            if any(normalized_name.lower().strip() == c.lower().strip() for c in comm_list):
                                combined_bills.add(b_num)
                                
                    if combined_bills:
                        for bill in sorted(list(combined_bills)):
                            _append_event({"Date": date_str, "Time": time_val, "SortTime": sort_time_24h, "Status": status, "Committee": normalized_name.strip(), "Bill": bill, "Outcome": "Scheduled", "AgendaOrder": 1, "Source": "DOCKET", "Origin": schedule_meeting_origin(meeting_date, now), "DiagnosticHint": ""})
                            if date_str not in docket_memory: docket_memory[date_str] = {}
                            if bill not in docket_memory[date_str]: docket_memory[date_str][bill] = []
                            if normalized_name.strip() not in docket_memory[date_str][bill]: docket_memory[date_str][bill].append(normalized_name.strip())
                        has_docket = True

                    if dlq_flag:
                        _append_event({"Date": date_str, "Time": time_val, "SortTime": sort_time_24h, "Status": status, "Committee": normalized_name.strip(), "Bill": dlq_flag, "Outcome": "", "AgendaOrder": 0, "Source": "API_Skeleton", "Origin": "api_schedule", "DiagnosticHint": ""})
                        has_docket = True

                    if not has_docket:
                        if sort_time_24h == "06:00" and "after" in time_val.lower(): clean_desc = f"⚠️ Time Unverified (Check Parent) - {clean_desc}"
                        _append_event({"Date": date_str, "Time": time_val, "SortTime": sort_time_24h, "Status": status, "Committee": normalized_name.strip(), "Bill": clean_desc if clean_desc else "No agenda listed.", "Outcome": "", "AgendaOrder": -1, "Source": "API_Skeleton", "Origin": schedule_meeting_origin(meeting_date, now), "DiagnosticHint": ""})

                # ============================================================
                # §7.2: TimeClass distribution counters (per (date,committee) meeting, from the
                # completed map — exact, no per-row double counting). timeclass_relative_unresolved
                # is the honest residual the front end top-surfaces (~22/session steady state);
                # a JUMP means the resolver's anchoring regressed — trended on the Health tab.
                # timeclass_total is the explicit DENOMINATOR (Standard #7 / source_miss_visibility:
                # a metric without a denominator is ambiguous) — the "" TBA/no-time class is
                # total − (concrete + resolved + unresolved).
                _tc_counts = Counter(_time_class_by_key.values())
                source_miss_counts["timeclass_total"] = len(_time_class_by_key)
                for _tc_name in ("concrete", "relative_resolved", "relative_unresolved"):
                    source_miss_counts[f"timeclass_{_tc_name}"] = _tc_counts.get(_tc_name, 0)

                # PR-C2 Part B: compute ADDED / CHANGED deltas (raw LIS signal)
                # ============================================================
                # Diff the post-live api_schedule_map against the pre-live
                # snapshot captured before this loop. Deltas are computed
                # BEFORE the best_times post-pass so the witness log faithfully
                # records what LIS told us, not our downstream adjustments.
                # REMOVED is intentionally NOT emitted — a key missing from a
                # given poll cannot be reliably distinguished from "LIS did
                # not return it this cycle due to filtering / cross-session
                # cache staleness". Data-loss detection for those cases is
                # handled by Part C (HISTORY-vs-witness reconciliation).
                try:
                    for _wkey, _wval in api_schedule_map.items():
                        _prev = _pre_live_schedule_snapshot.get(_wkey)
                        # Iterate the whitelist (Gemini concern #1): if we ever add
                        # a new tracked field, we only have to touch
                        # WITNESS_DELTA_FIELDS + WITNESS_HEADER and the comparison
                        # stays honest. Never iterate _wval.items() — that would
                        # make any future metadata key (last_modified, ETag, etc.)
                        # implicitly a delta trigger.
                        _cur_by_field = {f: str(_wval.get(f, "")) for f in WITNESS_DELTA_FIELDS}
                        if "_" in _wkey:
                            _mdate, _mcomm = _wkey.split("_", 1)
                        else:
                            _mdate, _mcomm = "", _wkey
                        if _prev is None:
                            # New key — not seen in cache snapshot; treat as ADDED.
                            # First-run note: on first cycle after a fresh deploy,
                            # EVERY live meeting is ADDED because the cache is
                            # empty. That's expected and self-normalizes after
                            # one cycle.
                            _witness_deltas.append({
                                "seen_at_utc": _witness_seen_at_utc,
                                "run_id": _witness_run_id,
                                "event_type": "ADDED",
                                "meeting_date": _mdate,
                                "committee": _mcomm,
                                "time": _cur_by_field["Time"],
                                "sort_time": _cur_by_field["SortTime"],
                                "status": _cur_by_field["Status"],
                                "location": _cur_by_field["Location"],
                                "prev_time": "",
                                "prev_sort_time": "",
                                "prev_status": "",
                                "prev_location": "",
                            })
                        else:
                            _prev_by_field = {f: str(_prev.get(f, "")) for f in WITNESS_DELTA_FIELDS}
                            _changed_fields = {
                                f for f in WITNESS_DELTA_FIELDS
                                if _cur_by_field[f] != _prev_by_field[f]
                            }
                            if not _changed_fields:
                                continue
                            # Migration burst guard (Gemini concern #1): API_Cache
                            # did not previously store Location, so on the first
                            # cycle(s) after this deploy EVERY cached entry has
                            # Location="" while the live entry has a real value.
                            # Without this guard, every pre-existing meeting would
                            # emit a bogus CHANGED delta. Real Location changes —
                            # prev non-empty and current non-empty but different —
                            # still pass through untouched. Count backfills so the
                            # one-time burst is visible without being noise.
                            if (
                                _changed_fields == {"Location"}
                                and _prev_by_field["Location"] == ""
                                and _cur_by_field["Location"] != ""
                            ):
                                source_miss_counts["witness_location_backfills"] += 1
                                continue
                            _witness_deltas.append({
                                "seen_at_utc": _witness_seen_at_utc,
                                "run_id": _witness_run_id,
                                "event_type": "CHANGED",
                                "meeting_date": _mdate,
                                "committee": _mcomm,
                                "time": _cur_by_field["Time"],
                                "sort_time": _cur_by_field["SortTime"],
                                "status": _cur_by_field["Status"],
                                "location": _cur_by_field["Location"],
                                "prev_time": _prev_by_field["Time"],
                                "prev_sort_time": _prev_by_field["SortTime"],
                                "prev_status": _prev_by_field["Status"],
                                "prev_location": _prev_by_field["Location"],
                            })
                    print(
                        f"📝 Schedule_Witness: {len(_witness_deltas)} deltas detected "
                        f"(ADDED+CHANGED); "
                        f"suppressed_location_backfills={source_miss_counts['witness_location_backfills']}."
                    )
                except Exception as _delta_err:
                    # Delta computation must never block the live merge. If it
                    # fails we still want the cache + master_events writes to
                    # proceed; the next cycle will recompute.
                    push_system_alert(
                        f"Schedule_Witness delta computation failed: {_delta_err}. "
                        f"Witness log skipped this cycle.",
                        status="WARN", category="DATA_ANOMALY", severity="WARN",
                        dedup_key="witness_delta_fail",
                    )
                    _witness_deltas = []

                # If LIS provides multiple schedule rows for the same date+committee,
                # promote any concrete time to sibling API/API_Skeleton rows that are
                # still placeholder time values.
                best_times = {}
                for ev in master_events:
                    if not str(ev.get("Source", "")).startswith("API"):
                        continue
                    date_key = str(ev.get("Date", "")).strip()
                    committee_key = str(ev.get("Committee", "")).strip()
                    if not date_key or not committee_key:
                        continue
                    t_val = str(ev.get("Time", "")).strip()
                    if _is_non_concrete_time(t_val):
                        continue
                    best_times[f"{date_key}_{committee_key}"] = {
                        "Time": t_val,
                        "SortTime": str(ev.get("SortTime", "23:59")).strip()
                    }

                if best_times:
                    for ev in master_events:
                        if not str(ev.get("Source", "")).startswith("API"):
                            continue
                        map_key = f"{str(ev.get('Date', '')).strip()}_{str(ev.get('Committee', '')).strip()}"
                        if map_key in best_times and _is_non_concrete_time(ev.get("Time", "")):
                            ev["Time"] = best_times[map_key]["Time"]
                            ev["SortTime"] = best_times[map_key]["SortTime"]

                    for map_key, sched in api_schedule_map.items():
                        if map_key in best_times and _is_non_concrete_time(sched.get("Time", "")):
                            sched["Time"] = best_times[map_key]["Time"]
                            sched["SortTime"] = best_times[map_key]["SortTime"]

        except (requests.RequestException, json.JSONDecodeError) as e:
            # A genuine upstream failure (network/HTTP/JSON) — the fetch or its parse broke. Degrade to
            # cached times (fail-open) and say so.
            print(f"🚨 API Schedule failed: {e}")
            push_system_alert(f"🚨 LIS Schedule API failed during run: {e}. Times may be stale or unavailable.", status="OFFLINE")
        except Exception as e:
            # ANY other exception in this ~400-line block is a WORKER CODE BUG, not an API failure — do NOT
            # let it wear the OFFLINE costume. Audit #105: an UnboundLocalError in the schedule loop was
            # alerted as "LIS Schedule API failed" for THREE merges; everyone read it as a transient LIS
            # outage while it silently gutted api_schedule_map/convene_times (meeting_unsourced 0→66,
            # breaker trips, two wrong diagnoses). Behavior stays fail-open (cycle continues on cached
            # times, breaker still guards the write) but the alert is now self-describing: exception TYPE +
            # the exact code line, severity CRITICAL, category UNKNOWN → human review (Standard #4).
            # Defensive frame extraction (Gemini #214): a crash inside the crash-handler would trade the
            # fail-open degrade for a hard worker failure. e.__traceback__ is guarded, frames may be empty.
            _frames = traceback.extract_tb(e.__traceback__) if e.__traceback__ else []
            _lineno = _frames[-1].lineno if _frames else "?"
            _srcline = (_frames[-1].line or "").strip()[:80] if _frames else ""
            print(f"🐛 WORKER BUG in schedule ingestion ({type(e).__name__} at line {_lineno}): {e}")
            push_system_alert(
                f"🐛 WORKER CODE BUG in schedule ingestion — {type(e).__name__} at line {_lineno} "
                f"(`{_srcline}`): {e}. This is NOT an LIS outage; schedule-derived "
                f"data (times/convene anchors/skeleton rows) is degraded this cycle and the breaker may trip. "
                f"Fix the code — this will NOT self-heal.",
                status="CRITICAL", category="UNKNOWN", severity="CRITICAL",
                dedup_key="schedule_ingestion_code_bug",
            )

    # ================================================================
    # PR-C2 Part B: write Schedule_Witness change-feed (append-only)
    # ================================================================
    # Append-only log of ADDED/CHANGED LIS Schedule API events, one row per
    # delta. NOT gated by the circuit breaker: witness is an independent tab
    # whose entire purpose is to survive cycle failures so Part C can run
    # HISTORY-vs-witness reconciliation even when Sheet1 was held back.
    #
    # Schema (13 cols): see WITNESS_HEADER (hoisted above the live loop).
    # ISO timestamps (YYYY-MM-DDTHH:MM:SSZ) sort lexically, so retention
    # deletes by contiguous prefix — done by L3b nightly audit, not here
    # (Gemini round-1 concern #2: in-cycle append + delete_rows race).
    #
    # Volume math: steady-state ~0-100 deltas/cycle × 96 cycles/day × 90-day
    # retention × 13 cols << Sheets' 10M-cell limit (change-feed semantics,
    # not snapshot). The size canary below surfaces runaway growth.
    # A-2 Part 2 (ZERO-TOUCH, Standard #8): the witness may live in VA·Ops to keep VA·Live lean, and the
    # worker moves it there ITSELF once VA·Live crosses the shard line — no command to run, no env var to set
    # (that half-manual design was the owner's exact objection: "will it always need that?" — no). One-time
    # + fail-CLOSED: _autoshard_witness_if_full copy-verify-then-deletes and only raises BEFORE any delete,
    # so a failure keeps the witness intact in VA·Live. WITNESS_WORKBOOK=ops remains a manual OVERRIDE.
    # Resolved ONCE here: every witness access (append, size-canary, Part-C read) flows through
    # _ensure_witness_tab → this book, so there is a single source of truth and no missed site.
    _witness_loc = "live"
    try:
        _witness_loc, _did_shard, _reclaimed = _autoshard_witness_if_full(sheet, WITNESS_TAB_NAME)
        if _did_shard:
            push_system_alert(
                f"Storage housekeeping (done automatically — nothing for you to do). VA·Live crossed the "
                f"{WITNESS_SHARD_THRESHOLD_CELLS:,}-cell line, so the internal Schedule_Witness log was moved to "
                f"the VA·Ops workbook"
                + (f", reclaiming ~{_reclaimed:,} cells" if _reclaimed else "")
                + ". Nothing lobbyist-facing changed and the calendar is unaffected.",
                status="INFO", category="DATA_ANOMALY", severity="INFO", dedup_key="witness_autoshard_done")
    except Exception as _shard_err:
        push_system_alert(
            f"Couldn't auto-move Schedule_Witness to VA·Ops this cycle ({_shard_err}); it stays in VA·Live "
            f"(no data lost — the copy is verified before the original is ever removed). Retries next cycle; "
            f"only needs a human if it keeps failing for days.",
            status="CRITICAL", category="API_FAILURE", severity="CRITICAL", dedup_key="witness_autoshard_fail")
        _witness_loc = "live"

    _use_ops = _witness_loc == "ops" or os.environ.get("WITNESS_WORKBOOK", "").strip().lower() == "ops"
    _witness_book = sheet
    if _use_ops:
        try:
            _witness_book = _open_book_by_key(sheet, OPS_WORKBOOK_ID)
            print(f"📝 {WITNESS_TAB_NAME}: using VA·Ops workbook ({OPS_WORKBOOK_ID[:12]}…).")
        except Exception as _ops_open_err:
            push_system_alert(
                f"Witness should be in VA·Ops but it could not be opened ({_ops_open_err}); witness falls "
                f"back to VA·Live this cycle.",
                status="WARN", category="API_FAILURE", severity="WARN", dedup_key="witness_ops_open_fail")
            _witness_book = sheet

    def _ensure_witness_tab():
        """Return the Schedule_Witness worksheet from the resolved witness workbook (_witness_book — VA·Live
        by default, VA·Ops when WITNESS_WORKBOOK=ops), auto-creating it with header on first call. Returns
        None on permanent failure so callers can skip gracefully."""
        try:
            return _witness_book.worksheet(WITNESS_TAB_NAME)
        except gspread.exceptions.WorksheetNotFound:
            try:
                new_ws = _witness_book.add_worksheet(
                    title=WITNESS_TAB_NAME,
                    rows=1000,
                    cols=len(WITNESS_HEADER),
                )
                new_ws.update(values=[WITNESS_HEADER], range_name="A1")
                print(f"📝 Created {WITNESS_TAB_NAME} tab with header.")
                return new_ws
            except Exception as _create_err:
                push_system_alert(
                    f"Could not create {WITNESS_TAB_NAME} tab: {_create_err}. "
                    f"PR-C2 witness log disabled until tab exists.",
                    status="WARN", category="API_FAILURE", severity="WARN",
                    dedup_key="witness_create_fail",
                )
                return None
        except Exception as _lookup_err:
            push_system_alert(
                f"Could not open {WITNESS_TAB_NAME} tab: {_lookup_err}. "
                f"PR-C2 witness log skipped this cycle.",
                status="WARN", category="API_FAILURE", severity="WARN",
                dedup_key="witness_open_fail",
            )
            return None

    witness_tab = None
    if _witness_deltas:
        witness_tab = _ensure_witness_tab()
        if witness_tab is not None:
            try:
                rows_to_append = [
                    [d[col] for col in WITNESS_HEADER]
                    for d in _witness_deltas
                ]
                witness_tab.append_rows(rows_to_append, value_input_option="RAW")
                print(
                    f"📝 {WITNESS_TAB_NAME}: appended {len(rows_to_append)} deltas "
                    f"(run_id={_witness_run_id})."
                )
            except Exception as _append_err:
                push_system_alert(
                    f"{WITNESS_TAB_NAME} append failed: {_append_err}. "
                    f"{len(_witness_deltas)} deltas lost this cycle; next cycle "
                    f"will re-observe any still-current state.",
                    status="WARN", category="API_FAILURE", severity="WARN",
                    dedup_key="witness_append_fail",
                )

    # Size canary (Gemini concern #2): in-cycle prune was removed because
    # append_rows + col_values(1) + delete_rows on the same tab in the same
    # cycle is a documented eventual-consistency race in the Sheets API — it
    # can silently delete rows we just wrote, or skew the prune boundary.
    # Retention is now owned by the L3b retention prune (SHIPPED in #126:
    # tools/witness_retention/prune.py + the witness_retention.yml workflow),
    # which runs outside the cycle path, shares the worker concurrency group
    # for exclusive tab access, and deletes rows older than 90 days.
    #
    # What stays in-cycle: a cheap first-column read so we can (a) WARN if
    # the tab exceeds the safety threshold — which would indicate the L3b
    # prune is NOT running — and (b) expose the row count in source_miss_counts so X-Ray can
    # plot witness growth. Read-only; no writes from here.
    if witness_tab is None:
        # Open read-only for the canary even if we had no deltas this cycle.
        witness_tab = _ensure_witness_tab()
    if witness_tab is not None:
        try:
            _witness_rows_total = len(witness_tab.col_values(1))
            source_miss_counts["witness_rows"] = _witness_rows_total
            if _witness_rows_total > WITNESS_CANARY_ROW_THRESHOLD:
                push_system_alert(
                    f"{WITNESS_TAB_NAME} row count is {_witness_rows_total:,} "
                    f"(> {WITNESS_CANARY_ROW_THRESHOLD:,}). L3b nightly audit "
                    f"retention prune has not been running; witness tab is "
                    f"approaching Sheets' 10M-cell limit. Manual compact or "
                    f"L3b audit required.",
                    status="WARN", category="DATA_ANOMALY", severity="WARN",
                    dedup_key="witness_canary_over_threshold",
                )
        except Exception as _canary_err:
            # Canary failure must not block the cycle. Surface it once so we
            # know the read path is broken — next cycle will retry.
            push_system_alert(
                f"{WITNESS_TAB_NAME} size canary read failed: {_canary_err}. "
                f"Retention monitoring disabled this cycle.",
                status="INFO", category="API_FAILURE", severity="INFO",
                dedup_key="witness_canary_read_fail",
            )

    # === Health-observability: per-cycle alert + metrics HISTORY tab (helper) ===
    # Sheet1 is OVERWRITTEN every cycle, so the operator only ever sees the LATEST
    # SYSTEM_ALERT / SYSTEM_METRICS row. Metrics_History is an append-only mirror of THIS
    # cycle's SYSTEM rows, so the Health tab can show alert HISTORY (what fired and when) +
    # metric TRENDS (sparklines), not just a point-in-time snapshot. Same minimal schema the
    # front-end already parses (Status / Origin / Outcome) plus a lexically-sortable
    # RunTimestampUTC so the OUT-OF-BAND prune (tools/metrics_history/prune.py) deletes by
    # contiguous prefix — no in-cycle append+delete_rows race (same rule as Schedule_Witness).
    # Defined at function-body scope (before its single call site in the end-of-cycle block),
    # never inside a conditional — CLAUDE.md pre-push audit #2.
    METRICS_HISTORY_TAB = "Metrics_History"
    METRICS_HISTORY_HEADER = ["RunTimestampUTC", "Status", "Origin", "Outcome"]

    def _ensure_metrics_history_tab():
        """Return the Metrics_History worksheet, auto-creating it with header on first call.
        Returns None on permanent failure so the caller skips gracefully (mirrors
        _ensure_witness_tab — same fail-open, alert-don't-crash contract)."""
        try:
            return sheet.worksheet(METRICS_HISTORY_TAB)
        except gspread.exceptions.WorksheetNotFound:
            try:
                _ws = sheet.add_worksheet(title=METRICS_HISTORY_TAB, rows=1000,
                                          cols=len(METRICS_HISTORY_HEADER))
                _ws.update(values=[METRICS_HISTORY_HEADER], range_name="A1")
                print(f"📈 Created {METRICS_HISTORY_TAB} tab with header.")
                return _ws
            except Exception as _mh_create_err:
                push_system_alert(
                    f"Could not create {METRICS_HISTORY_TAB} tab: {_mh_create_err}. "
                    f"Alert/metric history disabled until the tab exists.",
                    status="WARN", category="API_FAILURE", severity="WARN",
                    dedup_key="metrics_history_create_fail",
                )
                return None
        except Exception as _mh_open_err:
            push_system_alert(
                f"Could not open {METRICS_HISTORY_TAB} tab: {_mh_open_err}. "
                f"Alert/metric history skipped this cycle.",
                status="WARN", category="API_FAILURE", severity="WARN",
                dedup_key="metrics_history_open_fail",
            )
            return None

    # === SESSION MARKER FALLBACK FOR MISSING CONVENE TIMES ===
    # Some dates have session activity (adjourned, recessed) but no "Convenes" entry.
    # Use the earliest session marker as a fallback convene time.
    # This is an approximation, flagged via "~" prefix in the Time field.
    _session_markers = {}  # date -> chamber -> earliest (time, sort_time, name)
    for ev in master_events:
        if not str(ev.get("Source", "")).startswith("API"):
            continue
        committee = str(ev.get("Committee", ""))
        c_lower = committee.lower()
        if not any(k in c_lower for k in ["adjourned", "recessed", "reconvene"]):
            continue
        t = ev.get("Time", "")
        if not t or t.lower() in ("", "time tba", "tba"):
            continue
        date = ev.get("Date", "")
        chamber = "House" if "house" in c_lower else "Senate" if "senate" in c_lower else None
        if not chamber or not date:
            continue
        sort_t = ev.get("SortTime", "23:59")
        if date not in _session_markers:
            _session_markers[date] = {}
        if chamber not in _session_markers[date] or sort_t < _session_markers[date][chamber][1]:
            _session_markers[date][chamber] = (t, sort_t, committee)

    _fallback_count = 0
    for date, chambers in _session_markers.items():
        for chamber, (t, sort_t, name) in chambers.items():
            existing_time = convene_times.get(date, {}).get(chamber, {}).get("Time", "")
            if date not in convene_times or chamber not in convene_times.get(date, {}) or _is_non_concrete_time(existing_time):
                if date not in convene_times:
                    convene_times[date] = {}
                convene_times[date][chamber] = {
                    "Time": f"~{t}",
                    "SortTime": sort_t,
                    "Name": f"{chamber} Convenes",
                }
                _fallback_count += 1
    if _fallback_count:
        print(f"⚠️ {_fallback_count} convene times derived from session markers (adjourned/recessed fallback)")

    # === CONVENE TIME COVERAGE DIAGNOSTIC ===
    # Log which dates have convene times and which don't.
    # Floor actions on dates without convene times become Journal Entry -> Ledger.
    convene_dates_house = sorted([d for d in convene_times if "House" in convene_times[d]])
    convene_dates_senate = sorted([d for d in convene_times if "Senate" in convene_times[d]])
    print(f"📊 Convene time coverage: House={len(convene_dates_house)} dates, Senate={len(convene_dates_senate)} dates")
    if convene_dates_house:
        print(f"   House range: {convene_dates_house[0]} to {convene_dates_house[-1]}")
    if convene_dates_senate:
        print(f"   Senate range: {convene_dates_senate[0]} to {convene_dates_senate[-1]}")

    _phase("setup + all fetches (session/maps/schedule/docket/witness/API_Cache-read)")
    print("📡 Processing HISTORY.CSV via Sequential Turing Machine...")
    # `blob.lis.virginia.gov` was a CNAME alias to the canonical Azure
    # blob host; verified NXDOMAIN universally as of 2026-05-05. Use the
    # canonical Azure URL only (matches DOCKET.CSV's URL pattern at line
    # ~2066). If this fails, surface it loudly — there is no longer a
    # second host to fall back to. See [[failures/assumptions_audit#52]].
    df_past = _history_future.result()   # prefetched at the top of the fetch section; already downloaded
    _blob_pool.shutdown(wait=False)
    _phase("HISTORY.CSV download (prefetched — should be ~0s if hidden behind phase 1)")

    # Source-feed freshness (the grounded form of "per-bill freshness"): age of the HISTORY.CSV
    # blob itself. parsedate_to_datetime handles the RFC-1123 Last-Modified ("Wed, 21 Oct 2026
    # 07:28:00 GMT"); a negative/None result leaves -1 (unknown) — never a false-fresh 0.
    try:
        _hist_lm = _blob_last_modified.get(f"https://lis.blob.core.windows.net/lisfiles/{blob_code}/HISTORY.CSV")
        if _hist_lm:
            from email.utils import parsedate_to_datetime
            _lm_dt = parsedate_to_datetime(_hist_lm)
            if _lm_dt is not None:
                if _lm_dt.tzinfo is None:
                    _lm_dt = _lm_dt.replace(tzinfo=timezone.utc)
                _age_min = (datetime.now(timezone.utc) - _lm_dt).total_seconds() / 60.0
                if _age_min >= 0:
                    source_miss_counts["history_blob_age_min"] = round(_age_min, 1)
                    print(f"🕒 HISTORY.CSV source blob last modified {_hist_lm} ({_age_min:.0f} min ago).")
    except Exception as _lm_err:
        # Optional ≠ silent (Standard #4/#6, audit #48): a parse failure leaves -1 (unknown) and must
        # never crash the cycle, but it must SURFACE — otherwise the Health source-feed gauge can simply
        # vanish with no metric/alert explaining why. Counter + categorized alert (dedup on the exception
        # type so a recurring break can't flood); the alert rides this cycle's Sheet1 write (CodeRabbit #181).
        print(f"⚠️ HISTORY.CSV blob-age computation skipped ({_lm_err})")
        source_miss_counts["history_blob_age_monitor_failures"] = (
            source_miss_counts.get("history_blob_age_monitor_failures", 0) + 1
        )
        push_system_alert(
            f"HISTORY.CSV blob-age computation skipped: {type(_lm_err).__name__}: {_lm_err}. "
            f"Source-feed freshness shows 'unknown' this cycle.",
            status="INFO", category="DATA_ANOMALY", severity="INFO",
            dedup_key=f"history_blob_age_monitor_fail::{type(_lm_err).__name__}",
        )

    # Always-defined BEFORE the empty-HISTORY branch so the Stage-2 input signature
    # never NameErrors on an empty cycle (Gemini #146). Populated from VOTE.CSV below
    # independently of HISTORY availability below.
    _vote_id_set = set()
    if df_past.empty:
        push_system_alert(
            f"HISTORY.CSV fetch returned empty for session {blob_code} from "
            f"lis.blob.core.windows.net. Worker will proceed with no past-action "
            f"data this cycle — Sheet1 row count will collapse if this persists.",
            status="CRITICAL", category="API_FAILURE", severity="CRITICAL",
            dedup_key="history_csv_fetch_empty",
        )

    # The actions HISTORY.CSV is missing (frozen at LIS since 2026-07-30), from the tab the bill job keeps.
    source_miss_counts["history_last_day_unproven"] = len(_unproven := bills_on_the_files_last_day(
        df_past, source_miss_counts.get("history_blob_age_min", -1), datetime.now(timezone.utc)))
    if _unproven:
        push_system_alert(f"HISTORY.CSV stopped updating, and {len(_unproven)} bill(s) acted on the day it stopped (e.g. {_unproven[:5]}). "
                          f"Later actions of that same day may be missing.",
                          status="WARN", category="API_FAILURE", severity="WARN", dedup_key="history_last_day_unproven")
    try:
        df_past, _filled, _events_bad, _behind, _compared = read_missing_actions(sheet, df_past, _session_code_5d)
        source_miss_counts.update(history_rows_filled=_filled, calendar_actions_behind=len(_behind), calendar_actions_compared=_compared)
        if _behind:
            push_system_alert(f"{len(_behind)} of {_compared} bills have a newer action on their own page than on the calendar "
                              f"(e.g. {', '.join(_behind[:5])}). The calendar is missing actions.",
                              status="CRITICAL", category="DATA_ANOMALY", severity="CRITICAL", dedup_key="calendar_actions_behind")
        print(f"🧩 {_filled} action(s) HISTORY.CSV lacks were added from {bill_events_fill.EVENTS_TAB}; "
              f"{_compared - len(_behind)} of {_compared} bills are as new as their own page.")
        _lost = bill_events_fill.places_unknown(FILLED_EVENTS, lambda c: COMMITTEE_CODE_MAP.get(c, ""),
                                                lambda n: COMMITTEE_ID_TO_CODE.get(n, ""))
        source_miss_counts["bills_place_unknown"] = len(_lost)
        if _lost:
            push_system_alert(f"{len(_lost)} bill(s): LIS's own fields don't say which committee has the bill now ({'; '.join(_lost[:5])}). "
                              f"The calendar shows it where it last acted.",
                              status="WARN", category="COMMITTEE_DRIFT", severity="WARN", dedup_key="bills_place_unknown")
        if _events_bad:
            push_system_alert(f"{bill_events_fill.EVENTS_TAB}: {_events_bad} row(s) unreadable; those bills' newest "
                              f"actions may be missing from the calendar this cycle.",
                              status="WARN", category="DATA_ANOMALY", severity="WARN",
                              dedup_key="history_fill_unreadable")
    except (gspread.exceptions.GSpreadException, requests.exceptions.RequestException, ValueError) as _fill_err:
        source_miss_counts["history_rows_filled"] = -1
        push_system_alert(f"The actions missing from HISTORY.CSV could not be added and checked "
                          f"({type(_fill_err).__name__}: {_fill_err}); bill actions newer than that file are not on "
                          f"the calendar this cycle.",
                          status="CRITICAL", category="API_FAILURE", severity="CRITICAL", dedup_key="history_fill_failed")

    _date_col = next((c for c in df_past.columns if 'date' in c.lower()), None)
    _text_col = next((c for c in df_past.columns if 'desc' in c.lower() or 'action' in c.lower()), None)
    _met = {(day, ch) for d, chs in convene_times.items() if (day := _event_date(d)) for ch, v in chs.items()
            if (api_schedule_map.get(f"{d}_{v.get('Name', '')}") or {}).get("Status") != "CANCELLED"}
    _acted = {(_event_date(d), {"H ": "House", "S ": "Senate"}.get(str(t)[:2])) for d, t in
              (zip(df_past[_date_col], df_past[_text_col]) if _date_col and _text_col else ())}
    _silent, _judged = floor_days_without_actions(_met, _acted, _today_naive.date(), (session_data or {}).get("convenes"),
                                                  (session_data or {}).get("last_day"))
    source_miss_counts.update(calendar_floor_days_silent=len(_silent), calendar_floor_days_judged=_judged)
    if _silent:
        push_system_alert(f"The calendar has no action by a chamber on {len(_silent)} of {_judged} recent days it met "
                          f"({', '.join(f'{c} {d}' for d, c in _silent[:6])}). A source has stopped or lost a day.",
                          status="CRITICAL", category="API_FAILURE", severity="CRITICAL",
                          dedup_key="calendar_floor_days_silent")

    # Initialize LegEvent persistent cache state UNCONDITIONALLY here,
    # before the HISTORY-dependent block. The cache loads from Google
    # Sheets (LegEvent_Bills + LegEvent_Events tabs), not from HISTORY.CSV
    # — its preconditions are independent of df_past. The unconditional
    # `_persist_legevent_cache(...)` call later in this function (~line
    # 3340, PR-C7.0.2 placement) references `legevent_bills_meta /
    # legevent_bills_ws / legevent_events_ws`; if HISTORY.CSV fails AND
    # those vars aren't bound here, that call raises UnboundLocalError
    # before the alert above can land in Sheet1. Hydration (which
    # genuinely needs df_past) stays inside the `if not df_past.empty:`
    # block below. See [[failures/assumptions_audit#50]] for the
    # function-scope-binding lesson and Codex P1 review on PR #44.
    legevent_now_utc = datetime.now(timezone.utc)
    legevent_bills_ws, legevent_events_ws = _get_or_create_legevent_tabs(
        sheet, push_system_alert,
    )
    legevent_bills_meta, _persistent_events_cache = _load_legevent_cache(
        legevent_bills_ws, legevent_events_ws, push_system_alert,
        active_session=_session_code_5d,
    )
    # Seed the per-cycle resolver cache from the persistent store. The
    # PR-C3.1 resolver short-circuits on `cache_key in legislation_event_cache`
    # so any pre-populated entry skips the network fetch.
    _legislation_event_cache.update(_persistent_events_cache)

    source_miss_counts["legevent_cache_loaded_bills"] = len(legevent_bills_meta)
    source_miss_counts["legevent_cache_loaded_events"] = sum(
        len(v) for v in _persistent_events_cache.values()
    )

    # PR-C7.1b-1: Status-grouping drift check (Standard #1 — static values
    # must have runtime validation that alerts when they drift). The
    # structural router groups LIS's published Status vocabulary; if LIS
    # adds a NEW status, our grouping silently routes it via the
    # time-presence fallback until extended. Fetch LIS's published list
    # and alert on any status we haven't classified. Read-only; any fetch
    # failure degrades to an INFO and skips (never blocks the cycle).
    try:
        _sl = http_session.get(
            "https://lis.virginia.gov/Legislation/api/GetLegislationStatusListAsync",
            headers=LEGISLATION_EVENT_HEADERS, timeout=10,
        )
        if _sl.status_code == 200:
            _sl_json = _sl.json()
            # Gemini review: verify References is a LIST before iterating —
            # a non-iterable truthy value (int/bool from an unexpected API
            # shape) would otherwise raise TypeError. (Caught by the
            # surrounding try, but this degrades cleanly to "skipped"
            # rather than a generic exception. Fragile-data mandate.)
            _refs = _sl_json.get("References") if isinstance(_sl_json, dict) else None
            _live_status_names = [
                x.get("Name") for x in _refs if isinstance(x, dict)
            ] if isinstance(_refs, list) else []
            _status_drift = _validate_status_grouping(_live_status_names)
            # GREEN-STATE: record the outcome (0 = clean, N = drift) so the Health tab can show this
            # canary actively ran. Only when the upstream list ACTUALLY produced statuses — a 200 with
            # empty References would otherwise validate [] -> 0 and report a FALSE green; leave -1
            # (unknown) in that case, and on the HTTP-fail / except paths below (CodeRabbit #181).
            if _live_status_names:
                source_miss_counts["canary_status_grouping"] = len(_status_drift)
            if _status_drift:
                # PR-C7.1b-1 observability: print on EVERY path (not just
                # success) so the worker LOG is self-describing — push_alert
                # only reaches Sheet1, invisible in stdout. Drift is the
                # anomaly we MOST need to see in the log.
                print(f"🚨 Status-grouping DRIFT: {len(_status_drift)} unclassified status(es): {_status_drift}")
                push_system_alert(
                    f"LegislationStatus drift: LIS publishes {len(_status_drift)} "
                    f"status(es) the structural router has not classified "
                    f"(meeting/admin): {_status_drift}. These route via the "
                    f"time-presence fallback until structural_router's grouping "
                    f"is extended. See assumptions_audit #58.",
                    status="CRITICAL", category="DATA_ANOMALY", severity="CRITICAL",
                    dedup_key=f"status_grouping_drift::{','.join(_status_drift)}",
                )
            else:
                print(f"✅ Status-grouping coverage: all {len(_live_status_names)} published statuses classified.")
        else:
            print(f"⚠️ Status-grouping drift check: LegislationStatus list HTTP {_sl.status_code} — skipped this cycle.")
            push_system_alert(
                f"Could not fetch LegislationStatus list for drift check: HTTP {_sl.status_code}. "
                f"Skipping drift validation this cycle.",
                status="INFO", category="API_FAILURE", severity="INFO",
                dedup_key="status_list_fetch_http",
            )
    except Exception as _sl_err:
        print(f"⚠️ Status-grouping drift check skipped: {type(_sl_err).__name__}: {_sl_err}")
        push_system_alert(
            f"Status-grouping drift check skipped (fetch/parse failed): {type(_sl_err).__name__}: {_sl_err}.",
            status="INFO", category="API_FAILURE", severity="INFO",
            dedup_key="status_list_fetch_exc",
        )

    # Pre-init: refid_col is assigned only inside `if not df_past.empty:` below, but the post-loop
    # refid-shape drift monitor reads it on EVERY path (incl. an empty-history cycle). Without this it
    # UnboundLocalErrors there — caught, but it silently suppresses the monitor + would fire a spurious
    # WARN every empty cycle. Bound to None so the monitor's `if refid_col` guard cleanly skips. (audit #49)
    refid_col = None
    # Vote publication is independent of HISTORY availability. A frozen/empty history must not disable
    # the vote-feed referee that could expose the upstream outage (source-register READY, audit #198).
    _vote_last_modified = None
    try:
        _vote_url = f"https://lis.blob.core.windows.net/lisfiles/{blob_code}/VOTE.CSV"
        # LIS-safety guardrail #1: conditional fetch (don't re-download unchanged VOTE.CSV).
        # Reuses the blob-cache helpers; a 304 = Azure byte-identity guarantee → reuse cached
        # bytes; the length-guarded cache + fail-safe full GET keep this accuracy-neutral.
        _v_etag, _v_cached = _read_blob_cache(_vote_url)
        _vr = http_session.get(_vote_url, timeout=60,
                               headers={**HEADERS, **({"If-None-Match": _v_etag} if _v_etag else {})})
        if _vr.status_code == 304 and _v_cached is not None:
            _v_bytes = _v_cached
            blob_cache_stats["reuse_304"] += 1
            print(f"♻️  blob cache HIT — 304, reused {len(_v_bytes)//1024} KB (no re-download): {_vote_url}")
        else:
            # 304 with NO usable cache (race/eviction) hands back an EMPTY body that
            # raise_for_status() does NOT reject (304 is 3xx) — re-GET UNCONDITIONALLY first
            # so we never overwrite the cache with empty bytes (Gemini #154 critical).
            if _vr.status_code == 304:
                _vr = http_session.get(_vote_url, headers=HEADERS, timeout=60)
            _vr.raise_for_status()   # non-200 (404/500) -> except below, a DISTINCT "fetch failed" alert
            _v_bytes = _vr.content
            blob_cache_stats["download_200"] += 1
            _write_blob_cache(_vote_url, _vr.headers.get("ETag"), _v_bytes, _vr.headers.get("Last-Modified"))
        _vote_last_modified = _vr.headers.get("Last-Modified") or _cached_stamp(_vote_url)
        for _vrow in csv.reader(io.StringIO(_v_bytes.decode("utf-8", "replace"))):
            if _vrow and _vrow[0].strip().isdigit():
                _vote_id_set.add(_vrow[0].strip())
    except Exception as _ve:
        push_system_alert(f"VOTE.CSV fetch failed ({_ve}); refid vote-join unavailable (shadow telemetry).",
                          status="WARN", category="API_FAILURE", severity="WARN", dedup_key="vote_csv_fail")
    _vote_liveness = feed_liveness.vote_stamp(_vote_last_modified, datetime.now(timezone.utc))
    source_miss_counts["vote_blob_age_min"] = _vote_liveness["age_min"]
    if _vote_liveness["verdict"] != "pass":
        push_system_alert(_vote_liveness["why"] + "; vote-source publication freshness is "
                          + ("stale." if _vote_liveness["verdict"] == "fail" else "unknown."),
                          status="WARN", category="API_FAILURE", severity="WARN", dedup_key="vote_csv_liveness")
    if not df_past.empty:
        bill_col = next((c for c in df_past.columns if 'bill' in c.lower()), 'BillNumber')
        date_col = next((c for c in df_past.columns if 'date' in c.lower()), 'HistoryDate')
        desc_col = next((c for c in df_past.columns if 'desc' in c.lower() or 'action' in c.lower()), 'Description')
        refid_col = next((c for c in df_past.columns if 'refid' in c.lower() or 'ref_id' in c.lower() or 'ref' in c.lower()), None)
        if refid_col:
            print(f"🔑 Found refid column: '{refid_col}' — enabling structural committee resolution.")
        else:
            print("⚠️ No refid column found in HISTORY.CSV — falling back to text-only committee matching.")
        df_past['CleanBill'] = df_past[bill_col].astype(str).str.replace(' ', '').str.upper()
        df_past['ParsedDate'] = pd.to_datetime(df_past[date_col], errors='coerce')
        # === PR-C8.1 (SHADOW): structural refid-class indexes (read-only telemetry) ===
        # Two indexes the refid classifier needs, both derived from authorized-session data:
        #   _vote_id_set  — VOTE.CSV roll-call keys (a numeric refid in this set = floor vote)
        #   _refid_fanout — (numeric refid, date) -> distinct-bill count (batch-document signature)
        # NOTHING is reclassified here; we only STAMP RefidClass per row for native measurement
        # before the C8.2 flip. See docs/architecture/pr_c8_structural_classification.md.
        # VOTE.CSV is a RAGGED csv (each roll-call row has a different member count), which
        # pandas/safe_fetch_csv silently mangles to 0 usable ids — fetch raw and read with
        # csv.reader. Vote id = the first column (a digit string like "26110000").
        # (_vote_id_set already initialised right after the HISTORY fetch — Gemini #146.)
        # THIN-VOTE GUARD — RECALIBRATED 2026-07-29 (owner-reported chronic alert; pre-push audit #14).
        #
        # This was `len(_vote_id_set) < 50`, an ABSOLUTE floor. The 20261→20262 rollover made it fire every
        # cycle: a session that has just begun legitimately has almost no roll calls, and the alert cannot
        # clear until the new session accumulates 50 — i.e. a chronic warning that says nothing.
        # A permanent alert is worse than no alert, because it teaches the reader to ignore the panel.
        #
        # MEASURED on both authorised sessions rather than guessed:
        #   20261 (complete) : 1,606 numeric vote ids over 65,414 history rows  (ratio 0.0246)
        #   20262 (fresh)    :    18 numeric vote ids over  1,318 history rows  (ratio 0.0137)
        # The RATIOS are the same order — it is the absolute count that differs, which is precisely what a
        # young session looks like and precisely what the old threshold could not tell from a broken feed.
        #
        # So the condition this alert actually guards is "VOTE.CSV came back truncated while the session is
        # demonstrably active", which needs BOTH terms:
        #   • the session is underway   -> history rows past a floor well above a fresh session's ~1.3k
        #   • votes are absent for that activity -> ratio far below the ~0.014–0.025 a real session sustains
        # A truncated fetch mid-session drives the ratio toward 0 and still fires. A young session does not.
        _VOTE_SESSION_UNDERWAY_ROWS = 5_000     # 20262 sat at 1,318; 20261 at 65,414
        _VOTE_MIN_RATIO = 0.005                 # a third of the lowest ratio actually observed
        _hist_rows = len(df_past)
        _vote_ratio = (len(_vote_id_set) / _hist_rows) if _hist_rows else 0.0
        if _hist_rows >= _VOTE_SESSION_UNDERWAY_ROWS and _vote_ratio < _VOTE_MIN_RATIO:
            push_system_alert(f"VOTE.CSV returned {len(_vote_id_set)} roll-call ids against {_hist_rows:,} "
                              f"history rows (ratio {_vote_ratio:.4f}, expected ≳{_VOTE_MIN_RATIO}); the "
                              f"session is active so this reads as a truncated feed, not a young session. "
                              f"refid vote-join evidence degraded this cycle (shadow telemetry only).",
                              status="WARN", category="API_FAILURE", severity="WARN", dedup_key="vote_csv_thin")
        print(f"🗳️  VOTE.CSV roll-call ids: {len(_vote_id_set)} (refid vote-join index)")
        _refid_fanout = {}
        if refid_col:
            _fan = {}
            for _rid, _pdt, _cb in zip(df_past[refid_col], df_past['ParsedDate'], df_past['CleanBill']):
                _rids = _normalize_refid(_rid)   # float64/nan-proof (matches the stamp's key)
                if _rids.isdigit() and pd.notna(_pdt):
                    _fan.setdefault((_rids, _pdt.strftime('%Y-%m-%d')), set()).add(_cb)
            _refid_fanout = {_k: len(_v) for _k, _v in _fan.items()}
        # df_past window (assumptions_audit #68/#75). The flaky-subset SessionEvents
        # bug that silently SHRANK this window (2026-06-03: processed=310 vs 65,180)
        # is now fixed at the ROOT in extract_dates — the start is anchored to the
        # stable SessionYear (Nov 1 prior year), never the flaky min(events). So no
        # hardcoded INVESTIGATION_* floor is needed; the only guard is extending the
        # upper bound to today so an in-progress session captures recent rows.
        # A carried-over bill's 2026 actions ARE in the 2027 file (443 bills); this start date is what
        # leaves them out. Standard #2 (no silent shrink) + #5 (fully API-derived).
        _eff_start = test_start_date
        _eff_end = max(test_end_date, _today_naive)
        # Count every row the window removes, by reason, BEFORE removing it (audit #172). An unparseable date
        # compares False on both sides and used to vanish here without a trace.
        _pd_dates = df_past['ParsedDate']
        _undated = int(_pd_dates.isna().sum())
        source_miss_counts["history_rows_file"] = int(len(df_past))
        source_miss_counts["history_rows_before_window"] = int((_pd_dates < _eff_start).sum())
        source_miss_counts["history_rows_after_window"] = int((_pd_dates > _eff_end).sum())
        source_miss_counts["history_rows_undated"] = _undated
        _newest = _pd_dates.max()
        source_miss_counts["history_newest_date"] = _newest.strftime('%Y-%m-%d') if pd.notna(_newest) else ""
        source_miss_counts["history_window_counted"] = True
        if _undated:
            push_system_alert(f"HISTORY.CSV: {_undated} row(s) have an unparseable date and were left out of the "
                              f"calendar window this cycle (column {date_col!r}). LIS may have changed the date "
                              f"format; these actions are not on the calendar.",
                              status="WARN", category="DATA_ANOMALY", severity="WARN",
                              dedup_key="history_undated_rows")
        df_past = df_past[(df_past['ParsedDate'] >= _eff_start) & (df_past['ParsedDate'] <= _eff_end)]
        source_miss_counts["history_rows_in_window"] = int(len(df_past))
        print(f"🗓️  HISTORY window {_eff_start:%Y-%m-%d}..{_eff_end:%Y-%m-%d}: {len(df_past)} of "
              f"{source_miss_counts['history_rows_file']} rows in window "
              f"({source_miss_counts['history_rows_before_window']} before, "
              f"{source_miss_counts['history_rows_after_window']} after, {_undated} undated; "
              f"newest {source_miss_counts['history_newest_date'] or 'none'})")

        # Were the bills a committee voted on listed for that meeting beforehand? (docket file + agenda pages)
        _voted = {}
        if not refid_col:   # meetings_unlisted stays -1, "not judged"
            push_system_alert("The history has no reference column this run, so committee votes can't be read and no meeting was checked for bills we "
                              "had not listed. LIS may have renamed the column.", status="WARN", category="DATA_ANOMALY", severity="WARN",
                              dedup_key="agenda_share::no_refid")
        for _bill, _day, _ref in zip(df_past['CleanBill'], df_past['ParsedDate'], df_past[refid_col]) if refid_col else ():
            _full = re.match(r"([HS]\d{1,2})V\d+$", str(_ref).strip())     # the full committee's recorded vote, not a subcommittee's
            _room = resolve_committee_from_refid(_full.group(0))[0] if _full else None
            if _room:
                _voted.setdefault((_day.strftime('%Y-%m-%d'), _room), set()).add(_bill)
        _unlisted, _share = meetings_we_did_not_list(_voted, docket_memory, _today_naive.date())
        source_miss_counts["meetings_unlisted"] = len(_unlisted) if refid_col else -1
        source_miss_counts["agenda_bills_listed"] = {c: f"{a} of {n}" for c, (a, n) in _share.items()}
        for _ch, (_a, _n) in _share.items():
            _thin = _n >= AGENDA_MIN_BILLS and _a < _n * AGENDA_MIN_SHARE
            _miss = [f"{c} {d} ({k} bills)" for d, c, k in _unlisted if c.startswith(_ch)]
            if _thin or _miss:
                push_system_alert(f"{_ch} committees voted on {_n} bills in the last {AGENDA_LOOKBACK_DAYS} days; we had listed {_a} of them for "
                                  f"the meeting beforehand. Meetings with none listed: {', '.join(_miss[:5]) or 'no whole meeting'}.",
                                  status="WARN" if _thin else "INFO", category="DATA_ANOMALY", severity="WARN" if _thin else "INFO",
                                  dedup_key=f"agenda_share::{_ch}")

        # ============================================================
        # PR-C2 Part C: HISTORY-vs-witness reconciliation (gap recovery)
        # ============================================================
        # Runs ONLY when Part A detected a gap that crossed the CRITICAL
        # threshold (>= GAP_CRITICAL_MINUTES) AND the gap is bounded (<=
        # GAP_RECONCILIATION_MAX_DAYS). Over the 7-day cap the check is
        # skipped with a CRITICAL alert — the window is too wide for the
        # blind-window-loss signal to be actionable (user requested manual
        # review above that threshold).
        #
        # "Active re-poll" is already happening: the current cycle's live
        # Schedule API pass (Part B) captured whatever LIS has NOW. Part C
        # is the downstream check — for each meeting-verb HISTORY row whose
        # ParsedDate falls inside the gap window, see if Schedule_Witness has
        # ANY evidence that ANY committee was scheduled on that same date.
        # A date with meeting-verb HISTORY actions but zero witness evidence
        # = confirmed blind-window loss (we were offline while LIS surfaced
        # and then retracted the schedule, and the meeting happened anyway).
        #
        # NOTE (future consideration): the CRITICAL notification here is
        # routed through push_system_alert → SYSTEM_ALERT row. Owner may
        # later want this on a dedicated dashboard / push channel. See
        # docs/ideas/future_improvements.md (PR-C2 7-day alert routing).
        _reconciliation_should_run = (
            gap_cause in {"outage", "breaker_carryforward"}
            and gap_minutes is not None
            and gap_minutes >= GAP_CRITICAL_MINUTES
            and _gap_window_start_utc is not None
        )
        if _reconciliation_should_run:
            _gap_days = gap_minutes / (60.0 * 24.0)
            if _gap_days > GAP_RECONCILIATION_MAX_DAYS:
                push_system_alert(
                    f"Gap-recovery reconciliation SKIPPED: gap of {_gap_days:.2f} days exceeds "
                    f"{GAP_RECONCILIATION_MAX_DAYS}-day cap (gap_cause={gap_cause}). "
                    f"HISTORY.CSV will still be processed, but blind-window losses during "
                    f"the gap cannot be confirmed programmatically. Manual review required.",
                    status="CRITICAL", category="DATA_ANOMALY", severity="CRITICAL",
                    dedup_key=f"gap_reconciliation_oversized::{_cycle_start_utc.strftime('%Y-%m-%d')}",
                )
            else:
                try:
                    _et = pytz.timezone("America/New_York")
                    _gap_start_et_date = _gap_window_start_utc.astimezone(_et).date()
                    _cycle_end_et_date = _cycle_start_utc.astimezone(_et).date()
                    gap_date_strs = set()
                    _d = _gap_start_et_date
                    while _d <= _cycle_end_et_date:
                        gap_date_strs.add(_d.strftime("%Y-%m-%d"))
                        _d += timedelta(days=1)

                    # Build witness date index from THIS cycle's deltas +
                    # any prior witness rows. Prior rows matter for gaps
                    # that start long before the current cycle — we may
                    # have witnessed a committee well ahead of its meeting
                    # date. Read failure falls back to deltas-only; alert
                    # fires but reconciliation proceeds with a weaker index
                    # (better a partial check than no check).
                    witness_dates = {
                        delta.get("meeting_date", "") for delta in _witness_deltas
                    }
                    if witness_tab is not None:
                        try:
                            # Gemini round-3 HIGH: do NOT use get_all_values()
                            # — Schedule_Witness is a change-feed that can
                            # approach Sheets' 10M-cell ceiling; pulling the
                            # entire tab into memory every cycle is a
                            # scale cliff. Only meeting_date is needed to
                            # build the witness-date set. WITNESS_HEADER is
                            # the canonical schema we write at tab creation,
                            # so the column index is stable; col_values is
                            # 1-indexed.
                            _date_col_idx = WITNESS_HEADER.index("meeting_date") + 1
                            _dates_from_tab = witness_tab.col_values(_date_col_idx)
                            if len(_dates_from_tab) > 1:
                                # _dates_from_tab[0] is the header cell; skip it.
                                witness_dates.update(_dates_from_tab[1:])
                        except Exception as _wread_err:
                            push_system_alert(
                                f"Part C reconciliation: couldn't read {WITNESS_TAB_NAME} "
                                f"for prior-cycle witness index ({_wread_err}). Falling "
                                f"back to this-cycle deltas only.",
                                status="WARN", category="API_FAILURE", severity="WARN",
                                dedup_key="reconciliation_witness_read_fail",
                            )

                    if refid_col and refid_col in df_past.columns:
                        # Part C: STRUCTURAL meeting signal — a recorded-vote refid (VOTE_COMMITTEE /
                        # VOTE_FLOOR). Cache-INDEPENDENT (computed from History_refid + the VOTE.CSV id
                        # set, both already in scope here — this block runs BEFORE the LegEvent cache
                        # is hydrated, so route_event is unavailable). Replaces the VA-English
                        # MEETING_VERB_TOKENS proxy — the last text dependency in the worker
                        # (Standard #3/#6, 50-state-clean). Measured (full 20261 HISTORY): of 51
                        # verb-flagged dates the recorded-vote signal catches 45, and all 6 "misses"
                        # are BENIGN — 4 are non-session FALSE-positives the verb mask over-caught
                        # (three Sundays + a Sunday batch-dated bulk of "read first time"), and 2 are
                        # floor days whose chamber convene the witness side records anyway. Committee
                        # meetings (the real blind-window risk) always produce a recorded vote, so they
                        # are caught — the structural signal is MORE precise here, not less. Filter to
                        # gap dates FIRST (a small window) so classify_refid runs on few rows.
                        _date_strs_series = df_past['ParsedDate'].dt.strftime('%Y-%m-%d')
                        _gap_rows = df_past[_date_strs_series.isin(gap_date_strs)]
                        if len(_gap_rows):
                            # Normalize each refid ONCE (Gemini #123), then both the VOTE.CSV
                            # membership test and classify_refid reuse it (classify_refid's internal
                            # normalize is idempotent on an already-clean value).
                            _norm_refids = _gap_rows[refid_col].map(_normalize_refid)
                            _meeting_mask = _norm_refids.map(
                                lambda _r: _classify_refid(_r, in_vote_csv=(_r in _vote_id_set))
                                in (_REFID_VOTE_COMMITTEE, _REFID_VOTE_FLOOR)
                            )
                            _candidates = _gap_rows[_meeting_mask]
                        else:
                            _candidates = _gap_rows  # empty (no HISTORY rows in the gap window)

                        _reconciled_dates = 0
                        _blind_window_dates = 0
                        for _gdate, _group in _candidates.groupby(
                            _candidates['ParsedDate'].dt.strftime('%Y-%m-%d')
                        ):
                            _reconciled_dates += 1
                            if _gdate not in witness_dates:
                                _blind_window_dates += 1
                                _bills = (
                                    _group[bill_col].astype(str)
                                    .str.replace(' ', '').str.upper().unique().tolist()
                                )
                                _bills_sample = ', '.join(_bills[:5])
                                if len(_bills) > 5:
                                    _bills_sample += f"...+{len(_bills) - 5}"
                                push_system_alert(
                                    f"CONFIRMED BLIND-WINDOW LOSS on {_gdate}: HISTORY shows "
                                    f"{len(_group)} recorded-vote meeting actions (bills: {_bills_sample}) "
                                    f"but {WITNESS_TAB_NAME} has zero evidence of ANY committee "
                                    f"being scheduled that date. Gap window: "
                                    f"{_gap_start_et_date}→{_cycle_end_et_date} "
                                    f"(cause={gap_cause}, gap_minutes={gap_minutes:.1f}).",
                                    status="WARN", category="DATA_ANOMALY", severity="WARN",
                                    dedup_key=f"blind_window_loss::{_gdate}::{gap_cause}",
                                )
                        print(
                            f"🔍 Part C reconciliation: checked {len(_candidates)} "
                            f"recorded-vote meeting HISTORY rows across {_reconciled_dates} of "
                            f"{len(gap_date_strs)} gap-window dates; "
                            f"{_blind_window_dates} confirmed blind-window dates."
                        )
                        source_miss_counts["reconciliation_blind_dates"] = _blind_window_dates
                        source_miss_counts["reconciliation_checked_dates"] = _reconciled_dates
                    else:
                        push_system_alert(
                            f"Part C reconciliation: HISTORY.CSV missing History_refid column "
                            f"({refid_col!r}). Skipping the structural blind-window check.",
                            status="WARN", category="DATA_ANOMALY", severity="WARN",
                            dedup_key="reconciliation_no_refid_col",
                        )
                except Exception as _recon_err:
                    push_system_alert(
                        f"Part C reconciliation failed: {_recon_err}. "
                        f"Gap-recovery blind-window check skipped this cycle.",
                        status="WARN", category="DATA_ANOMALY", severity="WARN",
                        dedup_key="reconciliation_fail",
                    )

        df_past['OriginalOrder'] = range(len(df_past))
        df_past = df_past.sort_values(by=['ParsedDate', 'OriginalOrder'])
        
        # Enterprise State Memory
        bill_locations = {}
        last_seen_date = {}
        _floor_hit = 0      # Floor actions that got convene times
        _floor_miss = 0     # Floor actions that missed convene times
        # PR-C7.1c review fold-in (Codex P2 + Gemini medium): combo →
        # unrecovered miss count, NOT a set. The original `set()` lost
        # multiplicity — if 3 floor actions on the same date/chamber missed
        # and 1 was rescued by LegEvent recovery, `.discard()` removed the
        # combo entirely, hiding the other 2 from the CONVENE GAP report.
        # `Counter` preserves the per-combo unrecovered count so a recovery
        # decrement (and possible delete-on-zero) leaves remaining misses
        # visible. The downstream report iterates keys (combos with count
        # > 0 are the live ones). Imported at module top to avoid Point-10
        # local-shadow risk.
        _floor_miss_dates = Counter()

        # PR-B: Date-indexed view of api_schedule_map so NO_SCHEDULE_MATCH rows
        # can carry a diagnostic_hint listing the committees LIS *did* schedule
        # that day. Pure measurement — no classification impact. See
        # docs/workflow/source_miss_visibility.md and
        # docs/failures/gemini_review_patterns.md #37.
        api_schedule_by_date = {}
        for _api_key, _api_val in api_schedule_map.items():
            if "_" not in _api_key:
                continue
            _d, _c = _api_key.split("_", 1)
            api_schedule_by_date.setdefault(_d, []).append(
                (_c, str(_api_val.get("Time", "")))
            )

        def _build_diagnostic_hint(date_str, event_location, acting_chamber_prefix):
            """Return a compact string describing why the row couldn't be sourced.

            Lists up to 3 same-chamber committees LIS scheduled that date so
            a human triaging can see if the miss is a naming mismatch (API had
            a meeting but under a different label) vs a genuine absence (no
            scheduled committee that day could plausibly host this action).
            """
            candidates = api_schedule_by_date.get(date_str, [])
            chamber = (acting_chamber_prefix or "").strip().lower()
            if chamber:
                # Prefer same-chamber candidates when possible.
                same = [c for c in candidates if c[0].strip().lower().startswith(chamber)]
                if same:
                    candidates = same
            # Deduplicate on committee name, keep first occurrence order.
            seen = set()
            trimmed = []
            for name, t in candidates:
                if name in seen:
                    continue
                seen.add(name)
                trimmed.append(f"{name}@{t}")
                if len(trimmed) >= 3:
                    break
            api_str = "; ".join(trimmed) if trimmed else "<none>"
            return f"loc='{event_location}'; api_{date_str}=[{api_str}]"

        # ====================================================================
        # PR-C7: LegEvent persistent cache — hydrate before iteration
        # ====================================================================
        # Owner-mandated structural pivot: drop the MEETING_VERB_TOKENS gate
        # (PR-C3.1) and let every journal_default row attempt LegEvent
        # recovery via a cross-cycle persistent cache. The cache uses
        # HISTORY.CSV mutation as the live-readiness signal (hash per bill),
        # with a 6h TTL safety net and explicit Tier A → B → C priority for
        # cold-start drainage.
        #
        # Sizing audit (PR-C6.4): cold-start = 2,002 bills, 4 cycles to
        # full hydration at 500/cycle. Steady-state = 50-200 fetches/cycle.
        #
        # Cache state (`legevent_bills_meta`, `legevent_bills_ws`,
        # `legevent_events_ws`) is initialized UNCONDITIONALLY above the
        # `if not df_past.empty:` block — see the LegEvent init block near
        # line 2575. Hydration happens here because it depends on df_past.
        # ====================================================================

        # Compute per-bill HISTORY hash from df_past. Group by CleanBill and
        # build (date, outcome, refid) tuples so a clerk's edit to any of
        # those fields trips the hash and queues the bill for refresh.
        legevent_history_hashes: dict = {}
        legevent_candidate_bills: set = set()
        if not df_past.empty:
            for clean_bill, group in df_past.groupby("CleanBill"):
                bill_str = str(clean_bill).strip()
                if not bill_str:
                    continue
                legevent_candidate_bills.add(bill_str)
                rows_tuple = []
                for _, hr in group.iterrows():
                    d = hr["ParsedDate"].strftime("%Y-%m-%d") if pd.notna(hr.get("ParsedDate")) else ""
                    o = str(hr.get(desc_col, "") or "")
                    r = str(hr.get(refid_col, "") or "") if refid_col else ""
                    rows_tuple.append((d, o, _place_key(r, hr.get(ACTION_CODE_COL), hr.get(SENT_TO_COL), hr.get(POINTS_AT_COL))))
                legevent_history_hashes[bill_str] = _hash_history_rows_for_bill(rows_tuple)

        legevent_queue, legevent_tiers = _build_legevent_refresh_queue(
            candidate_bills=legevent_candidate_bills,
            current_hashes=legevent_history_hashes,
            bills_meta=legevent_bills_meta,
            session_5d=_session_code_5d,
            now_utc=legevent_now_utc,
            fetch_cap=LEGEVENT_FETCHES_PER_CYCLE,
            ttl_seconds=LEGEVENT_TTL_SECONDS,
            # PR-C7.1h: pass the reloaded events cache so Tier A = "no cached
            # events" (truncation victims drain first), not merely "no
            # metadata row." Must be BEFORE the negative-cache [] seeding.
            events_cache=_legislation_event_cache,
        )
        source_miss_counts["legevent_tier_a_uncached"]     = legevent_tiers["tier_a"]
        source_miss_counts["legevent_tier_b_hash_changed"] = legevent_tiers["tier_b"]
        source_miss_counts["legevent_tier_c_ttl_expired"]  = legevent_tiers["tier_c"]
        source_miss_counts["legevent_skipped_terminal"]    = legevent_tiers["skipped_terminal"]
        source_miss_counts["legevent_skipped_fresh"]       = legevent_tiers["skipped_fresh"]
        source_miss_counts["legevent_hydration_queued"]    = legevent_tiers["queued_overflow"]
        source_miss_counts["legevent_schema_backfill"] = legevent_tiers["schema_backfill"]

        print(
            f"📚 LegEvent cache: loaded={len(legevent_bills_meta)} bills, "
            f"tiers A/B/C={legevent_tiers['tier_a']}/{legevent_tiers['tier_b']}/{legevent_tiers['tier_c']}, "
            f"skipped(terminal/fresh)={legevent_tiers['skipped_terminal']}/{legevent_tiers['skipped_fresh']}, "
            f"schema_backfill={legevent_tiers['schema_backfill']}, "
            f"queued_overflow={legevent_tiers['queued_overflow']}, "
            f"refreshing={len(legevent_queue)} (cap={LEGEVENT_FETCHES_PER_CYCLE})"
        )

        if legevent_queue:
            n_fetched = _hydrate_legevent_cache(
                refresh_queue=legevent_queue,
                http_session=http_session,
                session_5d=_session_code_5d,
                current_hashes=legevent_history_hashes,
                legislation_id_cache=_legislation_id_cache,
                legislation_event_cache=_legislation_event_cache,
                bills_meta=legevent_bills_meta,
                push_alert=push_system_alert,
                now_utc=legevent_now_utc,
            )
            source_miss_counts["legevent_fetched_this_cycle"] = n_fetched
            print(f"📚 LegEvent cache: hydrated {n_fetched} bills this cycle.")

        # Codex (P1) + Gemini (critical) review fix: seed negative-cache
        # entries for every candidate bill NOT in the hydration queue.
        # Without this, a Tier A overflow bill (or a bill skipped on
        # terminal/fresh) reaches the row loop with no cache entry, and
        # `_resolve_via_legislation_event_api` falls into its network-
        # fetch path on cache miss. That bypasses LEGEVENT_FETCHES_PER_CYCLE
        # and re-creates the PR-C3 hang vector this PR is supposed to
        # eliminate. Seeding both caches with empty negative values
        # forces the resolver to short-circuit:
        #   - legislation_id_cache: "" (falsy) → resolver returns None
        #     at the `if not legislation_id` check, no events fetch
        #   - legislation_event_cache: [] → defense in depth (resolver
        #     hits the empty events list, returns None at `if not matching`)
        # Both seeds skip non-hydrated bills cleanly. The row loop NEVER
        # makes a network call regardless of which tier the bill is in.
        _hydrated_bills_set = set(legevent_queue)
        _overflow_seeded = 0
        for _bill in legevent_candidate_bills:
            if _bill in _hydrated_bills_set:
                continue
            _ck = (_bill, _session_code_5d)
            # Don't clobber existing cache entries (terminal / fresh bills
            # were loaded from persistent storage with their real events).
            if _ck not in _legislation_id_cache:
                _legislation_id_cache[_ck] = ""
            if _ck not in _legislation_event_cache:
                _legislation_event_cache[_ck] = []
                _overflow_seeded += 1
        source_miss_counts["legevent_overflow_no_fetch"] = _overflow_seeded
        if _overflow_seeded:
            print(
                f"📚 LegEvent cache: seeded {_overflow_seeded} non-hydrated bills "
                f"with negative cache (row-loop fetches suppressed)."
            )

        # PR-C7.1l: derive the MINISTERIAL EventCode set from the now-hydrated
        # cache. An event TYPE whose every occurrence (>= MINISTERIAL_MIN_SAMPLES)
        # carries neither a vote nor a real meeting timestamp is non-deliberative
        # (Signed by, Enrolled, Placed on Calendar, Assigned sub, Received, …) →
        # ledger, not a timed meeting. Dictionary-free + self-calibrating: a new
        # state's codes or a new LIS event type are judged from their own data.
        # Closes the empty-status ambiguity that surfaced "Signed by" rows in
        # X-Ray Section 9 (assumptions_audit #67). Recomputed each cycle; a
        # sparse cold-start cache just yields a smaller set (graceful, never a
        # false positive). Passed into every _route_for_row call below.
        _ministerial_codes = _compute_ministerial_eventcodes(
            (e for _evs in _legislation_event_cache.values() for e in _evs)
        )
        source_miss_counts["legevent_ministerial_eventtypes"] = len(_ministerial_codes)

        # PR-hardening3: GOVERNOR EVENTCODE DRIFT — closes the executive prefix rule's one
        # fail-UNSAFE gap (PR-C8.4b). route_event routes the action-required families
        # (G72/G73/G79) to the calendar BY PREFIX; a brand-new action-required G-family OUTSIDE
        # those would silently route admin -> Ledger (a buried veto). Compare every G-prefix code
        # in the now-hydrated cache against the classified set and SHOUT on any unknown so the
        # owner classifies it before it bites. Mirrors the status-grouping drift check; same cache
        # iteration the ministerial derivation just used (cache fully populated here). Defensive
        # loop (isinstance guard + compute the code once) — a malformed non-dict cache entry must
        # never crash the drift check (Gemini #118; route_event guards the same way).
        _live_g_codes = set()
        for _evs in _legislation_event_cache.values():
            for e in (_evs or []):
                if not isinstance(e, dict):
                    continue
                _code = str(e.get("EventCode") or "").strip()
                if _code[:1] == "G":
                    _live_g_codes.add(_code)
        _gov_drift = _validate_governor_eventcodes(_live_g_codes)
        # GREEN-STATE only when the cache actually yielded G-codes; an empty cache validates [] -> 0
        # (false green). Leave -1 (unknown) when there's no evidence this cycle (CodeRabbit #181).
        if _live_g_codes:
            source_miss_counts["canary_governor_eventcodes"] = len(_gov_drift)
        if _gov_drift:
            print(f"🚨 Governor EventCode DRIFT: {len(_gov_drift)} unclassified G-code(s): {_gov_drift}")
            push_system_alert(
                f"Governor EventCode drift: LIS publishes {len(_gov_drift)} G-prefix EventCode(s) "
                f"the executive router has not classified: {_gov_drift}. A NEW action-required "
                f"family (veto/recommendation) outside G72/G73/G79 would route admin -> Ledger "
                f"(a buried veto). Classify each in route_event before it bites. See post_c8_hardening.",
                status="CRITICAL", category="DATA_ANOMALY", severity="CRITICAL",
                dedup_key=f"governor_eventcode_drift::{','.join(_gov_drift)}",
            )
        if _ministerial_codes:
            print(
                f"🗂️  LegEvent ministerial event types (runtime-derived, ledger-routed): "
                f"{len(_ministerial_codes)} codes covering "
                f"{sum(1 for _evs in _legislation_event_cache.values() for e in _evs if str(e.get('EventCode') or '') in _ministerial_codes)} events."
            )

        # PR-C7.1n: build the EventType-reference admin-recovery index from LIS's
        # OWN published EventCode<->description table. Used to recover an ADMIN
        # route for a row whose event couldn't be matched by date (HISTORY-vs-
        # LegEvent date drift on governor/conference/reconvene actions) — instead
        # of a hand text pattern, look the outcome up in LIS's vocabulary and
        # route admin only when every mapped EventCode is admin. Read-only,
        # degrades to an empty index (no-op) on any fetch failure.
        _admin_recovery_index = frozenset()
        try:
            _etref = http_session.get(
                "https://lis.virginia.gov/LegislationEvent/api/getlegislationeventtypereferencesasync",
                headers=LEGISLATION_EVENT_HEADERS, params={"sessionCode": _session_code_5d}, timeout=15,
            )
            if _etref.status_code == 200:
                _etj = _etref.json()
                _etitems = _etj if isinstance(_etj, list) else next(
                    (v for v in _etj.values() if isinstance(v, list)), []) if isinstance(_etj, dict) else []
                _admin_recovery_index = _build_admin_recovery_index(_etitems, _ministerial_codes)
            else:
                push_system_alert(
                    f"EventType reference fetch HTTP {_etref.status_code}; admin-recovery disabled "
                    f"this cycle (date-drifted governor/conference rows fall back to text).",
                    status="WARN", category="API_FAILURE", severity="WARN",
                    dedup_key="eventtype_ref_fetch_fail",
                )
        except Exception as _eterr:
            push_system_alert(
                f"EventType reference fetch failed: {_eterr}. Admin-recovery disabled this cycle.",
                status="WARN", category="API_FAILURE", severity="WARN",
                dedup_key="eventtype_ref_fetch_fail",
            )
        source_miss_counts["legevent_admin_recovery_descs"] = len(_admin_recovery_index)
        if _admin_recovery_index:
            print(f"🗂️  EventType admin-recovery descriptions (LIS reference): {len(_admin_recovery_index)}.")

        # Shared READ-ONLY inputs (identical across the production run and the
        # order-invariance re-run). Bundled so the oracle can't drift from the real call.
        _stm_shared_kwargs = dict(
            api_schedule_map=api_schedule_map,
            docket_memory=docket_memory,
            convene_times=convene_times,
            _append_event=_append_event,
            push_system_alert=push_system_alert,
            source_miss_counts=source_miss_counts,
            _admin_recovery_index=_admin_recovery_index,
            _ministerial_codes=_ministerial_codes,
            _vote_id_set=_vote_id_set,
            _refid_fanout=_refid_fanout,
            committee_modal_standing=committee_modal_standing,
            adjourned_clock_by_date=adjourned_clock_by_date,
            desc_col=desc_col,
            refid_col=refid_col,
            _session_code_5d=_session_code_5d,
            _legislation_event_cache=_legislation_event_cache,
            _legislation_id_cache=_legislation_id_cache,
            _build_diagnostic_hint=_build_diagnostic_hint,
            _classify_refid=_classify_refid,
            _normalize_refid=_normalize_refid,
            http_session=http_session,
        )
        # Phase-1 (schedule/docket/chamber) events are ALREADY in master_events; the STM
        # appends ON TOP. Capture the baseline length so the oracle compares only the STM's
        # OWN contribution (master_events[_pre_stm_len:]), not the shared phase-1 prefix —
        # the first oracle run flagged 2,493 phantom "only-date" events that were just the
        # phase-1 prefix the re-run's reset had dropped (run 27660470113).
        _pre_stm_len = len(master_events)
        _pre_stm_smc = dict(source_miss_counts)   # telemetry baseline → measure the STM's per-cycle DELTA
        _pre_stm_fmd = Counter(_floor_miss_dates) # floor baseline → clean reset on an incremental fallback
                                                  # (so the flip's shadow can prove breaker counters match)

        # ── INCREMENTAL-STM FLIP (flag-gated): reprocess only CHANGED bills + reuse cached events ──
        # STM_INCREMENTAL_PRIMARY: "" (off, default full STM) | "shadow" (full drives Sheet1; ALSO
        # run the incremental in isolation and prove events+breaker-telemetry identical) | "1" (the
        # incremental drives Sheet1 — the time win). Reuse is gated on the cache loading AND the
        # shared-input signature being unchanged (else a time shift could move a bill that didn't
        # change its own history → full recompute). Validated by order-invariance + the cache shadow
        # + the day-by-day replay; the "shadow" mode is the final gate before "1". See future_improvements Step 6.
        _incr_mode = os.environ.get("STM_INCREMENTAL_PRIMARY", "")
        _incr_ready, _incr_changed, _incr_cache = False, set(), {}
        if _incr_mode in ("1", "shadow"):
            try:
                _incr_sig = _compute_stm_shared_sig(ACTIVE_SESSION, df_docket, _vote_id_set,
                                                    api_schedule_map, convene_times)
                _incr_cache, _incr_cache_ws, _incr_cache_ok, _incr_prev_sig = _load_stm_bill_cache(sheet)
                if _incr_cache_ok and _incr_prev_sig and _incr_sig == _incr_prev_sig:
                    _incr_changed = {b for b, h in legevent_history_hashes.items()
                                     if _incr_cache.get(b, {}).get("hash") != h}
                    _incr_ready = True
            except Exception as _incr_prep_err:
                print(f"⚠️ incremental prep failed → full STM this cycle: {_incr_prep_err}")
                _incr_ready = False

        def _run_incremental_into_master(_fh, _fm):
            """Subset-STM on the CHANGED bills (fresh per-bill state) + reconstruct UNCHANGED bills'
            events from cache THROUGH _append_event — so every breaker counter (meeting_unsourced,
            rows_appended, invariant_violations) is reproduced exactly (they're functions of the
            event set). Events are the full 14-field tuples → lossless dict reconstruction.

            TELEMETRY (Gemini #157, reasoned): reused bills go through _append_event, so the
            event-derived counters that GATE SAFETY are exact — the breaker reads only
            invariant_violations/rows_appended (rate), meeting_unsourced (Y2), and _unconfirmed
            (Y3, recomputed from the FINAL event set). The STM's other counters are PROCESS state
            (dropped_noise, total_processed, legevent_cache_hits/misses, *_recovered, sourced_*,
            _floor_hit/_floor_miss) — they describe work DONE, are NOT present in the final events,
            and feed nothing downstream (verified: _floor_hit/_floor_miss are STM-internal only).
            In primary mode they correctly report only the changed bills actually processed; they
            are deliberately NOT mirrored here (a partial mirror would be *wrong*, not more complete).
            The "⚡ INCREMENTAL-PRIMARY" log line labels the cycle so the lower process counts read
            correctly. Full process-counter parity would need per-bill delta caching — unnecessary
            for correctness; see future_improvements Step 6."""
            # .astype(str).str.strip() is NOT redundant (Gemini #157): legevent_history_hashes — and
            # thus _incr_changed — is keyed by str(clean_bill).strip() (the groupby build), so the
            # df_past side MUST use the same normalization or a changed bill with stray whitespace
            # would miss the .isin and be wrongly reused STALE. Cheap (vectorized, once/cycle).
            _df_changed = df_past[df_past["CleanBill"].astype(str).str.strip().isin(_incr_changed)]
            _fh, _fm = run_sequential_turing_machine(_df_changed,
                bill_locations={}, last_seen_date={}, _floor_miss_dates=_floor_miss_dates,
                _floor_hit=_fh, _floor_miss=_fm, **_stm_shared_kwargs)
            for _cb, _entry in _incr_cache.items():
                # Skip: the sig row; CHANGED bills (recomputed by the subset-STM above); and — the
                # phantom guard (Gemini #157) — any cached bill NO LONGER in the current HISTORY
                # (`legevent_history_hashes`). Without the last check a deleted/filtered bill would
                # be reconstructed as a phantom event the full run never produces — silent in primary
                # mode. (New bills are already in _incr_changed via a missing/mismatched cache hash.)
                if (_cb == _STM_CACHE_SHARED_SIG_KEY or _cb in _incr_changed
                        or _cb not in legevent_history_hashes):
                    continue
                if not isinstance(_entry, dict):       # a corrupt cache row may not be a dict (Gemini #157)
                    continue
                _evs = _entry.get("events")
                if not isinstance(_evs, list):         # None/int/garbage on a corrupt load — skip, never crash (Gemini #157)
                    continue
                for _ek in _evs:
                    _ev = _reconstruct_stm_event(_ek)
                    if _ev:                            # skip a malformed (empty) reconstruction
                        _append_event(_ev)
            return _fh, _fm

        def _run_full_stm(_fh, _fm):
            return run_sequential_turing_machine(df_past,
                bill_locations=bill_locations, last_seen_date=last_seen_date,
                _floor_miss_dates=_floor_miss_dates, _floor_hit=_fh, _floor_miss=_fm,
                **_stm_shared_kwargs)

        if _incr_mode == "1" and _incr_ready:
            try:
                _floor_hit, _floor_miss = _run_incremental_into_master(_floor_hit, _floor_miss)
                # reused = cached bills that are NOT changed AND still in the current HISTORY — exactly
                # what the reuse loop reconstructs (excludes new bills, which are in _incr_changed, and
                # phantom bills, which are skipped). The naive len(cache)-1-len(changed) under-counts
                # because _incr_changed also holds NEW bills absent from the cache (Gemini #157).
                _reused_n = len((set(_incr_cache) - {_STM_CACHE_SHARED_SIG_KEY} - _incr_changed)
                                & set(legevent_history_hashes))
                print(f"⚡ INCREMENTAL-PRIMARY: recomputed {len(_incr_changed)} changed bills; "
                      f"reused {_reused_n} from cache (full STM skipped).")
            except Exception as _incr_primary_err:
                # FAIL-SAFE: any incremental failure → discard the partial contribution and run the
                # full STM, so a reconstruction bug can never write a partial/wrong Sheet1 (accuracy > speed).
                push_system_alert(
                    f"INCREMENTAL-PRIMARY failed ({_incr_primary_err}); fell back to the full STM this cycle "
                    f"(output unaffected). Investigate before trusting incremental-primary.",
                    status="WARN", category="DATA_ANOMALY", severity="WARN", dedup_key="stm_incremental_primary_fallback")
                print(f"⚠️ incremental-primary failed → full STM fallback: {_incr_primary_err}")
                del master_events[_pre_stm_len:]                       # drop the partial incremental contribution
                for _k in list(source_miss_counts):
                    source_miss_counts[_k] = _pre_stm_smc.get(_k, 0)   # reset telemetry to the pre-STM baseline
                _floor_miss_dates.clear(); _floor_miss_dates.update(_pre_stm_fmd)  # and the floor counter
                _floor_hit, _floor_miss = _run_full_stm(_floor_hit, _floor_miss)
        else:
            _floor_hit, _floor_miss = _run_full_stm(_floor_hit, _floor_miss)

        # SHADOW validation of the incremental-PRIMARY path: the full STM above drives Sheet1 +
        # telemetry; here we run the EXACT primary path (subset-STM + reconstruct) in ISOLATION and
        # prove it reproduces the full output AND the breaker-feeding counters. Snapshot/restore so
        # production is untouched; CRITICAL on any divergence. This is the gate before flipping to "1".
        if _incr_mode == "shadow" and _incr_ready:
            # Snapshots captured BEFORE the try so the finally can ALWAYS restore — a shadow
            # exception must NEVER leave production master_events/telemetry corrupted (it would be
            # written to Sheet1). The divergence verdict is computed in the try and reported AFTER
            # the finally, on restored state. (Gemini #157 CRITICAL.)
            _full_events = [dict(e) for e in master_events[_pre_stm_len:]]
            _full_smc = dict(source_miss_counts)
            _shadow_alerts = list(alert_rows)
            _shadow_dedup = set(_alert_dedup_keys)
            _shadow_fmd = Counter(_floor_miss_dates)
            _shadow_failed = False
            _ev_ok, _only_full, _only_incr, _crit_diff, _tel_all = True, [], [], {}, {}
            try:
                del master_events[_pre_stm_len:]                       # isolate the incremental run
                _floor_miss_dates.clear(); _floor_miss_dates.update(_pre_stm_fmd)  # start floor from the pre-STM baseline
                for _k in list(source_miss_counts):
                    source_miss_counts[_k] = _pre_stm_smc.get(_k, 0)
                _run_incremental_into_master(0, 0)
                _incr_events = list(master_events[_pre_stm_len:])
                _ev_ok, _only_full, _only_incr = _stm_outputs_equivalent(_full_events, _incr_events)
                # ACCURACY-CRITICAL counters — these feed the Section-9 circuit breaker. Reconstruction
                # via _append_event reproduces them exactly, so a mismatch here is a real bug → CRITICAL.
                _crit = ("meeting_unsourced", "rows_appended", "invariant_violations")
                _crit_diff = {k: (_full_smc.get(k, 0) - _pre_stm_smc.get(k, 0),
                                  source_miss_counts.get(k, 0) - _pre_stm_smc.get(k, 0))
                              for k in _crit
                              if (_full_smc.get(k, 0) - _pre_stm_smc.get(k, 0))
                              != (source_miss_counts.get(k, 0) - _pre_stm_smc.get(k, 0))}
                # FULL telemetry diff (every counter the STM moved this cycle) — OBSERVE-ONLY. The
                # incremental reproduces event-derived counters but NOT per-row PROCESS counters
                # (total_processed, dropped_noise, cache hits/misses, *_attempted, *_recovered) for
                # reused bills — inherently irreproducible without re-processing, and they feed nothing
                # downstream. Surfaced so the expected deltas are visible during the shadow window.
                _all_keys = set(_full_smc) | set(source_miss_counts) | set(_pre_stm_smc)
                _tel_all = {k: (_full_smc.get(k, 0) - _pre_stm_smc.get(k, 0),
                                source_miss_counts.get(k, 0) - _pre_stm_smc.get(k, 0))
                            for k in _all_keys
                            if (_full_smc.get(k, 0) - _pre_stm_smc.get(k, 0))
                            != (source_miss_counts.get(k, 0) - _pre_stm_smc.get(k, 0))}
            except Exception as _incr_shadow_err:
                _shadow_failed = True
                print(f"⚠️ incremental-primary shadow failed (observe-only, non-fatal): {_incr_shadow_err}")
            finally:
                # ALWAYS restore production — full output + telemetry + alerts + floor — even on exception.
                del master_events[_pre_stm_len:]
                master_events.extend(_full_events)
                for _k in list(source_miss_counts):
                    source_miss_counts[_k] = _full_smc.get(_k, 0)
                alert_rows[:] = _shadow_alerts
                _alert_dedup_keys.clear(); _alert_dedup_keys.update(_shadow_dedup)
                _floor_miss_dates.clear(); _floor_miss_dates.update(_shadow_fmd)
            # Report on the RESTORED state (a divergence alert then lands on production alert_rows).
            if _shadow_failed:
                pass
            elif _ev_ok and not _crit_diff:
                print(f"✅ INCREMENTAL-PRIMARY SHADOW MATCH — subset-STM({len(_incr_changed)} changed) + cache "
                      f"reuse == full STM: CALENDAR + breaker telemetry identical. Non-breaker telemetry deltas "
                      f"(observe-only, expected for reused bills): {_tel_all if _tel_all else 'none'}.")
            else:
                push_system_alert(
                    f"INCREMENTAL-PRIMARY SHADOW DIVERGENCE: the incremental path would NOT reproduce the full "
                    f"run — events only-full={len(_only_full)}, only-incr={len(_only_incr)}; BREAKER telemetry "
                    f"deltas (full,incr)={_crit_diff}. Do NOT set STM_INCREMENTAL_PRIMARY=1 until root-caused. "
                    f"only-full={_only_full[:2]}; only-incr={_only_incr[:2]}; all-telemetry-Δ={_tel_all}",
                    status="CRITICAL", category="DATA_ANOMALY", severity="CRITICAL",
                    dedup_key="stm_incremental_primary_divergence")
                print(f"🚨 INCREMENTAL-PRIMARY SHADOW DIVERGENCE — events Δ=({len(_only_full)},{len(_only_incr)}), "
                      f"breaker Δ={_crit_diff} (SYSTEM_ALERT)")

        # ── INCREMENTAL-STM ORACLE: cross-bill order-invariance (flag-gated) ─────
        # Proves a bill's events depend only on its own rows + shared inputs, not on
        # how bills interleave — the exact invariant the incremental engine rests on.
        # Re-runs the STM in BILL-grouped order on the SAME inputs and asserts the
        # output MULTISET is identical. OFF in production (doubles STM time); a
        # dedicated CI job sets STM_ORDER_INVARIANCE_CHECK=1. Restores the production
        # (date-order) output + telemetry afterward, so it never alters the cycle.
        if os.environ.get("STM_ORDER_INVARIANCE_CHECK") == "1":
            print("🔬 STM order-invariance oracle: re-running in BILL-grouped order...")
            _events_date = [dict(e) for e in master_events[_pre_stm_len:]]   # STM's date-order contribution ONLY
            _smc_snapshot = dict(source_miss_counts)
            # Isolate the re-run's alert side-effects: snapshot + restore alert_rows and
            # _alert_dedup_keys so the re-run (which reuses the real push_system_alert via
            # the _append_event closure) can't pollute production alerts OR leak a dedup
            # key that would suppress a LATER legitimate alert this cycle (Gemini #148).
            _alert_rows_snapshot = list(alert_rows)
            _dedup_keys_snapshot = set(_alert_dedup_keys)
            del master_events[_pre_stm_len:]      # keep the phase-1 baseline; drop only the STM's date-order events
            for _k in list(source_miss_counts): source_miss_counts[_k] = 0
            # Group by CleanBill (the STM's per-bill key: bill_num = row['CleanBill']).
            # A STABLE sort preserves each bill's PRODUCTION (date) row order within the
            # group, so the ONLY difference from run 1 is cross-bill interleaving, NOT
            # same-day tie order — which is exactly the invariant under test (Gemini #148):
            # without stability, same-(bill,date) rows could reorder and false-fail.
            _df_bill = df_past.sort_values("CleanBill", kind="stable").reset_index(drop=True)
            # The re-run reuses the REAL push_system_alert (via _stm_shared_kwargs):
            # _append_event is a closure over it and can't be swapped, and re-run alerts
            # dedup against run 1's by dedup_key, so no duplicate SYSTEM_ALERTs (Gemini #148).
            run_sequential_turing_machine(
                _df_bill,
                bill_locations={}, last_seen_date={}, _floor_miss_dates=Counter(),
                _floor_hit=0, _floor_miss=0, **_stm_shared_kwargs)
            _events_bill = list(master_events[_pre_stm_len:])                  # STM's bill-order contribution ONLY
            _ok, _only_date, _only_bill = _stm_outputs_equivalent(_events_date, _events_bill)
            del master_events[_pre_stm_len:]; master_events.extend(_events_date)   # RESTORE production (baseline + date-order STM)
            for _k in list(source_miss_counts): source_miss_counts[_k] = _smc_snapshot.get(_k, 0)
            alert_rows[:] = _alert_rows_snapshot                                  # in-place: closure ref preserved
            _alert_dedup_keys.clear(); _alert_dedup_keys.update(_dedup_keys_snapshot)
            if _ok:
                print(f"✅ STM ORDER-INVARIANCE HOLDS — {len(_events_date)} events identical under date-order "
                      f"vs bill-order. Per-bill decomposition is OUTPUT-SAFE; the incremental STM is greenlit.")
            else:
                push_system_alert(
                    f"STM ORDER-VARIANCE: per-bill decomposition is NOT output-identical to the full date-order run "
                    f"— {len(_only_date)} event(s) only-in-date-order, {len(_only_bill)} only-in-bill-order. The "
                    f"incremental STM must NOT ship until this hidden cross-bill dependency is root-caused. "
                    f"only-date={_only_date[:2]}; only-bill={_only_bill[:2]}",
                    status="CRITICAL", category="DATA_ANOMALY", severity="CRITICAL", dedup_key="stm_order_variance")
                print(f"🚨 STM ORDER-VARIANCE — only-date={len(_only_date)}, only-bill={len(_only_bill)} (SYSTEM_ALERT raised)")

        # ── INCREMENTAL-STM SHADOW: prove cached-bill reuse == full, every cycle (flag-gated) ──
        # Builds the incremental output from last cycle's per-bill cache + this cycle's full
        # output and DIFFS it against full. OBSERVE-ONLY — production always uses the full
        # output; this just validates, over many REAL cycles, that reusing an unchanged bill's
        # cached events is safe BEFORE any flip to incremental-primary. Order-invariance is
        # proven, so the only remaining risk is the shared-input dependency (a bill's TIME
        # shifting when the schedule/docket/convene move) — which the shared-sig gate catches.
        if os.environ.get("STM_INCREMENTAL_SHADOW") == "1":
            try:
                # Shared-input signature: everything that can change a bill's location/time
                # EXCEPT its own HISTORY (that's the per-bill hash). Canonical hashes so a
                # dict/row reorder can't false-trip it (the #146 lesson). If this moved since
                # last cycle, NO bill is reusable (times may have shifted) -> full recompute.
                _shared_sig = _compute_stm_shared_sig(
                    ACTIVE_SESSION, df_docket, _vote_id_set, api_schedule_map, convene_times)
                _bill_cache, _bill_cache_ws, _bill_cache_ok, _prev_shared_sig = _load_stm_bill_cache(sheet)
                _shared_changed = (not _prev_shared_sig) or (_shared_sig != _prev_shared_sig)
                _stm_full_contribution = master_events[_pre_stm_len:]
                _match, _of, _oi, _reused, _recomp = _stm_incremental_shadow(
                    _stm_full_contribution, legevent_history_hashes, _shared_changed, _bill_cache)
                if _match:
                    print(f"✅ INCREMENTAL SHADOW MATCH — {_reused} bills reused, {_recomp} recomputed "
                          f"(shared_changed={_shared_changed}); cached-bill reuse is SAFE this cycle.")
                else:
                    # SHADOW / experimental (observe-only): the incremental engine's output is NEVER used —
                    # it runs in parallel to PROVE it matches the proven full engine before any future flip.
                    # A mismatch here is the shadow DOING ITS JOB ("not ready, stay off"), NOT a live-calendar
                    # problem — so it is INFO, and must NOT turn the Stability ring amber (owner 2026-07-07).
                    push_system_alert(
                        f"Experimental engine check (SHADOW — the LIVE calendar is UNAFFECTED). The optional "
                        f"faster 'incremental' engine — which runs in parallel and whose output is never shown "
                        f"— didn't match the proven engine on {len(_of) + len(_oi)} row(s) this cycle "
                        f"({len(_of)} only-in-full, {len(_oi)} only-in-incremental). This is EXPECTED while it's "
                        f"being validated: it stays OFF until it matches perfectly, so nothing you see is "
                        f"affected. No action needed unless you're actively enabling it — set the repo variable "
                        f"STM_INCREMENTAL_SHADOW to empty to stop these checks. "
                        f"(debug: only-full={_of[:2]}; only-incr={_oi[:2]})",
                        status="INFO", category="DATA_ANOMALY", severity="INFO",
                        dedup_key="stm_incremental_divergence")
                    print(f"ℹ️ Incremental SHADOW divergence (observe-only, LIVE calendar unaffected) — "
                          f"only-full={len(_of)}, only-incr={len(_oi)}")
                _persist_stm_bill_cache(sheet, _bill_cache_ws, _stm_full_contribution,
                                        legevent_history_hashes, _shared_sig, _bill_cache_ok)
            except Exception as _shadow_err:
                print(f"⚠️ Incremental shadow check failed (observe-only, non-fatal): {_shadow_err}")

        # ── INCREMENTAL-STM REPLAY SIM: day-by-day across the 2026 session (flag-gated) ──
        # The strongest pre-2027 validation: replays the FULL session day by day (when bills
        # actually changed), proving incremental==full at every step on real in-season deltas.
        # 100% LOCAL — slices the already-downloaded HISTORY; run_sequential_turing_machine is
        # cache-lookup-only (ZERO network), so the replay makes NO LIS calls. Snapshot+restore
        # of master_events/source_miss_counts/alerts so it never perturbs the cycle (its own
        # summary alert is raised AFTER the restore). Set repo var STM_REPLAY_SIM=1 + dispatch
        # the stm_replay_sim workflow; it runs for ~hours in the background. See alerting.md.
        if os.environ.get("STM_REPLAY_SIM") == "1":
            _rp_events = list(master_events)
            _rp_smc = dict(source_miss_counts)
            _rp_alerts = list(alert_rows)
            _rp_dedup = set(_alert_dedup_keys)
            _rp_days, _rp_mismatch, _rp_details, _rp_secs = 0, 0, [], 0.0
            try:
                _rp_t0 = time.perf_counter()
                _rp_stride = max(1, int(os.environ.get("STM_REPLAY_STRIDE", "5") or "5"))
                # Pre-extract per-day row ADDITIONS in ONE pass (column zip — no groupby/
                # iterrows on the growing slice every day, Gemini #152). Then walk days
                # accumulating per-bill rows and re-hashing ONLY the bills that changed that
                # day; run the (expensive) full STM + compare every Nth day (stride) so the
                # ~90 STM re-runs — the real cost — drop to ~18.
                _norm = df_past["ParsedDate"].dt.normalize()
                _desc_vals = (df_past[desc_col].astype(str) if desc_col in df_past.columns
                              else [""] * len(df_past))
                _refid_vals = (df_past[refid_col].astype(str) if (refid_col and refid_col in df_past.columns)
                               else [""] * len(df_past))
                _day_adds = {}
                for _bv, _dn, _pdv, _dv, _rv in zip(df_past["CleanBill"].astype(str), _norm,
                                                    df_past["ParsedDate"], _desc_vals, _refid_vals):
                    if pd.isna(_dn):
                        continue
                    _bb = _bv.strip()
                    if not _bb:
                        continue
                    _ds = _pdv.strftime("%Y-%m-%d") if pd.notna(_pdv) else ""
                    _day_adds.setdefault(_dn, []).append((_bb, (_ds, str(_dv or ""), str(_rv or ""))))
                _all_days = sorted(_day_adds)
                print(f"🎬 REPLAY SIM: {len(_all_days)} session-days (stride {_rp_stride}), LOCAL, network-free...")
                _acc_rows, _acc_hash, _rp_cache = {}, {}, {}
                for _di, _day in enumerate(_all_days):
                    _changed = set()
                    for _bb, _rt in _day_adds[_day]:                 # accumulate EVERY day (HISTORY-as-of-D exact)
                        _acc_rows.setdefault(_bb, []).append(_rt)
                        _changed.add(_bb)
                    for _bb in _changed:                             # re-hash ONLY bills that changed today
                        _acc_hash[_bb] = _hash_history_rows_for_bill(_acc_rows[_bb])
                    if _di % _rp_stride != 0 and _di != len(_all_days) - 1:
                        continue                                     # only CHECK (full STM + diff) on stride days
                    _hashes_d = dict(_acc_hash)
                    _df_d = df_past[_norm <= _day]
                    del master_events[_pre_stm_len:]                 # isolate this day's STM output
                    for _k in list(source_miss_counts):
                        source_miss_counts[_k] = 0
                    run_sequential_turing_machine(_df_d, bill_locations={}, last_seen_date={},
                        _floor_miss_dates=Counter(), _floor_hit=0, _floor_miss=0, **_stm_shared_kwargs)
                    _full_d = list(master_events[_pre_stm_len:])
                    _m, _of, _oi, _r, _rc = _stm_incremental_shadow(_full_d, _hashes_d, False, _rp_cache)
                    _rp_days += 1
                    if not _m:
                        _rp_mismatch += 1
                        if len(_rp_details) < 5:
                            _rp_details.append((str(_day.date()), len(_of), len(_oi)))
                    _rp_cache, _byb = {}, {}                          # next checkpoint's reuse ground truth
                    for _e in _full_d:
                        _byb.setdefault(_event_bill_key(_e), []).append(_stm_event_key(_e))
                    for _bb in set(_byb) | set(_hashes_d):
                        _rp_cache[_bb] = {"hash": _hashes_d.get(_bb, ""), "events": _byb.get(_bb, [])}
                _rp_secs = time.perf_counter() - _rp_t0
            except Exception as _replay_err:
                print(f"⚠️ Replay sim failed (observe-only, non-fatal): {_replay_err}")
            finally:                                                 # ALWAYS restore the production cycle
                master_events[:] = _rp_events
                for _k in list(source_miss_counts):
                    source_miss_counts[_k] = _rp_smc.get(_k, 0)
                alert_rows[:] = _rp_alerts
                _alert_dedup_keys.clear()
                _alert_dedup_keys.update(_rp_dedup)
            if _rp_days and _rp_mismatch == 0:
                print(f"🎬✅ REPLAY SIM PASSED — {_rp_days} checkpoints across the session, incremental==full at "
                      f"EVERY one. The engine reproduces the 2026 calendar on real in-season deltas. ({_rp_secs:.0f}s)")
            elif _rp_mismatch:
                push_system_alert(
                    f"REPLAY SIM: incremental != full at {_rp_mismatch}/{_rp_days} session checkpoints — a HISTORY-delta "
                    f"reuse bug in the incremental engine. Sample (day, only-full, only-incr): {_rp_details}. "
                    f"Must NOT flip to incremental-primary until root-caused.",
                    status="CRITICAL", category="DATA_ANOMALY", severity="CRITICAL", dedup_key="stm_replay_mismatch")
                print(f"🎬🚨 REPLAY SIM FAILED — {_rp_mismatch}/{_rp_days} days diverged. Sample: {_rp_details}")
    # === CONVENE TIME GAP REPORT ===
    scrape_start_str = scrape_start.strftime('%Y-%m-%d')
    print(f"📊 Convene times populated for {len(convene_times)} dates total")
    _scrape_convene = {d for d in convene_times if d >= scrape_start_str}
    print(f"   In scrape window (>= {scrape_start_str}): {len(_scrape_convene)} dates")
    # Check for TBA convene times (populated but useless)
    _tba_convene = [(d, ch) for d in convene_times for ch in convene_times[d] if convene_times[d][ch].get("Time", "") in ("Time TBA", "TBA", "")]
    if _tba_convene:
        print(f"⚠️ {len(_tba_convene)} convene time entries have TBA/empty times (populated but not concrete):")
        for d, ch in sorted(_tba_convene)[:10]:
            print(f"     {d}_{ch}: Time='{convene_times[d][ch].get('Time', '')}'")
    if _floor_miss > 0:
        # Separate pre-scrape misses (expected) from in-window misses (real bugs).
        # PR-C7.1c review fold-in: `_floor_miss_dates` is now a Counter
        # (was a set). Wrap with `set(...)` for the difference op — Counter's
        # `-` operator is element-wise subtraction, not set difference.
        _all_combos = set(_floor_miss_dates)
        _in_window_misses = {c for c in _all_combos if c.split("_")[0] >= scrape_start_str}
        _pre_window_misses = _all_combos - _in_window_misses
        # PR-C7.1c: surface LegEvent recovery count so the gap report
        # reflects "what's left after route-gated recovery" — _floor_miss
        # was decremented inline for each rescued row, so this print line
        # already shows the post-recovery residue.
        _floor_recov = source_miss_counts.get("legevent_floor_recovered", 0)
        if _floor_recov:
            print(f"⏪ LegEvent floor recovery rescued {_floor_recov} row(s) (route==meeting); residue below.")
        print(f"🚨 CONVENE GAP: {_floor_miss} floor actions missed convene times (vs {_floor_hit} hits)")
        print(f"   Missing date/chamber combos: {len(_floor_miss_dates)} total")
        print(f"   Pre-scrape (expected, state-building only): {len(_pre_window_misses)}")
        print(f"   In scrape window (REAL BUGS): {len(_in_window_misses)}")
        if _in_window_misses:
            for combo in sorted(_in_window_misses)[:20]:
                print(f"     🔴 {combo}")
        if _pre_window_misses:
            for combo in sorted(_pre_window_misses)[:5]:
                print(f"     ⚪ {combo} (pre-scrape)")
            if len(_pre_window_misses) > 5:
                print(f"     ... and {len(_pre_window_misses) - 5} more pre-scrape combos")
    else:
        print(f"✅ All {_floor_hit} floor actions matched convene times.")

    print("🧹 Filtering Noise & Slicing Viewport...")
    filtered_events = []
    ephemeral_pattern = re.compile(r'\b(for the day|temporarily|temporarilly|to tomorrow|until tomorrow|till tomorrow|for the week|temporay)\b', re.IGNORECASE)
    # Origins that originally manifested as "Journal Entry" time (pre-PR-A).
    # The ephemeral filter used to key off Time == "Journal Entry"; now that
    # Time carries a visible tag instead, gate off Origin.
    UNSOURCED_ORIGINS = {"journal_default", "floor_miss"}

    for ev in master_events:
        if bool(ephemeral_pattern.search(ev["Outcome"])) and ev.get("Origin") in UNSOURCED_ORIGINS:
            if any(x in ev["Committee"] for x in ["Floor", "Convenes", "Chamber", "Executive", "Conference"]):
                pass
            else:
                was_scheduled = False
                d_str = ev["Date"]
                b_num = ev["Bill"]
                c_name = ev["Committee"]
                if d_str in docket_memory and b_num in docket_memory[d_str]:
                    for d_comm in docket_memory[d_str][b_num]:
                        if d_comm.lower() in c_name.lower() or c_name.lower() in d_comm.lower():
                            was_scheduled = True; break
                if not was_scheduled:
                    # Source-miss visibility: was silent `continue` pre-PR-A.
                    # Count the drop and push one alert per date+committee+bill
                    # so X-Ray Section 0 can surface it.
                    source_miss_counts["dropped_ephemeral"] += 1
                    push_system_alert(
                        f"Ephemeral-filter dropped {b_num} at '{c_name}' on {d_str} ({ev.get('Outcome', '')[:80]}).",
                        status="INFO",
                        category="DATA_ANOMALY",
                        severity="INFO",
                        dedup_key=f"ephemeral::{d_str}::{c_name}::{b_num}",
                    )
                    continue
        filtered_events.append(ev)

    # Persist the LegEvent cache UNCONDITIONALLY here. Two design
    # constraints:
    #   1. State must carry forward regardless of row-pipeline outcome.
    #      Sheet1 correctness depends on the row pipeline; the cache's
    #      correctness depends only on whether LIS LegislationEvent
    #      fetches succeeded. Gating persist on any downstream check
    #      (breaker pass, non-empty final_df, viewport non-empty) creates
    #      a self-reinforcing deadlock in any cold-start where cycle 1's
    #      output trips that check — the cache never persists, the next
    #      cycle reloads zero, the same hydration runs, the same downstream
    #      check trips again. Loop forever.
    #   2. Persist alerts must land in this cycle's Sheet1 output.
    #      `_persist_legevent_cache` calls `push_system_alert` on failure;
    #      those alerts append to `alert_rows`, which gets folded into
    #      `filtered_events` ~40 lines below. Anywhere downstream of that
    #      fold (e.g., next to the breaker check, after sheet_data is
    #      built) means alerts about THIS cycle's persist failures
    #      surface only on the NEXT cycle — too late for X-Ray Section 0
    #      to attribute the failure to the cycle that caused it.
    # Function is idempotent — writes the FULL caches each time, not
    # deltas — so calling on every cycle is safe.
    _phase("HISTORY STM processing + LegEvent hydration + classification")
    _persist_legevent_cache(
        bills_meta=legevent_bills_meta,
        events_cache=_legislation_event_cache,
        bills_ws=legevent_bills_ws,
        events_ws=legevent_events_ws,
        push_alert=push_system_alert,
    )

    # === SOURCE-MISS METRICS (Section 0 denominator) ===
    # Surface the counters that PR-A's post-mortem identified as missing.
    # ONE benign summary for the blank upstream HISTORY rows (owner 2026-07-07): LIS itself publishes rows
    # with a chamber prefix but NO action text; we refuse to fabricate and count them. Emit a single
    # plain-language INFO — not N per-row WARNs — so the Health tab stays readable and does NOT alarm the
    # Stability ring (these are Virginia's data defects, not ours, and nothing is lost). A genuinely novel
    # malformation is a different path and still WARNs.
    _blank_history_rows = source_miss_counts.get("malformed_empty_history", 0)
    if _blank_history_rows:
        push_system_alert(
            f"{_blank_history_rows} blank row(s) in Virginia's HISTORY feed this cycle — LIS published rows "
            f"with a chamber but NO action text, so there was nothing to place on the calendar. We flagged "
            f"them rather than guess; nothing is missing or wrong. Benign — an upstream data defect, not ours.",
            status="INFO", category="DATA_ANOMALY", severity="INFO",
            dedup_key="history_blank_rows_summary")

    # Meeting/agenda-link DRIFT canary (docs/ideas/meeting_agenda_links, Standard #1): the label→link
    # classifier recognises agenda/livestream/benign-supporting labels structurally. A label matching NONE of
    # those is reported here — if LIS coins a NEW agenda/meeting label, an operator sees it instead of a link
    # silently going missing. INFO (an observability signal, not a fault); a handful of ambiguous
    # "presentation"/"testimony" labels is normal.
    source_miss_counts["agenda_link_unknown_labels"] = len(_link_unknown_labels)
    # The denominator pair (Standard #7): how many (date, committee) meetings carry at least one display
    # link this cycle vs all meetings seen. Live steady-state ≈ 1,181 agendas + 1,478 livestreams (measured
    # 2026-07-10); a collapse to 0 while meetings_seen holds = the extractor broke (or the label scheme
    # drifted past the canary), visible from the SYSTEM_METRICS row without scanning Sheet1.
    source_miss_counts["agenda_links_meetings"] = sum(1 for _a, _m in _meeting_links.values() if _a or _m)
    source_miss_counts["agenda_links_meetings_seen"] = len(_meeting_links)
    if _link_unknown_labels:
        _sample = ", ".join(sorted(_link_unknown_labels)[:8])
        push_system_alert(
            f"{len(_link_unknown_labels)} unrecognised meeting-link label(s) in the Schedule feed this cycle "
            f"(sample: {_sample}). Not surfaced as agenda/meeting links. If any looks like a real agenda or "
            f"livestream, its label pattern needs adding to _extract_meeting_links; otherwise benign.",
            status="INFO", category="DATA_ANOMALY", severity="INFO",
            dedup_key="agenda_link_unknown_labels")

    # Encoded as a JSON-in-outcome alert row with Bill="SYSTEM_METRICS" so
    # X-Ray Section 0 can parse it. One-liner summary also goes to stdout
    # so it lands in worker logs.
    try:
        metrics_summary = (
            f"Source-miss metrics: processed={source_miss_counts['total_processed']} "
            f"sourced_api={source_miss_counts['sourced_api']} "
            f"sourced_convene={source_miss_counts['sourced_convene']} "
            f"derived_standing={source_miss_counts['derived_standing']} "
            f"unsourced_journal={source_miss_counts['unsourced_journal']} "
            f"unsourced_anchor={source_miss_counts['unsourced_anchor']} "
            f"dropped_ephemeral={source_miss_counts['dropped_ephemeral']} "
            f"dropped_noise={source_miss_counts['dropped_noise']} "
            f"floor_anchor_miss={source_miss_counts['floor_anchor_miss']} "
            f"gap_cause={source_miss_counts.get('gap_cause', 'unknown')} "
            f"gap_minutes={source_miss_counts.get('gap_minutes', -1)} "
            f"witness_rows={source_miss_counts.get('witness_rows', -1)} "
            f"witness_location_backfills={source_miss_counts.get('witness_location_backfills', 0)} "
            f"legevent_route_meeting={source_miss_counts['legevent_route_meeting']} "
            f"legevent_route_admin={source_miss_counts['legevent_route_admin']} "
            f"legevent_route_executive={source_miss_counts['legevent_route_executive']} "
            f"legevent_route_blank={source_miss_counts['legevent_route_blank']} "
            f"legevent_floor_recovered={source_miss_counts['legevent_floor_recovered']} "
            f"legevent_admin_skipped={source_miss_counts['legevent_admin_skipped']} "
            f"legevent_executive_placed={source_miss_counts['legevent_executive_placed']} "
            # PR-C8.1 SHADOW: structural refid-class distribution (telemetry only)
            f"| refidclass: vote_committee={source_miss_counts['refidclass_vote_committee']} "
            f"vote_floor={source_miss_counts['refidclass_vote_floor']} "
            f"batch_notice={source_miss_counts['refidclass_batch_notice']} "
            f"singleton_doc={source_miss_counts['refidclass_singleton_doc']} "
            f"committee_ref={source_miss_counts['refidclass_committee_ref']} "
            f"vote_unmatched={source_miss_counts['refidclass_vote_unmatched']} "
            f"document={source_miss_counts['refidclass_document']} "
            f"unknown_refid={source_miss_counts['refidclass_unknown_refid']} "
            f"empty={source_miss_counts['refidclass_empty']}"
            # NB: sibling_inherited (PR-C7.1j) is NOT in this line — it's
            # computed AFTER this row is serialized (it needs final_df); it
            # surfaces in its own "🔗 Sibling-time inheritance: N …" print.
        )
        print(f"📊 {metrics_summary}")

        # Refid SHAPE drift monitor (the SUSTAINABLE answer to unknown_refid — mirrors the status-
        # grouping drift check). Instead of hand-adding a grammar per new refid shape, alert when a
        # NOVEL shape (a LIS refid namespace classify_refid doesn't recognize) appears in volume →
        # human review. UNKNOWN_REFID is fanout/vote-independent (only the numeric branch consults
        # those, and numerics never return UNKNOWN), so the unknown cohort re-derives from the refid
        # column alone — no hot-loop hook. route_event still routes these rows; this keeps the refid
        # MEASUREMENT honest (Standard #1 runtime-validation, #4 UNKNOWN→human, #8 anomaly-only).
        try:
            _refid_have_history = bool(refid_col) and refid_col in df_past.columns and not df_past.empty
            _refid_series = (df_past[refid_col].astype(str) if _refid_have_history else [])
            _unknown_refids = [_r for _r in (_normalize_refid(_v) for _v in _refid_series)
                               if _r and _classify_refid(_r) == _REFID_UNKNOWN]
            _shape_drift = _validate_refid_shapes(_unknown_refids)
            # GREEN-STATE only when HISTORY actually produced a refid column. An empty/failed
            # HISTORY fetch yields no rows -> _validate_refid_shapes([]) -> 0, a FALSE green; leave
            # -1 (unknown) so a transient blob failure never reads as healthy (CodeRabbit #181).
            if _refid_have_history:
                source_miss_counts["canary_refid_shape"] = len(_shape_drift)
            if _shape_drift:
                _top = ", ".join(f"{s}×{c}" for s, c in sorted(_shape_drift.items(), key=lambda kv: -kv[1]))
                print(f"🚨 Refid-shape DRIFT: {len(_shape_drift)} novel shape(s): {_top}")
                push_system_alert(
                    f"Refid-shape drift: {len(_shape_drift)} NEW refid namespace(s) LIS introduced that "
                    f"classify_refid does not recognize, each ≥{_REFID_SHAPE_MIN_VOLUME} rows: {_top}. "
                    f"Review the cohort, then extend the grammar or acknowledge it in "
                    f"KNOWN_REFID_SHAPES (structural_router).",
                    status="WARN", category="DATA_ANOMALY", severity="WARN",
                    dedup_key=f"refid_shape_drift::{','.join(sorted(_shape_drift))}",
                )
        except Exception as _rsd_e:
            # Optional ≠ silent (Standard #4/#6): a monitor failure must not crash the cycle, but a bare
            # print is invisible off the runner — surface a categorized alert + counter so a broken
            # cross-check reaches Bug_Logs, not just stdout (audit #48). dedup on the exception TYPE so a
            # recurring break doesn't flood. (With refid_col pre-init'd, this no longer fires on empty cycles.)
            print(f"⚠️ refid-shape drift check skipped ({_rsd_e})")
            source_miss_counts["refid_shape_monitor_failures"] = (
                source_miss_counts.get("refid_shape_monitor_failures", 0) + 1
            )
            push_system_alert(
                f"Refid-shape drift check skipped: {type(_rsd_e).__name__}: {_rsd_e}. "
                f"Secondary UNKNOWN-refid drift monitor disabled this cycle.",
                status="WARN", category="DATA_ANOMALY", severity="WARN",
                dedup_key=f"refid_shape_monitor_fail::{type(_rsd_e).__name__}",
            )

        # ScheduleType drift monitor (companion to the refid-shape + status-grouping checks; the
        # sustainability-debt sweep 2026-06-28 found _SCHEDULE_TYPE_MAP had no drift-alert). A NEW LIS
        # ScheduleTypeID currently lands in SCHED_OTHER (surface, fail-safe) with no other signal — alert
        # so it gets a structural class, not a silent OTHER bucket (Standard #1/#8).
        try:
            _new_sched_types = _validate_schedule_types(_live_schedule_type_ids)
            # GREEN-STATE only when the Schedule path actually populated live ids; an empty set (the
            # API never ran / returned nothing) validates [] -> 0, a FALSE green. Leave -1 otherwise
            # (CodeRabbit #181).
            if _live_schedule_type_ids:
                source_miss_counts["canary_scheduletype"] = len(_new_sched_types)
            if _new_sched_types:
                print(f"🚨 ScheduleType DRIFT: {len(_new_sched_types)} new id(s): {_new_sched_types}")
                push_system_alert(
                    f"ScheduleType drift: LIS published {len(_new_sched_types)} ScheduleTypeID(s) not in "
                    f"_SCHEDULE_TYPE_MAP: {_new_sched_types}. They route SCHED_OTHER (surface) — classify "
                    f"them in structural_router._SCHEDULE_TYPE_MAP.",
                    status="WARN", category="DATA_ANOMALY", severity="WARN",
                    dedup_key=f"scheduletype_drift::{','.join(_new_sched_types)}",
                )
        except Exception as _std_e:
            # Same no-silent-failure rule as the refid monitor above (audit #48): surface + count, not
            # just a print invisible off the runner.
            print(f"⚠️ scheduletype drift check skipped ({_std_e})")
            source_miss_counts["scheduletype_monitor_failures"] = (
                source_miss_counts.get("scheduletype_monitor_failures", 0) + 1
            )
            push_system_alert(
                f"ScheduleType drift check skipped: {type(_std_e).__name__}: {_std_e}.",
                status="WARN", category="DATA_ANOMALY", severity="WARN",
                dedup_key=f"scheduletype_monitor_fail::{type(_std_e).__name__}",
            )

        # ReferenceType drift monitor (the 2nd half of the sustainability-debt sweep fix). route_event
        # explicitly classifies only the DOCUMENT/REFERRAL ReferenceTypes; a NEW LIS ReferenceType would
        # ride the vote/time/else fallback silently. Alert so the grouping gets reviewed (Standard #1/#8).
        # KNOWN_REFERENCE_TYPES is seeded from the measured live vocab, so this is silent today.
        try:
            _live_reftypes = {
                _ev.get("ReferenceType")
                for _evs in _legislation_event_cache.values() for _ev in (_evs or [])
                if isinstance(_ev, dict)   # a malformed cached entry must not AttributeError the monitor (CodeRabbit #180)
            }
            _new_reftypes = _validate_reference_types(_live_reftypes)
            # GREEN-STATE only when the cache actually yielded real ReferenceType values; an empty cache
            # (cold start) or one with no ReferenceType fields validates [] -> 0, a FALSE green. Leave -1
            # (unknown) when there's no real evidence this cycle (CodeRabbit #181).
            if any(_rt for _rt in _live_reftypes):
                source_miss_counts["canary_referencetype"] = len(_new_reftypes)
            if _new_reftypes:
                print(f"🚨 ReferenceType DRIFT: {len(_new_reftypes)} new value(s): {_new_reftypes}")
                push_system_alert(
                    f"ReferenceType drift: LIS published {len(_new_reftypes)} ReferenceType(s) not in "
                    f"KNOWN_REFERENCE_TYPES: {_new_reftypes}. They ride route_event's vote/time/else "
                    f"fallback — review + extend the grouping in structural_router.",
                    status="WARN", category="DATA_ANOMALY", severity="WARN",
                    dedup_key=f"referencetype_drift::{','.join(_new_reftypes)}",
                )
        except Exception as _rt_e:
            # Same no-silent-failure rule as the monitors above (audit #48): surface + count, not print-only.
            print(f"⚠️ referencetype drift check skipped ({_rt_e})")
            source_miss_counts["referencetype_monitor_failures"] = (
                source_miss_counts.get("referencetype_monitor_failures", 0) + 1
            )
            push_system_alert(
                f"ReferenceType drift check skipped: {type(_rt_e).__name__}: {_rt_e}.",
                status="WARN", category="DATA_ANOMALY", severity="WARN",
                dedup_key=f"referencetype_monitor_fail::{type(_rt_e).__name__}",
            )

        # G4 (Standard #7 — a metric needs a DENOMINATOR): derived_standing is a
        # LAST-resort fraction of the recovery-eligible pool (rows the structural
        # recovery targeted = its successes + its NO_SCHEDULE_MATCH failures).
        _derived = source_miss_counts.get("derived_standing", 0)
        _recov_pool = source_miss_counts.get("legevent_context_recovered", 0) + source_miss_counts.get("unsourced_journal", 0)
        print(f"🔎 Derived/assumed times: {_derived} of ~{_recov_pool} recovery-eligible rows "
              f"({(100.0 * _derived / _recov_pool if _recov_pool else 0):.2f}%) — flagged Origin=derived_standing")
        # G2 (Standard #2/#4 — volume guard): a derived_standing spike signals
        # over-derivation (modal-map / matching bug) that LOWERS meeting_unsourced
        # and looks falsely healthy. Alert above the absolute floor.
        if _derived > DERIVED_STANDING_ALERT_MAX:
            push_system_alert(
                f"derived_standing={_derived} exceeds {DERIVED_STANDING_ALERT_MAX} — the FLAGGED last-resort "
                f"assumed-time path is firing far more than expected; verify the modal map / matching "
                f"(possible over-derivation masking meeting_unsourced).",
                status="WARN", category="DATA_ANOMALY", severity="WARN", dedup_key="derived_standing_volume",
            )
        alert_rows.append({
            "Date": now.strftime("%Y-%m-%d"),
            "Time": now.strftime("%I:%M %p"),
            "SortTime": now.strftime("%H:%M"),
            "Status": "METRICS",
            "Committee": "System Status",
            "Bill": "SYSTEM_METRICS",
            "Outcome": json.dumps(source_miss_counts, separators=(',', ':')),
            "AgendaOrder": -100,
            "Source": "SYSTEM",
            "Origin": "system_metrics",
            "DiagnosticHint": "",
        })
    except Exception as _metrics_err:
        print(f"⚠️ Failed to emit source-miss metrics row: {_metrics_err}")

    # Sheets per-minute limit (429) waited out by sheets_retry this cycle: visible on Health, never silent.
    if sheets_retry.retries():
        _gave_up = sheets_retry.exhausted()
        push_system_alert(
            f"Sheets rate limit (429) hit {sheets_retry.retries()} time(s) this cycle; "
            + (f"{_gave_up} call(s) still failed after every retry." if _gave_up else "every call recovered on retry."),
            status="WARN" if _gave_up else "INFO",   # Health reads the Status cell first (Codex #271)
            category="API_FAILURE", severity="WARN" if _gave_up else "INFO", dedup_key="sheets_429")

    # Health-observability: mirror THIS cycle's SYSTEM rows into the append-only Metrics_History
    # tab (alert HISTORY + metric TRENDS — see _ensure_metrics_history_tab). Built from `alert_rows`
    # (which holds exactly this cycle's SYSTEM_ALERT + SYSTEM_METRICS dicts) and placed BEFORE the
    # alert_rows→filtered_events merge for two reasons: (1) it's independent of the breaker / Sheet1
    # write, like Schedule_Witness, so a held-back cycle still records — its alert history matters
    # most then; (2) CRITICALLY, an append-failure push_system_alert lands in alert_rows in time to
    # ride the merge below into final_df→Sheet1, so the failure SURFACES on the Health tab instead of
    # dying in stdout (Qodo #181 — the old placement ran after sheet_data was already built).
    if alert_rows:
        try:
            _mh_ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            _mh_payload = [
                [_mh_ts, str(_a.get("Status", "")), str(_a.get("Origin", "")), str(_a.get("Outcome", ""))]
                for _a in alert_rows
                if _a.get("Origin") in ("system_metrics", "system_alert")
            ]
            if _mh_payload:
                _mh_tab = _ensure_metrics_history_tab()
                if _mh_tab is not None:
                    _mh_tab.append_rows(_mh_payload, value_input_option="RAW")
                    print(f"📈 {METRICS_HISTORY_TAB}: appended {len(_mh_payload)} system row(s) @ {_mh_ts}.")
        except Exception as _mh_err:
            # No silent failure (Standard #4/#6): a history-append failure must not crash the cycle,
            # but it must SURFACE — the trend store going dark is itself an observability gap. The
            # alert lands in alert_rows and is merged into Sheet1 just below. dedup on the exception
            # type so a recurring break can't flood.
            print(f"⚠️ {METRICS_HISTORY_TAB} append skipped ({_mh_err})")
            push_system_alert(
                f"{METRICS_HISTORY_TAB} append failed: {type(_mh_err).__name__}: {_mh_err}. "
                f"This cycle's alert/metric history was not recorded; the Health tab's trends + "
                f"alert-history will show a gap until the next successful append.",
                status="WARN", category="API_FAILURE", severity="WARN",
                dedup_key=f"metrics_history_append_fail::{type(_mh_err).__name__}",
            )

    if alert_rows:
        filtered_events.extend(alert_rows)

    _phase("LegEvent cache persistence (_persist_legevent_cache — full-cache chunked write)")
    final_df = pd.DataFrame(filtered_events)
    if not final_df.empty:
        # === OPTION A: Collapse unsourced rows into single Ledger Updates block ===
        # Must run BEFORE dedup so that journal entries from different phantom committees
        # that share the same bill+date get properly deduplicated under one card.
        #
        # Pre-PR-A this keyed off Time == "Journal Entry", which silently erased
        # provenance. The Origin column now carries the true source so downstream
        # (X-Ray Section 0) can still distinguish these rows even after the
        # committee-label rename (see docs/workflow/source_miss_visibility.md).
        if 'Origin' not in final_df.columns:
            final_df['Origin'] = ''

        # === PR-C7.1j: sibling-time inheritance for split committee actions ===
        # LIS HISTORY.CSV splits ONE voted committee action — e.g. "Reported
        # from Local Government AND rereferred to Finance (15-Y 0-N)" — into a
        # PRIMARY row ("Reported from X", which resolves the committee meeting
        # time via api_schedule) and a SECONDARY row ("Rereferred to Y", which
        # the worker attributes to the destination committee Y, finds no
        # meeting there, and leaves timeless → Ledger). The secondary action
        # genuinely happened in the SAME meeting as the primary. Structural
        # rule, ZERO vocabulary (no admin/meeting word lists — scales to 50
        # states unchanged): a timeless, MEETING-ROUTED row inherits the
        # Time / SortTime / Committee of a same-(Bill, Date) sibling that
        # resolved a real committee/floor meeting — but ONLY when that
        # meeting is UNAMBIGUOUS (a single distinct resolved time for the
        # bill that day). If the bill had multiple distinct meetings that
        # day we do NOT guess (Standard #3, no probabilistic attribution).
        try:
            import collections as _collections
            _CONCRETE = {"api_schedule", "convene_anchor", "legislation_event"}
            _is_ph = final_df['Time'].astype(str).str.startswith("⏱️ [NO_")
            _route_lc = (final_df['LegEventRoute'].fillna("").astype(str).str.strip().str.lower()
                         if 'LegEventRoute' in final_df.columns
                         else pd.Series([""] * len(final_df), index=final_df.index))
            # Map (Bill, Date) -> set of distinct resolved (Time, SortTime, Committee).
            _resolved = final_df[final_df['Origin'].isin(_CONCRETE) & ~_is_ph]
            _meeting_by_key = _collections.defaultdict(set)
            for _bill, _date, _t, _st, _comm in zip(
                _resolved['Bill'], _resolved['Date'], _resolved['Time'],
                _resolved['SortTime'], _resolved['Committee']):
                _meeting_by_key[(_bill, _date)].add((str(_t), str(_st), str(_comm)))
            # Timeless, meeting-routed secondary rows (NOT admin_default — those
            # are deliberately timeless; only journal_default/floor_miss).
            _inherit_mask = (
                final_df['Origin'].isin(['journal_default', 'floor_miss'])
                & _is_ph & (_route_lc == "meeting")
            )
            _inherited = 0
            for _idx in list(final_df[_inherit_mask].index):
                _mt = _meeting_by_key.get((final_df.at[_idx, 'Bill'], final_df.at[_idx, 'Date']))
                if _mt and len(_mt) == 1:          # unambiguous single meeting that day
                    _t, _st, _comm = next(iter(_mt))
                    final_df.at[_idx, 'Time'] = _t
                    final_df.at[_idx, 'SortTime'] = _st
                    final_df.at[_idx, 'Committee'] = _comm
                    final_df.at[_idx, 'Origin'] = 'sibling_meeting'
                    _inherited += 1
            source_miss_counts["sibling_inherited"] = (
                source_miss_counts.get("sibling_inherited", 0) + _inherited)
            if _inherited:
                print(f"\U0001f517 Sibling-time inheritance: {_inherited} split-action rows "
                      f"inherited their meeting's time + committee.")
        except Exception as _sib_err:
            push_system_alert(
                f"Sibling-time inheritance failed: {_sib_err}. Rows stay timeless this cycle.",
                status="WARN", category="DATA_ANOMALY", severity="WARN",
                dedup_key="sibling_inherit_fail",
            )

        # PR-C7.1g (#66 fold-in): admin_default joins the collapse set — these
        # are structurally-administrative rows we deliberately left timeless;
        # they belong in 📋 Ledger Updates exactly like journal_default /
        # floor_miss. (None of the three emits a per-row source-miss WARN now —
        # journal_default's was dropped 2026-07-03 as a routine deferral, Standard
        # #8; all three stay visible via the [NO_SCHEDULE_MATCH] marker + counters.)
        journal_mask = final_df['Origin'].isin(['journal_default', 'floor_miss', 'admin_default'])
        if journal_mask.any():
            final_df.loc[journal_mask, 'Committee'] = '📋 Ledger Updates'
            print(f"📋 Collapsed {int(journal_mask.sum())} unsourced/admin rows into Ledger Updates blocks.")

        # === ABC "Audit": count EVERY row this pipeline removes ==========================
        # Until now the three reductions below (placeholder-dedup, key-dedup, viewport slice) removed
        # rows with NO counter, so `rows_appended` (counted pre-filter) could never be reconciled against
        # what reached the sheet. That missing arithmetic is exactly why the sentinel needed a magic
        # `--min-rows 5000` floor: with no way to ASK "did every row arrive or get accounted for?", the
        # only available question was "does it look big enough?" — a question whose answer depends on how
        # busy the session is, and which is false-alarming right now on a complete 3,615-row special
        # session. Counting each drop makes the conservation identity assertable and deletes the guess.
        _rows_before_reductions = len(final_df)

        _n = len(final_df)
        final_df = final_df[~((final_df['Bill'] == "No agenda listed.") & final_df.duplicated(subset=['Date', 'Committee', 'Time'], keep=False))]
        source_miss_counts["dropped_placeholder_dup"] = _n - len(final_df)
        # Deterministic dedup: keep='last' must NOT depend on pandas' unstable sort.
        # A row-unique tiebreaker (_dedup_order = append order) totally orders the
        # rows, so the survivor of any (Date,Committee,Bill) group is fixed. Today
        # there are 0 such collisions (sustainability_audit DETERMINISM proves it),
        # so this is output-neutral now and the guard for a future schema that
        # carries >1 action per (bill,committee,date). assumptions_audit ref.
        final_df = final_df.reset_index(drop=True)
        final_df['_dedup_order'] = final_df.index  # 0..N-1 after reset_index — the append-order tiebreaker
        final_df = final_df.sort_values(by=['Date', 'Committee', 'Bill', 'Source', '_dedup_order'])
        _n = len(final_df)
        final_df = final_df.drop_duplicates(subset=['Date', 'Committee', 'Bill'], keep='last')
        source_miss_counts["dropped_key_dup"] = _n - len(final_df)
        final_df = final_df.drop(columns=['_dedup_order'])
        final_df = final_df.fillna("")

        scrape_start_str = scrape_start.strftime('%Y-%m-%d')
        # PR-FC1: slice on the FORWARD-extended upper bound so future-dated
        # scheduled_future rows survive to Sheet1 (Gemini PR-#60 finding #4:
        # the viewport slice must use the same extended bound as the fetch,
        # or future rows are fetched then silently dropped here). No-op today
        # (effective_scrape_end == scrape_end while the session is pinned/past).
        scrape_end_str = effective_scrape_end.strftime('%Y-%m-%d')
        # System rows (SYSTEM_ALERT, SYSTEM_METRICS) are stamped with `now`
        # which typically falls outside the investigation window. Exempt them
        # from the viewport slice so X-Ray Section 0 / Bug_Logs can see them.
        # Without this exemption, PR-A's denominator row is silently dropped
        # before Sheet1 is written. See docs/failures/gemini_review_patterns.md #36.
        system_origins = {'system_alert', 'system_metrics'}
        in_window = (final_df['Date'] >= scrape_start_str) & (final_df['Date'] <= scrape_end_str)
        is_system = final_df['Origin'].isin(system_origins)
        _n = len(final_df)
        final_df = final_df[in_window | is_system]
        source_miss_counts["dropped_out_of_window"] = _n - len(final_df)

        # === ABC "Balance": the conservation identity that replaces the magic floor ==============
        # Every row entering this stage must leave it accounted for — written, or removed by exactly
        # one of the three counted reductions. This is provably true on day 1 of a session and on day
        # 90, at ANY size, with NO constant to calibrate, and it is strictly STRONGER than the floor:
        # a truncation that still left 6,000 rows passes `>= 5000` and fails this.
        # Reported (not raised) so a counting bug can never suppress a cycle's output — the sentinel
        # gates on it from SYSTEM_METRICS, where a non-zero residual is the alarm.
        _reductions = (source_miss_counts["dropped_placeholder_dup"]
                       + source_miss_counts["dropped_key_dup"]
                       + source_miss_counts["dropped_out_of_window"])
        source_miss_counts["rows_final"] = len(final_df)
        source_miss_counts["balance_residual"] = _rows_before_reductions - len(final_df) - _reductions

        # The SYSTEM_METRICS row was serialized ~150 lines ABOVE (it has to be — it is itself a row in
        # final_df), so every key set in this block would publish as a stale 0. That is the exact trap the
        # `unconfirmed` note in the source_miss_counts init warns about, and it would have made the whole
        # identity unobservable while looking fine. Re-serialize the row IN PLACE now that the balance is
        # known. Fail-open: a patch failure must never lose the cycle's output, but it must not pass
        # silently either — an un-patched row would publish balance_residual=0, i.e. "all rows accounted
        # for", which is precisely the false all-clear this guard exists to prevent.
        try:
            _mrow = final_df['Origin'] == 'system_metrics'
            if _mrow.any():
                final_df.loc[_mrow, 'Outcome'] = json.dumps(source_miss_counts, separators=(',', ':'))
            else:
                push_system_alert(
                    "No SYSTEM_METRICS row present at balance time — the row-conservation counters "
                    "were not published this cycle.",
                    status="WARN", category="DATA_ANOMALY", severity="WARN",
                    dedup_key="balance_metrics_row_missing")
        except Exception as _bal_err:
            push_system_alert(
                f"Failed to publish row-conservation counters into SYSTEM_METRICS ({_bal_err}) — "
                f"balance_residual will read as a stale 0 this cycle, which must NOT be read as "
                f"'all rows accounted for'.",
                status="WARN", category="DATA_ANOMALY", severity="WARN",
                dedup_key="balance_metrics_patch_fail")

        if source_miss_counts["balance_residual"] != 0:
            push_system_alert(
                f"Row conservation FAILED: {_rows_before_reductions} rows entered the final stage, "
                f"{len(final_df)} were written, {_reductions} were accounted for as drops — "
                f"{source_miss_counts['balance_residual']} row(s) unaccounted for. Rows vanished "
                f"between the pipeline and the sheet.",
                status="ALERT", category="DATA_ANOMALY", severity="CRITICAL",
                dedup_key="balance_residual")

        # Persist the settled-agenda parse cache (speed audit). Independent of
        # final_df, so it runs even on an empty-output cycle. Fail-safe inside.
        _persist_agenda_cache(sheet, _agenda_cache_ws, agenda_parse_cache, _agenda_cache_dirty, _agenda_cache_load_ok)
        if _agenda_cache_hits:
            print(f"⚡ Agenda cache: {_agenda_cache_hits} settled agendas served from cache (skipped fetch+PDF-parse).")

        if not final_df.empty:
            # Write cache FIRST so any failure alert can be included in Sheet1 output
            if new_cache_entries and cache_sheet:
                print(f"🗄️ Writing {len(new_cache_entries)} new historic records to API_Cache...")
                try:
                    existing_keys = {f"{r.get('Date', '')}_{r.get('Committee', '')}".strip().lower() for r in cache_records} if cache_sheet else set()
                    unique_new_entries = [e for e in new_cache_entries if f"{e[0]}_{e[1]}".strip().lower() not in existing_keys]
                    if unique_new_entries:
                        try:
                            cache_sheet.append_rows(unique_new_entries)  # nosemgrep: clear-then-write -- an append; the clear below is the compaction path
                            print(f"✅ Wrote {len(unique_new_entries)} new records to API_Cache.")
                        except Exception as append_err:
                            if "10000000" in str(append_err) or "limit" in str(append_err).lower():
                                # Cache hit cell limit — compact by deduplicating and replacing
                                print(f"⚠️ API_Cache hit cell limit. Compacting...")
                                merged = {}
                                for r in cache_records:
                                    k = f"{r.get('Date', '')}_{r.get('Committee', '')}".strip().lower()
                                    # PR-C2 Part B: pad pre-migration rows (no Location
                                    # column) with "" so the compaction schema stays
                                    # rectangular and get_all_records() keeps working.
                                    merged[k] = [str(r.get("Date", "")), str(r.get("Committee", "")),
                                                 str(r.get("Time", "")), str(r.get("SortTime", "")),
                                                 str(r.get("Status", "")), str(r.get("Location", ""))]
                                for e in new_cache_entries:
                                    k = f"{e[0]}_{e[1]}".strip().lower()
                                    merged[k] = e  # new data overwrites stale
                                header = [["Date", "Committee", "Time", "SortTime", "Status", "Location"]]
                                rows = list(merged.values())
                                # Write in chunks to stay under Sheets API payload limits
                                CHUNK_SIZE = 10000
                                cache_sheet.clear()
                                try:
                                    cache_sheet.update(values=header, range_name="A1")  # nosemgrep: clear-then-write -- API_Cache compaction: chunked under the 10M-cell limit on purpose, with the rollback below
                                    for i in range(0, len(rows), CHUNK_SIZE):
                                        chunk = rows[i:i + CHUNK_SIZE]
                                        start_row = i + 2  # row 1 is header
                                        cache_sheet.update(values=chunk, range_name=f"A{start_row}")  # nosemgrep: clear-then-write -- chunked compaction, rollback below
                                    print(f"✅ Compacted API_Cache: {len(merged)} unique entries (was {len(cache_records)} rows).")
                                except Exception as compact_err:
                                    # Compaction write failed after clear — attempt to restore original data
                                    print(f"🚨 Compaction write failed: {compact_err}. Attempting rollback...")
                                    try:
                                        restore_rows = header
                                        for r in cache_records:
                                            # Pad pre-migration rows with "" so rollback
                                            # stays rectangular against the new 6-col header.
                                            restore_rows.append([str(r.get("Date", "")), str(r.get("Committee", "")),
                                                                 str(r.get("Time", "")), str(r.get("SortTime", "")),
                                                                 str(r.get("Status", "")), str(r.get("Location", ""))])
                                        for i in range(0, len(restore_rows), CHUNK_SIZE):
                                            chunk = restore_rows[i:i + CHUNK_SIZE]
                                            cache_sheet.update(values=chunk, range_name=f"A{i + 1}")  # nosemgrep: clear-then-write -- the rollback itself
                                        print(f"✅ Rollback succeeded: restored {len(cache_records)} original rows.")
                                    except Exception as rollback_err:
                                        print(f"🚨 CRITICAL: Rollback also failed: {rollback_err}. Cache data lost.")
                                    raise compact_err
                            else:
                                raise append_err
                except Exception as e:
                    print(f"🚨 CRITICAL: Failed to update API_Cache: {e}")
                    cache_alert = pd.DataFrame([{
                        "Date": now.strftime("%Y-%m-%d"),
                        "Time": now.strftime("%I:%M %p"),
                        "SortTime": now.strftime("%H:%M"),
                        "Status": "CRITICAL",
                        "Committee": "System Status",
                        "Bill": "SYSTEM_ALERT",
                        "Outcome": f"🚨 API_Cache write failure: {e}. {len(new_cache_entries)} records lost. Historical data may be incomplete on next offline run.",
                        "AgendaOrder": -99,
                        "Source": "SYSTEM",
                        "Origin": "system_alert",
                        "DiagnosticHint": "",
                    }])
                    final_df = pd.concat([final_df, cache_alert], ignore_index=True)
                    final_df = final_df.fillna("")

            # ── Meeting/agenda DISPLAY links (docs/ideas/meeting_agenda_links) ──
            # Attach the two additive columns keyed by (Date, Committee) — the meeting's own rows carry its
            # links; other rows (bill actions, system) get "". ADDITIVE + LAST so the front-end's column-letter
            # reads (A–O) never shift, and the write stays A1:Q — inside the 29-col grid, state cells (S+)
            # untouched. NOT the AD1 off-grid pattern (assumptions_audit #99); measured safe 2026-07-10.
            if not final_df.empty:
                if "Committee" not in final_df.columns:
                    final_df["Committee"] = ""
                if "Date" not in final_df.columns:
                    final_df["Date"] = ""
                # zip over the two column Series, not .apply(axis=1) — ~61k rows/cycle, and per-row Series
                # materialization is the dominant cost of the row-wise form (Gemini #214, repo perf rule).
                _links_pairs = [_meeting_links.get((d, c), ("", ""))
                                for d, c in zip(final_df["Date"].astype(str),
                                                final_df["Committee"].astype(str).str.strip())]
                final_df["AgendaURL"] = [t[0] for t in _links_pairs]
                final_df["MeetingURL"] = [t[1] for t in _links_pairs]
                # Force the two new columns to the END, existing order preserved (front-end reads by letter).
                _rest = [c for c in final_df.columns if c not in ("AgendaURL", "MeetingURL")]
                final_df = final_df[_rest + ["AgendaURL", "MeetingURL"]]

            sheet_data = [final_df.columns.values.tolist()] + final_df.values.tolist()
            # Unconditional (before the breaker if/else) so this timing prints even on a
            # trip — final_df assembly + the API_Cache write both already ran (Gemini #139).
            _phase("final_df assembly + API_Cache write")

            # PR-hardening1b-1: count the surfaced 'unconfirmed' rows over the FINAL written rows
            # (final_df == sheet_data, AFTER the ephemeral filter + (Date,Committee,Bill) dedup),
            # excluding SYSTEM rows — the sentinel/X-Ray population the Y3 rolling baseline tracks
            # (counting in _append_event was PRE-filter and over-counted: 46 vs the sheet's 31).
            # A LOCAL, not source_miss_counts: the SYSTEM_METRICS JSON is serialized far above
            # (~L5393, before final_df exists), so a published count would be a stale 0 (Gemini #122
            # r2). ray2 already publishes 'unconfirmed' from the sheet and Y3 records the ratcheted
            # value, so observability is covered. Consumed by the delta-alert + the Y3 write below.
            # zip the Series directly (no per-row dict materialization — Gemini #122 perf, ~37k rows);
            # column-presence guard so a missing column leaves the count 0 rather than KeyError.
            _unconfirmed = 0
            _uc_cols = ("Outcome", "LegEventRoute", "RefidClass", "ScheduleClass", "Source")
            if all(_c in final_df.columns for _c in _uc_cols):
                _unconfirmed = sum(
                    1 for _o, _r, _rc, _sc, _src in zip(*(final_df[_c] for _c in _uc_cols))
                    if str(_src).strip().upper() != "SYSTEM"
                    and _classify_action(_o, _r, _rc, _sc) == "unconfirmed"
                )
            print(f"📊 Unconfirmed (surfaced) rows on the written sheet: {_unconfirmed}")

            # PR-C1 + PR-C7.0.4: MASS-VIOLATION CIRCUIT BREAKER — last
            # safety net before Sheet1 is overwritten. If this cycle's
            # write-time invariants failed at a high rate, OR the meeting-
            # verb-unsourced count regressed sharply against the last
            # known good baseline, refuse the clear+update. The previous
            # cycle's data stays as last-known-good; a compact summary
            # goes to Sheet1!X1 so lobbyists / X-Ray can see that a cycle
            # was held back and why. Thresholds are intentionally generous
            # — the breaker is a safety net for REGRESSIONS, not a gate
            # on normal operation.
            #
            # PR-C7.0.4 recalibration: replace the absolute meeting_unsourced
            # threshold (50, set against a pre-PR-C7 baseline of ~9) with
            # delta-vs-last-known-good (read from Sheet1!Y2) plus an
            # absolute catastrophic floor. Steady-state post-PR-C7 is ~150
            # (X-Ray classifier false positives, fixed structurally in
            # PR-C7.1). Stale data is unacceptable in a live tracking
            # environment; the old absolute threshold froze Sheet1 for
            # 3+ days. The delta-based check tracks the baseline rolling-
            # forward AND auto-tracks improvements when PR-C7.1 ships.
            # See [[failures/assumptions_audit#53]].
            CIRCUIT_MAX_VIOLATION_RATE = 0.10              # >10% of rows failing invariants
            CIRCUIT_MAX_ABS_VIOLATIONS = 50                # or >=50 absolute
            CIRCUIT_MAX_MEETING_UNSOURCED_DELTA = 25       # or >25 worse than last good
            CIRCUIT_MAX_MEETING_UNSOURCED_ABS = 500        # or >500 catastrophic absolute floor
            CIRCUIT_CONSECUTIVE_TRIP_ESCALATION = 3        # 3 trips in a row -> CRITICAL + fail the run (Gemini SRE A)
            UNCONFIRMED_DELTA_ALERT = 25                   # PR-hardening1b: alert (NOT trip) on a >25 unconfirmed spike vs Y3
            # Review-fix (Gemini): denominator is rows_appended, not
            # total_processed — rows_appended counts ONLY rows that reached
            # the chokepoint (the universe where invariants COULD fire),
            # so the rate is a true fraction-of-opportunity, not diluted
            # by pre-append drops.
            _rows_appended = max(1, source_miss_counts["rows_appended"])
            _total_processed = source_miss_counts["total_processed"]
            _violations = source_miss_counts["invariant_violations"]
            _meeting_unsourced = source_miss_counts["meeting_unsourced"]
            _violation_rate = _violations / _rows_appended
            # PR-C7.0.4: delta is max(0, current - prior) — improvements
            # don't count toward tripping. Activation keys on baseline
            # PRESENCE, not on `value > 0` (Codex P2 review fix): a
            # successful post-PR-C7.1 cycle that drives meeting_unsourced
            # to 0 writes Y2="0", which is a VALID baseline; the delta
            # check must stay active so a subsequent 0 → 26+ regression
            # still trips. First cycle after deploy / operator-cleared /
            # malformed Y2: presence=False → delta-check inactive (one
            # cycle's grace) and the catastrophic absolute floor handles
            # pathological spikes.
            _meeting_unsourced_delta = max(0, _meeting_unsourced - last_known_good_meeting_unsourced)
            _delta_check_active = y2_baseline_present
            _breaker_tripped = (
                _violation_rate > CIRCUIT_MAX_VIOLATION_RATE
                or _violations >= CIRCUIT_MAX_ABS_VIOLATIONS
                or (_delta_check_active and _meeting_unsourced_delta > CIRCUIT_MAX_MEETING_UNSOURCED_DELTA)
                or _meeting_unsourced > CIRCUIT_MAX_MEETING_UNSOURCED_ABS
            )

            # PR-hardening1b: UNCONFIRMED ROLLING-BASELINE SPIKE ALERT (the rolling replacement for
            # the sentinel's absolute --unconfirmed-max). Delta vs the Y3 baseline, max(0, ...) so
            # improvements never alert; active only when a baseline is present (first cycle / cleared
            # Y3 = one cycle's grace). This ALERTS — it does NOT add to _breaker_tripped — because
            # 'unconfirmed' rows are SAFE-surfaced (visible + flagged), not bad data; a spike means
            # new LIS structure to classify, not a reason to withhold the whole sheet (audit #53).
            # _unconfirmed is the LOCAL counted over final_df above (the written rows).
            _unconfirmed_delta = max(0, _unconfirmed - last_known_good_unconfirmed)
            if y3_baseline_present and _unconfirmed_delta > UNCONFIRMED_DELTA_ALERT:
                push_system_alert(
                    f"Unconfirmed spike: {_unconfirmed} rows in the surfaced 'unconfirmed' lane this "
                    f"cycle, +{_unconfirmed_delta} vs the Y3 rolling baseline ({last_known_good_unconfirmed}). "
                    f"A jump this size usually means LIS introduced structure the classifier doesn't "
                    f"cover yet — investigate (new EventCode/ScheduleTypeID/refid shape). Rows stay "
                    f"SAFE-surfaced; the sheet still publishes (this is an alert, not a halt).",
                    status="WARN", category="DATA_ANOMALY", severity="WARN",
                    dedup_key=f"unconfirmed_spike::{datetime.now(timezone.utc).strftime('%Y-%m-%d')}",
                )

            # Review-fix (Codex P1): cycle-end timestamp for Sheet1!Y1 MUST
            # be real UTC. The `now` variable 30 lines up is
            # datetime.now(America/New_York).replace(tzinfo=None) — naive
            # ET mislabeled as UTC by its "Z" suffix. Compute a real UTC
            # timestamp here and use it for every "end of cycle UTC" write
            # below. Kept separate so all other uses of `now` (alert row
            # Date/Time stamped in ET, which is what lobbyists expect) are
            # unchanged.
            _cycle_end_utc = datetime.now(timezone.utc)
            _cycle_end_utc_iso = _cycle_end_utc.strftime("%Y-%m-%dT%H:%M:%SZ")

            if _breaker_tripped:
                _breaker_msg = (
                    f"🚨 CIRCUIT BREAKER TRIPPED at {_cycle_end_utc_iso} — "
                    f"invariant_violations={_violations} "
                    f"meeting_unsourced={_meeting_unsourced} "
                    f"meeting_unsourced_delta={_meeting_unsourced_delta} "
                    f"(vs Y2 baseline={last_known_good_meeting_unsourced}) "
                    f"rows_appended={_rows_appended} "
                    f"total_processed={_total_processed} "
                    f"violation_rate={_violation_rate:.2%}. "
                    f"Refusing Sheet1 overwrite to preserve last-known-good. "
                    f"Thresholds: rate>{CIRCUIT_MAX_VIOLATION_RATE:.0%} or "
                    f"violations>={CIRCUIT_MAX_ABS_VIOLATIONS} or "
                    f"meeting_unsourced_delta>{CIRCUIT_MAX_MEETING_UNSOURCED_DELTA} "
                    f"(when baseline>0) or meeting_unsourced>{CIRCUIT_MAX_MEETING_UNSOURCED_ABS}."
                )
                print(_breaker_msg)
                # Non-destructive visibility #1: compact banner to Sheet1!X1.
                # Does not clear the data. Normal cycles overwrite X1 with ""
                # below so a stale banner never lingers across healthy cycles.
                try:
                    worksheet.update_acell("X1", _breaker_msg[:4500])
                except Exception as _x1_err:
                    print(f"⚠️ Failed to write circuit-breaker banner to Sheet1!X1: {_x1_err}")

                # Review-fix (Codex P2): durable machine-readable trip record
                # to Sheet1!W1. `push_system_alert` only appends to the
                # in-memory `alert_rows` list, which is thrown away on this
                # path because we intentionally skip worksheet.update(). So
                # the critical trip was previously only visible in the X1
                # banner + GitHub Actions stdout — invisible to any monitor
                # that watches SYSTEM_ALERT rows. W1 now carries a JSON
                # payload that the NEXT cycle reads + surfaces as a proper
                # SYSTEM_ALERT carry-forward alert (see _breaker_carryforward
                # block at the top of run_calendar_update). W1 is cleared on
                # successful overwrite so stale records don't double-report.
                try:
                    _breaker_record = {
                        "trip_utc": _cycle_end_utc_iso,
                        "invariant_violations": _violations,
                        "meeting_unsourced": _meeting_unsourced,
                        "meeting_unsourced_delta": _meeting_unsourced_delta,
                        "meeting_unsourced_baseline_y2": last_known_good_meeting_unsourced,
                        "rows_appended": _rows_appended,
                        "total_processed": _total_processed,
                        "violation_rate": round(_violation_rate, 4),
                        "thresholds": {
                            "rate": CIRCUIT_MAX_VIOLATION_RATE,
                            "violations_abs": CIRCUIT_MAX_ABS_VIOLATIONS,
                            "meeting_unsourced_delta": CIRCUIT_MAX_MEETING_UNSOURCED_DELTA,
                            "meeting_unsourced_abs": CIRCUIT_MAX_MEETING_UNSOURCED_ABS,
                        },
                    }
                    worksheet.update_acell("W1", json.dumps(_breaker_record)[:49000])
                except Exception as _w1_err:
                    print(f"⚠️ Failed to write circuit-breaker record to Sheet1!W1: {_w1_err}")

                push_system_alert(
                    _breaker_msg,
                    status="CRITICAL",
                    category="DATA_ANOMALY",
                    severity="CRITICAL",
                    dedup_key=f"circuit_breaker::{_cycle_end_utc.strftime('%Y-%m-%d')}",
                )
                print("🛑 Sheet1 overwrite skipped. State cell Y1 NOT advanced so next cycle's gap-backfill (PR-C2) covers this missed window.")

                # Consecutive-trip ESCALATION (Gemini SRE A): a single trip preserves
                # last-known-good and stays GREEN (no email). A CONTINUOUS trip (e.g. an
                # upstream schema break) would freeze Sheet1 indefinitely with only quiet
                # in-sheet alerts. Count trips-in-a-row in T1 (survives the trip cycle);
                # on the Nth, fail the run so GitHub EMAILS — escalating past in-sheet.
                _consec_trips = _consec_trips_prev + 1
                try:
                    worksheet.update_acell("T1", str(_consec_trips))
                except Exception as _t1_err:
                    print(f"⚠️ Failed to write Sheet1!T1 consecutive-trip count: {_t1_err}")
                if _consec_trips >= CIRCUIT_CONSECUTIVE_TRIP_ESCALATION:
                    _stuck = (f"🛑🛑 CIRCUIT BREAKER STUCK: tripped {_consec_trips} consecutive cycles — "
                              f"Sheet1 is FROZEN (not updating) and last-known-good is going stale. Almost "
                              f"certainly an upstream LIS schema/data break. INVESTIGATE NOW.")
                    try:
                        worksheet.update_acell("X1", _stuck[:4500])
                    except Exception:
                        pass
                    print(_stuck)
                    # Synchronous Slack post BEFORE sys.exit — this is the loudest
                    # event (Sheet1 frozen N cycles). notify_slack is no-op without the
                    # secret, so this stays safe pre-wiring. (The trip CRITICAL above
                    # already posted once; the STUCK escalation adds the "frozen N
                    # cycles" context that warrants a second, louder ping.)
                    notify_slack(f"🛑🛑 *VA · Calendar · Update* — CIRCUIT BREAKER STUCK\n{_stuck}")
                    print("🛑🛑 Failing the run (exit 1) so the stuck breaker ESCALATES to a GitHub "
                          "Actions failure email — past the in-sheet-only alert.")
                    sys.exit(1)
            else:
                print("💾 Writing to Enterprise Database...")
                # ONE request replaces the whole sheet (what clear() + update() did, without the window where a
                # failed update left the calendar EMPTY — assumptions_audit #179). The state cells it blanks are
                # restored below exactly as they were after clear().
                sheet_replace.replace_tab(worksheet, sheet_data)

                # Non-destructive: clear any stale breaker banner from a prior
                # tripped cycle so X1 reflects CURRENT state. Cheap cell write.
                try:
                    worksheet.update_acell("X1", "")
                except Exception as _x1_clear_err:
                    print(f"⚠️ Failed to clear Sheet1!X1 breaker banner: {_x1_clear_err}")

                # Review-fix (Codex P2): also clear W1 (the durable trip
                # record) on successful write. If we didn't, a healthy
                # cycle would leave the prior trip record sitting in W1,
                # and the NEXT cycle's carry-forward read would surface
                # the same trip a second time.
                try:
                    worksheet.update_acell("W1", "")
                except Exception as _w1_clear_err:
                    print(f"⚠️ Failed to clear Sheet1!W1 breaker record: {_w1_clear_err}")

                # Reset the consecutive breaker-trip counter on a healthy write — the
                # the whole-sheet replace above blanked T1, so restore it to 0 (Gemini SRE A).
                try:
                    worksheet.update_acell("T1", "0")
                except Exception as _t1_reset_err:
                    print(f"⚠️ Failed to reset Sheet1!T1: {_t1_reset_err}")

                # Session-active flag for the sentinel's staleness gate (Gemini SRE C).
                # the whole-sheet replace blanked it; re-write each healthy cycle. The sentinel reads S1 and,
                # during an ACTIVE session, enforces a freshness gate on the newest action
                # date — catching a frozen pipeline that preserves last-known-good and
                # therefore passes every shape check.
                try:
                    worksheet.update_acell("S1", _session_phase)
                except Exception as _s1_err:
                    print(f"⚠️ Failed to write Sheet1!S1 session flag: {_s1_err}")

                # PR-C1: advance the last-successful-cycle cursor. Written
                # ONLY on a successful Sheet1 write so that a failed/halted
                # cycle leaves Y1 pointing at the last good cycle — PR-C2's
                # gap-backfill logic can then use this as its "since" cursor.
                # Review-fix (Codex P1): use real UTC, not ET-masquerading-
                # as-UTC. _cycle_end_utc_iso is computed above from
                # datetime.now(timezone.utc).
                try:
                    worksheet.update_acell("Y1", _cycle_end_utc_iso)
                except Exception as _state_write_err:
                    push_system_alert(
                        f"Could not write state cell Sheet1!Y1 after successful cycle: {_state_write_err}",
                        status="WARN",
                        category="API_FAILURE",
                        severity="WARN",
                        dedup_key="state_cell_y1_write_fail",
                    )

                # Public DATA-FRESHNESS marker for the lobbyist-facing site. Same value
                # as Y1 (this cycle's successful end, real UTC) but a SEPARATE, stable
                # display contract: Y1 is the internal PR-C1 backfill cursor and may
                # change meaning later; AA1 exists solely so the site can read
                # gviz…&range=AA1 and show "data refreshed X ago". It measures TRUE
                # freshness, immune to GitHub dispatch/queue delay — ONLY a fully
                # successful cycle reaches here, so a failed/delayed/halted run leaves
                # the last-good time and the site correctly shows staleness. The whole-sheet
                # replace blanks it each cycle; re-written here like the other state cells.
                # State-cell map: docs/architecture/calendar_pipeline.md.
                try:
                    # Sheet1 is the default 26-col grid (A–Z) — the existing state
                    # cells deliberately stop at Z. AA (col 27, freshness), AB (col 28,
                    # Stage-2 input signature) and AC (col 29, cadence state, guardrail
                    # #5) are beyond it, and update_acell does NOT auto-expand the grid
                    # (it would APIError every cycle, Gemini #142). Widen once to fit all
                    # three; idempotent — the whole-sheet replace writes values but never shrinks the
                    # grid, so after the first cycle col_count >= 29 and this is a no-op.
                    if worksheet.col_count < 29:
                        worksheet.add_cols(29 - worksheet.col_count)
                    worksheet.update_acell("AA1", _cycle_end_utc_iso)
                except Exception as _freshness_write_err:
                    push_system_alert(
                        f"Could not write data-freshness cell Sheet1!AA1 after successful cycle: {_freshness_write_err}",
                        status="WARN",
                        category="API_FAILURE",
                        severity="WARN",
                        dedup_key="state_cell_aa1_write_fail",
                    )

                # LIS-safety guardrail #5: write this cycle's cadence state (last-full-run + forward meeting
                # windows) to AC1 so the NEXT scheduled tick — and the bill worker — can choose fast vs slow
                # with NO LIS call. Written every successful cycle like AA1: a failed cycle leaves the prior
                # AC1, whose stale lfr just makes the next tick eligible to run (fail-toward-freshness). This
                # write is UNCONDITIONAL on the success path (pre-push audit #11) — never nested under a gate
                # that could permanently suppress it. Windows are built from the SAME concrete-time meeting
                # rows the site shows (Origin in CONCRETE_ORIGINS, non-placeholder Time) — STRUCTURAL, no
                # text/keyword (Standard #3). Non-fatal: a write failure alerts but never aborts the cycle.
                _cad_ac1_state = None
                try:
                    _cad_concrete = final_df[
                        final_df['Origin'].isin(cadence.CONCRETE_ORIGINS)
                        & ~final_df['Time'].astype(str).str.startswith("⏱️ [NO_")
                    ]
                    _cad_windows, _cad_stats = cadence.build_windows(
                        zip(_cad_concrete['Date'].astype(str), _cad_concrete['SortTime'].astype(str)),
                        datetime.now(pytz.timezone("America/New_York")))
                    if worksheet.col_count < 29:
                        worksheet.add_cols(29 - worksheet.col_count)
                    _cad_new_state = cadence.serialize_state(CYCLE_START_UTC, _cad_windows)
                    worksheet.update_acell(cadence.CADENCE_STATE_CELL, _cad_new_state)
                    _cad_ac1_state = _cad_new_state      # AC1 is written: the tick gate below may move forward
                    print(f"⏱️ Cadence state (AC1) written: {_cad_stats['windows']} forward window(s) from "
                          f"{_cad_stats['parsed']} concrete meeting rows "
                          f"({_cad_stats['skipped']} unparseable, {_cad_stats['dropped_past']} past, "
                          f"{_cad_stats['dropped_horizon']} beyond horizon).")
                except Exception as _cad_write_err:
                    push_system_alert(
                        f"Could not write cadence-state cell Sheet1!AC1 after successful cycle: {_cad_write_err}",
                        status="WARN",
                        category="API_FAILURE",
                        severity="WARN",
                        dedup_key="state_cell_ac1_write_fail",
                    )
                # Tick gate, success path (going private A1, Codex #279): only once AC1 holds THIS cycle's start does the
                # calendar's row move forward, from that start, with the windows just written. The bill row is reset to
                # "due" (first moment outside quiet hours): the shared windows may have changed (a meeting found 30
                # minutes out), and only the bill's own gate knows its marker; it rewrites its row on that tick.
                # Outside the AC1 try on purpose: a bug here must not be reported as an AC1 write failure (#105).
                if _cad_ac1_state is not None:
                    try:
                        _tg_now = datetime.now(pytz.utc)
                        cadence.write_tick_gate(
                            sheet, "calendar_worker.yml",
                            cadence.next_due(_cad_ac1_state, _tg_now, cadence.floors_for("calendar", "VA"),
                                             CYCLE_START_UTC), _tg_now, "full cycle succeeded")
                        cadence.write_tick_gate(
                            sheet, "bill_tracker.yml",
                            cadence.next_due(_cad_ac1_state, _tg_now, cadence.floors_for("bill", "VA"), None),
                            _tg_now, "calendar windows refreshed: bill gate re-checks")
                    except _tick_gate_io_errors() as _tg_err:   # audited: categorized + printed; AC1 is already written
                        print(f"⚠️ [API_FAILURE] Tick gate write after the cycle failed ({type(_tg_err).__name__}: "
                              f"{_tg_err}) — Cloudflare dispatches every tick until it is written.")

                # Stage-2 (OBSERVE-ONLY): compute this cycle's input signature from the
                # still-in-scope inputs, LOG whether it matches last cycle's (i.e. whether
                # a recompute COULD have been skipped), and persist it to AB1 for next
                # cycle's comparison. NOTHING skips on a match yet — this validates the
                # detector on real cycles before Stage 2b wires the actual skip. Non-fatal:
                # any error just means no signature this cycle (it'll read as CHANGED next).
                try:
                    _input_signature = _sha(
                        "v=" + WORKER_OUTPUT_LOGIC_VERSION,
                        "sess=" + str(ACTIVE_SESSION),
                        "hist=" + _df_content_hash(df_past),
                        "dock=" + _df_content_hash(df_docket),
                        # Join-then-hash (not *-unpack) so a multi-thousand-element set
                        # doesn't build a huge args tuple — byte-identical to the unpacked
                        # form since _sha 0x1f-separates parts (Gemini #146 r2).
                        "vote=" + (_sha("\x1f".join(sorted(_vote_id_set))) if _vote_id_set else "EMPTY"),
                        # Canonical per-entry hash: sorted (key, value) items, NOT the
                        # dict's str() repr (which is insertion-order-fragile, Gemini #146).
                        "sched=" + _sha("\x1f".join(
                            f"{k}|{sorted((api_schedule_map.get(k) or {}).items())}"
                            for k in sorted(api_schedule_map)
                        )),
                    )
                    _sig_match = bool(_prev_input_signature) and _input_signature == _prev_input_signature
                    print(f"🔁 INPUT SIGNATURE {'MATCH' if _sig_match else 'CHANGED'} "
                          f"(observe-only — would-skip recompute: {'YES' if _sig_match else 'no'}); "
                          f"cur={_input_signature[:12]} prev={(_prev_input_signature or 'none')[:12]} "
                          f"logic={WORKER_OUTPUT_LOGIC_VERSION}")
                    worksheet.update_acell("AB1", _input_signature)
                except Exception as _sig_err:
                    print(f"⚠️ Stage-2 input-signature compute/write failed (observe-only, non-fatal): {_sig_err}")

                # PR-C7.0.4: write THIS cycle's meeting_unsourced as the
                # rolling baseline for next cycle's delta-check. Only on
                # successful overwrite — a tripped/halted cycle leaves Y2
                # at the LAST GOOD value so the next cycle compares
                # against the same baseline (no drift). When PR-C7.1
                # ships and meeting_unsourced drops sharply, Y2 ratchets
                # down automatically, locking in the new floor.
                try:
                    worksheet.update_acell("Y2", str(_meeting_unsourced))
                except Exception as _y2_write_err:
                    push_system_alert(
                        f"Could not write state cell Sheet1!Y2 after successful cycle: {_y2_write_err}",
                        status="WARN",
                        category="API_FAILURE",
                        severity="WARN",
                        dedup_key="state_cell_y2_write_fail",
                    )

                # PR-hardening1b: ratchet the UNCONFIRMED rolling baseline (Y3) — same discipline as
                # Y2. Written ONLY on a successful overwrite, so a halted cycle leaves Y3 at the last
                # good value (no drift). Improvements ratchet it down automatically, locking the new
                # floor; a future spike then alerts against the tightened baseline.
                try:
                    worksheet.update_acell("Y3", str(_unconfirmed))
                except Exception as _y3_write_err:
                    push_system_alert(
                        f"Could not write state cell Sheet1!Y3 after successful cycle: {_y3_write_err}",
                        status="WARN",
                        category="API_FAILURE",
                        severity="WARN",
                        dedup_key="state_cell_y3_write_fail",
                    )

                # PR (auto-rollover): re-assert the sheet-session marker (V1) to the
                # active session — the whole-sheet replace above (replace_tab) blanked ALL cells (incl. V1),
                # so like Y2/Y3 it must be restored each successful cycle. Reaching here
                # means any rollover was already archived AND V1 advanced before the
                # overwrite (failures raised), so the value is unconditionally the active
                # session. A failure here leaves V1 empty -> next cycle re-initialises it
                # (the completed session is already archived, so no re-archive occurs).
                try:
                    worksheet.update_acell(SHEET_SESSION_CELL, ACTIVE_SESSION)
                except Exception as _ss_write_err:
                    push_system_alert(
                        f"Could not restore sheet-session marker Sheet1!{SHEET_SESSION_CELL} "
                        f"after a successful cycle: {_ss_write_err}",
                        status="WARN", category="API_FAILURE", severity="WARN",
                        dedup_key="sheet_session_write_fail",
                    )

                # A-1 (Gemini CRITICAL fold-in): the session-probe cache S2 is ALSO blanked by the whole-sheet replace
                # above. Restore it unconditionally each successful cycle for a FOLLOWED (non-historical)
                # session — reaching the success path means the gate already probe-verified it — else S2 would
                # be empty next cycle and the "probe once" design would re-probe LIS EVERY cycle (a ban risk;
                # pre-push audit #11 side-effect-gating). Historical sessions never set S2 (no probe).
                if not is_historical_authorized(ACTIVE_SESSION):
                    try:
                        worksheet.update_acell(SESSION_PROBE_CELL, f"verified:{ACTIVE_SESSION}")
                    except Exception as _sp_write_err:
                        push_system_alert(
                            f"Could not restore session-probe cache Sheet1!{SESSION_PROBE_CELL} "
                            f"after a successful cycle: {_sp_write_err}",
                            status="WARN", category="API_FAILURE", severity="WARN",
                            dedup_key="session_probe_cell_write_fail",
                        )

                _phase("Sheet1 whole-sheet replace + state-cell writes")
                print("✅ SUCCESS: Regression Test Build is complete.")
        else:
            print("⚠️ Viewport slice resulted in an empty dataframe.")
            sheet_replace.replace_tab(worksheet, [["Date", "Time", "SortTime", "Status", "Committee", "Bill", "Outcome", "AgendaOrder", "Source", "Origin"]])   # ONE request (audit #179)
    else:
        print("⚠️ No data generated for the window.")

if __name__ == "__main__":
    # PR-C7.1f: quiet-hours gate. VA GA does no business overnight, so a
    # SCHEDULED (cron) run in the quiet window is wasted LIS/Sheets API
    # exposure with nothing to scrape. Skip it. Computed in ET at runtime
    # so it stays correct across DST (EDT off-season, EST during session)
    # without a fixed-UTC cron drifting an hour twice a year.
    #
    # IMPORTANT — only `schedule` events are gated. A human clicking
    # "Run Now" (workflow_dispatch) or the ⏩ LegEvent Backfill Burst
    # (which loops `python calendar_worker.py` inside a workflow_dispatch
    # job) ALWAYS run, so cold-start / re-hydration is never blocked by
    # the time of day. GitHub sets GITHUB_EVENT_NAME on every run.
    QUIET_START_HOUR_ET = 23  # 11pm ET — no scheduled runs at/after this
    QUIET_END_HOUR_ET = 6     # 6am ET  — scheduled runs resume at/after this
    # A scheduled tick = GitHub's cron OR Cloudflare's cron dispatch (tick=scheduled) — cadence.is_scheduled_tick.
    if cadence.is_scheduled_tick(os.environ):
        _et_hour = datetime.now(pytz.timezone("America/New_York")).hour
        # Gemini medium (PR #62): handle both a midnight-spanning window
        # (start > end, the normal 23→6 case) AND a within-day window
        # (start < end), so a future reconfigure (e.g. 1am-5am) doesn't
        # invert the logic and mark almost the whole day quiet.
        if QUIET_START_HOUR_ET > QUIET_END_HOUR_ET:
            _in_quiet = (_et_hour >= QUIET_START_HOUR_ET) or (_et_hour < QUIET_END_HOUR_ET)
        else:
            _in_quiet = QUIET_START_HOUR_ET <= _et_hour < QUIET_END_HOUR_ET
        if _in_quiet:
            print(
                f"😴 Quiet hours ({QUIET_START_HOUR_ET}:00–{QUIET_END_HOUR_ET}:00 ET): "
                f"current ET hour={_et_hour}; scheduled run skipped (no GA business "
                f"overnight). Manual dispatch and the Backfill Burst bypass this gate."
            )
            sys.exit(0)
        # LIS-safety guardrail #5: activity-correlated cadence. This worker fires on a fast 15-min cron
        # (calendar_worker.yml) and SELF-THROTTLES here — a full cycle runs only when the legislature is
        # active (now inside a real meeting window), else it skips down to the ~3h baseline (EMPTY tier).
        # The decision reads ONLY the cadence-state cell Sheet1!AC1 (this worker maintains it each
        # successful cycle) → ZERO LIS on a skip. Manual dispatch / Backfill Burst never reach here
        # (not a scheduled tick, gated above with quiet hours). Fails OPEN on ANY error: a
        # cadence bug must never SILENCE the worker — only ever slow it. See docs/knowledge/lis_api_safety.md.
        try:
            _cad_creds = os.environ.get("GCP_CREDENTIALS")
            if not _cad_creds:
                # No creds (local/dev run) — can't read AC1; fail OPEN, run.mirrors bill_tracker (Gemini #198).
                print("⏱️ Cadence gate: GCP_CREDENTIALS unset — cannot read AC1; running this cycle.")
            else:
                _cad_gc = sheets_retry.authorize(Credentials.from_service_account_info(
                    json.loads(_cad_creds),
                    scopes=["https://www.googleapis.com/auth/spreadsheets"]))
                _cad_sheet = _cad_gc.open_by_key(SPREADSHEET_ID)
                _raw_cadence = _cad_sheet.worksheet("Sheet1").acell(cadence.CADENCE_STATE_CELL).value
                # the calendar worker is Virginia's own (its VA logic splits out at the calendar<->product merge)
                _cad_floors = cadence.floors_for("calendar", "VA")
                _cad_now = datetime.now(pytz.utc)
                _run_now, _tier, _why = cadence.decide(
                    _raw_cadence, _cad_now, datetime.now(pytz.timezone("America/New_York")), _cad_floors)
                print(f"⏱️ Cadence gate (guardrail #5): {_why}")
                # Tick gate (going private A1): publish WHEN the next full cycle could run, so Cloudflare's tick
                # starts a GitHub job only then (cadence.next_due asks this same gate). Computed from the LAST
                # SUCCESSFUL cycle's marker, never from this one: if this cycle is due and then fails, the row stays
                # "due" and the next tick retries (Codex #279). The row moves forward only on the success path
                # (after AC1 is written, below). A failed write is reported and harmless: without a fresh row the
                # tick dispatches every 15 minutes, exactly as before.
                try:
                    _cad_last = cadence.parse_state(_raw_cadence)["lfr"]
                    _cad_next = cadence.next_due(_raw_cadence, _cad_now, _cad_floors, _cad_last)
                    cadence.write_tick_gate(_cad_sheet, "calendar_worker.yml", _cad_next, _cad_now, _why)
                    print(f"⏱️ Tick gate: next calendar cycle due {_cad_next:%Y-%m-%d %H:%M} UTC")
                except _tick_gate_io_errors() as _tg_err:   # audited: categorized + printed; the gate decision stands
                    print(f"⚠️ [API_FAILURE] Tick gate write failed ({type(_tg_err).__name__}: {_tg_err}) — "
                          f"Cloudflare dispatches every tick until it is written.")
                if not _run_now:
                    sys.exit(0)
        except SystemExit:
            raise
        except Exception as _cad_gate_err:
            # Fail OPEN (run), but ROUTE the error — not just print (Qodo #198): a recurring gate failure is
            # an operational signal. notify_slack is best-effort here (the cycle proceeds regardless).
            _cad_msg = (f"⚠️ Cadence gate error ({type(_cad_gate_err).__name__}: {_cad_gate_err}) — failing "
                        f"OPEN (running this cycle). Investigate if it persists.")
            print(_cad_msg)
            try:
                notify_slack(_cad_msg)
            except Exception:
                pass
        # LIS-safety guardrail #2: jitter. A fixed cron fires at exactly :00; hitting LIS at
        # the same wall-clock instant every cycle is a needless metronome signature. Delay a
        # SCHEDULED run by a small random amount (manual dispatch / Backfill Burst stay
        # immediate) so our arrival is decorrelated from the tick. Tiny vs the 3h interval and
        # harmless at higher cadence (the concurrency lock still serializes cycles). Configurable
        # via JITTER_MAX_SECONDS; 0 disables. See docs/knowledge/lis_api_safety.md.
        try:
            _jitter_max = max(0, int(os.environ.get("JITTER_MAX_SECONDS", "180")))
        except (ValueError, TypeError):
            _jitter_max = 180  # a malformed env var must never crash the scheduled run (Gemini #155)
        if _jitter_max:
            _jitter = random.randint(0, _jitter_max)
            print(f"🎲 Jitter (guardrail #2): sleeping {_jitter}s (of max {_jitter_max}s) before "
                  f"the scheduled cycle — decorrelate from the cron tick.")
            time.sleep(_jitter)
    # LIS-safety guardrail #4: a runaway request loop aborts the cycle via LisRequestCapExceeded
    # (BaseException → bypasses inner excepts). Surface it loudly (Slack + non-zero exit → GitHub
    # failure email) and stop; Sheet1 keeps last-known-good (we never wrote a partial output).
    try:
        run_calendar_update()
        print(f"📊 LIS session requests this cycle: {lis_request_count['n']} (cap {LIS_REQUEST_CAP}).")
    except LisRequestCapExceeded as _cap_err:
        print(f"🚨 CRITICAL — {_cap_err}")
        try:
            notify_slack(f"🚨 CRITICAL — LIS request cap exceeded: {_cap_err} Cycle aborted; "
                         f"Sheet1 unchanged (last-known-good preserved). Investigate for a runaway loop.")
        except Exception:
            pass
        sys.exit(1)
