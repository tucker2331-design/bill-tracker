#!/usr/bin/env python3
"""tools/session_archive/outside_copy.py: nothing private can get into the copy meant for outside Google, and every tab comes back from it. Private things
are planted here one at a time; each must stop the pack."""
import copy
import json
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "tools", "session_archive"))
import outside_copy as O  # noqa: E402
import practice as P  # noqa: E402

C, n = O.C, 0


def ok(cond, what):
    global n
    n += 1
    if not cond:
        raise AssertionError(what)


def stops(tabs, what, f=None):
    try:
        (f or O.ready)(tabs)
    except (O.Private, C.NotSaved) as e:
        ok(True, what)
        return str(e)
    raise AssertionError(f"not stopped: {what}")


def grid(tab, rows, stamps=()):
    head = O.SHAPES[tab][0]
    return C.tidy([head + list(stamps)] + [[f"{h[:4]} {i}" for h in head] for i in range(rows)])


def named(state, tab, g):
    return f"{state} 20261 {tab} 20261230 {C.fingerprint(g)}"


NOTE = json.dumps({"session_code": "20261", "records": 3})
SHEETS = {named("VA", t, g): g for t in O.SHAPES for g in [grid(t, 4, ["", NOTE] if t == "Bill_Tracker" else ["", "2026-12-30T01:02:03Z"] if t == "Sheet1" else [])]}
SHEETS["Session_20261"] = grid("Sheet1", 5, ["", "ADJOURNED", 0, "", 20261, "2026-12-08T23:08:38Z", "ONLINE", "a" * 64, '{"lfr": 1}'])
BILLS = next(t for t in SHEETS if " Bill_Tracker " in t)
MEMBERS = next(t for t in SHEETS if " Legislators " in t)
i = O.SHAPES["Legislators"][0].index
for r in SHEETS[MEMBERS][1:]:
    r[i("Email")], r[i("Offices (JSON)")] = "member@example.gov", '[{"phone": "717-555-0100"}]'
renamed = named("VA", "Legislators", SHEETS[MEMBERS])
SHEETS[renamed] = SHEETS.pop(MEMBERS)
STAY = {"C7_1a_Summary": [["Key"], ["x@example.com"]], "NY 2025 NY_Bill_Tracker 20261229 bbf0000e7d16": [["Bill"], ["S1"]], "Sheet1": []}

blob, want = O.ready({**SHEETS, **STAY})
ok(set(O.unpack(blob, want)) == set(SHEETS), "the listed tabs go in and the others stay")
ok(O.ready({**SHEETS, **STAY})[1] == want, "the same tabs give the same file")
text = json.dumps(O.unpack(blob, want))
ok("member@example.gov" not in text and "555-0100" not in text, "members' addresses and phone numbers are not in it")

# ── planted private things ──
SECRET = "gh" + "p_" + "A1b2" * 9
for what, value in {"an email": "ask jo@example.org", "a phone number": "call (804) 555-0123", "another way to write one": "804.555.0123", "a key": SECRET}.items():
    for tab in SHEETS:
        bad = copy.deepcopy(SHEETS)
        at = bad.pop(tab)
        at[2][1] = value
        said = stops({**bad, tab: at}, f"{what} in {tab}")
        ok(value not in said and "555-0123" not in said, "and what was found is not shown")
for tab in SHEETS:
    bad = copy.deepcopy(SHEETS)
    bad[tab][0] = O.SHAPES[O.kind(tab)][0] + ["Team Position"]
    stops(bad, f"a new column in {tab}")
    bad = copy.deepcopy(SHEETS)
    bad[tab][0][1] = "Our Notes"
    stops(bad, f"a renamed column in {tab}")
    bad = copy.deepcopy(SHEETS)
    bad[tab][1] = bad[tab][1] + ["", "", "we oppose this"]
    stops(bad, f"a note beside the columns in {tab}")
for name in ("VA 20261 Team_Positions 20261230 0123456789ab", "War_Room", "Session_20261 notes"):
    stops({**SHEETS, name: [["Bill", "Position"], ["HB1", "oppose"]]}, f"a tab nobody listed: {name}")
bad = copy.deepcopy(SHEETS)
bad[BILLS][0][-1] = json.dumps({"session_code": "20261", "contact": "jo@example.org"})
stops(bad, "an email in the job's own summary")
stops({"Sheet1": []}, "nothing to pack")
O.ALLOWED[O._print("jo@example.org")] = "test"
bad = copy.deepcopy(SHEETS)
bad[BILLS][1][1] = "write to jo@example.org"
ok(O.ready(bad)[0], "one a person has allowed may stay")
bad[BILLS][2][1] = "write to al@example.org"
stops(bad, "and it allows only itself")
O.ALLOWED.pop(O._print("jo@example.org"))

# ── the way back ──
empty = P.Book({})
for name in SHEETS:
    O.restore(empty, blob, want, name)
    if name != renamed:
        ok(C.read(empty.worksheet(name)) == C.tidy(SHEETS[name]), f"{name} is back from the pack alone, cell for cell")
stops(None, "a changed file is refused", lambda _t: O.unpack(blob[:-1] + b"x", want))
tabs = O.unpack(blob, want)
tabs[BILLS]["grid"][1][1] = "changed"
other = O.gzip.compress(json.dumps({"tabs": tabs}).encode())
stops(None, "a tab changed before the checksum was made is refused by its own fingerprint", lambda _t: O.unpack(other, O.checksum(other)))
stops(None, "a tab that isn't in the pack", lambda _t: O.restore(empty, blob, want, "Session_20251"))
with open(os.path.join(ROOT, "tools", "session_archive", "outside_copy.py"), encoding="utf-8") as f:
    code = f.read()
ok(not any(x in code for x in ("requests", "urllib", "subprocess", "http.client")), "it has no way to send anything")
print(f"test_outside_copy: {n} checks passed")
