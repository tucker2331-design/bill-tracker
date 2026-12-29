#!/usr/bin/env python3
"""Pennsylvania's Member_Stats job (legislators/pa_history.py, pa_job.py, pa_legislators.py, states/openstates_csv.py).

REAL INPUT: the PA Bill History exports in tools/historical_cache/pa/ (2025_0 fetched 2026-10-31, 2023_0 the closed
session's final export). Independent checks on them:
  * every bill a law in the normalized session == the bills the adapter calls signed (200 on 2025_0: the same 200
    "Act No." actions test_pa_intake.py counts from the export's own lines);
  * the 2023_0 export spells the sponsor district `distictNumber` on every sponsor row (65,091), 2025_0 on none, and
    both are read (the bug that linked 0% of 2023-24's sponsors, 2026-12-20).
SYNTHETIC: a small Open States vote file, to pin floor vs committee (read from PA's own roll-call link), de-duplication,
and the two stop rules.

Run: python3 test_pa_member_stats.py
"""
import csv
import datetime
import glob
import io
import json
import os
import tempfile
import urllib.error
import zipfile

from legislators import member_stats as MS
from legislators import pa_history as PH
from legislators import pa_job as PJ
from states import openstates_csv as OS
from states import pa_adapter as A
from states import pa_fetch as F
from states.pa import PA

HERE = os.path.dirname(os.path.abspath(__file__))
FAILS = []


def check(name, ok):
    print(("PASS " if ok else "FAIL ") + name)
    if not ok:
        FAILS.append(name)


def raises(fn, exc=Exception, text=""):
    try:
        fn()
    except exc as e:
        return text in str(e)
    return False


def export(code):
    """The one saved PA export for a session (the cache folder is the state's lower-case code)."""
    found = glob.glob(os.path.join(HERE, "tools", "historical_cache", PA.code.lower(), code, "*.zip"))
    if len(found) != 1:
        raise SystemExit(f"FAIL: expected one saved {PA.code} export for {code}, found {len(found)}")
    with open(found[0], "rb") as f:
        return f.read()


# ── the session's terms ────────────────────────────────────────────────────────────────────────────────────────────
check("2025_0 shows 2023-24 and 2025-26, benchmarked on 2019-20 and 2021-22",
      PJ.codes("2025_0") == (["2023_0", "2025_0"], ["2019_0", "2021_0"]))
check("the next session rolls every term forward", PJ.codes("2027_0") == (["2025_0", "2027_0"], ["2021_0", "2023_0"]))
check("term labels", PH.label("2025_0") == "2025–26" and PH.label("2099_0") == "2099–00")

# ── bills from PA's own export, normalized ─────────────────────────────────────────────────────────────────────────
st25, st23 = {}, {}
s25 = PH.session("2025_0", A.read_export(export("2025_0")), [], True, st25, datetime.date(2026, 10, 31))
s23 = PH.session("2023_0", A.read_export(export("2023_0")), [], False, st23, datetime.date(2026, 10, 31))
b25 = s25["bills"]
check("2025_0: HB/SB only (4,184 of 5,269 documents; resolutions are not bills on this page)",
      len(b25) == 4184 and st25["documents"] == 5269 and all(b["id"][:2] in ("HB", "SB") for b in b25))
recs, _ = A.build_records(A.read_export(export("2025_0")), [], datetime.date(2026, 10, 31), "", {})
signed = {r["bill"] for r in recs if r.get("outcome") == "signed"}
check("laws == the bills the adapter calls signed (200, the export's own Act No. count)",
      sum(b["law"] for b in b25) == len(signed) == 200)
check("an open session ends nothing but vetoes (PA's live bills are still moving)",
      {b["end"] for b in b25} <= {"", "vetoed"} and all(not b["end"] for b in b25 if b["law"]))
check("a closed session: every bill not law and not vetoed is dead (PA carries nothing over)",
      all(b["end"] in ("dead", "vetoed") for b in s23["bills"] if not b["law"])
      and all(b["end"] == "" for b in s23["bills"] if b["law"]))
check("end_of", PH.end_of("signed", False) == "" and PH.end_of("vetoed", True) == "vetoed"
      and PH.end_of("in_progress", True) == "" and PH.end_of("in_progress", False) == "dead")
check("out of committee and passed its own chamber, pinned (1,213 and 740 on the 2026-10-31 export)",
      (sum(b["out"] for b in b25), sum(b["passed"] for b in b25)) == (1213, 740))
check("a bill out of committee was first referred in its own chamber (no out without a committee)",
      all(b["cmte"] for b in b25 if b["out"]) and all(b["cmte"].startswith({"H": "House ", "S": "Senate "}[b["origin"]])
                                                     for b in b25 if b["cmte"]))
check("2023_0 spells the district `distictNumber` on every sponsor row, and every one is read and counted",
      st23["district_attr_misspelt"] == st23["sponsor_links"]["members_sponsor_seats"] == 65091)
