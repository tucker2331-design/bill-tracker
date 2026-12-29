"""Goldens for tools/verification/state_checks.py — the pure comparison, stability and row logic, network-free.

The real-data proof is separate and recorded in docs/testing/state_outside_checks.md: run against each adapter's own
output on the same source version, PA (5,290 bills) and CA (147 bills) both compared clean, 0 problems either way.
Run: python3 test_state_checks.py
"""
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools", "verification"))
import state_checks as S  # noqa: E402

_checks = 0


def ok(cond, msg):
    global _checks
    _checks += 1
    if not cond:
        raise AssertionError(msg)


UTC = dt.timezone.utc
T0 = dt.datetime(2026, 12, 15, 12, 0, tzinfo=UTC)


def src_bill(title="An Act", patron="SMITH", actions=(("2026-12-01", "Referred to X"),), updated=None):
    return {"title": title, "patrons": {patron}, "actions": list(actions), "updated": updated}


def pub_bill(title="An Act", patron="SMITH", history=(("2026-12-01", "Referred to X"),), status=None, last=None):
    h = [{"action": a, "date": d} for d, a in history]
    st = status if status is not None else (h[-1]["action"] if h else "")
    la = last if last is not None else (h[-1]["date"] if h else "")
    return {"title": title, "status": st, "patron": patron, "last_action": la, "history": h}


def kinds(probs):
    return sorted(k for _, k in probs)


# ── clean ──
r = S.compare({"HB1": src_bill()}, T0, {"HB1": pub_bill()}, T0, True)
ok(r["accuracy"] == [] and r["completeness"] == [], "identical source and sheet are clean")
ok(not r["source_newer"], "same as-of: the source is not newer")

# whitespace never counts (sources wrap lines; jobs strip or collapse)
r = S.compare({"HB1": src_bill(title="An  Act")}, T0, {"HB1": pub_bill(title=" An Act ")}, T0, True)
ok(r["accuracy"] == [], "whitespace-only title difference is not a problem")

# ── accuracy: each kind ──
r = S.compare({}, T0, {"HB9": pub_bill()}, T0, True)
ok(kinds(r["accuracy"]) == ["not in the source"], "a published bill the source does not list")
r = S.compare({"HB1": src_bill()}, T0, {"HB1": pub_bill(title="Wrong")}, T0, True)
ok(kinds(r["accuracy"]) == ["title differs"], "title")
r = S.compare({"HB1": src_bill()}, T0, {"HB1": pub_bill(patron="JONES")}, T0, True)
ok(kinds(r["accuracy"]) == ["chief sponsor differs"], "sponsor")
r = S.compare({"HB1": src_bill()}, T0, {"HB1": pub_bill(history=(("2026-12-01", "Referred to X"),
                                                                 ("2026-12-02", "Invented")))}, T0, True)
ok("history line not in the source" in kinds(r["accuracy"]), "an invented history line")
ok("latest action not in the source" in kinds(r["accuracy"]), "the invented line is also the status")
r = S.compare({"HB1": src_bill()}, T0, {"HB1": pub_bill(status="Signed", last="2026-12-01")}, T0, True)
ok(kinds(r["accuracy"]) == ["latest action not in the source"], "status words not among the actions")
r = S.compare({"HB1": src_bill()}, T0, {"HB1": pub_bill(status="Signed", last="2026-12-01")}, T0, False)
ok(r["accuracy"] == [], "status is not compared where it is not an action (NY)")
p = pub_bill()
p["history"] = None
r = S.compare({"HB1": src_bill()}, T0, {"HB1": p}, T0, True)
ok(kinds(r["accuracy"]) == ["history unreadable"], "unreadable history is a problem, never skipped")
# a sponsor list with several acceptable names (CA: every LEAD author)
r = S.compare({"AB1": {**src_bill(), "patrons": {"A", "B"}}}, T0, {"AB1": pub_bill(patron="B")}, T0, True)
ok(r["accuracy"] == [], "any of the source's lead authors is accepted")
# duplicate history lines are counted as a multiset (two identical lines in the source must both be published)
two = (("2026-12-01", "Read"), ("2026-12-01", "Read"))
r = S.compare({"HB1": src_bill(actions=two)}, T0, {"HB1": pub_bill(history=two[:1])}, T0, True)
ok(kinds(r["completeness"]) == ["source action missing from history"], "a repeated action is counted twice")

