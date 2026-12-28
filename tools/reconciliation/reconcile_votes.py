#!/usr/bin/env python3
"""Reconciliation tripwire (Standard #2) — diff our calendar output against an
INDEPENDENT LIS source the pipeline never touches: the official committee
MinutesBook. The continuous answer to "who's to say that's all the bugs" — it
catches UNKNOWN output drift in production, not just bugs we can enumerate.

WHAT IT RECONCILES (and what it deliberately does NOT):
The official minutes reliably record that a committee MET on a date and ACTED on
a bill, but their structured `VoteTally` field is frequently EMPTY (the tally
lives in the LegislationEvent — our own source — so a vote-to-minutes diff is
both unreliable AND partly circular; measured 2026-06-07). So the tripwire
verifies the durable, independent signal — **every committee report we publish
corresponds to a real official meeting of that committee that acted on that
bill** — which catches mis-attribution, fabricated meetings, and gross date
errors. Per row:
  MATCH_SAMEDAY    bill in that committee's official minutes on the same date
  MATCH_NEARBY     bill in that committee's minutes within ±DATE_TOL days (date drift — informational)
  MISATTRIB        committee HAS minutes near the date but the bill is ABSENT (DRIFT — alert)
  NO_BOOK          no official book for that committee near the date (coverage gap: thin House minutes / subcommittee / unpublished — NOT our error)

DRIFT = MISATTRIB / (committee meetings we could check). Exit non-zero if it
exceeds --max-drift. Designed to run one-shot AND on a schedule (manual until
proven). Usage: python3 tools/reconciliation/reconcile_votes.py [--max-drift 0.5] [--limit N]
The session is Sheet1's own (Sheet1!V1); there is nothing to pin.
"""
import sys, io, csv, re, json, time, argparse, urllib.request, os
import http.client
from collections import Counter
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from lis_authorization import (assert_lis_authorized,  # LIS API 2025/2026-only gate (ban-safe)
    LIS_API_KEY as API_KEY, LIS_PUBLIC_API_KEY as PUB_KEY)  # S-1: single env-first key source (no literal here)
from tools.verification.evidence import judge, PASS as EV_PASS, INSUFFICIENT as EV_INSUFFICIENT  # audit #172

# Mis-attribution drift measured on a healthy run: 11 of 3,320 checkable reports (0.33%, 2026 session). Used only
# to derive how many checkable reports it takes to judge drift at all (evidence.min_sample); never a threshold.
HEALTHY_DRIFT_RATE = 0.0033

SHEET = "1PQDtaTTUeYv781bx4_ZiehcvbEmUt8t7jFmZYJoJGKM"
# The session Sheet1 holds: the calendar worker writes its session code to Sheet1!V1 (calendar_worker.SHEET_SESSION_CELL,
# kept equal by test_reconcile_votes.py) only after its own LIS probe gate passed for that session. The check reads the
# same cell, so it always compares Sheet1's rows with THAT session's minutes (open_anti_patterns #20: it was pinned to
# 20261 and would have read every 2027 report as mis-attributed).
SESSION_CELL = "V1"
MIN_EXPECTED_BOOKS = 50   # a real session publishes hundreds of minutes books


def _col_index(cell):
    """'V1' -> 21 (A=0). Letters only; the row is always 1 here."""
    n = 0
    for ch in re.match(r"[A-Z]+", cell).group(0):
        n = n * 26 + (ord(ch) - 64)
    return n - 1


def sheet_session(header):
    """Sheet1's session code from its header row, or None when the marker is absent or not a 5-digit LIS code (never
    a guess: a wrong session would compare every row with another session's minutes)."""
    i = _col_index(SESSION_CELL)
    v = (header[i] if i < len(header) else "").strip()
    return v if re.fullmatch(r"\d{5}", v) else None


def choose_session(marker, requested):
    """(session, why-not). The sheet's own session, or None with the reason the run cannot judge."""
    if marker is None:
        return None, f"Sheet1!{SESSION_CELL} holds no session code, so which session's minutes to compare is unknown"
    if requested and requested != marker:
        return None, f"--session {requested} was asked for, but Sheet1 holds {marker}: comparing them would misread every row"
    return marker, ""


