"""Goldens for tools/verification/shape_watch.py — the forward-looking shape check, network-free.

Each FAILURE case is a past incident's shape, replayed on a synthetic tab (the audit number says which); each QUIET
case is healthy change that must never fail (growth, a new session, a meeting passing, a session's first "signed").
Run: python3 test_shape_watch.py
"""
import copy
import json
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools", "verification"))
import shape_watch as S  # noqa: E402

_checks = 0


def ok(cond, msg):
    global _checks
    _checks += 1
    if not cond:
        raise AssertionError(msg)


HEADER = ["Bill", "Title", "Status (LIS)", "Outcome", "Patron", "Patron ID", "Chamber", "Crossed Over",
          "Last Committee", "Referrals", "Last Action", "Latest Vote (JSON)", "Upcoming (JSON)", "History (JSON)",
          "Data As Of (UTC)", "Source", "House Floor", "Senate Floor"]
ENUMS = S.load_site_enums()   # the real web/src/data/types.ts — the check reads the site's own vocabulary


def tab(n=100, session="20271", asof="2026-12-18T19:00:00Z", committee=True, upcoming=None, outcome="in_progress",
        hist='[{"action": "Referred", "date": "2026-12-01"}]', extra_rows=0):
    payload = json.dumps({"session_code": session, "universe_count": n + extra_rows})
    rows = []
    for i in range(n + extra_rows):
        new = i >= n                                    # a freshly prefiled bill: no committee, no history yet
        rows.append([f"HB{i + 1}", f"Title {i}", "In Committee", outcome, "Smith", "H1", "House", "no",
                     "" if (new or not committee) else "House Rules", "1", "Referred",
                     '{"tally": "", "date": ""}', upcoming(i) if upcoming else "[]",
                     "[]" if new else hist, asof, "LIS", "", ""])
    return [HEADER + ["", payload]] + rows


def history_of(k, **kw):
    """k earlier publishes of the same tab, each with its own as-of stamp (and flags set as the job would)."""
    out = []
    for j in range(k):
        p = S.profile(tab(asof=f"2026-12-{j + 1:02d}T10:00:00Z", **kw))
        S.judge(p, list(out), ENUMS)
        out.append(p)
    return out


def verdict(values, history):
    p = S.profile(values)
    f, n = S.judge(p, history, ENUMS)
    return p, f, n


# ── the site's vocabulary is read from its source ─────────────────────────────────────────────────────────────────
ok({"signed", "in_progress", "carried_over", "adopted"} <= ENUMS["Outcome"], f"Outcome enum read: {ENUMS['Outcome']}")
ok(ENUMS["Chamber"] == {"House", "Senate"}, "Chamber enum read")
ok(ENUMS["FloorEvent"] == {"", "passed", "defeated"}, "FloorEvent enum read")
e = S.site_enums('export type A = "x" | "y";\n// export type B = "z";\n/* export type C = "q"; */\nexport type D = { a: 1 };')
ok(e == {"A": {"x", "y"}}, f"commented-out and object types are not enums: {e}")

# ── the profile ───────────────────────────────────────────────────────────────────────────────────────────────────
p = S.profile(tab())
ok(p["rows"] == 100 and p["session"] == "20271" and p["asof"] == "2026-12-18T19:00:00Z", f"profile basics {p}")
ok(p["cols"]["Latest Vote (JSON)"]["filled"] == 0, "a JSON object of blanks is empty, not filled (CA's no-vote)")
ok(p["cols"]["Upcoming (JSON)"]["filled"] == 0, "[] is empty")
ok(p["cols"]["Outcome"]["vocab"] == {"in_progress": 100}, "short-list columns keep their values")
ok("vocab" not in p["cols"]["Bill"], "a column of unique values is not a short list")
ok(S.meaningful('{"a": [], "b": ""}', True) is False and S.meaningful("{bad", True) is None, "meaningful()")
ok(S._session_key("2025_0") == (2025, 0) and S._session_key("20271") == (20271,), "session keys")

# ── quiet: healthy change never fails ─────────────────────────────────────────────────────────────────────────────
h = history_of(10)
_, f, n = verdict(tab(asof="2026-12-19T10:00:00Z"), h)
ok(f == [], f"an unchanged publish passes: {f}")
_, f, n = verdict(tab(asof="2026-12-19T10:00:00Z", extra_rows=300), h)
ok(f == [], f"300 new prefiled bills (no committee, no history) is growth, not a drop: {f}")
_, f, n = verdict(tab(session="20281", n=40, asof="2027-12-01T10:00:00Z"), h)
ok(f == [] and any("new session" in x for x in n), f"a new session starts learning again, never fails: {f} {n}")