# ── completeness ──
r = S.compare({"HB1": src_bill(), "HB2": src_bill()}, T0, {"HB1": pub_bill()}, T0, True)
ok(kinds(r["completeness"]) == ["bill missing"], "a source bill not published")
r = S.compare({"HB1": src_bill(actions=(("2026-12-01", "Referred to X"), ("2026-12-03", "Reported")))}, T0,
              {"HB1": pub_bill()}, T0, True)
ok(kinds(r["completeness"]) == ["source action missing from history"], "a source action not published")

# ── timing: the source newer than our data is PENDING, never a failure ──
later = T0 + dt.timedelta(hours=6)
r = S.compare({"HB1": src_bill(actions=(("2026-12-01", "Referred to X"), ("2026-12-15", "Reported")),
                               updated=later)}, later, {"HB1": pub_bill()}, T0, True)
ok(r["completeness"] == [] and r["completeness_pending"] == 1, "a bill changed after our as-of is pending")
r = S.compare({"HB1": src_bill(actions=(("2026-12-01", "Referred to X"), ("2026-12-15", "Reported")),
                               updated=T0 - dt.timedelta(hours=1))}, later, {"HB1": pub_bill()}, T0, True)
ok(len(r["completeness"]) == 1, "a bill changed BEFORE our as-of and still missing an action is a real miss")
r = S.compare({"HB1": src_bill(), "HB2": src_bill(updated=later)}, later, {"HB1": pub_bill()}, T0, True)
ok(r["completeness"] == [] and r["completeness_pending"] == 1, "a bill new since our data is pending")
# same source version: nothing can be pending, even with a later per-bill stamp (a clock quirk is not an excuse)
r = S.compare({"HB1": src_bill(updated=later), "HB2": src_bill(updated=later)}, T0, {"HB1": pub_bill()}, T0, True)
ok(len(r["completeness"]) == 1 and r["completeness_pending"] == 0, "same version: no pending")
# no per-bill stamp (NY): pending when the newest action is on/after the day before our as-of day
r = S.compare({"S1": src_bill(actions=(("2026-12-14", "Referred"),))}, later, {}, T0, True)
ok(r["completeness_pending"] == 1, "NY rule: an action dated the day before our as-of is pending")
r = S.compare({"S1": src_bill(actions=(("2026-12-10", "Referred"),))}, later, {}, T0, True)
ok(len(r["completeness"]) == 1, "NY rule: an older bill missing is a real miss")
# accuracy problems on a pending bill are pending too (an amended title the sheet has not caught up with)
r = S.compare({"HB1": src_bill(title="Amended", updated=later)}, later, {"HB1": pub_bill()}, T0, True)
ok(r["accuracy"] == [] and r["accuracy_pending"] == 1, "a title changed after our data is pending")

# ── time stamps ──
ok(S.parse_us_stamp("December 15, 2026 1:30:13 PM EST") == dt.datetime(2026, 12, 15, 18, 30, 13, tzinfo=UTC),
   "PA export stamp in EST")
ok(S.parse_us_stamp("May 13, 2026 12:05:00 PM EDT") == dt.datetime(2026, 5, 13, 16, 5, tzinfo=UTC), "EDT")
ok(S.parse_us_stamp("garbage") is None and S.parse_us_stamp("May 13, 2026 12:05:00 PM XYZ") is None,
   "unreadable stamps are None, not a guess")
ok(S.mdy("12/01/26") == "2026-12-01" and S.mdy("12/01/1999") == "1999-12-01" and S.mdy("02/30/26") == "",
   "PA dates: two- and four-digit years, impossible dates rejected")
ok(S.pacific("2026-12-08 11:53:02") == dt.datetime(2026, 12, 8, 19, 53, 2, tzinfo=UTC), "CA stamps are Pacific")
ok(S.published_as_of({"source_published_utc": "2026-12-15T12:20:09Z"}) == dt.datetime(2026, 12, 15, 12, 20, 9, tzinfo=UTC),
   "CA: the file's own publication time")
ok(S.published_as_of({"export_date": "December 15, 2026 1:30:13 PM EST", "checked_at_utc": "2026-12-15T19:00:00Z"})
   == dt.datetime(2026, 12, 15, 18, 30, 13, tzinfo=UTC), "PA: the export's own date wins over our run time")
ok(S.published_as_of({"checked_at_utc": "2026-12-15T19:00:00Z"}) == dt.datetime(2026, 12, 15, 19, tzinfo=UTC),
   "NY: our read time")
ok(S.published_as_of(None) is None, "no payload, no as-of")