def books_floor_broken(nbooks, meetings):
    """True when the minutes index is too thin to be real. Zero books while we publish reports is always broken. Below
    MIN_EXPECTED_BOOKS is broken only once our own rows name at least twice that many distinct committee meetings: early
    in a session LIS has published few books and that is not a source change (thin House minutes still leave hundreds
    by the end of a session)."""
    if meetings and not nbooks:
        return True
    return nbooks < MIN_EXPECTED_BOOKS and meetings >= 2 * MIN_EXPECTED_BOOKS

def _get(url, headers=None, timeout=60, retries=3):
    for a in range(retries):
        try:
            req = urllib.request.Request(url, headers=headers or {})
            return urllib.request.urlopen(req, timeout=timeout).read()
        except Exception as e:
            if a == retries - 1:
                raise
            time.sleep(2 ** a)

def committee_core(name):
    s = re.sub(r'\s+', ' ', str(name or '')).lower()
    s = re.sub(r'\b(senate|house|committee|the)\b', '', s)
    s = s.split(' - ')[0].split('subcommittee')[0].split('-')[0]
    return re.sub(r'[^a-z]', '', s)

def _norm(s):
    # Normalize BOTH sides identically before substring-matching: lowercase,
    # drop every non-alphanumeric. "13-Y 0-N 1-A" -> "13y0n1a"; "SJ 209" ->
    # "sj209". (The first cut normalized only the vote and compared against the
    # raw blob — a self-inflicted 100%-"drift" false positive; a tripwire must be
    # validated against known-good data before its signal is trusted.)
    return re.sub(r'[^a-z0-9]', '', str(s).lower())  # "(13-Y 0-N 1-A)" -> "13y0n1a"

# ── days-clean ledger (W1.4) ────────────────────────────────────────────────────────────────────────────
# One of the three authorised WRITERS of the incident ledger. FAIL-OPEN by construction: this guard must fail
# on DATA, never on bookkeeping, so an unavailable ledger can never change its verdict.
_LEDGER_DETECTOR = "reconcile_votes"


_LEDGER_ERRORS: list = []   # ledger calls that raised in THIS module's wrapper (counted, see _finish)


def _ledger_api():
    """Import the ledger REGARDLESS of how this guard was invoked.

    The workflows run `python3 tools/<dir>/<guard>.py`, which puts that subdirectory on `sys.path` — NOT the
    repo root — so a bare `from tools.incident_log.log import …` raises ModuleNotFoundError. The fail-open
    handlers below would have swallowed it and the ledger would have been silently non-functional forever:
    every guard reporting success at recording nothing. Verified by probe, not assumed; regression-tested in
    test_incident_log_wiring.py.
    """
    import os
    import sys
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    if root not in sys.path:
        sys.path.insert(0, root)
    from tools.incident_log.log import close_incident, record_incident
    return record_incident, close_incident


def _ledger(cls, summary):
    """Open an incident. Deduped inside the ledger: a multi-cycle outage stays ONE incident (W1.2)."""
    try:
        record_incident, _ = _ledger_api()
        record_incident(cls, summary, _LEDGER_DETECTOR)
    except Exception as e:
        print(f"⚠️ [reconcile_votes] could not record the incident (non-fatal): {e}")
        _LEDGER_ERRORS.append(f"record: {e}")


def _ledger_close(cls):
    """Close this guard's own open incident — the recovery signal."""
    try:
        _, close_incident = _ledger_api()
        close_incident(cls, _LEDGER_DETECTOR)
    except Exception as e:
        print(f"⚠️ [reconcile_votes] could not close the incident (non-fatal): {e}")
        _LEDGER_ERRORS.append(f"close: {e}")