def up(i):
    return '[{"date": "2026-12-20", "committee": "Rules"}]' if i < 60 else "[]"


hu = history_of(10, upcoming=up)
_, f, n = verdict(tab(asof="2026-12-21T10:00:00Z"), hu)
ok(f == [], f"meetings that passed empty the Upcoming column by nature: {f}")
_, f, n = verdict(tab(asof="2026-12-19T10:00:00Z", outcome="signed"), h)
ok(f == [] and any("first time seen in Outcome" in x for x in n), f"a session's first 'signed' is INFO: {f} {n}")
_, f, n = verdict(tab(), [])
ok(f == [] and any("learning" in x for x in n), "no history: invariants only, says it is learning")
# a repeated read of the SAME publish is one observation (guard runs 4x a day; the job may publish once)
same = [S.profile(tab()) for _ in range(12)]
ok(len(S._publishes(same, "20271")) == 1, "twelve reads of one publish are one publish")

# ── failures: past incidents replayed ─────────────────────────────────────────────────────────────────────────────
# #163: the session read backwards (VA 2026-12-10 published 20251 after 20261 — the one in-session drop in history)
_, f, _ = verdict(tab(session="20261", asof="2026-12-19T10:00:00Z"), h)
ok(any("went backwards" in x for x in f), f"#163 session backwards: {f}")
ok(any("went backwards" in x for x in verdict(tab(session="2024_0"), history_of(3, session="2025_0"))[1]),
   "PA-style session codes compare too")
# #161 / #154: an outcome the site does not know (it would show "in progress", silently)
_, f, _ = verdict(tab(outcome="enacted", asof="2026-12-19T10:00:00Z"), h)
ok(any("cannot show" in x and "enacted" in x for x in f), f"#161 unknown outcome: {f}")
# a state with no site (NY): its "unknown_structural" outcome is reported, not failed
p_ny = S.profile(tab(outcome="unknown_structural"))
f, n = S.judge(p_ny, [], ENUMS, has_site=False)
ok(f == [] and any("no site yet" in x and "unknown_structural" in x for x in n), f"no-site state: {f} {n}")
# #152 / #147 / #164 / #171: a column read as empty
_, f, _ = verdict(tab(committee=False, asof="2026-12-19T10:00:00Z"), h)
ok(any("Last Committee is empty" in x for x in f), f"#152 a column read as empty: {f}")
# ...and it KEEPS failing while it stays empty (a break must not excuse itself after one run)
p1, f1, _ = verdict(tab(committee=False, asof="2026-12-19T10:00:00Z"), h)
_, f2, _ = verdict(tab(committee=False, asof="2026-12-19T11:00:00Z"), h + [p1])
ok(any("Last Committee is empty" in x for x in f2), f"still empty next publish -> still failing: {f2}")
# a truncated download / a failed read published as data (#171, #168's shape): the list shrinks
_, f, _ = verdict(tab(n=60, asof="2026-12-19T10:00:00Z"), h)
ok(any("shrank" in x for x in f), f"in-session shrink: {f}")
_, f, _ = verdict([HEADER + ["", json.dumps({"session_code": "20271", "universe_count": 0})]], h)
ok(any("has no rows" in x for x in f), f"an empty publish: {f}")
# ...and it never un-sticks: the bill job keeps every bill it published, so a shorter list is our loss, not the source's
hs = list(h)
for j, stamp in enumerate(["2026-12-19T10:00:00Z", "2026-12-19T11:00:00Z", "2026-12-19T12:00:00Z"]):
    p, f, n = verdict(tab(n=95, asof=stamp), hs)
    hs.append(p)
ok(any("shrank" in x for x in f), f"PLANTED: the same lower count x3 publishes still fails: {f} {n}")
# a partial fill drop on a column that never fell (learned) — and it persists across publishes
half = [r[:] for r in tab(asof="2026-12-19T10:00:00Z")]
for r in half[1:51]:
    r[8] = ""