check("2025_0 spells it correctly: nothing counted", st25["district_attr_misspelt"] == 0)
check("sponsor_district reads either spelling, the correct one first",
      A.sponsor_district(A.ET.fromstring('<s districtNumber="7" distictNumber="9"/>')) == "7"
      and A.sponsor_district(A.ET.fromstring('<s distictNumber="9"/>')) == "9")

# ── floor roll calls from Open States, by PA's own link ───────────────────────────────────────────────────────────
H = "https://www.palegis.us"
check("floor (new link)", PH.rollcall_kind([f"{H}/house/roll-calls/summary?sessYr=2025&sessInd=0&rcNum=12"]) == ("floor", ("H", "12")))
check("floor (old link)", PH.rollcall_kind(["https://www.legis.state.pa.us/CFDOCS/Legis/RC/Public/rc_view_action2.cfm?"
                                            "sess_yr=2023&sess_ind=0&rc_body=S&rc_nbr=88"]) == ("floor", ("S", "88")))
check("committee", PH.rollcall_kind([f"{H}/senate/committees/roll-call-votes/vote-summary?v=1"]) == ("committee", None))
check("anything else is unknown, never guessed", PH.rollcall_kind([f"{H}/legislation/bills/2025/hb1"]) == ("unknown", None))


def vote_zip(votes, people, n_members=10):
    """An Open States PA session file: `votes` = [(id, org, url)], `people` = [(vote_id, voter_id, option)]."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        def table(name, head, rows):
            s = io.StringIO()
            w = csv.writer(s)
            w.writerow(head)
            w.writerows(rows)
            z.writestr(f"PA/2025-2026/PA_2025-2026_{name}.csv", s.getvalue())
        table("organizations", ["id", "classification"], [["o-h", "lower"], ["o-s", "upper"], ["o-c", "committee"]])
        table("votes", ["id", "organization_id"], [[v, o] for v, o, _ in votes])
        table("vote_sources", ["vote_event_id", "url"], [[v, u] for v, _, u in votes])
        table("vote_people", ["vote_event_id", "voter_id", "option"], people)
        table("bill_sources", ["bill_id", "url"], [["b1", "x"]])     # a *_sources table that is NOT vote_sources
    return buf.getvalue()


member_of = {f"p{i}": str(1000 + i) for i in range(10)}
floor = f"{H}/house/roll-calls/summary?rcNum="
votes = [("v1", "o-h", floor + "1"), ("v2", "o-h", floor + "2"), ("v2b", "o-h", floor + "2"),      # v2b: same roll call
         ("v3", "o-c", f"{H}/house/committees/roll-call-votes/x"), ("v4", "o-h", f"{H}/elsewhere")]
people = [(v, f"p{i}", "yes" if i % 3 else "no") for v in ("v1", "v2", "v2b") for i in range(10)] + \
         [("v3", "p1", "yes"), ("v3", "p2", "yes"), ("v4", "p1", "no")]
rs: dict = {}
rc = PH.rollcalls(vote_zip(votes, people), member_of, rs)
check("floor only, one per roll call: committee and unknown links counted, the repeat dropped and counted",
      len(rc) == 2 and rs["rollcalls_by_kind"] == {"committee": 1, "floor": 3, "floor_duplicate": 1, "unknown": 1})
check("voters joined by person id to PA member ids; yes/no as Y/N",
      rc[0]["votes"]["1000"] == "N" and rc[0]["votes"]["1001"] == "Y" and rs["floor_votes_without_member_id"] == 0)
check("the *_vote_sources table is found by its own suffix (not bill_sources)", rs["floor_rollcalls"] == 2)
check("no floor roll call at all stops the run",
      raises(lambda: PH.rollcalls(vote_zip(votes[3:], people[-3:]), member_of, {}), ValueError, "no floor roll calls"))
thin = [(f"t{i}", "o-h", floor + str(100 + i)) for i in range(5)]
thin_people = [(v, f"p{i}", "yes") for v in ("t0",) for i in range(10)] + [(f"t{i}", "p0", "yes") for i in range(1, 5)]
check("many floor roll calls with under half the chamber voting stops the run (committee votes read as floor?)",
      raises(lambda: PH.rollcalls(vote_zip(thin, thin_people), member_of, {}), ValueError, "under half the chamber"))
_only = io.BytesIO()
with zipfile.ZipFile(_only, "w") as _z:
    _z.writestr("PA_2025-2026_votes.csv", "id,organization_id\n")
check("a file missing a table stops the run",
      raises(lambda: PH.rollcalls(_only.getvalue(), member_of, {}), ValueError, "has no"))
check("votes shown when at most 1% of voters are unidentified, withheld above",
      PH.votes_complete({"floor_votes": 1000, "floor_votes_without_member_id": 10})
      and not PH.votes_complete({"floor_votes": 1000, "floor_votes_without_member_id": 11}))

# ── the page's year words come from what was read ─────────────────────────────────────────────────────────────────
mk = lambda c: {"code": c, "label": PH.label(c)}
w = PJ.page_words([mk("2023_0"), mk("2025_0")], [mk("2019_0"), mk("2021_0")], [mk("2025_0")])
check("page words: first year, span, the sessions whose votes are shown, the benchmark's start",
      (w["data_start"], w["span"], w["votes_source"]) == ("2023", "2023–26", "Open States roll calls (2025–26)")
      and "from 2019 on" in w["carry_info"])
check("no complete vote session is said, never left blank",
      PJ.page_words([mk("2025_0"), mk("2027_0")], [], [])["votes_source"] == "Open States roll calls (none complete)")
grid, _ = MS.grid(["1"], [{"code": "x", "label": "x", "open": True, "bills": [], "rollcalls": [], "party": {},
                           "chamber_of": {}}], [], {}, "now", words={"span": "2023–26"})
_rc = {"code": "x", "label": "2025–26", "open": True, "bills": [], "rollcalls": [{"chamber": "H", "votes": {}}], "party": {}, "chamber_of": {}}
_rule = lambda voted: json.loads("".join(MS.grid(["1"], [_rc], voted, {}, "t")[0][1][2:]))["vote_rule"]
check("a row says which sessions' votes were read, so none read is not shown as too few",
      _rule([_rc]) == {"sessions": ["2025–26"], "min": 40} and _rule([{**_rc, "rollcalls": []}])["sessions"] == [] and _rule([])["sessions"] == [])
check("each member row carries the derived words", json.loads("".join(grid[1][2:]))["words"] == {"span": "2023–26"})

# ── polite fetching ───────────────────────────────────────────────────────────────────────────────────────────────
with tempfile.TemporaryDirectory() as d:
    class Resp:
        def __init__(self, body): self.body, self.status = body, 200
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return self.body
    asked = []
    t = [1000.0]
    fe = F.PoliteFetcher(d, opener=lambda req, to: asked.append(req.full_url) or Resp(b"x"), clock=lambda: t[0],
                         sleep=lambda s: None)
    url = "https://www.palegis.us/data/file?documentType=BillHistoryData&session=2021_0"
    fe.get(url, min_interval=7 * 86400)
    t[0] += 2 * 86400
    fe.get(url, min_interval=7 * 86400)
    check("a closed session's export is asked for at most weekly", len(asked) == 1)
    check("a caller may never ask more often than the hourly rule", raises(lambda: fe.get(url, min_interval=60), ValueError))

    zbytes = vote_zip(votes, people)
    good = "https://data.openstates.org/csv/latest/PA_2025-2026_csv_1NfvBd9nhhuuKYmA37pIc7.zip"
    osd = os.path.join(d, "os")
    n = []
    clock = [0.0]
    OS.get(good, osd, 86400, opener=lambda req, to: n.append(1) or Resp(zbytes), clock=lambda: clock[0])
    clock[0] = 3600
    OS.get(good, osd, 86400, opener=lambda req, to: n.append(1) or Resp(zbytes), clock=lambda: clock[0])
    check("Open States: served from the cache inside max_age", len(n) == 1)
    check("Open States: only its per-session CSV files", raises(lambda: OS.get("https://data.openstates.org/x", osd, 1),
                                                                ValueError, "refusing"))
    other = "https://data.openstates.org/csv/latest/PA_2023-2024_csv_3JyWQ6VzjiKwGqHXux6EyY.zip"
    check("an answer that is not a zip is an error and is not cached",
          raises(lambda: OS.get(other, osd, 1, opener=lambda r, t: Resp(b"<html>")), ValueError, "did not answer with a zip")
          and not glob.glob(os.path.join(osd, "*.part")) and len(glob.glob(os.path.join(osd, "*.zip"))) == 1)

    check("a truncated PK body is rejected without replacing the valid cached archive",
          raises(lambda: OS.get(good, osd, 1, opener=lambda r, t: Resp(b"PK\x03\x04truncated"),
                                clock=lambda: clock[0]), ValueError, "did not answer with a zip")
          and len(glob.glob(os.path.join(osd, "*.zip"))) == 1)
    OS.get(good, osd, 86400, opener=lambda req, to: n.append(1) or Resp(zbytes), clock=lambda: clock[0])
    check("the last valid archive still reads without a request", len(n) == 1)

    def refuse(req, to):
        raise urllib.error.HTTPError(req.full_url, 403, "Forbidden", {}, None)
    check("a 403 stops, no retry", raises(lambda: OS.get(other, osd, 1, opener=refuse), OS.Refused))

print(f"\n{'ALL PASS' if not FAILS else f'{len(FAILS)} FAILED'}")
raise SystemExit(1 if FAILS else 0)
