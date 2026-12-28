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
    return B.judge(prior, session, count, session_key, state=state, today=today)


# ── the measured history ──
ok(judge(P("20261", 3645), "20251", 3512)[0] is False, "VA 2026-12-10: session read backwards -> held")
ok(judge(P("20261", 3645), "20271", 501)[0] is True, "VA 2026-12-15: new session -> published")
ok(judge(P("20252026", 5040), "20272028", 140)[0] is True, "CA 2026-12-14: new session -> published")
ok(judge(P("2025_0", 5269), "2025_0", 5290)[0] is True, "PA: growth -> published")
ok(judge(P("2025_0", 5290), "2025_0", 5290)[0] is True, "PA: same count -> published")

# ── a shrink within the session ──
pub, why, held = judge(P("20271", 509), "20271", 300)
ok(not pub and held == {"kind": "shrink", "session": "20271", "from": 509, "count": 300, "same": 300, "runs": 1}, f"shrink held: {held}")
ok("509 -> 300" in why and "run 1 of 3" in why, why)

# the hold stamps the PRIOR payload (it still describes the rows on screen) plus the refusal
class WS:
    def __init__(self, v): self.v, self.writes = v, []
    def acell(self, a1): return type("C", (), {"value": self.v})()
    def update(self, values, range_name, value_input_option): self.writes.append((range_name, values)); self.v = values[0][0]

ws = WS(json.dumps(P("20271", 509)))
prior = B.read_prior(ws, "AA1")
stamped = B.hold(ws, "AA1", prior, held, why, "2026-12-19T10:00:00Z")
ok(len(ws.writes) == 1 and ws.writes[0][0] == "AA1", "one single-cell write")
ok(stamped["records_written"] == 509 and stamped["publish_held_runs"] == 1 and stamped["publish_held"]["count"] == 300,
   f"payload keeps the rows' count and records the refusal: {stamped}")

# the same lower count again: run 2 still held, run 3 accepted (un-stick, Standard #8)
pub2, why2, held2 = judge(B.read_prior(ws, "AA1"), "20271", 300)
ok(not pub2 and held2["runs"] == 2 and held2["from"] == 509, f"run 2 held: {held2}")
B.hold(ws, "AA1", B.read_prior(ws, "AA1"), held2, why2, "t")
pub3, why3, held3 = judge(B.read_prior(ws, "AA1"), "20271", 300)
ok(pub3 and held3["bills"] == 209 and why3.startswith("accepted") and "509 -> 300" in why3, f"run 3 accepted: {why3}")

# a DIFFERENT lower count restarts the count (a flapping source never un-sticks itself)
ws2 = WS(json.dumps(dict(P("20271", 509), publish_held={"kind": "shrink", "session": "20271", "from": 509, "count": 300, "runs": 2})))
p4, w4, h4 = judge(B.read_prior(ws2, "AA1"), "20271", 301)
ok(not p4 and h4["runs"] == 1 and h4["from"] == 509, f"different count -> run 1 again, baseline kept: {h4}")

# recovering to the full count publishes, whatever was held
ok(judge(dict(P("20271", 509), publish_held={"kind": "shrink", "session": "20271", "count": 300, "runs": 2}), "20271", 509)[0],
   "recovery publishes")

# a backwards session never un-sticks
prior_b = dict(P("20271", 509), publish_held={"kind": "session_backwards", "session": "20261", "count": 3645, "runs": 5})
ok(judge(prior_b, "20261", 3645)[0] is False, "backwards session held on every run")

# no baseline -> publish, and say why
ok(judge(None, "20271", 1) == (True, "no prior payload", None), "no prior payload")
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
ok(judge(NYP, 2025, 90)[1] == "prior payload has no session or count", "the default key does not read NY's field")
ok(judge({"session_code": True, "records_written": 5}, True, 1)[0], "a boolean is never a session")

# ── a session read wrongly (open_anti_patterns #24): refused, and one already published is left on the next good run ──
FEB = datetime.date(2027, 2, 1)
for right, wrong in (("20271", "20291"), ("2027_0", "2029_0"), ("20272028", "20292030")):
    ok(judge(P(right, 900), wrong, 20, today=FEB)[2]["kind"] == "session_not_open", f"{wrong} in February 2027 is refused")
    ok(judge(P(wrong, 20), right, 900, today=FEB)[0], f"already published by mistake: {right} is back at once")
ok(judge(P("20271", 900), "20281", 0, today=FEB)[2]["kind"] == "session_empty", "next year's empty session never replaces a full one")
ok(judge(P("20271", 900), "20281", 1, today=FEB)[0], "...but its first bill does")
ok(judge(P("2025_0", 9), "2027-0", 9)[2]["kind"] == "session_not_open", "a code of no known shape is refused")

# ── the missing bills are compared, not the total (#24): simulated runs over a real-shaped list ──
def runs(tab, reads, session="20271"):
    """Publish `reads` (lists of bill numbers) one after another over a tab; returns [published?], the tab, the payload."""
    payload, out = P(session, len(tab)), []
    for i, new in enumerate(reads):
        go, why, rec = B.judge(payload, session, len(new), state="VA", today=FEB, new_bills=new, published=lambda: tab)
        if go:
            nxt = P(session, len(new))
            B.note(nxt, payload, why, rec, f"t{i}")
            tab, payload = list(new), nxt
        else:
            payload = dict(payload, publish_held=rec)
        out.append((go, why))
    return [g for g, _ in out], tab, payload, [w for _, w in out]

FULL = [f"HB{i}" for i in range(1000)]
new = lambda n: [f"SB{i}" for i in range(n)]  # noqa: E731
got, tab, pay, whys = runs(FULL, [FULL[100:] + new(10 * i) for i in range(1, 7)])
ok(got == [False, False, True, True, True, True], f"100 bills removed while the list grows: accepted on the third run: {got}")
ok(pay["publish_removed"]["bills"] == 100 and pay["publish_removed"]["at"] == "t2", f"the removal is carried: {pay}")
got, *_ = runs(FULL, [FULL[100:] + new(5), FULL[90:] + new(5), FULL[80:] + new(5), FULL[70:] + new(5), FULL])
ok(got == [False] * 4 + [True], f"a different set missing each run is never accepted, and a whole read publishes: {got}")
got, tab, _, whys = runs(FULL, [FULL[5:] + new(50)])
ok(got == [True] and "5 published bill(s)" in whys[0] and "HB0" in whys[0], f"lost while growing: published, and said: {whys}")
got, tab, _, _ = runs(FULL, [FULL[100:]] * 3 + [FULL])
ok(got == [False, False, True, True] and len(tab) == 1000, "bills accepted as gone by mistake are back on the first run that lists them")
got, *_ = runs(FULL + ["HB1", "HB2"], [FULL])
ok(got == [True], "a total that fell only because two lines were doubled is not a removal")
n = P("20271", 5)
B.note(n, dict(P("20261", 5), publish_removed={"session": "20261", "at": "t"}), "ok", None, "t")
ok("publish_removed" not in n, "a removal is not carried into the next session")
print(f"publish_breaker: {_n} checks passed")
