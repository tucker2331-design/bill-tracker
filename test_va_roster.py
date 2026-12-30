"""Goldens for Virginia's Committee_Roster (states/va_roster.py + va_legislators.fetch_roster). Network-free.

Shapes are LIS's own (probe-confirmed 2026-07-17, tools/roster/roster.py): committees with ParentCommitteeID for
subcommittees, CommitteeRoleTitle in {Chair, Vice-Chair, Member}, MemberNumber "H0285".
Run: python3 test_va_roster.py
"""
import json
import os
import sys
import types

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from states import va_roster as V  # noqa: E402
from states.pa_roster import ROSTER_HEADER  # noqa: E402

_n = 0


def ok(cond, msg):
    global _n
    _n += 1
    if not cond:
        raise AssertionError(msg)


# ── the key is the bill tab's Last Committee rule ────────────────────────────────────────────────────────────────
ok(V.committee_key("H", "Courts of Justice") == "House Courts of Justice", "House prefix")
ok(V.committee_key("S", "Finance and Appropriations") == "Senate Finance and Appropriations", "Senate prefix")
ok(V.committee_key("J", "Joint Rules") == "Joint Rules", "no prefix outside H/S (as build_committee_maps)")

# The same rule as calendar_worker.build_committee_maps, read off the real function with a fake Committee API.
API = {"Committees": [
    {"CommitteeID": 8, "CommitteeNumber": "H08", "Name": "Courts of Justice", "ChamberCode": "H"},
    {"CommitteeID": 801, "CommitteeNumber": "H08001", "Name": "Criminal", "ChamberCode": "H", "ParentCommitteeID": 8},
    {"CommitteeID": 5, "CommitteeNumber": "S05", "Name": "Finance and Appropriations", "ChamberCode": "S"},
]}


class _Resp:
    def __init__(self, payload, status=200):
        self._p, self.status_code = payload, status

    def json(self):
        return self._p


class _Http:
    def get(self, *a, **k):
        return _Resp(API)


import calendar_worker  # noqa: E402

code_map, _lex, _parents, success = calendar_worker.build_committee_maps(_Http(), "20261")
ok(success, "fake Committee API accepted")
for c in API["Committees"]:
    ok(code_map[c["CommitteeNumber"]] == V.committee_key(c["ChamberCode"], c["Name"]),
       f"key == build_committee_maps name for {c['CommitteeNumber']}")

# ── rows ───────────────────────────────────────────────────────────────────────────────────────────────────────────
LEG = [["Member ID", "Name", "Chamber", "District", "Party", "Serving", "Offices (JSON)", "Links (JSON)",
        "Other IDs (JSON)", "Source", "Data As Of (UTC)"],
       ["H0285", "Cliff Hayes", "House", "77", "D", "yes", "[]", "{}", "[]", "x", "t"],
       ["S0120", "Jane Senator", "Senate", "12", "R", "yes", "[]", "{}", '["H0100"]', "x", "t"],
       ["H0301", "Sam Newman", "House", "3", "R", "yes", "[]", "{}", "not json", "x", "t"]]
D = V.directory_of(LEG)
ok(D["H0285"] == ("Cliff Hayes", "D", "77"), "directory by member id")
ok(D["H0100"] == ("Jane Senator", "R", "12"), "an Other ID answers to the same person")
ok("H0301" in D, "an unreadable Other IDs cell drops only the extra ids")

COMS = [{"committee_id": 8, "number": "H08", "name": "Courts of Justice", "chamber": "H", "parent_id": None},
        {"committee_id": 801, "number": "H08001", "name": "Criminal", "chamber": "H", "parent_id": 8},
        {"committee_id": 5, "number": "S05", "name": "Finance and Appropriations", "chamber": "S", "parent_id": None},
        {"committee_id": 9, "number": "H09", "name": "Rules", "chamber": "H", "parent_id": None}]
ROS = {8: [{"member_number": "H0301", "name": "Newman", "role": "Member", "voting_sequence": 3},
           {"member_number": "H0285", "name": "Hayes", "role": "Chair", "voting_sequence": 1},
           {"member_number": "H0777", "name": "Unlisted", "role": "Vice-Chair", "voting_sequence": 2},
           {"member_number": "", "name": "No id", "role": "Member"}],
       801: [{"member_number": "H0285", "name": "Hayes", "role": "Chair"}],
       5: [{"member_number": "S0120", "name": "Senator", "role": "Co-Chair", "voting_sequence": 1}],
       9: []}
