"""Goldens for the legislator page's numbers: legislators/va_history.py (LIS bulk files -> sessions),
legislators/portfolio.py (carry / usual / votes / ties) and legislators/va_job.py (the Member_Stats tab). Network-free:
a two-session Virginia built by hand, in LIS's own file shapes (measured on 20251/20261, 2026-12-20).
Run: python3 test_member_stats.py
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from legislators import portfolio as P  # noqa: E402
from legislators import va_history as VH  # noqa: E402
from legislators import va_job as J  # noqa: E402

_n = 0


def ok(cond, msg):
    global _n
    _n += 1
    if not cond:
        raise AssertionError(msg)


def raises(fn, needle, msg):
    try:
        fn()
    except (RuntimeError, ValueError) as e:
        ok(needle in str(e), f"{msg}: wrong error {e}")
        return
    raise AssertionError(f"{msg}: did not raise")


# ── floor roll calls by id shape (case law #188) ─────────────────────────────────────────────────────────────────
ok(VH.is_floor("2510002") and VH.is_floor("26110000"), "House floor roll calls are all digits")
ok(VH.is_floor("SV239"), "Senate floor votes are SV + digits")
for cid in ("H20001V2611257", "H08V2612845", "S11V836", "C10V2650", "VSV1", "26110458X", "SV12X"):
    ok(not VH.is_floor(cid), f"{cid} is not a floor roll call")

# ── a tiny Virginia: 4 delegates (D majority 3-1), 2 senators ────────────────────────────────────────────────────
MEMBERS = "MBR_HOU,MBR_MBRNO,MBR_NAME\nH,H0001,Ann  Able\nH,H0002,Bo Best\nH,H0003,Cy Cole\nH,H0004,Di Dunn\n" \
          "S,S0001,Ed Eve\nS,S0002,Flo Fay\n"
PARTY = {"H0001": "D", "H0002": "D", "H0003": "D", "H0004": "R", "S0001": "D", "S0002": "R"}
H = ["H0001", "H0002", "H0003", "H0004"]


def floor(rid, no=()):
    return rid + "," + ",".join(f"{m},{'N' if m in no else 'Y'}" for m in H)


def session(bills, history, votes, sponsors):
    files = {
        "Members.csv": MEMBERS,
        "BILLS.CSV": "Bill_id,Bill_description,Patron_id,Passed_house,Passed_senate,Approved,Chapter_id,"
                     "Last_house_action,Last_house_action_date\n" + "\n".join(bills) + "\n",
        "HISTORY.CSV": "Bill_id,History_date,History_description,History_refid\n" + "\n".join(history) + "\n",
        "VOTE.CSV": "\n".join(votes) + "\n",
        "Sponsors.csv": "MEMBER_NAME,MEMBER_ID,BILL_NUMBER,PATRON_TYPE\n" + "\n".join(sponsors) + "\n",
    }
    return files.__getitem__


NAMES = {"H14": "House Labor and Commerce", "H08": "House Courts of Justice"}
# 2025: H0001's HB1 passed (flag); HB2 had only a COMMITTEE vote (must NOT count as out); HB3 reached a floor roll
# call it lost; HJ1 is a resolution (not a bill on this page). H0004 (minority) has HB4, left in committee.
Y25 = session(
    ["HB1,One,H0001,Y,Y,Y,CHAP1,Passed,01/20/2025", "HB2,Two,H0001,N,N,N,,Left in Labor and Commerce,02/01/2025",
     "HB3,Three,H0001,N,N,N,,Defeated by House,02/04/2025", "HJ1,Res,H0001,Y,N,N,,Agreed to,01/10/2025",
     "HB4,Four,H0004,N,N,N,,Left in Courts of Justice,02/01/2025"],
    ["HB1,01/10/2025,H Referred to Committee on Labor and Commerce,H14",
     "HB1,01/20/2025,H Read third time and passed House,2510001",
     "HB2,01/12/2025,H Referred to Committee on Labor and Commerce,H14",
     "HB2,01/20/2025,H Subcommittee recommends laying on the table,H14001V2510077",
     "HB3,01/12/2025,H Referred to Committee on Courts of Justice,H08",
     "HB3,02/04/2025,H Defeated by House,2510003",
     "HB4,01/12/2025,H Referred to Committee on Courts of Justice,H08"],
    [floor("2510001"), "H14001V2510077,H0001,Y,H0004,N", floor("2510003", no=("H0001", "H0002", "H0004")),
     "SV1,S0001,Y,S0002,Y"],
    # rows as LIS writes them (20261 Sponsors.csv): PATRON_TYPE is "<position> - <role>", never a bare number
    ['"Ann Able","H0001","HB1","1" - Chief Patron', '"Bo Best","H0002","HB1","2" - Co-Patron',
     '"Di Dunn","H0004","HB1","3" - Chief Co-Patron', '"Ann Able","H0001","HB2","1" - Chief Patron',
     '"Bo Best","H0002","HB2","2" - Co-Patron', '"Ann Able","H0001","HB3","1" - Chief Patron',
     '"Di Dunn","H0004","HB4","1" - Chief Patron'])
st = {}
s25 = VH.closed_session("20251", "2025", Y25, NAMES, PARTY, st)
b = {x["id"]: x for x in s25["bills"]}
ok(set(b) == {"HB 1", "HB 2", "HB 3", "HB 4"}, f"bills only (no resolutions): {sorted(b)}")
ok(b["HB 1"]["out"] == 1 and b["HB 1"]["passed"] == 1 and b["HB 1"]["law"] == 1, "HB1 passed and became law")
ok(b["HB 2"]["out"] == 0, "a committee vote id never marks a bill out of committee (#188)")
ok(b["HB 3"]["out"] == 1 and b["HB 3"]["passed"] == 0, "a floor roll call it lost: out, not passed")
ok(b["HB 1"]["cmte"] == "House Labor and Commerce" and b["HB 4"]["cmte"] == "House Courts of Justice", "committee")
ok(b["HB 1"]["cosponsors"] == ["H0002", "H0004"], f"co-patrons, chief patron left out: {b['HB 1']['cosponsors']}")
ok(all(x["sponsor"] not in x["cosponsors"] for x in b.values()),
   "no bill lists its own sponsor as a co-signer (Codex #330: the role is '1 - Chief Patron', not '1')")
ok(st.get("chief_patron_rows") == 4 and not st.get("unknown_patron_roles"), f"chief rows counted: {st}")
import ast as _ast  # noqa: E402
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "bill_tracker.py"), encoding="utf-8") as _f:
    _bt = _ast.parse(_f.read())
_known = next(_ast.literal_eval(n.value.args[0]) for n in _bt.body if isinstance(n, _ast.Assign)
              and getattr(n.targets[0], "id", "") == "KNOWN_PATRON_ROLES")
ok(set(_known) == set(VH.KNOWN_PATRON_ROLES), "the member history reads the same role vocabulary as the bill job")
_bad = session(["HB1,One,H0001,Y,Y,Y,CHAP1,Passed,01/20/2025"], [], [], ['"Ann Able","H0001","HB1","1"'])
try:
    VH.closed_session("20251", "2025", _bad, NAMES, PARTY, {})
    ok(False, "a Sponsors.csv with no Chief Patron must stop the build")
except ValueError as e:
    ok("DATA_ANOMALY" in str(e), f"no Chief Patron in the file stops the build: {e}")
ok({r["id"] for r in s25["rollcalls"]} == {"2510001", "2510003", "SV1"}, "floor roll calls only (House + Senate)")
ok(st["votes_not_floor"] == 1, "the committee vote is counted, not used")
ok(P.standing(s25, "H", "D") == "majority" and P.standing(s25, "H", "R") == "minority", "standing from seats")

# 3 of 4 House members voting is "the chamber"; 1 of 4 on most floor ids means the id shapes changed: stop
bad = session(["HB1,One,H0001,Y,N,N,,x,01/20/2025"], [],
              [floor("2510001")] + [f"25100{i:02d},H0001,Y" for i in range(10, 13)], [])
raises(lambda: VH.closed_session("20251", "2025", bad, NAMES, PARTY, {}), "DATA_ANOMALY", "floor ids under half")

# ── the job: closed sessions + the bill tab -> one row per member ────────────────────────────────────────────────
COMMITTEES = [{"number": "H14", "name": "Labor and Commerce", "chamber": "H", "parent_id": None},
              {"number": "H08", "name": "Courts of Justice", "chamber": "H", "parent_id": None},
              {"number": "H14001", "name": "Sub", "chamber": "H", "parent_id": 14}]
LIS_MEMBERS = {m: {"party": p} for m, p in PARTY.items()}
jst = {}
c25 = J.read_closed("20251", Y25, COMMITTEES, LIS_MEMBERS, jst)
ok(jst["20251"]["members_by_party"]["H"] == {"D": 3, "R": 1}, f"seats published: {jst['20251']}")
ok(c25["names"]["H0001"] == "Ann Able", "names from LIS's member file, spaces collapsed")
raises(lambda: J.read_closed("20251", Y25, COMMITTEES, {}, {}), "API_FAILURE", "no member list -> stop")
raises(lambda: J.read_closed("20251", Y25, [], LIS_MEMBERS, {}), "API_FAILURE", "no committee list -> stop")
raises(lambda: J.read_closed("20251", Y25, COMMITTEES, {"H0004": {"party": "R"}}, {}), "DATA_ANOMALY",
       "most sponsors without a party -> stop")

# 2026 (closed, first year of the 2026–27 term) and 2027 (under way, from the bill tab). HB 10 is continued from
# 2026 into 2027: one bill, its committee from 2026, its status from the tab.
Y26 = session(["HB10,Ten,H0001,N,N,N,,Continued to 2027 in Labor and Commerce,02/10/2026",
               "HB11,Eleven,H0001,Y,N,N,,Passed House,02/01/2026"],
              ["HB10,01/12/2026,H Referred to Committee on Labor and Commerce,H14",
               "HB11,01/12/2026,H Referred to Committee on Courts of Justice,H08",
               "HB11,02/01/2026,H Read third time and passed House,2610011"],
              [floor("2610011", no=("H0004",))], ['"Ann Able","H0001","HB10","1" - Chief Patron', '"Ann Able","H0001","HB11","1" - Chief Patron'])
c26 = J.read_closed("20261", Y26, COMMITTEES, LIS_MEMBERS, jst)
HEAD = ["Bill", "Title", "Patron ID", "Outcome", "Crossed Over", "Last Committee", "House Floor", "Senate Floor",
        "Co-Patrons (JSON)", "History (JSON)", "Outcome Origin"]
TAB = [HEAD,
       ["HB 10", "Ten", "H0001", "in_committee", "", "House Labor and Commerce", "passed", "", "[]",
        json.dumps([{"date": "2027-01-20", "action": "H Passed House"}]), "structural_flag"],
       ["HB 20", "Twenty", "H0001", "in_committee", "", "House Courts of Justice", "", "", '[{"member_id":"H0002"}]',
        "[]", "structural_flag"]]
LEG = [["Member ID", "Name", "Chamber", "District", "Party"], ["H0001", "Ann Able", "House", "1", "D"],
       ["H0004", "Di Dunn", "House", "4", "R"], ["H0009", "New Member", "House", "9", "D"]]
grid, bst = J.build(TAB, LEG, [c25, c26], "20271", "2027-01-21T00:00:00Z", {"H": "House", "S": "Senate"})
ok(grid[0][:3] == ["Member ID", "Data As Of (UTC)", "Stats 1"], f"header {grid[0]}")
ok([r[0] for r in grid[1:]] == ["H0001", "H0004", "H0009"], "one row per Legislators row, in its order")
ok(bst["member_stats_sessions"] == ["20251", "20261", "20271"], f"one row per session, no 2026–27 merge: {bst}")
ok(bst["member_stats_open_bills"] == 2 and bst["member_stats_open_new_bills"] == 1, f"HB10 carried, HB20 new: {bst}")
row = {r[0]: json.loads("".join(r[2:])) for r in grid[1:]}
a = row["H0001"]
ok(a["first_session"] == "20251", "first session in the data")
ok([c["session"] for c in a["carry"]] == ["2026", "2027"], f"2026 and 2027 rows (2025 has no benchmark): {a['carry']}")
c, c27 = a["carry"]
ok(c["bills"] == 2 and not c["open"], f"2026: HB10 (introduced 2026, continued) + HB11, closed: {c}")
ok(c["out"] == 2 and c["passed"] == 2, f"HB10 out with its 2027 status (newer), HB11 out (2026 roll call): {c}")
# usual: 2025 majority-House rate per committee: Labor and Commerce 1 of 2 (HB1 out, HB2 not); Courts 1 of 1 (HB3)
ok(c["expected"] == 1.5, f"0.5 (HB10, L&C) + 1.0 (HB11, Courts) = 1.5: {c['expected']}")
ok(c27["bills"] == 1 and c27["open"] and c27["out"] == 0, f"2027 so far: HB20 only, never HB10 twice: {c27}")
# 2027 usual: earlier sessions 2025 + 2026, Courts majority: HB3 (2025, out) and HB11 (2026, out) -> 1.0
ok(c27["expected"] == 1.0, f"HB20 (Courts): 2 of 2 earlier Courts bills got out = 1.0: {c27['expected']}")
hb10 = next(x for x in a["bills"] if x["id"] == "HB 10")
ok(hb10["s"] == "2026" and hb10["live"] and hb10["cmte"] == "House Labor and Commerce",
   f"a continued bill sits in its first year, is marked live (still on the site), keeps LIS's committee: {hb10}")
ok(not next(x for x in a["bills"] if x["id"] == "HB 11").get("live"), "a bill that ended in 2026 is not live")
ok(c["standing"] == "majority", "standing")
ok([v["session"] for v in a["votes"]] == [], "too few contested votes to rank (40 needed): no row, never a guess")
ok(row["H0009"]["carry"] == [] and row["H0009"]["bills"] == [], "a new member: empty, not an error")
ok(bst["member_stats_empty"] == 2, "empty members counted (H0004: no bills this term, too few votes; H0009)")

# a long record is split across cells, never cut
from legislators import member_stats as MS  # noqa: E402  (the cell size lives in the shared builder)
MS.CELL_CHARS, keep = 50, MS.CELL_CHARS
g2, _ = J.build(TAB, LEG, [c25, c26], "20271", "t", {"H": "House", "S": "Senate"})
MS.CELL_CHARS = keep
ok(len(g2[0]) > 3 and json.loads("".join(g2[1][2:])) == a, "split across Stats 1..n and joined back whole")
ok(len({len(r) for r in g2}) == 1, "every row padded to the header's width")

raises(lambda: J.build(TAB, [["Member ID", "Name"]], [c25, c26], "20271", "t", {"H": "House"}), "Legislators tab",
       "a changed Legislators header stops the run")
ok(J.closed_codes("20271", {"20251", "20261", "20262"}) == ["20251", "20261"], "regular sessions before the active")

# ── a prefile with no committee yet: compared with its chamber and standing, never with other committee-less bills ──
def _b(cmte, out, sp="A"):
    return {"id": "x", "origin": "H", "sponsor": sp, "cosponsors": [], "cmte": cmte, "out": out, "passed": 0, "law": 0}
_old = {"code": "1", "label": "1", "open": False, "party": {"A": "D", "Z": "D", "Y": "R"},
        "chamber_of": {"A": "H", "Z": "H", "Y": "H"},
        "bills": [_b("", 1), _b("", 1), _b("House Rules", 0), _b("House Rules", 0)]}
_pref, _late = _b("", 0), _b("", 0)
_open = {**_old, "code": "2", "label": "2", "open": True, "bills": [_pref]}
_closed_later = {**_old, "code": "3", "label": "3", "open": False, "bills": [_late]}
_r = P.expected_rates([_old, _open])
ok(_r[id(_pref)] == 0.5, f"open + no committee: 2 of 4 earlier majority House bills got out = 0.5, not 2 of 2: {_r}")
_r2 = P.expected_rates([_old, _closed_later])
ok(_r2[id(_late)] == 1.0, "a CLOSED session's bill with no committee keeps the committee-less key (it never went to one)")

# ── how a bill ended (structural: LIS flags / the tab's Outcome + Outcome Origin) ─────────────────────────────────
ok(VH.closed_end({"Failed": "Y", "Carried_over": "Y"}, False) == "carried_dead", "both flags: dead, carried over (D)")
ok(VH.closed_end({"Failed": "Y"}, False) == "dead" and VH.closed_end({"Carried_over": "Y"}, False) == "carried",
   "failed alone / carried alone")
ok(VH.closed_end({"Vetoed": "Y"}, False) == "vetoed" and VH.closed_end({"Vetoed": "Y"}, True) == "",
   "a veto, unless overridden into law")
ok(VH.open_end("dead", "structural_flag_carried") == "carried_dead" and VH.open_end("dead", "structural_flag") == "dead",
   "the tab says carried-then-failed through Outcome Origin, never the status words")
ok(VH.open_end("carried_over", "") == "carried" and VH.open_end("vetoed", "") == "vetoed"
   and VH.open_end("in_committee", "") == "" and VH.open_end("signed", "") == "", "the other outcomes")

print(f"test_member_stats: {_n} checks passed")