p1, f, _ = verdict(half, h)
ok(any("Last Committee filled in 50" in x for x in f), f"learned fill drop: {f}")
half2 = copy.deepcopy(half)
for r in half2[1:]:
    r[14] = "2026-12-19T11:00:00Z"
_, f, _ = verdict(half2, h + [p1])
ok(any("Last Committee filled in 50" in x for x in f), f"the drop keeps failing next publish (flags): {f}")
# ...and past the learning window: LEARN_MIN+ broken publishes never become the reference (Codex #319, same class)
hb = h + [p1]
for k in range(S.LEARN_MIN + 2):
    hk = copy.deepcopy(half)
    for r in hk[1:]:
        r[14] = f"2026-12-2{k // 10}T{k % 10:02d}:00:00Z"
    pk, f, _ = verdict(hk, list(hb))
    hb.append(pk)
ok(any("Last Committee filled in 50 rows, down from 100" in x for x in f),
   f"a drop longer than the window still fails against the last healthy level: {f}")
# ...but not while learning: reported, not failed
_, f, n = verdict(half, history_of(4))
ok(f == [] and any("would flag" in x for x in n), f"learning: held, not failed: {f} {n}")
# PLANTED: a column that has fallen before gets no excuse for a real loss
hv = history_of(6) + [S.profile(tab(committee=True, asof="2026-12-07T10:00:00Z", n=100))]
dip = [r[:] for r in tab(asof="2026-12-08T10:00:00Z")]
for r in dip[1:21]:
    r[8] = ""
pd, _, _ = verdict(dip, [])          # a dip that the guard did NOT flag (seen while learning)
hv += [pd] + history_of(3)[-1:]
hv[-1]["asof"] = "2026-12-09T10:00:00Z"
_, f, n = verdict(half, hv)
ok(any("Last Committee filled in 50 rows" in x for x in f), f"an earlier dip excuses nothing: {f} {n}")
# #155: a blank chamber (the site would guess one from the bill number) / a blank outcome
nochamber = tab(asof="2026-12-19T10:00:00Z")
for r in nochamber[1:7]:
    r[6] = ""
ok(any("6 row(s) have no Chamber" in x for x in verdict(nochamber, h)[1]), "#155 blank chamber, invariant")
ok(any("have no Chamber" in x for x in verdict(nochamber, [])[1]), "...even with no history (not learned)")
# invariants
dup = tab(asof="2026-12-19T10:00:00Z")
dup.append(dup[1][:])
ok(any("Bill value(s) appear more than once" in x for x in verdict(dup, h)[1]), "duplicate bill numbers")
blank = tab(asof="2026-12-19T10:00:00Z")
blank[5][0] = ""
ok(any("row(s) have no Bill" in x for x in verdict(blank, h)[1]), "blank bill number")
bad = tab(asof="2026-12-19T10:00:00Z")
bad[3][13] = '[{"action": "Referred"'
ok(any("not readable JSON" in x for x in verdict(bad, h)[1]), "unparseable JSON cell")
gone = [r[:13] + r[14:] for r in tab(asof="2026-12-19T10:00:00Z")]
ok(any("column(s) gone" in x and "History (JSON)" in x for x in verdict(gone, h)[1]), "a column removed/renamed")
flag = tab(asof="2026-12-19T10:00:00Z")
flag[2][7] = "Yes"
ok(any("Crossed Over" in x for x in verdict(flag, h)[1]), "a yes/no flag the site would read as no")


# ── a failed run is never the baseline (PR #313 review: Codex P1) ────────────────────────────────────────────────
# the session read backwards twice in a row: the second run must fail too, not compare against the first bad one
pb1, f1, _ = verdict(tab(session="20261", asof="2026-12-19T10:00:00Z"), h)
pb2, f2, _ = verdict(tab(session="20261", asof="2026-12-19T11:00:00Z"), h + [pb1])
ok(pb1["bad"] == ["session"] and any("went backwards" in x for x in f2), f"backwards session keeps failing: {f2}")
_, f3, _ = verdict(tab(session="20261", asof="2026-12-19T12:00:00Z"), h + [pb1, pb2])
ok(any("went backwards" in x for x in f3), "...with no un-stick: a session never legitimately goes back")
_, f4, n4 = verdict(tab(asof="2026-12-19T13:00:00Z"), h + [pb1, pb2])
ok(f4 == [] and not any("new session" in x for x in n4), f"the right session again passes, quietly: {f4} {n4}")
# a column our own code still writes keeps failing, however often it repeats; one we took out of the code is accepted at once
seen = list(h)
for i in range(12):
    p = S.profile([r[:13] + r[14:] for r in tab(asof=f"2026-12-19T{i + 10}:00:00Z")])
    f, _ = S.judge(p, seen, written={"History (JSON)"})
    ok(any("column(s) gone" in x and "History (JSON)" in x for x in f), f"PLANTED: a lost column rings on run {i + 1}: {f}")
    seen.append(p)