rows, st = V.build_roster(COMS, ROS, D)
ok([r["key"] for r in rows] == ["House Courts of Justice"] * 3 + ["Senate Finance and Appropriations"],
   "standing committees only; the subcommittee is not written")
cj = [r for r in rows if r["key"] == "House Courts of Justice"]
ok([(r["member_id"], r["role"]) for r in cj] == [("H0285", "Chair"), ("H0777", "Vice Chair"), ("H0301", "")],
   "officers first (Chair, Vice Chair), plain member shows no role")
ok(cj[0]["member"] == "Cliff Hayes" and cj[0]["party"] == "D" and cj[0]["district"] == "77",
   "name/party/district from the directory (the legislator page's own)")
ok(cj[1]["member"] == "Unlisted" and cj[1]["party"] == "", "a member the directory lacks keeps LIS's name, blank party")
ok(cj[0]["chamber"] == "House" and cj[0]["committee"] == "Courts of Justice", "chamber label + committee name")
sf = [r for r in rows if r["key"].startswith("Senate")][0]
ok(sf["role"] == "Co-Chair", "an unknown role is shown as LIS wrote it")
ok(st["roster_roles_unrecognised"] == 1 and st["roster_roles_unrecognised_sample"] == ["Co-Chair"], "...and counted")
ok(st["roster_committees"] == 3 and st["roster_committees_empty"] == 1, "committees counted; the empty one too")
ok(st["roster_members_unreadable"] == 1, "a seat with no member id is counted, not written")
ok(st["roster_members_without_legislator"] == 1 and st["roster_members_without_legislator_sample"] == ["H0777"],
   "seats with no directory row counted")
ok(st["roster_seats"] == 4, "seat count")

cov = V.coverage(["House Courts of Justice", "", "House Rules", "Senate Finance and Appropriations", "House Rules"], rows)
ok(cov == {"bills_committee_without_roster": 2, "committees_without_roster_sample": ["House Rules"]},
   "bills in a committee with no roster are counted")

grid = V.roster_rows(rows)
ok(grid[0] == ROSTER_HEADER and len(grid) == 5, "the shared roster header (PA, CA)")
ok(grid[1] == ["House", "House Courts of Justice", "Courts of Justice", "H0285", "Cliff Hayes", "D", "77", "Chair"],
   "row order matches the header")

# ── fetch_roster: the gate, the fetch, never a partial tab ─────────────────────────────────────────────────────────
import va_legislators as J  # noqa: E402

BILLS = [["Bill", "Last Committee"], ["HB1", "House Courts of Justice"], ["HB2", "House Rules"]]
LIS_COMS = {"Committees": [
    {"CommitteeID": 8, "CommitteeNumber": "H08", "Name": "Courts of Justice", "ChamberCode": "H"},
    {"CommitteeID": 801, "CommitteeNumber": "H08001", "Name": "Criminal", "ChamberCode": "H", "ParentCommitteeID": 8},
    {"CommitteeID": 9, "CommitteeNumber": "H09", "Name": "Rules", "ChamberCode": "H"}]}
LIS_ROS = {8: {"MemberList": [{"MemberNumber": "H0285", "MemberDisplayName": "Hayes", "CommitteeRoleTitle": "Chair",
                               "VotingSequence": 1}]},
           9: {"MemberList": [{"MemberNumber": "H0301", "MemberDisplayName": "Newman",
                               "CommitteeRoleTitle": "Member", "VotingSequence": 1}]}}


class FakeSession:
    def __init__(self, fail=None):
        self.calls, self.fail = [], fail or set()

    def get(self, url, params=None, headers=None, timeout=None):
        self.calls.append((url, dict(params or {})))
        if "getcommitteelistasync" in url:
            return _Resp(LIS_COMS)
        cid = (params or {}).get("committeeID")
        if cid in self.fail:
            return _Resp({}, 500)
        return _Resp(LIS_ROS.get(cid, {"MemberList": []}))


