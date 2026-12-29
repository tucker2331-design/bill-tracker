"""publish_breaker: never a smaller bill list within a session, never an older session; un-sticks on repeats.

Cases are the real Metrics_History events measured 2026-12-19 (see the module docstring).
Run: python3 test_publish_breaker.py
"""
import datetime
import json

import publish_breaker as B

_n = 0


def ok(cond, msg):
    global _n
    assert cond, msg
    _n += 1


def P(session, count, **kw):
    return dict({"session_code": session, "records_written": count, "universe_count": count}, **kw)


NOW = datetime.date(2026, 12, 19)


def judge(prior, session, count, session_key="session_code", today=NOW):
    """The state follows from the code's shape, as each job names its own."""
    shape = str(session)
    state = "NY" if session_key == "session_year" else "PA" if "_" in shape else "CA" if len(shape) == 8 else "VA"
    return B.judge(prior, session, count, session_key, state=state, today=today, new_bills=names(count),
                   published=lambda: names((prior or {}).get("records_written") or 0))


def names(n):
    return [f"HB{i}" for i in range(n)]


# ── the measured history ──
ok(judge(P("20261", 3645), "20251", 3512)[0] is False, "VA 2026-12-10: session read backwards -> held")
ok(judge(P("20261", 3645), "20271", 501)[0] is True, "VA 2026-12-15: new session -> published")
ok(judge(P("20252026", 5040), "20272028", 140)[0] is True, "CA 2026-12-14: new session -> published")
ok(judge(P("2025_0", 5269), "2025_0", 5290)[0] is True, "PA: growth -> published")
ok(judge(P("2025_0", 5290), "2025_0", 5290)[0] is True, "PA: same count -> published")

# ── a shrink within the session ──
pub, why, held = judge(P("20271", 509), "20271", 300)
ok(not pub and (held["kind"], held["from"], held["count"], held["bills"], held["runs"]) == ("missing", 509, 300, 209, 1), f"shrink held: {held}")
ok("209 published bill(s)" in why and "run 1 of 3" in why, why)

# the hold stamps the PRIOR payload (it still describes the rows on screen) plus the refusal
class WS:
    def __init__(self, v): self.v, self.writes = v, []
    def acell(self, a1): return type("C", (), {"value": self.v})()
    def update(self, values, range_name, value_input_option): self.writes.append((range_name, values)); self.v = values[0][0]

ws = WS(json.dumps(P("20271", 509)))
prior = B.read_prior(ws, "AA1")
stamped = B.hold(ws, "AA1", prior, held, why, "2026-12-19T10:00:00Z")
ok(len(ws.writes) == 1 and ws.writes[0][0] == "AA1", "one single-cell write")
ok(stamped["records_written"] == 509 and stamped["publish_held_runs"] == 1 and stamped["publish_held"]["count"] == 300
   and "gone" not in stamped["publish_held"],
   f"payload keeps the rows' count and records the refusal: {stamped}")

# run 2 still held; run 3 publishes the fresh rows WITH the missing bills kept, and the alarm goes on
pub2, why2, held2 = judge(B.read_prior(ws, "AA1"), "20271", 300)
ok(not pub2 and held2["runs"] == 2 and held2["from"] == 509, f"run 2 held: {held2}")
B.hold(ws, "AA1", B.read_prior(ws, "AA1"), held2, why2, "t")
pub3, why3, held3 = judge(B.read_prior(ws, "AA1"), "20271", 300)
ok(pub3 and held3["bills"] == 209 and held3["runs"] == 3 and "no longer lists 209" in why3, f"run 3: published, still counted: {why3}")

# recovering to the full count publishes, whatever was held
ok(judge(dict(P("20271", 509), publish_held={"kind": "missing", "session": "20271", "count": 300, "runs": 2}), "20271", 509) == (True, "ok", None),
   "recovery publishes")

# a backwards session never un-sticks
prior_b = dict(P("20271", 509), publish_held={"kind": "session_backwards", "session": "20261", "count": 3645, "runs": 5})
ok(judge(prior_b, "20261", 3645)[0] is False, "backwards session held on every run")

# no baseline -> publish, and say why
ok(judge(None, "20271", 1) == (True, "no prior payload", None), "no prior payload")
ok(B.judge(None, "20271", 1, state="VA", today=NOW, new_bills=["HB1"], published=lambda: ["HB1", "HB2"])[1].startswith("ok, but"),
   "a full tab whose summary cannot be read is said, never taken for a first run")
ok(judge({"universe_count": 5}, "20271", 1)[0] and "no session or count" in judge({"x": 1}, "20271", 1)[1], "unusable prior")
ok(judge(P("2025_0", 5290), "20301", 10)[2]["kind"] == "session_not_open", "a code whose time has not come is refused")
ok(B.read_prior(WS(""), "AA1") is None and B.read_prior(WS("not json"), "AA1") is None and B.read_prior(WS("[1]"), "AA1") is None,
   "empty, unparsable or non-object payloads give no baseline")
ok(judge(P("20271", 509), "", 3)[0], "a run with no session code of its own is not judged")

# NY: the session is an int year under `session_year`
NYP = {"session_year": 2025, "records_written": 100}
ok(judge(NYP, 2025, 90, session_key="session_year")[0] is False, "NY int year: a shrink is held")
ok(judge(NYP, 2025, 100, session_key="session_year")[0], "NY int year: same count publishes")
ok(judge(dict(NYP, session_year=2027), 2025, 100, session_key="session_year", today=datetime.date(2027, 2, 1))[0] is False, "NY year backwards held")
ok("no session or count" in judge(NYP, 2025, 90)[1], "the default key does not read NY's field")
ok(judge({"session_code": True, "records_written": 5}, True, 1)[0], "a boolean is never a session")