# ── the sheet ──
# The published column contract, pinned as literals (Gemini #285): a rename in state_checks.py must break this test, so
# the check never silently moves to a contract the sites do not publish. None = per-state status column, not checked.
ok(S.SHARED_HEADER == ["Bill", "Title", None, "Outcome", "Patron", "Patron ID", "Chamber", "Crossed Over",
                       "Last Committee", "Referrals", "Last Action", "Latest Vote (JSON)", "Upcoming (JSON)",
                       "History (JSON)", "Data As Of (UTC)", "Source"], "the shared header contract is unchanged")
ok(S.pacific(None) is None and S.pacific(42) is None, "a NULL TRANS_UPDATE reads as unknown, not a crash")
hdr = ["Bill", "Title", "Status (PA General Assembly)", "Outcome", "Patron", "Patron ID", "Chamber", "Crossed Over",
       "Last Committee", "Referrals", "Last Action", "Latest Vote (JSON)", "Upcoming (JSON)", "History (JSON)",
       "Data As Of (UTC)", "Source"]
row = ["HB1", "An Act", "Referred to X", "", "SMITH", "", "House", "no", "", "1", "2026-12-01", "{}", "[]",
       '[{"action": "Referred to X", "date": "2026-12-01"}]', "", "PA"]
header, pub, dups = S.read_published([hdr + ['{"records_written": 1}'], row, row, [""] * 16])
ok(list(pub) == ["HB1"] and dups == ["HB1"], "a duplicate is counted; blank padding is not a bill")
ok(S.find_payload(header) == {"records_written": 1}, "the payload is found by content")
ok(S.find_payload(["{not json", '{"records_written": 2}']) == {"records_written": 2}, "a broken brace cell is skipped")
ok(S.stability(header, [], {"x": 1}, 1000) == [], "a clean sheet is stable")
ok(any("duplicate" in s for s in S.stability(header, ["HB1"], {}, 1000)), "duplicates fail stability")
ok(any("header column 2" in s for s in S.stability(["Bill", "Name"] + hdr[2:], [], {}, 1000)), "header drift")
ok(any("payload" in s for s in S.stability(header, [], None, 1000)), "missing payload")
ok(any("cells" in s for s in S.stability(header, [], {}, 8_000_001)), "over 80% of the cell ceiling")
ok(any("unreadable" in s for s in S.stability(header, [], {}, None)), "an unreadable size is a failure, not a pass")
_, pub2, _ = S.read_published([hdr, row[:13] + ["not json"] + row[14:]])
ok(pub2["HB1"]["history"] is None, "unreadable history JSON is kept as None (compare reports it)")

# ── result rows ──
r = S.compare({"HB1": src_bill()}, T0, {"HB1": pub_bill(title="Wrong")}, T0, True)
rows = S.result_rows(r, [], T0, {})
ok([x[1] for x in rows] == ["accuracy", "completeness", "stability"], "three checks, fixed order")
ok(rows[0][2] == "fail" and rows[0][3] == 1 and "title differs" in rows[0][5], "a failing row names the problem")
ok(rows[1][2] == "pass" and rows[2][2] == "pass", "the others pass")
ok(all(x[2] == "unknown" for x in S.unknown_rows("boom", T0)), "could not run -> unknown in every row, never pass")
# ── liveness (feed_liveness): the source's own stamp against the clock; only where the source stamps itself ──
ok(S.check_names("PA")[-1] == "liveness" and S.check_names("CA")[-1] == "liveness", "PA and CA judge liveness")
ok("liveness" not in S.check_names("NY"), "NY has no self-stamp, so no liveness row (not a permanent unknown)")
ok([x[1] for x in S.unknown_rows("boom", T0, "PA")][-1] == "liveness", "could not run -> liveness is unknown too")
lv = S.liveness_row("the Bill History export", T0 - dt.timedelta(hours=1), T0)
ok(lv[1] == "liveness" and lv[2] == "pass" and lv[3] == 0, "a source stamped an hour ago passes")
lv = S.liveness_row("the newest daily zip", T0 - dt.timedelta(days=3), T0)
ok(lv[2] == "fail" and lv[3] == 1 and "3.0 days old" in lv[5], "a source 3 days quiet fails, and says how old")
ok(S.liveness_row("x", None, T0)[2] == "unknown", "no stamp -> unknown, never pass")

# A later try runs only when today's checks have no real answer (assumptions_audit #215)
def _tab(state="pass", when=T0, names=None):
    return [S.RESULTS_HEADER] + [[S.iso(when), c, state, "", 0, ""] for c in (names or S.check_names("PA"))]