p = S.profile([r[:13] + r[14:] for r in tab(asof="2026-12-20T10:00:00Z")])
f, n = S.judge(p, seen, written=set())
ok(f == [] and any("no job writes them" in x for x in n), f"a column taken out on purpose: {f} {n}")
W = S.written_columns()
ok({"History (JSON)", "Member ID", "Title"} <= W and "Made Up" not in W, "the names come from the code that writes the tabs")

# ── the high-water mark is the session's highest, for as long as the session lasts ───────────────────────────────
_, f, _ = verdict(tab(n=96, asof="2026-12-19T13:00:00Z"), hs)
ok(any("down from 100" in x for x in f), f"96 after 95 is still four bills short of 100: {f}")
_, f, _ = verdict(tab(n=100, asof="2026-12-19T14:00:00Z"), hs)
ok(not any("shrank" in x for x in f), f"all 100 back: clear at once: {f}")

# ── a site value is checked whatever its length or how many there are (Codex P2) ─────────────────────────────────
longo = tab(asof="2026-12-19T10:00:00Z")
longo[4][3] = "awaiting governor action after enrolled bill returned with amendments"   # > VOCAB_LEN
pl, f, _ = verdict(longo, h)
ok("vocab" not in pl["cols"]["Outcome"] and any("cannot show" in x and "awaiting governor" in x for x in f),
   f"a long invalid Outcome fails though the INFO vocab is dropped: {f}")
many = tab(asof="2026-12-19T10:00:00Z")
for i, r in enumerate(many[1:]):
    r[3] = f"code_{i}"                                   # 100 distinct values: past VOCAB_MAX and SITE_VALS_MAX
pm, f, _ = verdict(many, h)
ok(any("cannot show" in x and "more cell(s)" in x for x in f), f"100 distinct outcomes fail, the excess counted: {f}")
ok(pm["site_vals"]["Outcome"]["more"] == 100 - S.SITE_VALS_MAX, "the excess is counted, not dropped")
wideo = tab(asof="2026-12-19T10:00:00Z")
wideo[9][3] = "enacted"
old_max, S.PROFILE_MAX_CHARS = S.PROFILE_MAX_CHARS, 100      # force the cell-size trim
pw = S.profile(wideo)
S.PROFILE_MAX_CHARS = old_max
ok(not any("vocab" in c for c in pw["cols"].values()), "the trim dropped every INFO vocab")
ok(any("enacted" in x for x in S.judge(pw, h, ENUMS)[0]), "...and the site values still fail the bad Outcome")

# ── history rows round-trip; a foreign row is counted, not fatal ─────────────────────────────────────────────────
NOW = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)
p, f, n = verdict(tab(), h)
row = S.history_row(NOW, p, f, n, "Bill_Tracker")
back, badn = S.read_history([S.HISTORY_HEADER, row, ["x", "", "", "", "{not json", "", "Bill_Tracker"],
                                 S.history_row(NOW, p, f, n, "Committee_Roster")], "Bill_Tracker")
ok(len(back) == 1 and badn == 1 and back[0]["rows"] == 100, f"history round trip ({len(back)}, {badn})")
ok(S.read_history([["Something", "else"]], "Bill_Tracker")[1] == 1, "a tab that is not ours: counted unreadable")
ok(len(S.read_history([S.HISTORY_HEADER, row], "Committee_Roster")[0]) == 0, "each tab reads only its own history")
g = S.guard_row(["x"], ["y"], 2)
ok(g["state"] == "failing" and g["check"] == "check:shape" and g["detail"].startswith("2 unreadable"), f"guard row {g}")
ok(S.guard_row([], [])["state"] == "ok", "no findings -> ok")
ok(S.unknown_row("boom")["state"] == "unknown", "could not run -> unknown, never ok")
# the profile always fits in one Sheets cell
wide = tab()
for i, r in enumerate(wide[1:]):
    r[2] = f"status {i % 25}"