def fake_lis(session, code="20271", ok_info=True, proceed=True):
    import states
    mod = types.ModuleType("states.va_lis")
    mod.get_armored_session = lambda: session
    mod.get_active_session_info = lambda http: ({"code": code} if ok_info else None, ok_info, False)
    mod.session_follow_gate = lambda c, http: (proceed, None if proceed else "refused")
    mod.HEADERS = {"WebAPIKey": "x"}
    sys.modules["states.va_lis"] = mod
    states.va_lis = mod


s = FakeSession()
fake_lis(s)
g, st = J.fetch_roster(LEG, BILLS)
ok(st["roster_status"] == "ok" and g[0] == ROSTER_HEADER and len(g) == 3, "a full answer is written")
ok(st["roster_alarm"] is False, "no alarm on a full answer")
ok(st["roster_session"] == "20271", "the active session LIS declares (the bill job's gate), not the frozen set")
ok(not any(p.get("committeeID") == 801 for _u, p in s.calls), "no call for a subcommittee roster")
ok(st["roster_requests"] == 3 and st["bills_committee_without_roster"] == 0, "1 list + 2 rosters; every bill keyed")

fake_lis(FakeSession(fail={9}))
g, st = J.fetch_roster(LEG, BILLS)
ok(g is None and st["roster_status"].startswith("kept") and st["roster_committee_miss"] == 1,
   "one committee unanswered -> the previous tab stays (never a partial roster)")
ok(st["roster_alarm"] is True, "...and it is an alarm (the run fails, Slack is told), not silent staleness")

fake_lis(FakeSession(), proceed=False)
g, st = J.fetch_roster(LEG, BILLS)
ok(g is None and "authorization halt" in st["roster_status"] and st["roster_alarm"], "the session gate halts the roster too")

fake_lis(FakeSession(), ok_info=False)
g, st = J.fetch_roster(LEG, BILLS)
ok(g is None and "active session" in st["roster_status"] and st["roster_alarm"], "no active session -> kept, alarm")

saved = dict(LIS_ROS)
LIS_ROS.clear()
fake_lis(FakeSession())
g, st = J.fetch_roster(LEG, BILLS)
ok(g is None and "no committee members" in st["roster_status"], "LIS answers but lists nobody -> kept, said why")
ok(st["roster_alarm"] is False, "...routine between sessions: a warning, not an alarm (Standard #8)")
LIS_ROS.update(saved)

# Codex, PR #318: one committee answered 200 with nobody while the others have members -> kept, alarm (never partial)
_rules = LIS_ROS.pop(9)
fake_lis(FakeSession())
g, st = J.fetch_roster(LEG, BILLS)
ok(g is None and st["roster_alarm"] and "H09" in st["roster_status"],
   f"one committee empty among full ones -> the previous tab stays, alarm: {st['roster_status']}")
LIS_ROS[9] = _rules

# Gemini, PR #318: a short directory row reads blanks, never crashes and never drops the member
short = [LEG[0], ["H0285", "Cliff Hayes", "House", "77"]]
ok(V.directory_of(short) == {"H0285": ("Cliff Hayes", "", "77")}, "a short row is padded, not skipped")

# ── main: an alarm fails the run (Slack); routine "no members yet" does not ────────────────────────────────────────
import io  # noqa: E402
import urllib.request  # noqa: E402

os.environ.pop("GCP_CREDENTIALS", None)
_real_open, _real_fetch, _real_build = urllib.request.urlopen, J.fetch_roster, J.build
_real_stats = J.fetch_member_stats    # its own goldens live in test_member_stats.py; here only main's wiring is tested
_STATS_OK = lambda rows, values: (None, {"member_stats_status": "kept: test", "member_stats_alarm": False})


