"""Goldens for states/members.py — sponsor -> member id by seat, and the Legislators directory. Network-free.

Each case is a shape measured on real data (2026-12-19): PA "M. MACKENZIE" at a seat; a mid-session replacement whose
seat now belongs to someone else; Open States dropping a member's earlier role; CA's committee authors with no seat;
VA's delegate-turned-senator with two LIS numbers; PA's own feed as a second source.
Run: python3 test_members.py
"""
import datetime
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from states import members as M  # noqa: E402

_n = 0


def ok(cond, msg):
    global _n
    _n += 1
    if not cond:
        raise AssertionError(msg)


# ── surnames, dates, keys ──────────────────────────────────────────────────────────────────────────────────────────
ok(M.surname("M. MACKENZIE") == "MACKENZIE", "initial + surname")
ok(M.surname("Rouse, Aaron R.") == "ROUSE", "'Last, First' form")
ok(M.surname("ARTHUR L HAYWOOD III") == "HAYWOOD" and M.surname("Rozia A. Henson, Jr.") == "HENSON", "suffixes")
ok(M.surname("Arreguín") == "ARREGUIN", "accents folded")
ok(M.surname("") == "" and M.surname("   ") == "", "no name -> empty")
ok(M.iso_date("2026-01-14T10:00:00Z") == "2026-01-14" and M.iso_date("1/14/2026") == "2026-01-14", "ISO and LIS dates")
ok(M.iso_date("13/40/2026") == "" and M.iso_date("Jan 14") == "", "an unreadable date is '' (counted), never guessed")
ok(M.window(["1/14/2026", "2025-11-17", "junk"], datetime.date(2027, 1, 1)) == ("2025-11-17", "2026-01-14", 1),
   "window over mixed formats; the unreadable one counted")
ok(M.window([], datetime.date(2027, 1, 1)) == ("2027-01-01", "2027-01-01", 0), "no actions yet: today")
pa_rec = {"id": "ocd-person/1", "name": "Aaron Bernstine", "links": [
    {"url": "https://www.palegis.us/house/members/bio/1742/rep-bernstine"},
    {"url": "https://www.legis.state.pa.us/cfdocs/legis/home/member_information/House_bio.cfm?id=1742"}]}
ok(M.pa_keys(pa_rec) == {"1742"}, f"PA member id from links: {M.pa_keys(pa_rec)}")
va_rec = {"id": "ocd-person/2", "name": "Chris Head", "links": [
    {"url": "https://house.vga.virginia.gov/members/H0237"},
    {"url": "https://lis.virginia.gov/cgi-bin/legp604.exe?191+mbr+H237"},
    {"url": "https://apps.senate.virginia.gov/Senator/memberpage.php?id=S122"}]}
ok(M.va_keys(va_rec) == {"H0237", "S0122"}, f"VA LIS numbers, H237 == H0237: {M.va_keys(va_rec)}")
ok(M.ocd_keys({"id": "ocd-person/3"}) == {"ocd-person/3"}, "CA uses the Open States person id")


# ── people and the seat directory ──────────────────────────────────────────────────────────────────────────────────
def rec(pid, name, family, roles, key_url, aliases=(), party="Republican", offices=()):
    return {"id": pid, "name": name, "family_name": family, "party": [{"name": party}],
            "roles": [{"type": t, "district": d, "start_date": s, "end_date": e} for t, d, s, e in roles],
            "other_names": [{"name": a} for a in aliases], "links": [{"url": key_url}],
            "offices": list(offices)}


watro = M.person(rec("ocd-person/w", "Dane Watro", "Watro", [("lower", "116", "2023-01-03", None)],
                     "https://www.palegis.us/house/members/bio/1900/x",
                     offices=[{"classification": "capitol", "address": "Room 1", "voice": "717-555-0100"}]), M.pa_keys)
mack = M.person(rec("ocd-person/m", "Milou Mackenzie", "Mackenzie", [("lower", "131", "2019-01-01", "2026-11-30")],
                    "https://www.palegis.us/house/members/bio/1800/x", aliases=["M. Mackenzie"]), M.pa_keys)
sabih = M.person(rec("ocd-person/s", "Meriam Sabih", "Sabih", [("lower", "131", "2026-12-01", None)],
                     "https://www.palegis.us/house/members/bio/2100/x", party="Democratic"), M.pa_keys)