ok(len(json.dumps(S.profile(wide))) <= S.PROFILE_MAX_CHARS, "profile fits a cell")

# ── the I/O path, on a fake spreadsheet (no network) ─────────────────────────────────────────────────────────────
import gspread  # noqa: E402


class FakeWS:
    def __init__(self, values):
        self.values = values

    def get_all_values(self):
        return [r[:] for r in self.values]

    def update(self, values, range_name, value_input_option):
        self.values = [list(v) for v in values] + self.values[len(values):]

    def append_row(self, row, value_input_option):
        self.values.append(list(row))

    def delete_rows(self, start, end):
        del self.values[start - 1:end]


class FakeSheet:
    def __init__(self, tabs):
        self.tabs = tabs

    def worksheet(self, name):
        if name not in self.tabs:
            raise gspread.exceptions.WorksheetNotFound(name)
        return self.tabs[name]

    def add_worksheet(self, title, rows, cols):
        self.tabs[title] = FakeWS([])
        return self.tabs[title]


sheet = FakeSheet({"Bill_Tracker": FakeWS(tab())})
r = S.run(lambda _id: sheet, "id", "Bill_Tracker", NOW, (OSError,), write=False)
ok(S.HISTORY_TAB not in sheet.tabs and r["state"] == "ok", "dry run writes nothing")
r = S.run(lambda _id: sheet, "id", "Bill_Tracker", NOW, (OSError,))
ok(sheet.tabs[S.HISTORY_TAB].values[0] == S.HISTORY_HEADER and len(sheet.tabs[S.HISTORY_TAB].values) == 2,
   "first run creates the history tab with one profile")
old_keep, S.HISTORY_KEEP = S.HISTORY_KEEP, 3
for _ in range(5):
    S.run(lambda _id: sheet, "id", "Bill_Tracker", NOW, (OSError,))
ok(len(sheet.tabs[S.HISTORY_TAB].values) == 1 + 3, f"history capped ({len(sheet.tabs[S.HISTORY_TAB].values)})")
S.HISTORY_KEEP = old_keep
foreign = FakeSheet({"Bill_Tracker": FakeWS(tab()), S.HISTORY_TAB: FakeWS([["mine", "not yours"]])})
r = S.run(lambda _id: foreign, "id", "Bill_Tracker", NOW, (OSError,))
ok(foreign.tabs[S.HISTORY_TAB].values == [["mine", "not yours"]] and "not written" in r["detail"],
   "a Shape_History tab we did not write is never overwritten")
ok(S.run(lambda _id: FakeSheet({}), "id", "Bill_Tracker", NOW, (OSError,))["state"] == "failing", "missing tab fails")
empty = FakeSheet({"Bill_Tracker": FakeWS(tab()), S.HISTORY_TAB: FakeWS([])})
r = S.run(lambda _id: empty, "id", "Bill_Tracker", NOW, (OSError,))
ok(empty.tabs[S.HISTORY_TAB].values[0] == S.HISTORY_HEADER and len(empty.tabs[S.HISTORY_TAB].values) == 2
   and "not written" not in r["detail"], "an EMPTY Shape_History tab is started (header + profile), not refused")


def boom(_id):
    raise OSError("network down")


ok(S.run(boom, "id", "Bill_Tracker", NOW, (OSError,))["state"] == "unknown", "an unreadable sheet -> unknown")

# a second watched tab (PA's roster): its own row, its own history, no site rules, its first column repeats
ROSTER = [["Chamber", "CommitteeKey", "Committee", "MemberId", "Member", "Party", "District", "Role"]] + \
    [["House", f"House C{i % 20}", f"C{i % 20}", str(i), f"M {i}", "D", str(i), ""] for i in range(200)]
rs = FakeSheet({"Bill_Tracker": FakeWS(tab()), "Committee_Roster": FakeWS(ROSTER)})
for k in range(4):
    r = S.run(lambda _id: rs, "id", "Committee_Roster", NOW, (OSError,), bill_tab=False)
ok(r["check"] == "check:shape:Committee_Roster" and r["state"] == "ok", f"roster watched on its own row: {r}")
rs.tabs["Committee_Roster"] = FakeWS(ROSTER[:1])   # 2026-12-02: the feed answered with nobody
r = S.run(lambda _id: rs, "id", "Committee_Roster", NOW, (OSError,), bill_tab=False)
ok(r["state"] == "failing" and "no rows" in r["detail"], f"#178 the roster emptied -> failing: {r['detail']}")
hist_tabs = {row[6] for row in rs.tabs[S.HISTORY_TAB].values[1:]}
ok(hist_tabs == {"Committee_Roster"}, f"history rows carry their tab: {hist_tabs}")

