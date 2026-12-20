#!/usr/bin/env python3
"""Goldens for feed_liveness (source register open loop, audit #181). Offline. The stamps are LIS's real Last-Modified
values for lisfiles/20271/, read 2026-12-20 15:20 UTC: six siblings rewritten within 1 s of midnight, HISTORY.CSV
frozen since 2026-07-30, DOCKET.CSV not yet published (404 before the session's first docket)."""
import ast
import datetime
import os
import sys

import feed_liveness as L

FAILURES = []


def check(label, got, want):
    ok = got == want
    print(f"  {'✓' if ok else '✗'} {label}")
    if not ok:
        print(f"      got: {got!r}  want: {want!r}")
        FAILURES.append(label)


P = L.parse_http_date
NOW = datetime.datetime(2026, 12, 20, 15, 20, tzinfo=datetime.timezone.utc)
LIS_20271 = {
    "BILLS.CSV": P("Sun, 20 Dec 2026 00:00:01 GMT"),
    "Sponsors.csv": P("Sun, 20 Dec 2026 00:00:00 GMT"),
    "Summaries.csv": P("Sun, 20 Dec 2026 00:00:00 GMT"),
    "HISTORY.CSV": P("Thu, 30 Jul 2026 01:00:01 GMT"),
    "DOCKET.CSV": None,
}

print("parse_http_date")
check("RFC 1123 -> aware UTC", P("Sun, 20 Dec 2026 00:00:01 GMT"),
      datetime.datetime(2026, 12, 20, 0, 0, 1, tzinfo=datetime.timezone.utc))
check("absent -> None (never a made-up time)", P(None), None)
check("garbage -> None", P("yesterday-ish"), None)

print("the real 2026-12-20 LIS state: HISTORY.CSV frozen, the rest moving")
j = L.judge(LIS_20271, NOW)
check("fails", j["verdict"], "fail")
check("names HISTORY.CSV and only it, with its lag", j["stale"], {"HISTORY.CSV": 143.0})
check("DOCKET.CSV is absent, not fresh", (j["absent"], j["files"]), (["DOCKET.CSV"], 4))
check("the moving files regenerate together", j["together"], True)
check("the reason says how far behind", "HISTORY.CSV is 143.0 days behind the newest file" in j["why"], True)
pl = L.payload(j)
check("payload: 1 of 4 stale", (pl["feeds_stale"], pl["feeds_stale_of"]), (1, 4))

print("healthy: every file from last night's run")
healthy = {k: v for k, v in LIS_20271.items() if k != "HISTORY.CSV"}
healthy["HISTORY.CSV"] = P("Sun, 20 Dec 2026 00:00:02 GMT")
j = L.judge(healthy, NOW)
check("passes", (j["verdict"], j["stale"]), ("pass", {}))
check("payload: 0 stale (a reading, not unknown)", L.payload(j)["feeds_stale"], 0)

print("one missed night is tolerated; two are not")
one = dict(healthy, **{"HISTORY.CSV": P("Sat, 19 Dec 2026 00:00:02 GMT")})
check("a file one night behind passes (its siblings still agree)", L.judge(one, NOW)["verdict"], "pass")
two = dict(healthy, **{"HISTORY.CSV": P("Thu, 17 Dec 2026 23:00:00 GMT")})
check("a file over two days behind fails", list(L.judge(two, NOW)["stale"]), ["HISTORY.CSV"])

print("the whole publisher stops (every sibling agrees, so only the clock can tell)")
later = NOW + datetime.timedelta(days=3)
j = L.judge(healthy, later)
check("every file stale", sorted(j["stale"]), ["BILLS.CSV", "HISTORY.CSV", "Sponsors.csv", "Summaries.csv"])
check("the reason names the age", "the newest file is 3.6 days old" in j["why"], True)

print("the siblings rule's own assumption is checked")
apart = dict(healthy, **{"Sponsors.csv": P("Sun, 20 Dec 2026 06:00:00 GMT")})
j = L.judge(apart, NOW)
check("files 6 h apart -> unknown, not pass", (j["verdict"], j["together"]), ("unknown", False))
check("and says the rule needs review", "needs review" in j["why"], True)

print("nothing readable")
j = L.judge({"BILLS.CSV": None, "HISTORY.CSV": None}, NOW)
check("unknown, never pass", j["verdict"], "unknown")
check("payload reads UNKNOWN (None), never 0", L.payload(j)["feeds_stale"], None)

print("a single self-stamped source (PA export, CA daily zip) is judged by the clock")
check("PA export stamped this morning passes",
      L.judge({"export": datetime.datetime(2026, 12, 20, 14, 30, tzinfo=datetime.timezone.utc)}, NOW)["verdict"], "pass")
et = datetime.timezone(datetime.timedelta(hours=-5))
check("a stamp in Eastern time is reported in UTC (PA's exportDate 9:30 ET = 14:30Z)",
      L.judge({"export": datetime.datetime(2026, 12, 20, 9, 30, tzinfo=et)}, NOW)["newest_utc"], "2026-12-20T14:30:00Z")
check("a CA daily zip 3 days old fails",
      L.judge({"zip": NOW - datetime.timedelta(days=3)}, NOW)["verdict"], "fail")

print("every LIS file the VA bill job fetches is judged (bill_tracker.LIS_FILES vs its _blob_url calls)")
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "bill_tracker.py")).read()
fetched = {n.args[1].value for n in ast.walk(ast.parse(src))
           if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "_blob_url"
           and len(n.args) == 2 and isinstance(n.args[1], ast.Constant)}
listed = set()
for n in ast.walk(ast.parse(src)):
    if isinstance(n, ast.Assign) and any(getattr(t, "id", "") == "LIS_FILES" for t in n.targets):
        listed = {e.value for e in n.value.elts}
check("the job fetches at least the measured five", len(fetched) >= 5, True)
check("LIS_FILES == the files fetched by name", listed, fetched)

print("VOTE.CSV nightly stamp — independent of vote count and HISTORY availability")
check("fresh empty-session header is not stale", L.vote_stamp("Sun, 20 Dec 2026 00:00:00 GMT", NOW)["verdict"], "pass")
check("frozen vote file fails", L.vote_stamp("Wed, 16 Dec 2026 00:00:00 GMT", NOW)["verdict"], "fail")
check("missing stamp is unknown", L.vote_stamp(None, NOW),
      {"verdict": "unknown", "age_min": -1, "why": "no readable VOTE.CSV Last-Modified this run"})
check("future stamp is unknown", L.vote_stamp("Mon, 21 Dec 2026 00:00:00 GMT", NOW)["age_min"], -1)
check("exactly two days tolerated", L.vote_stamp("Fri, 18 Dec 2026 15:20:00 GMT", NOW)["verdict"], "pass")
worker = ast.parse(open(os.path.join(os.path.dirname(__file__), "calendar_worker.py")).read())
run = next(n for n in worker.body if isinstance(n, ast.FunctionDef) and n.name == "run_calendar_update")
# This request must be in a top-level try of the cycle, outside the nonempty-HISTORY branch.
tries = [n for n in run.body if isinstance(n, ast.Try)]
check("VOTE fetch is not gated by nonempty HISTORY",
      any(any(isinstance(n, ast.Assign) and any(getattr(t, "id", "") == "_vote_url" for t in n.targets)
              for n in ast.walk(t)) for t in tries), True)

if FAILURES:
    print(f"\nFAILED {len(FAILURES)}: {FAILURES}")
    sys.exit(1)
print("\nALL PASS")