schmitt = M.person(rec("ocd-person/sc", "Lou Schmitt", "Schmitt", [("lower", "79", "2021-01-01", "2025-03-01")],
                       "https://www.palegis.us/house/members/bio/1700/x"), M.pa_keys)
verobish = M.person(rec("ocd-person/v", "Andrea Verobish", "Verobish", [("lower", "79", "2025-03-20", None)],
                        "https://www.palegis.us/house/members/bio/2000/x", party="Democratic"), M.pa_keys)
twin_a = M.person(rec("ocd-person/ta", "Ann Smith", "Smith", [("upper", "5", "2025-01-01", "2025-06-01")],
                      "https://www.palegis.us/senate/members/bio/3000/x"), M.pa_keys)
twin_b = M.person(rec("ocd-person/tb", "Bob Smith", "Smith", [("upper", "5", "2025-06-02", None)],
                      "https://www.palegis.us/senate/members/bio/3001/x"), M.pa_keys)
oldjones = M.person(rec("ocd-person/oj", "Earlier Jones", "Jones", [("lower", "98", "2015-01-01", "2020-11-30")],
                        "https://www.palegis.us/house/members/bio/1100/x"), M.pa_keys)
nokey = M.person(rec("ocd-person/nk", "No Key", "Key", [("upper", "9", "2020-01-01", None)], "https://example.org/"),
                 M.pa_keys)
ok(M.person({"name": "x"}, M.pa_keys) is None and M.person("not a dict", M.pa_keys) is None, "unreadable -> None")
ok(watro.party == "R" and sabih.party == "D" and watro.offices[0]["phone"] == "717-555-0100", "party + offices")

D = M.Directory([watro, mack, sabih, schmitt, verobish, twin_a, twin_b, nokey, oldjones], "2025-01-07", "2026-11-20")
ok(D.resolve("House", "116", "WATRO") == ("1900", ""), "a seat + its surname links")
ok(D.resolve("House", "131", "M. MACKENZIE") == ("1800", ""), "the 2025-26 holder, not the member-elect (window)")
ok(D.resolve("House", "079", "SCHMITT") == ("1700", "") and D.resolve("House", "79", "VEROBISH") == ("2000", ""),
   "a mid-session replacement: both people linked, each by surname, district zero-padding ignored")
ok(D.resolve("House", "98", "T. JONES") == ("", "no_seat"),
   "nobody in the WINDOW held the seat -> no_seat (an earlier Jones there in 2015-20 is never linked)")
ok(D.resolve("House", "116", "JONES") == ("", "name_mismatch"), "someone else's seat -> refused, never linked")
ok(D.resolve("House", "116", "") == ("", "no_name"), "a vacancy row with no name -> no_name")
ok(D.resolve("", "", "Committee on Budget") == ("", "no_seat_in_source"), "a committee author: no seat in the source")
ok(D.resolve("Senate", "5", "SMITH") == ("", "ambiguous"), "two same-surname holders of one seat -> refused")
ok(D.resolve("Senate", "9", "KEY") == ("", "no_member_id"), "a person with no state id -> refused")

# link_records fills in place, counts every refusal, and the second source can veto
records = [{"bill": "HB1", "patron_id": "", "copatrons": [{"name": "JONES", "member_id": ""},
                                                           {"name": "M. MACKENZIE", "member_id": ""}]},
           {"bill": "HB2", "patron_id": "", "copatrons": []}]
seats = {"HB1": [("House", "116", "WATRO"), ("House", "98", "T. JONES"), ("House", "131", "M. MACKENZIE")],
         "HB2": [("House", "79", "VEROBISH")]}
st = M.link_records(records, seats, D, check=lambda ch, d, n: "9999" if n == "VEROBISH" else "")
ok(records[0]["patron_id"] == "1900" and records[0]["copatrons"][1]["member_id"] == "1800", "chief + co-sponsor")
ok(records[0]["copatrons"][0]["member_id"] == "", "an unlinked co-sponsor stays blank")
ok(records[1]["patron_id"] == "" and st["members_sources_disagree"] == 1, "the two sources disagree -> refused")
ok(st["members_sponsor_seats"] == 4 and st["members_linked"] == 2 and st["members_unlinked"] == 2
   and st["members_unlinked_by_reason"] == {"no_seat": 1, "sources_disagree": 1}, f"census: {st}")
ok(M.link_records([{"bill": "HB9", "patron_id": "", "copatrons": None}], {}, D)["members_sponsor_seats"] == 0,
   "a bill with no seats is left alone")