class _Body(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


urllib.request.urlopen = lambda *a, **k: _Body(b"Bill,Last Committee\nHB1,House Rules\n")
J.build = lambda values, d, t, n: (LEG, {"bill_ids_without_legislator": 0, "legislator_rows": 3, "members_party_missing": 0})
J.fetch_member_stats = _STATS_OK
try:
    J.fetch_roster = lambda rows, values: (None, {"roster_status": "kept: x", "roster_alarm": True})
    ok(J.main(["--dry-run"]) == 1, "a roster alarm fails the run")
    J.fetch_roster = lambda rows, values: (None, {"roster_status": "kept: no members yet", "roster_alarm": False})
    ok(J.main(["--dry-run"]) == 0, "no members yet: the run passes (warning only)")
    J.fetch_member_stats = lambda rows, values: (None, {"member_stats_status": "failed: x", "member_stats_alarm": True})
    ok(J.main(["--dry-run"]) == 1, "a Member_Stats alarm fails the run")
    def _stats_down(rows, values):
        raise OSError("blob down")
    J.fetch_member_stats = _stats_down
    ok(J.main(["--dry-run"]) == 1, "an I/O error in the Member_Stats step fails the run, never a silent skip")
    J.fetch_member_stats = _STATS_OK
    def _boom(rows, values):
        raise OSError("LIS down")
    J.fetch_roster = _boom
    ok(J.main(["--dry-run"]) == 1, "an I/O error in the roster step fails the run, never a silent skip")

    def _bug(rows, values):
        raise TypeError("a code bug")
    J.fetch_roster = _bug
    try:
        J.main(["--dry-run"])
        raised = False
    except TypeError:
        raised = True
    ok(raised, "a code bug in the roster step is not caught: it fails loudly with its own traceback (#105)")

    # write mode: the directory is written BEFORE the roster step, so a roster bug can never hold it back
    written = []
    _real_write = J.members.write_tab
    J.members.write_tab = lambda sheet, rows, tab: written.append(tab) or "ok"

    class _WS:
        def get_all_values(self):
            return [["Bill", "Last Committee"], ["HB1", "House Rules"]]

    class _Sheet:
        def worksheet(self, name):
            return _WS()

    class _GC:
        def open_by_key(self, key):
            return _Sheet()

    import sheets_retry
    _real_auth = sheets_retry.authorize
    sheets_retry.authorize = lambda creds: _GC()
    from google.oauth2 import service_account
    _real_cred = service_account.Credentials.from_service_account_info
    service_account.Credentials.from_service_account_info = staticmethod(lambda info, scopes: None)
    os.environ["GCP_CREDENTIALS"] = "{}"
    try:
        J.main([])
    except TypeError:
        pass
    finally:
        os.environ.pop("GCP_CREDENTIALS", None)
        sheets_retry.authorize = _real_auth
        service_account.Credentials.from_service_account_info = _real_cred
        J.members.write_tab = _real_write
    ok(written == ["Legislators"], f"the directory was written before the roster step failed: {written}")
finally:
    urllib.request.urlopen, J.fetch_roster, J.build = _real_open, _real_fetch, _real_build
    J.fetch_member_stats = _real_stats



class _Tab:
    row_count, col_count = 5, 12

    def __init__(self, mark):
        self.mark, self.rows = mark, [["Chamber"], ["House"]]

    def acell(self, a1):
        return type("Cell", (), {"value": self.mark})()

    def batch_update(self, data, value_input_option=None):
        self.rows = [r for r in data[0]["values"] if any(r)]
        self.mark = data[1]["values"][0][0]


_keep, J.session_copy.keep_members = J.session_copy.keep_members, lambda sheet, state, tab, new, was: "no copy"   # test_session_copy.py tests it
for mark, session, want, left in (('{"list_session": "20271"}', "20281", "20271", 1), ('{"list_session": "20281"}', "20281", "", 2),
                                  ('{"list_session": "20281"}', "20271", "", 2), ("", "20281", "", 2), ("garbage", "20281", "", 2),
                                  ('{"list_session": "20271"}', "", "", 2)):
    tab = _Tab(mark)
    book = type("Book", (), {"worksheet": lambda self, name, t=tab: t})()
    ok(J.drop_older_roster(book, session) == (want, "no copy" if want else "") and len(tab.rows) == left,
       f"saved list marked {mark or 'nothing'}, session {session or 'unknown'}: {'dropped' if want else 'kept'}")
    ok(not want or (tab.rows[0][0] == "Chamber" and tab.mark == ""), "a dropped list leaves its header and no mark")

J.session_copy.keep_members = _keep

print(f"PASS  test_va_roster.py ({_n} checks)")
print(json.dumps({"checks": _n}))