# ── joins between tabs (2026-12-19): every id the bill tab points at must resolve where the site looks it up ────────
LEG = [["Member ID", "Name", "Chamber", "District", "Party", "Serving", "Offices (JSON)", "Links (JSON)",
        "Other IDs (JSON)", "Source", "Data As Of (UTC)"],
       ["H1", "Smith", "House", "1", "D", "yes", "[]", "{}", '["S9"]', "x", "t"]]
RST = [ROSTER[0], ["House", "House Rules", "Rules", "H1", "Smith", "D", "1", "Chair"]]
TARGETS = {"Legislators": LEG, "Committee_Roster": RST}

js = S.join_stats(tab(n=10), TARGETS)
ok(js["sponsor -> Legislators"] == {"refs": 10, "unresolved": 0, "sample": []}, f"sponsors resolve: {js}")
ok(js["committee -> Committee_Roster"]["unresolved"] == 0, "committees resolve by exact key")
ok("co-sponsor -> Legislators" not in js, "a column the tab lacks is not judged")
ok(S.join_stats(tab(n=3), {"Legislators": None, "Committee_Roster": RST}).keys() == {"committee -> Committee_Roster"},
   "a target tab that does not exist: that join is not judged")
ok(S.join_stats(tab(n=3), {"Legislators": [["Name"], ["Smith"]], "Committee_Roster": None}) == {},
   "a target without its key column: not judged")
cop = [HEADER + ["Co-Patrons (JSON)"]] + [r[:len(HEADER)] + ['[{"member_id": "S9"}, {"member_id": "X7"}, {}]']
                                          for r in tab(n=2)[1:]]
jc = S.join_stats(cop, TARGETS)["co-sponsor -> Legislators"]
ok(jc["refs"] == 4 and jc["unresolved"] == 2 and jc["sample"] == ["X7"],
   f"co-sponsors read from the JSON list; an Other ID resolves; a blank entry is no reference: {jc}")
blank = tab(n=4)
blank[1][5] = ""
ok(S.join_stats(blank, TARGETS)["sponsor -> Legislators"]["refs"] == 3, "a blank Patron ID is not a reference")


def joined(values, targets, history):
    p = S.profile(values)
    p["joins"] = S.join_stats(values, targets)
    f, n = S.judge(p, history, ENUMS)
    return p, f, n


def jhist(k, targets=TARGETS, n=100):
    out = []
    for j in range(k):
        p, _, _ = joined(tab(n=n, asof=f"2026-12-{j + 1:02d}T10:00:00Z"), targets, list(out))
        out.append(p)
    return out


# the padding class (#114, #119, #127, #132): the directory starts writing "H01" where bills say "H1" -> 0% at once
h3 = jhist(3)
padded = {"Legislators": [LEG[0], ["H01"] + LEG[1][1:8] + ["[]"] + LEG[1][9:]], "Committee_Roster": RST}
p, f, n = joined(tab(asof="2026-12-20T10:00:00Z"), padded, h3)
ok(any("sponsor -> Legislators: 0 of 100 ids resolve (0%)" in x and "e.g. H1" in x for x in f),
   f"collapse fails before any learning, with an example id: {f}")
ok("sample" not in p["joins"]["sponsor -> Legislators"], "the example ids are not saved in the profile")
ok(p.get("join_flags") == ["sponsor -> Legislators"], "the failed join is flagged in the profile")
# Codex #319: the break keeps failing on later publishes until it recovers (the failed publish is not a baseline)
hc = h3 + [p]
for d in (21, 22, 23, 24):
    p2, f2, _ = joined(tab(asof=f"2026-12-{d}T10:00:00Z"), padded, list(hc))
    ok(any("sponsor -> Legislators: 0 of 100 ids resolve" in x for x in f2),
       f"still broken on publish {len(hc) - 2} after the collapse: still failing {f2}")
    hc.append(p2)
