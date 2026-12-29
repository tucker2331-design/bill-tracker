"""Every alarm that remembers something must switch itself off once the fault is repaired. Run: python3 test_alarms_clear.py

A wrong or stuck alarm is the commonest recent bug (docs/failures/bug_trends.md; #207, #209, #210, #214, #216). Dashboard
counters are read afresh each run, so they end with their cause. These are the ones with a memory: the shape watch, the publish
breaker, the job watch, the outside checks, the source clock and the incident ledger. Each is broken, then repaired, and must fire
and then clear. The last line pins the one that keeps ringing on purpose (docs/state/open_anti_patterns.md #24)."""
import copy
import datetime as dt
import os
import re
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tools", "verification")]
import feed_liveness as F  # noqa: E402
import publish_breaker as P  # noqa: E402
import session_gate  # noqa: E402
import shape_watch as S  # noqa: E402
import trust_surface_guard as G  # noqa: E402

NOW = dt.datetime(2027, 2, 1, 12, tzinfo=dt.timezone.utc)
N = [0]


def ok(cond, msg):
    N[0] += 1
    assert cond, msg


# ── shape watch: 12 good publishes, a break, then the repair ─────────────────────────────────────────────────────
def shape(steps, session, state="VA"):
    """[failures] per publish. A step is (rows, {column: filled}, other profile fields)."""
    seen, out = [], []
    for i, (rows, cols, more) in enumerate(steps):
        p = {"key": "Bill", "rows": rows, "blank_keys": 0, "dup_keys": 0, "session": session, "site_vals": {},
             "asof": (NOW + dt.timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M:%SZ"),
             "cols": {k: {"filled": v} for k, v in cols.items()}, "joins": {"j": {"refs": 1000, "unresolved": 10}}, **more}
        out.append(S.judge(p, seen, begun=lambda c: session_gate.begun(state, c, NOW.date()))[0])
        seen.append(copy.deepcopy(p))
    return out


GOOD = (1000, {"A": 900, "B": 500}, {})
BREAKS = {"rows gone": (700, {"A": 630, "B": 350}, {}), "empty tab": (0, {"A": 0, "B": 0}, {}), "column gone": (1000, {"A": 900}, {}),
          "column empty": (1000, {"A": 900, "B": 0}, {}), "column emptier": (1000, {"A": 900, "B": 400}, {}),
          "bill twice": (1000, GOOD[1], {"dup_keys": 3}), "no bill number": (1000, GOOD[1], {"blank_keys": 3}),
          "unreadable cell": (1000, {"A": 900, "B": 500}, {"cols": {"A": {"filled": 900}, "B": {"filled": 500, "json_bad": 2}}}),
          "links broken": (1000, GOOD[1], {"joins": {"j": {"refs": 1000, "unresolved": 900}}}),
          "links worse": (1000, GOOD[1], {"joins": {"j": {"refs": 1000, "unresolved": 100}}})}
for name, broken in BREAKS.items():
    for session in ("20271", ""):                       # a bill list, and a list with no session (a roster)
        for long in (1, 2):                             # 3 of the same is taken as real on purpose (#207)
            got = shape([GOOD] * 12 + [broken] * long + [GOOD] * 3, session)
            ok(not any(got[:12]) and all(got[12:12 + long]), f"{name} ({session or 'roster'}): fires while broken: {got}")
            ok(not any(got[12 + long:]), f"{name} ({session or 'roster'}): clears on the first good publish: {got}")
got = shape([GOOD] * 12 + [(*GOOD[:2], {"session": "20261"})] * 2 + [GOOD] * 2, "20271")
ok(all(got[12:14]) and not any(got[14:]), f"session backwards clears when the right one returns: {got}")

got = shape([GOOD] * 12 + [(*GOOD[:2], {"session": "20291"})] * 2 + [GOOD] * 9, "20271")
ok(all(got[12:14]) and not any(got[14:]), f"a session that cannot have begun fails while it shows, and is no baseline after: {got}")
SHORT = (900, {"A": 810, "B": 450}, {})
got = shape([GOOD] * 12 + [SHORT] * 30 + [GOOD] * 2, "20271")
ok(all(got[12:42]) and not any(got[42:]), f"PLANTED: bills lost for 30 publishes ring on every one, and clear when they are back: {got}")


# ── publish breaker: runs of (session, count) → (published?, Health's count) ──────────────────────────────────────
def breaker(runs):
    prior, tab, out = {"session_code": "20271", "records_written": 1000}, list(range(1000)), []
    for session, count in runs:
        go, why, rec = P.judge(prior, session, count, state="VA", today=NOW.date(), new_bills=list(range(count)), published=lambda: tab)
        if go:
            tab = list(range(count)) + [b for b in tab if str(b) in (rec or {}).get("gone", [])]
            prior = {"session_code": session, "records_written": count}
            P.note(prior, why, rec, "t")
        else:
            prior = {**prior, "publish_held": rec, "publish_held_runs": rec["runs"]}
        out.append((go, prior["publish_held_runs"]))
    return out, len(tab)


ok(breaker([("20271", 500), ("20271", 1001)]) == ([(False, 1), (True, 0)], 1001), "a short read is held, the next good one publishes")
ok(breaker([("20261", 900), ("20271", 1000)])[0] == [(False, 1), (True, 0)], "the old session is held, the right one publishes")
ok(breaker([("20291", 20), ("20271", 1000)])[0] == [(False, 1), (True, 0)], "a wrong later session never gets in")
got = breaker([("20271", 990)] * 6 + [("20271", 1000)])
ok(got == ([(False, 1), (False, 2), (True, 3), (True, 4), (True, 5), (True, 6), (True, 0)], 1000), f"missing bills stay, ring on every run, and clear: {got}")


# ── job watch and outside checks: every red state goes back to ok ────────────────────────────────────────────────
def run(hours_ago, conclusion):
    return {"status": "completed", "conclusion": conclusion, "html_url": "",
            "created_at": (NOW - dt.timedelta(hours=hours_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")}


DAY = dt.timedelta(days=1)
good = run(0, "success")
for state, before in {"failing": [run(24, "failure"), run(48, "success")], "never_succeeded": [run(24, "failure")], "never_run": [],
                      "overdue": [run(24 * 9, "success"), run(24 * 10, "success")]}.items():
    ok(G.judge_runs(before, DAY, NOW)["state"] == state, f"job watch: {state} fires")
    ok(G.judge_runs([good] + before, DAY, NOW)["state"] == "ok", f"job watch: {state} clears after one good run")
HEAD = ["CheckedUTC", "Check", "State", "Value", "Limit", "Detail"]
for check in G.CHECK_LABELS:
    row = lambda state, days: [HEAD, [(NOW - DAY * days).strftime("%Y-%m-%dT%H:%M:%SZ"), check, state, "", "", ""]]  # noqa: E731
    for want, values in {"failing": row("fail", 0), "unknown": row("??", 0), "overdue": row("pass", 5), "never_run": [HEAD]}.items():
        ok(G.check_rows(values, NOW, (check,))[0]["state"] == want, f"{check}: {want} fires")
    ok(G.check_rows(row("pass", 0), NOW, (check,))[0]["state"] == "ok", f"{check}: a pass clears it")
old = {"check:x": {"State": "failing", "SinceUTC": "2027-01-01T00:00:00Z"}}
ok(G._carry_since([{"check": "check:x", "state": "ok", "since": None}], old)[0]["since"] is None, "a cleared check forgets when it broke")
stale, fresh = NOW - DAY * 3, NOW - dt.timedelta(hours=2)
ok(F.judge({"a": stale, "b": fresh, "c": fresh}, NOW)["verdict"] == "fail", "one stopped file fires")
ok(F.judge({"a": fresh, "b": fresh, "c": fresh}, NOW)["verdict"] == "pass", "...and clears when it moves")

# ── the incident ledger: whatever class of incident a check opens, the same check closes ─────────────────────────
for path in ("tools/verification/accuracy_sentinel.py", "tools/verification/completeness_tripwire.py",
             "tools/reconciliation/reconcile_votes.py"):
    with open(os.path.join(ROOT, path), encoding="utf-8") as fh:
        text = fh.read()
    opened, closed = (set(re.findall(rf'\b{fn}\s*\(\s*["\'](\w+)["\']', text)) for fn in ("_ledger", "_ledger_close"))
    ok(opened and opened == closed, f"{path}: opens {opened}, closes {closed}")

# ── Rings until a person acts, on purpose: every visitor sees the blank column, and only a person can find another source ──
ok(shape([GOOD] * 12 + [(1000, {"A": 900, "B": 0}, {})] * 30, "20271")[-1], "a column that is empty on the site keeps ringing")
print(f"ok: {N[0]} checks: every alarm with a memory fires and clears; an empty column rings on purpose")