LATER = T0 + dt.timedelta(hours=11)
ok(S.answered(_tab(), LATER, "PA"), "all passed today: nothing to try again")
ok(S.answered(_tab("fail"), LATER, "PA"), "a real failure is an answer, not a reason to ask the source again")
ok(not S.answered(_tab("unknown"), LATER, "PA"), "unknown: try again")
ok(not S.answered(_tab(names=("accuracy",)), LATER, "PA"), "a check with no row: try again")
ok(not S.answered(_tab(), T0 + dt.timedelta(hours=27), "PA"), "the daily run never happened: try again")
ok(not S.answered([], LATER, "PA") and not S.answered(_tab(when=LATER), T0, "PA"), "no tab, or a time in the future: try again")

# January in Pennsylvania: the new session is listed before it holds a bill, and the site keeps the old one until then
_L = ["2025_0", "2027_0"]
_d = dt.date
_no = lambda s: 1 / 0  # noqa: E731  (must not be read)
ok(S.pa_session_to_check(_L, "2025_0", _d(2027, 1, 5), lambda s: (0, None)) == "2025_0", "listed, no bill yet: compare what we hold")
ok(S.pa_session_to_check(_L, "2025_0", _d(2027, 1, 5), lambda s: (3, _d(2027, 1, 5))) == "2025_0", "the job last looked on the day of the first action: not a miss yet")
ok(S.pa_session_to_check(_L, "2025_0", _d(2027, 1, 6), lambda s: (3, _d(2027, 1, 5))) == "2027_0", "PLANTED: it looked a day later and stayed: fails that day")
ok(S.pa_session_to_check(_L, "2025_0", _d(2027, 1, 6), lambda s: (3, None)) == "2027_0", "PLANTED: bills whose dates we cannot read are no excuse")
ok(S.pa_session_to_check(_L, "2025_0", None, lambda s: (3, _d(2027, 1, 5))) == "2027_0", "PLANTED: a job that does not say when it looked is no excuse")
ok(S.pa_session_to_check(_L, "2027_0", _d(2027, 1, 9), _no) == "2027_0", "already on the newest: nothing else is read")
ok(S.pa_session_to_check(_L, "", None, _no) == "2027_0", "the sheet names no session: the newest, as before")
ok(S.pa_session_to_check(_L, "2023_0", _d(2027, 1, 9), _no) == "2027_0", "a session no longer listed: the newest")
ok(S.last_look({"checked_at_utc": "2027-01-06T03:00:00Z"}) == _d(2027, 1, 5) and S.last_look({}) is None, "the job's last look, on Pennsylvania's day")

# a source whose stamp keeps moving while its actions stand still: the meetings it had already listed give it away
_at = lambda day: dt.datetime(2026, 4, day, 12, tzinfo=dt.timezone.utc)
_heard = {("2026-04-07", "CX08"): {"AB1", "AB2"}, ("2026-04-08", "CS71"): {"SB1"}}
_acts = {"AB1": [("2026-04-07", "From committee")], "SB1": [("2026-04-09", "Set for hearing")]}
ok(S.silent_meetings(_heard, _acts, _at(20)) == (2, []), "every meeting left an action: quiet")
ok(S.silent_meetings(_heard, {"AB1": [("2026-04-01", "Read first time")]}, _at(20)) == (2, ["2026-04-07 CX08 (2 bills)", "2026-04-08 CS71 (1 bill)"]),
   "PLANTED: actions stop before the meetings: both named")
ok(S.silent_meetings(_heard, {"SB1": _acts["SB1"]}, _at(20))[1] == ["2026-04-07 CX08 (2 bills)"], "PLANTED: one house stops, the other moves: still named")
ok(S.silent_meetings(_heard, {}, _at(9)) == (0, []) and S.silent_meetings(_heard, {}, _at(10))[0] == 1, "judged once two whole days have passed")
ok(S.silent_meetings(_heard, {}, None) == (0, []), "no publication time: the stamp check already fails")
ok(S.liveness_row("x", _at(20), _at(20))[2] == "pass", "fresh stamp, no silent meeting: pass")
_row = S.liveness_row("x", _at(20), _at(20), ["2026-04-07 CX08 (2 bills)"])
ok(_row[2:4] == ["fail", 1] and "CX08" in _row[5], f"PLANTED: fresh stamp, silent meeting: fail {_row}")

print(f"test_state_checks: {_checks} checks passed")
