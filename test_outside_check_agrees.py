#!/usr/bin/env python3
"""Each state's REAL bill job and its OUTSIDE CHECK read the same source file here, and must agree on every bill.

WHY. The check compares our published list with the state's own file each day. When the job starts writing a value another way
(on 2026-12-29 it began turning web codes in Pennsylvania's titles into characters) and the check is not taught the same, the
check calls right rows wrong and rings on people who can do nothing about it. Each had its own passing tests; nothing ran both.
So any change to how a title, sponsor, action or date is written fails here until the check knows it too.

The other way round is covered by planting one wrong value of each kind: the check must name exactly that bill.

Run: python3 test_outside_check_agrees.py      (no network: Pennsylvania's whole 2025-26 file, California's committed sample,
                                               one New York bill in the shape its source answers with)
"""
import contextlib
import datetime
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bill_rows  # noqa: E402
import ca_bill_tracker  # noqa: E402
import ny_bill_tracker  # noqa: E402
import pa_bill_tracker  # noqa: E402
import states.ca_fetch  # noqa: E402
import states.pa_fetch  # noqa: E402
from tools.verification import state_checks as S  # noqa: E402

import test_ny_bill_tracker as NY_T  # noqa: E402
import test_pa_intake as PA_T  # noqa: E402

FAILS = 0


def check(name, ok, detail=""):
    global FAILS
    print(("PASS " if ok else "FAIL ") + name + (f" — {detail}" if detail and not ok else ""))
    FAILS += 0 if ok else 1


class CASample:
    """California's committed sample of its daily export, by address. No network."""
    requests_made = 0
    folder = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools", "historical_cache", "ca", "sample")

    def get(self, url):
        if url == ca_bill_tracker.CA.urls["index"]:
            return b'<tr><td><a href="pubinfo_daily_Wed.zip">pubinfo_daily_Wed.zip</a></td><td align="right">2026-11-18 04:23  </td></tr>\n'
        with open(os.path.join(self.folder, "pubinfo_load.zip"), "rb") as f:
            return f.read()

    def path(self, _url): return os.path.join(self.folder, "pubinfo_sample.zip")

    def published_utc(self, _url): return "2026-11-18T12:23:47Z"


def check_reads(module, name, stand_in, load, *args):
    """The outside check's own reading of the source, with the downloader swapped for the committed file."""
    was = getattr(module, name)
    setattr(module, name, stand_in)
    try:
        return load(*args)[0]
    finally:
        setattr(module, name, was)


def agree(state, rows, src, least):
    """rows: the list as the job writes it to the sheet. src: the same source as the outside check reads it."""
    status_is_action = S.STATES[state]["status_is_action"]
    now = datetime.datetime(2030, 1, 1, tzinfo=datetime.timezone.utc)     # after every bill's own stamp: nothing counts as "pending"

    def problems(table):
        _, pub, dups = S.read_published(table)
        r = S.compare(src, now, pub, now, status_is_action)
        return r["accuracy"] + r["completeness"], r["accuracy_pending"] + r["completeness_pending"], len(pub), dups

    bad, pending, n, dups = problems(rows)
    check(f"{state}: the job's {n:,} bills and the outside check agree on all of them", not bad and not dups and not pending and n >= least,
          f"{len(bad)} differ, {pending} set aside, {len(dups)} twice, of {n}: {S._examples(bad)}")
    # PLANTED: one wrong value of each kind in one bill, and one bill left out
    at = next(i for i, r in enumerate(rows) if i and len(json.loads(r[S.COL["history"]] or "[]")) > 1)
    bill = rows[at][S.COL["bill"]]
    acts = json.loads(rows[at][S.COL["history"]])
    for col, value, kind in (("title", rows[at][S.COL["title"]] + " x", "title differs"), ("patron", "Nobody", "chief sponsor differs"),
                             ("history", json.dumps(acts[1:]), "source action missing from history"),
                             ("history", json.dumps([dict(acts[0], date="1999-01-01")] + acts[1:]), "history line not in the source")):
        planted = [list(r) for r in rows]
        planted[at][S.COL[col]] = value
        got, _, _, _ = problems(planted)
        check(f"{state}: PLANTED, a wrong {col} is named: {kind}", (bill, kind) in got and {b for b, _ in got} == {bill}, str(got[:4]))
    got, _, _, _ = problems(rows[:at] + rows[at + 1:])
    check(f"{state}: PLANTED, a bill left out is named", got == [(bill, "bill missing")], str(got[:4]))


quiet = io.StringIO()
with contextlib.redirect_stdout(quiet):             # the jobs' own progress lines
    # Pennsylvania: the whole session file, the job's own reading and row writer
    fetcher = PA_T.SampleFetcher()
    records, _, _, _ = pa_bill_tracker.pa_adapter.run_intake_full(fetcher, None, datetime.date(2026, 12, 29), "2026-12-29T18:00:00Z", {})
    pa_rows = bill_rows.bill_tracker_rows(records, status_label=pa_bill_tracker.STATUS_HEADER, pipeline=True, links=True)
    pa_src = check_reads(states.pa_fetch, "PoliteFetcher", lambda *_a, **_k: PA_T.SampleFetcher(), S.load_pa)
    # California: the committed sample of its daily export
    ca_records, _ = ca_bill_tracker.build(CASample(), now=datetime.datetime(2026, 11, 19, 6, 41, tzinfo=datetime.timezone.utc))[:2]
    ca_rows = bill_rows.bill_tracker_rows(ca_records, status_label=ca_bill_tracker.STATUS_HEADER, pipeline=True)
    ca_src = check_reads(states.ca_fetch, "BulkFetcher", lambda *_a, **_k: CASample(), S.load_ca)

    class NYPages:
        def __init__(self, *_a, **_k): pass

        def iter_bills(self, *_a, **_k): return iter([NY_T._sample_bill()])

    ny_rows = ny_bill_tracker._sheet_rows([ny_bill_tracker.bill_to_record(NY_T._sample_bill(), "2026-12-29T18:00:00Z")[0]])
    ny_src = check_reads(ny_bill_tracker, "NYOpenLegClient", NYPages, S.load_ny, 2025)

check("the sample still holds titles written with web codes, the case that got through",
      any("&#" in (b.findtext("shortTitle") or "") for b in PA_T.A.read_export(PA_T.SampleFetcher().get(
          PA_T.PA.urls["bill_history"].format(session="2025_0"))).iter("bill")))
agree("PA", pa_rows, pa_src, 5000)
agree("CA", ca_rows, ca_src, 200)
agree("NY", ny_rows, ny_src, 1)
check("every state with an outside check is covered here", set(S.STATES) == {"PA", "CA", "NY"},
      f"add the new one: {sorted(S.STATES)}")
print("ALL PASS" if not FAILS else f"{FAILS} FAILED")
sys.exit(1 if FAILS else 0)