# ── the Legislators rows ───────────────────────────────────────────────────────────────────────────────────────────
rows = M.legislator_rows(D, datetime.date(2026, 12, 19), {"1700"}, "2026-12-19T00:00:00Z")
ok(rows[0] == M.LEGISLATORS_HEADER, "header")
by = {r[0]: r for r in rows[1:]}
ok(by["1800"][5] == "no" and by["2100"][5] == "yes", "serving: the outgoing member no, the member-elect yes")
ok(by["1700"][5] == "no" and "1700" in by, "a replaced member is kept (linked from a bill)")
ok(by["2100"][2:4] == ["House", "131"], "the seat shown is the latest held")
va = M.person(va_rec | {"family_name": "Head", "roles": [
    {"type": "lower", "district": "17", "start_date": "2012-01-11", "end_date": "2024-01-09"},
    {"type": "upper", "district": "3", "start_date": "2024-01-10"}]}, M.va_keys)
rv = M.legislator_rows(M.Directory([va], "2026-01-01", "2026-03-01"), datetime.date(2026, 12, 19), set(), "t")
ok(len(rv) == 2 and rv[1][0] == "S0122" and rv[1][8] == '["H0237"]',
   f"one row per person, under the id of the chamber they sit in now; the old id kept: {rv[1:]}")

# ── Chamber Since: unbroken service in the chamber held today (owner 2026-12-20: "delegate since", no "or earlier") ──
R = lambda ch, s, e="": (ch, "1", s, e)
ok(M.chamber_since([R("House", "2022-01-12", "2024-01-08"), R("House", "2024-01-10")], "House", "2026-12-20")
   == "2022-01-12", "a new district after redistricting is the same unbroken service (VA: Mike Cherry, since 2022)")
ok(M.chamber_since([R("House", "2020-01-08", "2021-12-31"), R("House", "2024-01-10")], "House", "2026-12-20")
   == "2024-01-10", "a two-year break starts the count again (VA: Josh Cole)")
ok(M.chamber_since([R("House", "", "2024-01-08"), R("House", "2024-01-10")], "House", "2026-12-20") == "",
   "a joined role with no start date: not on record, never a guessed year")
ok(M.chamber_since([R("House", "2018-01-10", "2024-01-09"), R("Senate", "2024-01-10")], "Senate", "2026-12-20")
   == "2024-01-10", "service in the other chamber does not count (Senator since 2024)")
ok(M.chamber_since([R("House", "2018-01-10", "2020-01-01")], "House", "2026-12-20") == "", "not serving: blank")
ok(M.chamber_since([R("House", "2023"), R("Senate", "2011-01-05", "2022-11-30")], "House", "2026-12-20") == ""
   and M.chamber_since([R("House", "2022-12-01"), R("House", "2011", "2022-11")], "House", "2026-12-20") == "",
   "a date that is only a year or month: not on record, and the bill job does not stop")
em = M.person(va_rec | {"email": " del@house.virginia.gov "}, M.va_keys)
ok(em.email == "del@house.virginia.gov" and M.person(va_rec, M.va_keys).email == "", "email read and trimmed")
g = M.directory_gaps(rv)
ok(g["members_serving"] == 1 and g["members_since_unknown"] == 0 and rv[1][12] == "2024-01-10",
   f"gaps counted over serving members: {g} {rv[1]}")

# ── load_people: a missing checkout raises; a bad file is counted ──────────────────────────────────────────────────
with tempfile.TemporaryDirectory() as tmp:
    try:
        M.load_people(tmp, M.pa_keys)
        ok(False, "a missing checkout must raise")
    except FileNotFoundError:
        ok(True, "no checkout is not 'no members'")
    os.makedirs(os.path.join(tmp, "legislature"))
    os.makedirs(os.path.join(tmp, "retired"))
    with open(os.path.join(tmp, "legislature", "a.yml"), "w", encoding="utf-8") as f:
        f.write("id: ocd-person/a\nname: Dane Watro\nfamily_name: Watro\nroles:\n- type: lower\n  district: '116'\n"
                "  start_date: 2023-01-03\nlinks:\n- url: https://www.palegis.us/house/members/bio/1900/x\n")
    with open(os.path.join(tmp, "retired", "b.yml"), "w", encoding="utf-8") as f:
        f.write("id: [unclosed\n")
    ppl, bad = M.load_people(tmp, M.pa_keys)
    ok(len(ppl) == 1 and ppl[0].keys == {"1900"} and ppl[0].roles[0][2] == "2023-01-03" and bad == ["b.yml"],
       f"YAML dates read as ISO text; the broken file counted: {ppl} {bad}")