# ── a session read wrongly (open_anti_patterns #24): refused, and one already published is left on the next good run ──
FEB = datetime.date(2027, 2, 1)
for right, wrong in (("20271", "20291"), ("2027_0", "2029_0"), ("20272028", "20292030")):
    ok(judge(P(right, 900), wrong, 20, today=FEB)[2]["kind"] == "session_not_open", f"{wrong} in February 2027 is refused")
    ok(judge(P(wrong, 20), right, 900, today=FEB)[0], f"already published by mistake: {right} is back at once")
ok(judge(P("20271", 900), "20281", 0, today=FEB)[2]["kind"] == "session_empty", "next year's empty session never replaces a full one")
ok(judge(P("20271", 900), "20281", 1, today=FEB)[0], "...but its first bill does")
ok(judge(P("2025_0", 9), "2027-0", 9)[2]["kind"] == "session_not_open", "a code of no known shape is refused")

# ── no published bill is ever lost, whatever the source does, and the alarm lasts exactly as long as the bill is missing ──
class Tab:
    """The bill tab: a header and rows of [bill, status, count]."""
    def __init__(self, bills): self.values = [["Bill", "Status", "N"]] + [[b, "as first read", 1] for b in bills]
    def get_values(self, value_render_option=None):
        assert value_render_option == "UNFORMATTED_VALUE", "numbers must come back as numbers"
        return [list(r) for r in self.values]


def runs(tab, reads, session="20271", header=("Bill", "Status", "N")):
    """Publish `reads` (lists of bill numbers) one after another; returns [(published?, alarm count)], the tab, the payload."""
    payload, out = P(session, len(tab)), []
    ws = Tab(tab)
    for i, new in enumerate(reads):
        go, why, rec = B.judge(payload, session, len(new), state="VA", today=FEB, new_bills=new, published=lambda: [r[0] for r in ws.values[1:]])
        if go:
            fresh = {"Bill": None, "Status": f"run {i}", "N": i}
            rows = B.keep_rows(ws, [list(header)] + [[b] + [fresh[h] for h in header[1:]] for b in new], rec)
            payload = P(session, len(new))
            B.note(payload, why, rec, f"t{i}")
            ws.values = rows
        else:
            payload = dict(payload, publish_held=rec, publish_held_runs=rec["runs"])
        out.append((go, payload["publish_held_runs"]))
    return out, ws.values, payload


FULL = [f"HB{i}" for i in range(1000)]
new = lambda n: [f"SB{i}" for i in range(n)]  # noqa: E731
listed = lambda values: {r[0] for r in values[1:]}  # noqa: E731
got, tab, pay = runs(FULL, [FULL[100:]] * 12)
ok([a for _, a in got] == list(range(1, 13)), f"PLANTED: the source wrongly leaves out the same 100 bills for good. The alarm never stops: {got}")
ok([g for g, _ in got] == [False, False] + [True] * 10 and listed(tab) == set(FULL), "...no bill leaves the site, and the rest keeps updating")
row = {r[0]: r for r in tab[1:]}
ok(row["HB0"] == ["HB0", "as first read", 1] and row["HB500"][1] == "run 11", "a kept bill shows what was last read, numbers as numbers; the others are fresh")
got, tab, pay = runs(FULL, [FULL[100:]] * 5 + [FULL])
ok(got[-1] == (True, 0) and "publish_held" not in pay and all(r[1] == "run 5" for r in tab[1:]), "the source lists them again: fresh rows, alarm off")
got, tab, _ = runs(FULL, [FULL[5:] + new(50)] * 4)
ok(got == [(True, n) for n in (1, 2, 3, 4)] and set(FULL) <= listed(tab), f"PLANTED: 5 bills lost while the list grows: kept, and rings from the first run: {got}")
got, tab, _ = runs(FULL, [FULL[i * 10:] for i in range(1, 9)])
ok(all(a for _, a in got) and got[-1][0] and listed(tab) == set(FULL), f"PLANTED: a different set missing each run: rings, nothing lost, never frozen: {got}")
got, tab, _ = runs(FULL, [FULL[100:]] * 4, header=("Bill", "N", "New column", "Status")[:2] + ("Status",))
ok({r[0]: r for r in tab[1:]}["HB0"] == ["HB0", 1, "as first read"], "kept rows follow the column names when the columns move")
got, *_ = runs(FULL + ["HB1", "HB2"], [FULL])
ok(got == [(True, 0)], "a total that fell only because two lines were doubled is no missing bill")
short = P("20271", 500)
for want in (False, False, True):
    go, why, rec = B.judge(short, "20271", 80, state="VA", today=FEB, new_bills=names(80), published=lambda: names(80))
    ok(go is want and ("where the last summary counted 500" in why), f"PLANTED: rows vanished from the tab itself: held, then said ({why})")
    short = dict(short, publish_held=rec)
try:
    B.keep_rows(Tab(["HB1"]), [["Bill", "Status", "N"]], {"gone": ["HB1", "HB2"]})
    ok(False, "a bill that cannot be read back must stop the write")
except ValueError as e:
    ok("1 published bill(s)" in str(e), str(e))
print(f"publish_breaker: {_n} checks passed")
