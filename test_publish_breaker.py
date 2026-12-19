"""publish_breaker: never a smaller bill list within a session, never an older session; un-sticks on repeats.

Cases are the real Metrics_History events measured 2026-12-19 (see the module docstring).
Run: python3 test_publish_breaker.py
"""
import json

import publish_breaker as B

_n = 0


def ok(cond, msg):
    global _n
    assert cond, msg
    _n += 1


def P(session, count, **kw):
    return dict({"session_code": session, "records_written": count, "universe_count": count}, **kw)


# ── the measured history ──
ok(B.judge(P("20261", 3645), "20251", 3512)[0] is False, "VA 2026-12-10: session read backwards -> held")
ok(B.judge(P("20261", 3645), "20271", 501)[0] is True, "VA 2026-12-15: new session -> published")
ok(B.judge(P("20252026", 5040), "20272028", 140)[0] is True, "CA 2026-12-14: new session -> published")
ok(B.judge(P("2025_0", 5269), "2025_0", 5290)[0] is True, "PA: growth -> published")
ok(B.judge(P("2025_0", 5290), "2025_0", 5290)[0] is True, "PA: same count -> published")

# ── a shrink within the session ──
pub, why, held = B.judge(P("20271", 509), "20271", 300)
ok(not pub and held == {"kind": "shrink", "session": "20271", "from": 509, "count": 300, "runs": 1}, f"shrink held: {held}")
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
pub2, why2, held2 = B.judge(B.read_prior(ws, "AA1"), "20271", 300)
ok(not pub2 and held2["runs"] == 2 and held2["from"] == 509, f"run 2 held: {held2}")
B.hold(ws, "AA1", B.read_prior(ws, "AA1"), held2, why2, "t")
pub3, why3, held3 = B.judge(B.read_prior(ws, "AA1"), "20271", 300)
ok(pub3 and held3 is None and why3.startswith("accepted") and "509 -> 300" in why3, f"run 3 accepted: {why3}")

# a DIFFERENT lower count restarts the count (a flapping source never un-sticks itself)
ws2 = WS(json.dumps(dict(P("20271", 509), publish_held={"kind": "shrink", "session": "20271", "from": 509, "count": 300, "runs": 2})))
p4, w4, h4 = B.judge(B.read_prior(ws2, "AA1"), "20271", 301)
ok(not p4 and h4["runs"] == 1 and h4["from"] == 509, f"different count -> run 1 again, baseline kept: {h4}")

# recovering to the full count publishes, whatever was held
ok(B.judge(dict(P("20271", 509), publish_held={"kind": "shrink", "session": "20271", "count": 300, "runs": 2}), "20271", 509)[0],
   "recovery publishes")

# a backwards session never un-sticks
prior_b = dict(P("20271", 509), publish_held={"kind": "session_backwards", "session": "20261", "count": 3645, "runs": 5})
ok(B.judge(prior_b, "20261", 3645)[0] is False, "backwards session held on every run")

# no baseline -> publish, and say why
ok(B.judge(None, "20271", 1) == (True, "no prior payload", None), "no prior payload")
ok(B.judge({"universe_count": 5}, "20271", 1)[0] and "no session or count" in B.judge({"x": 1}, "20271", 1)[1], "unusable prior")
ok(B.judge(P("2025_0", 5290), "20272028", 10)[0], "a session code of another shape is a new session, never compared")
ok(B.read_prior(WS(""), "AA1") is None and B.read_prior(WS("not json"), "AA1") is None and B.read_prior(WS("[1]"), "AA1") is None,
   "empty, unparsable or non-object payloads give no baseline")
ok(B.judge(P("20271", 509), "", 3)[0], "a run with no session code of its own is not judged")

# NY: the session is an int year under `session_year`
NYP = {"session_year": 2025, "records_written": 100}
ok(B.judge(NYP, 2025, 90, session_key="session_year")[0] is False, "NY int year: a shrink is held")
ok(B.judge(NYP, 2025, 100, session_key="session_year")[0], "NY int year: same count publishes")
ok(B.judge(dict(NYP, session_year=2027), 2025, 100, session_key="session_year")[0] is False, "NY year backwards held")
ok(B.judge(NYP, 2025, 90)[1] == "prior payload has no session or count", "the default key does not read NY's field")
ok(B.judge({"session_code": True, "records_written": 5}, True, 1)[0], "a boolean is never a session")

print(f"publish_breaker: {_n} checks passed")