# ── write_tab: an empty directory never replaces the tab (#178) ────────────────────────────────────────────────────
import gspread  # noqa: E402


class WS:
    """A worksheet as a grid: `update` writes the rectangle it is given (or fails when told to); there is no
    clear, so a writer that relies on one fails here."""
    def __init__(self, values=None):
        self.values = [list(r) for r in (values or [["old"]])]
        self.row_count, self.col_count, self.fail, self.writes = 10, 11, False, 0

    def resize(self, rows, cols):
        self.row_count, self.col_count = rows, cols

    def batch_update(self, data, value_input_option=None):   # sheet_replace sends ONE request (audit #179)
        if self.fail:
            raise gspread.exceptions.APIError(type("R", (), {"json": lambda s: {}, "text": "x", "status_code": 500})())
        self.writes += 1
        for d in data:
            assert d["range"].startswith("A1"), d["range"]
            self._put(d["values"])

    def _put(self, values):
        grid = self.values + [[] for _ in range(max(0, len(values) - len(self.values)))]
        for i, r in enumerate(values):
            grid[i] = list(r) + grid[i][len(r):]
        self.values = grid

    def update(self, values, range_name, value_input_option):
        if self.fail:
            raise gspread.exceptions.APIError(type("R", (), {"json": lambda s: {}, "text": "x", "status_code": 500})())
        self.writes += 1
        grid = self.values + [[] for _ in range(max(0, len(values) - len(self.values)))]
        for i, r in enumerate(values):
            grid[i] = list(r) + grid[i][len(r):]
        self.values = grid

    def live(self):
        return [r for r in self.values if any(c != "" for c in r)]


class Sheet:
    def __init__(self, has):
        self.tabs = {"Legislators": WS()} if has else {}

    def worksheet(self, name):
        if name not in self.tabs:
            raise gspread.exceptions.WorksheetNotFound(name)
        return self.tabs[name]

    def add_worksheet(self, title, rows, cols):
        self.tabs[title] = WS([])
        return self.tabs[title]


sh = Sheet(True)
ok(M.write_tab(sh, [M.LEGISLATORS_HEADER], "Legislators").startswith("empty") and sh.tabs["Legislators"].values ==
   [["old"]], "header only -> not written, the previous tab stays")
ok(M.write_tab(sh, rows, "Legislators") == "ok" and sh.tabs["Legislators"].live() == rows, "a directory is written")
ok(sh.tabs["Legislators"].writes == 1, "the replace is one write")
sh2 = Sheet(False)
ok(M.write_tab(sh2, rows, "Legislators") == "ok" and sh2.tabs["Legislators"].live() == rows, "first run creates it")
# Codex, PR #314: a failed write must leave the last directory whole, and a shorter list must not leave stale members.
longer = rows + [["X%d" % i, "Stale %d" % i] + [""] * (len(M.LEGISLATORS_HEADER) - 2) for i in range(5)]
sh3 = Sheet(True)
M.write_tab(sh3, longer, "Legislators")
sh3.tabs["Legislators"].fail = True
try:
    M.write_tab(sh3, rows, "Legislators")
    ok(False, "a failed write must raise to the caller")
except gspread.exceptions.APIError:
    ok(sh3.tabs["Legislators"].live() == longer, "a failed write leaves the previous directory whole")
sh3.tabs["Legislators"].fail = False
ok(M.write_tab(sh3, rows, "Legislators") == "ok" and sh3.tabs["Legislators"].live() == rows,
   "a shorter directory clears the stale members below it, in the same write")

# ── a missing checkout is a counted, red signal, not a status string (Gemini, PR #314) ─────────────────────────────
for pdir in (None, os.path.join(tempfile.gettempdir(), "no-such-openstates-checkout-314")):
    st = M.link_state([], {}, pdir, M.pa_keys, datetime.date(2026, 12, 19), "2026-12-19T00:00:00Z", {}, label="T")
    ok(st.get("members_directory_missing") == 1 and st["members_status"].startswith("failed"),
       f"no checkout ({pdir}) -> members_directory_missing = 1: {st}")

print(f"members: {_n} checks passed")