hr = list(hc)
for d in range(25, 25 + S.LEARN_MIN):                       # a long break past the rise window: still failing
    p2, f2, _ = joined(tab(asof=f"2026-12-{d:02d}T10:00:00Z" if d < 32 else f"2027-01-{d - 31:02d}T10:00:00Z"),
                       padded, list(hr))
    hr.append(p2)
ok(any("sponsor -> Legislators" in x for x in f2), f"a break longer than the rise window still fails: {f2}")
p2, f2, _ = joined(tab(asof="2027-02-01T10:00:00Z"), TARGETS, list(hc))
ok(not any("sponsor ->" in x for x in f2), f"recovered: the join passes again {f2}")

# a rise past the session's best, once learned (LEARN_MIN publishes)
part = {"Legislators": LEG, "Committee_Roster": [RST[0]] + [RST[1]]}
h8 = jhist(S.LEARN_MIN)
v = tab(asof="2026-12-21T10:00:00Z")
for r in v[1:11]:
    r[8] = "House Finance"                                   # 10 bills now sit in a committee the roster lacks
p, f, n = joined(v, part, h8)
ok(any("committee -> Committee_Roster: 10 of 100 ids do not resolve (10.0%), up from 0.0%" in x for x in f),
   f"learned rise fails: {f}")
p, f, n = joined(v, part, h8[:3])
ok(not any("committee ->" in x for x in f) and any("would flag" in x and "committee ->" in x for x in n),
   f"before learning it is reported, not failed: {f} {n}")

# quiet: growth at the same share; a new join absent from history; a join already at 100% unresolved (PA's empty
# roster between sessions) stays quiet; a small wobble under JOIN_MIN
p, f, n = joined(tab(n=150, asof="2026-12-22T10:00:00Z"), TARGETS, h8)
ok(not f, f"growth at the same share is quiet: {f}")
h_noj = [{k: v for k, v in q.items() if k != "joins"} for q in h8]
p, f, n = joined(v, part, h_noj)
ok(not any("committee ->" in x for x in f), "a join the history never judged is learned from here, never failed")
empty_roster = {"Legislators": LEG, "Committee_Roster": [RST[0]]}
he = jhist(S.LEARN_MIN, empty_roster)
p, f, n = joined(tab(n=120, asof="2026-12-23T10:00:00Z"), empty_roster, he)
ok(not f, f"a roster empty all along (100% unresolved) is its baseline, not a failure: {f}")
w = tab(asof="2026-12-24T10:00:00Z")
for r in w[1:5]:
    r[8] = "House Finance"
p, f, n = joined(w, part, h8)
ok(not any("committee ->" in x for x in f), "4 more unresolved (under JOIN_MIN) is quiet")

# PLANTED: a join that rose (unflagged) earlier this session gets no excuse either
hv = jhist(S.LEARN_MIN)
p, _, _ = joined(v, part, hv[:2])        # an early rise while still learning: held, not flagged
hv = hv[:2] + [p] + hv[2:]
for i, q in enumerate(hv):
    q["asof"] = f"2026-11-{i + 1:02d}T10:00:00Z"
p, f, n = joined(tab(asof="2026-12-25T10:00:00Z"), part, hv)
v2 = tab(asof="2026-12-26T10:00:00Z")
for r in v2[1:11]:
    r[8] = "House Finance"
p, f, n = joined(v2, part, hv + [p])
ok(any("committee ->" in x for x in f), f"an earlier rise excuses nothing: {f} {n}")

# run(): the bill tab's profile carries the joins (read from the state's own tabs) into Shape_History
js_sheet = FakeSheet({"Bill_Tracker": FakeWS(tab()), "Legislators": FakeWS(LEG), "Committee_Roster": FakeWS(RST)})
r = S.run(lambda _id: js_sheet, "id", "Bill_Tracker", NOW, (OSError,))
saved = json.loads(js_sheet.tabs[S.HISTORY_TAB].values[-1][4])
ok(r["state"] == "ok" and saved["joins"]["sponsor -> Legislators"] == {"refs": 100, "unresolved": 0},
   f"run saves the joins with the profile: {saved.get('joins')}")
no_tabs = FakeSheet({"Bill_Tracker": FakeWS(tab())})
S.run(lambda _id: no_tabs, "id", "Bill_Tracker", NOW, (OSError,))
ok(json.loads(no_tabs.tabs[S.HISTORY_TAB].values[-1][4])["joins"] == {}, "a state with neither tab: no joins, no error")

print(f"shape_watch: {_checks} checks passed")