def ended_unrepaired(summary, session):
    """The note that ends an incident whose session is over, or "" when it is this session's (or names none: the older form).

    Sheet1 keeps a finished session, and this check re-reads the same rows every week, until the next session holds a bill. So
    an incident still open when the session changes is a real mismatch nobody repaired, and those rows have left the site. No
    later run can judge it: this check reads one session's minutes, and LIS sessions outside our approved list are off limits
    once they are over (lis_authorization.py). It must neither stay open for ever nor be closed as "recovered" by the NEXT
    session's pass (open_anti_patterns #24), so it ends here and says how."""
    m = re.match(r"session (\d{5}): ", summary or "")
    if not m or m[1] == session:
        return ""
    return f"NOT repaired: session {m[1]} ended with it; its rows are kept in the archive tab Session_{m[1]}"


def _end_last_session(session):
    try:
        _ledger_api()
        from tools.incident_log.log import close_incident, open_summary
        note = ended_unrepaired(open_summary("accuracy", _LEDGER_DETECTOR), session)
        if note:
            print(f"::warning::[DATA_ANOMALY] vote mismatch {note}")
            close_incident("accuracy", _LEDGER_DETECTOR, note=note)
    except Exception as e:
        print(f"⚠️ [reconcile_votes] could not end last session's incident (non-fatal): {e}")
        _LEDGER_ERRORS.append(f"end last session: {e}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-drift", type=float, default=1.0)
    ap.add_argument("--limit", type=int, default=0, help="0 = all committee-report rows")
    ap.add_argument("--session", default="", help="optional; must equal Sheet1's own session (the default)")
    args = ap.parse_args()

    # 0) our output FIRST (Sheet1, public gviz): which session it holds, and whether it has anything to check. No LIS
    # request is made when there is nothing to check (off-season, or a new session before any committee votes).
    rows = list(csv.reader(io.StringIO(_get(f"https://docs.google.com/spreadsheets/d/{SHEET}/gviz/tq?tqx=out:csv&sheet=Sheet1", timeout=120).decode())))
    if not rows:
        print("🚨 Sheet1 came back empty — cannot reconcile; NOT reporting PASS.")
        return 2
    marker = sheet_session(rows[0])
    session, why_not = choose_session(marker, args.session.strip())
    if marker is None:
        print(f"🚨 {why_not}. NOT reporting PASS.")
        return 2
    if session is None:
        print(f"  NOT JUDGED — {why_not}. Ledger left unchanged.")
        return 0
    args.session = session
    print(f"Sheet1 holds session {session} (Sheet1!{SESSION_CELL}, written by the calendar worker after its LIS probe).")
    _end_last_session(session)
    ci = {c: i for i, c in enumerate(rows[0])}
    g = lambda r, c: (r[ci[c]] if c in ci and ci[c] < len(r) else "")
    targets = []
    for r in rows[1:]:
        cm = g(r, "Committee").lower(); o = g(r, "Outcome")
        if (cm.startswith("senate ") or cm.startswith("house ")) and "reported from" in o.lower() and re.search(r'\(\d+-Y', o):
            cc = "S" if cm.startswith("senate") else "H"
            vote = re.search(r'\((\d+-Y[^)]*)\)', o).group(1)
            targets.append((cc, committee_core(g(r, "Committee")), g(r, "Date"), g(r, "Bill"), vote))
    if args.limit:
        targets = targets[:args.limit]
    print(f"  {len(targets)} Sheet1 committee-report rows with a recorded vote\n")
    if not targets:
        print("  NOT JUDGED — no committee report with a recorded vote to check; no LIS request made. Ledger left unchanged.")
        return 0
    meetings = len({(cc, core, date) for cc, core, date, _, _ in targets})

    # The session is the one the live calendar worker follows (A-1: authorized for the active session it probed).
    assert_lis_authorized(session, active_session=marker)  # ban-safe: refuse to reconcile against an unauthorized session
    H = {"WebAPIKey": API_KEY, "Accept": "application/json"}
    HP = {"WebAPIKey": PUB_KEY, "Accept": "*/*"}

    # 1) independent index: official minutes books (chamber, committee-core) ->
    # {date: bookId}. We match a Sheet1 row to a book within ±DATE_TOL days, so
    # the known HISTORY-vs-LegEvent date drift (a row dated 1-2 days off the
    # actual meeting) does NOT masquerade as vote drift. The tripwire's job is to
    # catch a WRONG VOTE, not a slightly-off DATE (tracked separately).
    from datetime import datetime as _dt, timedelta as _td
    DATE_TOL = 2
    # EXTERNAL-SOURCE DEPENDENCY (Gemini review): this tripwire relies on the LIS
    # MinutesBook JSON API (NOT HTML/PDF scraping — more stable, but still external
    # and versionable). It is the SECOND, independent source; if it FAILS or returns
    # suspiciously FEW books, we must NOT silently report PASS — an empty/broken
    # independent source verifies nothing (0 drift would be a false PASS, the same
    # "homework-grading" trap). Raise a distinct EXTERNAL SOURCE CHANGE failure
    # (exit 2) so it is never confused with a real drift breach (exit 1).
    print("Fetching official MinutesBook index (independent source)…")
    book_idx = {}
    nbooks = 0
    try:
        for cc in ("S", "H"):
            j = json.loads(_get(f"https://lis.virginia.gov/MinutesBook/api/getpublishedminutesbooklistasync?sessionCode={args.session}&chamberCode={cc}", H).decode())
            for m in j.get("Minutes") or []:
                if m.get("CommitteeName") and m.get("MinutesDate"):
                    book_idx.setdefault((cc, committee_core(m["CommitteeName"])), {})[m["MinutesDate"][:10]] = m["MinutesBookID"]
                    nbooks += 1
    except Exception as e:
        print(f"🚨 EXTERNAL SOURCE CHANGE — MinutesBook API fetch/parse failed ({type(e).__name__}: {e}). "
              f"Cannot reconcile against the independent source; NOT reporting PASS.")
        return 2
    print(f"  {nbooks} official committee-meeting books; our rows name {meetings} committee meetings")
    if books_floor_broken(nbooks, meetings):
        print(f"🚨 EXTERNAL SOURCE CHANGE — only {nbooks} minutes books for {meetings} meetings we report; the "
              f"MinutesBook API likely changed shape or returned empty. An empty independent source "
              f"can't verify drift — NOT reporting PASS (this is NOT '0 drift').")
        return 2

    def books_near(cc, core, date):
        """(abs_offset, bookId) for this committee within ±DATE_TOL days, nearest first."""
        out = []
        try:
            d0 = _dt.strptime(date, "%Y-%m-%d")
        except Exception:
            return out
        bydate = book_idx.get((cc, core), {})
        for off in range(-DATE_TOL, DATE_TOL + 1):
            bid = bydate.get((d0 + _td(days=off)).strftime("%Y-%m-%d"))
            if bid:
                out.append((abs(off), bid))
        return sorted(out)

    # 3) reconcile (cache book content per bookId)
    cache = {}
    cats = Counter(); drift_examples = []
    for i, (cc, core, date, bill, vote) in enumerate(targets):
        near = books_near(cc, core, date)
        if not near:
            cats["NO_BOOK"] += 1; continue
        nbill = _norm(bill)
        hit_off = None
        for off, bid in near:
            if bid not in cache:
                try:
                    cache[bid] = _norm(_get(f"https://lis.virginia.gov/MinutesBook/api/getminutesbookasync?minutesBookId={bid}&sessionCode={args.session}", HP).decode())
                except (OSError, http.client.HTTPException, UnicodeDecodeError, ValueError) as e:
                    # Network / HTTP / decode failures only; our own bugs raise (Gemini #304). A book we could not READ is not a book that lacks the bill. It used to cache "" and fall
                    # through to MISATTRIB, so a fetch outage read as mis-attribution drift (audit #172).
                    cache[bid] = None
                    print(f"  ⚠️ minutes book {bid} unreadable ({type(e).__name__}) — rows needing it are UNCHECKED")
            if cache[bid] is None:
                continue
            if nbill in cache[bid]:
                hit_off = off; break
        # ANY unreadable book leaves the row unchecked: the bill may be in the one we could not read (Gemini #304).
        if hit_off is None and any(cache.get(bid) is None for _, bid in near):
            cats["UNREADABLE_BOOK"] += 1; continue
        if hit_off == 0:
            cats["MATCH_SAMEDAY"] += 1
        elif hit_off is not None:
            cats["MATCH_NEARBY"] += 1  # found within ±DATE_TOL — date-placement drift, informational
        else:
            # committee HAS minutes near the date but the bill is absent -> our
            # report may be mis-attributed to the wrong committee. True drift.
            cats["MISATTRIB"] += 1
            if len(drift_examples) < 25: drift_examples.append((bill, date, core))
        if (i + 1) % 500 == 0:
            print(f"  …{i+1}/{len(targets)}")

    checkable = cats["MATCH_SAMEDAY"] + cats["MATCH_NEARBY"] + cats["MISATTRIB"]  # committee had minutes to check against
    drift = cats["MISATTRIB"]
    # Three-state verdict, never `drift / checkable if checkable else 0.0`: with nothing checkable that read as 0%
    # drift, a PASS that CLOSED a real accuracy incident on a day nothing was verified (audit #172).
    verdict = judge(drift, checkable, limit=args.max_drift / 100.0, healthy_rate=HEALTHY_DRIFT_RATE,
                    higher_is_better=False)
    print("\n=== RECONCILIATION RESULT (Sheet1 committee reports vs independent official minutes) ===")
    for k in ("MATCH_SAMEDAY", "MATCH_NEARBY", "MISATTRIB", "NO_BOOK", "UNREADABLE_BOOK"):
        print(f"  {k:14s} {cats.get(k, 0)}")
    print(f"\n  checkable (committee had minutes near the date): {checkable}")
    print(f"  date-drift (found ±{DATE_TOL}d, not same-day):       {cats.get('MATCH_NEARBY',0)} (informational)")
    print(f"  coverage gap (no book near date):                {cats.get('NO_BOOK',0)} (thin House minutes / subcommittee / unpublished)")
    print(f"  unchecked (minutes book unreadable):             {cats.get('UNREADABLE_BOOK',0)}")
    print(f"  DRIFT (mis-attribution): {verdict.describe()}   threshold {args.max_drift:.2f}%")
    if drift_examples:
        print("\n  mis-attribution examples (bill, our-date, our-committee-core):")
        for bill, date, core in drift_examples:
            print(f"    {bill:8s} {date:11s} {core}")
    if verdict.verdict == EV_INSUFFICIENT:
        # Not judged: neither a pass (that would bank a day we could not check) nor a failure (nothing shows
        # drift). The ledger is left exactly as it was -- an open incident stays open until a run that CAN judge.
        print(f"\n  NOT JUDGED — {checkable} checkable report(s); judging drift needs {verdict.needed}+. "
              f"Ledger left unchanged.")
        return 0
    ok = verdict.verdict == EV_PASS
    print(f"\n  {'PASS' if ok else 'FAIL — DRIFT EXCEEDS THRESHOLD'}")
    # Mis-attribution means a WRONG committee reached the product, so this is an `accuracy` incident, not a
    # parity gap. MinutesBook is an INDEPENDENT LIS surface, which is what makes this tier-2 verification
    # rather than the circular re-read of our own feed (docs/architecture/incident_counter.md §3b).
    if ok:
        _ledger_close("accuracy")
    else:
        _ledger("accuracy", f"session {session}: vote mis-attribution drift {verdict.describe()} exceeds {args.max_drift:.2f}% "
                            f"vs the MinutesBook oracle ({drift} row(s))")
    return 0 if ok else 1

def _finish(rc, who):
    """Exit code with the ledger's counted write failures folded in (open_anti_patterns #16)."""
    try:
        _ledger_api()   # puts the repo root on sys.path (this file runs as a script) and imports the ledger
        from tools.incident_log.log import exit_code
    except Exception as e:   # the ledger module itself will not import: report it, and the run is red
        for x in _LEDGER_ERRORS + [f"cannot import the incident log: {e}"]:
            print(f"::error::[{who}] incident ledger write FAILED — {x}")
        return rc or 1
    return exit_code(rc, who, _LEDGER_ERRORS)


if __name__ == "__main__":
    sys.exit(_finish(main(), "reconcile_votes"))
