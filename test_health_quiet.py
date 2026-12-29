#!/usr/bin/env python3
"""Health alarms that were certain to fire on a normal day (2026-12-26, assumptions audit #204-#207). Offline.

Each case replays what the sheets and sources really held when Health went red, and the real break the same check must
still catch."""
import datetime as dt
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
for p in (ROOT, os.path.join(ROOT, "tools", "verification")):
    sys.path.insert(0, p)
import completeness_tripwire as T  # noqa: E402
import lis_session as L  # noqa: E402
import shape_watch as S  # noqa: E402
import sheets_retry as R  # noqa: E402
from states import pa_roster as P  # noqa: E402

FAILS = 0


def check(name, got, want=True):
    global FAILS
    ok = got == want
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"   got {got!r}, want {want!r}"))
    FAILS += 0 if ok else 1


D = dt.date
print("#204 is the General Assembly sitting?")
EV26 = [D(2025, 11, 17), D(2026, 1, 14), D(2026, 3, 14), D(2026, 4, 22)]      # the Session API's 2026 dates
EV27 = [D(2026, 11, 16), D(2027, 1, 13), D(2027, 2, 27), D(2027, 4, 7)]
end = lambda ev: max(ev) + dt.timedelta(days=14)


def phase(day, ev, year, kind="Regular", active=True):
    c, last = L.sitting_window(year, kind, ev)
    return L.session_phase(day, active, end(ev), c, last)


check("second Wednesday of January", [L.second_wednesday_of_january(y) for y in (2025, 2026, 2027, 2028)],
      [D(2025, 1, 8), D(2026, 1, 14), D(2027, 1, 13), D(2028, 1, 12)])
check("Christmas week before convening is PREFILING (this failed 8 runs)", phase(D(2026, 12, 25), EV27, 2027), "PREFILING")
check("convening day is ACTIVE", phase(D(2027, 1, 13), EV27, 2027), "ACTIVE")
check("mid-session is ACTIVE", phase(D(2027, 2, 10), EV27, 2027), "ACTIVE")
check("between adjournment and the reconvened session is ACTIVE", phase(D(2027, 3, 20), EV27, 2027), "ACTIVE")
check("the week after the reconvened session is over (it would have failed next)", phase(D(2026, 4, 30), EV26, 2026), "ADJOURNED")
check("LIS not flagging it active is ADJOURNED", phase(D(2027, 2, 10), EV27, 2027, active=False), "ADJOURNED")
partial = [D(2027, 2, 27), D(2027, 4, 7)]                                    # LIS drops the start (audit #75)
check("a partial event list never hides a sitting session", phase(D(2027, 1, 20), partial, 2027), "ACTIVE")
check("only the start date: still ACTIVE after it", phase(D(2027, 1, 20), [D(2027, 1, 13)], 2027), "ACTIVE")
check("no dates at all: ACTIVE, the strict answer", L.session_phase(D(2026, 12, 25), True, D(2027, 7, 1), None, None), "ACTIVE")
check("a special session is never called prefiling", phase(D(2026, 12, 25), EV27, 2027, "Special"), "ACTIVE")

print("#205 the missing-meetings check follows the sheet")
check("nothing on either side is young, not broken", T.schedule_broken(0, 0), False)
check("LIS empty while we hold meetings is broken", T.schedule_broken(0, 5), True)
check("few on both sides is young", T.schedule_broken(12, 14), False)
check("LIS thin while we hold plenty is broken", T.schedule_broken(12, 60), True)
src = open(os.path.join(ROOT, ".github", "workflows", "completeness_tripwire.yml"), encoding="utf-8").read()
check("the job types no session", "--session" in src, False)
# The same mistake twice (open_anti_patterns #20, then this): no job that runs on a clock may name a session itself.
typed = []
for name in sorted(os.listdir(os.path.join(ROOT, ".github", "workflows"))):
    text = open(os.path.join(ROOT, ".github", "workflows", name), encoding="utf-8").read()
    code = "\n".join(ln.split(" #")[0] for ln in text.splitlines() if not ln.lstrip().startswith("#"))
    if re.search(r"^\s+schedule:", code, re.M) and re.search(r"\b20[2-9]\d[1-9]\b", code):
        typed.append(name)
check("no scheduled job has a session code typed in", typed, [])

print("#206 a slow minute at Google")


class _Err(Exception):
    def __init__(self, code):
        self.response = type("Resp", (), {"status_code": code})()


def flaky(codes):
    seq = list(codes)

    def fn():
        if seq:
            raise _Err(seq.pop(0))
        return "ok"
    return fn


slept = []
R._counts.update(retries=0, exhausted=0, server_retries=0)
check("a 503 on a read is waited out", R.call_with_retry(flaky([503, 503]), slept.append, repeatable=True), "ok")
check("…after 5 and 10 s, counted apart from the rate limit", (slept, R.server_retries(), R.retries()), ([5, 10], 2, 0))
for name, codes, rep in (("a 503 on an append is never repeated", [503], False), ("a 403 is never repeated", [403], True)):
    slept.clear()
    try:
        R.call_with_retry(flaky(codes), slept.append, repeatable=rep)
        check(name, "no exception", "raises")
    except _Err:
        check(name, slept, [])


class _Session:
    def __init__(self, codes):
        self.codes, self.calls = list(codes), 0

    def request(self, **kw):
        self.calls += 1
        c = self.codes.pop(0)
        body = {"error": {"code": c, "message": "x", "status": "x"}}
        return type("Resp", (), {"status_code": c, "ok": c == 200, "text": "{}", "json": lambda s: body})()


waits, R.WAITS_S[:] = list(R.WAITS_S), [0, 0, 0, 0]
for method, calls in (("get", 2), ("put", 2), ("post", 1)):
    c = R.client_class()(auth=None, session=_Session([503, 200]))
    try:
        c.request(method, "https://x")
    except Exception as e:   # gspread's APIError: the POST case
        check(f"{method}: the 503 raises", type(e).__name__, "APIError")
    check(f"{method}: {calls} request(s)", c.session.calls, calls)
R.WAITS_S[:] = waits

print("#207 rosters")


def feed(term, n):
    items = "<item/>" * n
    return f"<rss><channel><title>t</title><description>{term} Committee Assignments</description>{items}</channel></rss>".encode()


check("the term is read from the feed", [P.feed_term(feed("2027-2028", 0)), P.feed_term(feed("", 0))], [2027, None])
check("a feed for the next term is waiting", bool(P.waiting_reason([2027, 2027], 2025, True)))
check("same term, no bill in a committee yet: waiting", bool(P.waiting_reason([2027, 2027], 2027, False)))
check("same term with bills in committee: an alarm", P.waiting_reason([2027, 2027], 2027, True), "")
check("a feed with no term: an alarm", P.waiting_reason([2027, None], 2025, True), "")
check("one chamber still on the published term: an alarm", P.waiting_reason([2025, 2027], 2025, True), "")

HDR = ["Chamber", "Committee", "Party"]


def prof(n, party=None):
    p = S.profile([HDR] + [["House", f"C{i}", "D" if i < (n if party is None else party) else ""] for i in range(n)],
                  unique_key=False)
    p["session"], p["asof"] = "", ""
    return p


def run(hist, cur):
    f, n = S.judge(cur, hist, None)
    return f, n


base = [prof(580) for _ in range(S.LEARN_MIN)]
a = prof(472)
f, _ = run(base, a)
check("CA's 580 -> 472 fails once, as one line about the list", (len(f), "the list shrank" in f[0]), (1, True))
b = prof(472)
f, _ = run(base + [a], b)
check("…and again on the second check", len(f), 1)
past = list(base)
for _ in range(40):
    past.append(prof(472))
    f, _ = run(past[:-1], past[-1])
check("…and on the fortieth: repeating proves nothing", any("the list shrank" in x for x in f))
old = [prof(472) for _ in range(3)]
old[2]["rows_accepted"] = True                   # accepted live on 2026-12-26, under the old rule
f, _ = run(base + old, prof(472))
check("CA's list, accepted before, stays quiet", f, [])

# who left? 40 members with 5 seats each; a title on the first seat of every 4th
LIST = ["Chamber", "Committee", "MemberId", "Role"]


def seats(members, session="", title=lambda m: m % 4 == 0):
    p = S.profile([LIST] + [["House", f"C{k}", f"M{m}", "Chair" if title(m) and k == 0 else ""] for m in members for k in range(5)],
                  unique_key=False)
    p["list_session"] = session
    return p


def lived(steps, was="20261"):
    """[failures] per check: 8 good ones, then the steps (list, who serves)."""
    seen = [seats(range(40), was) for _ in range(S.LEARN_MIN)]
    out = []
    for cur, serving in steps:
        out.append(S.judge(cur, seen, people={"serving": {f"M{m}" for m in serving}, "seats": 40})[0])
        seen.append(cur)
    return out


now = [m for m in range(43) if m not in (0, 4, 8)]                          # three left, three came and have no committee yet
got = lived([(seats([m for m in range(40) if m not in (0, 4, 8)], "20261"), now)] * 6)
check("members who left take their seats and titles with them: quiet at once, and after", got, [[]] * 6)
got = lived([(seats(range(3, 40), "20261"), range(40))] * 20)
check("PLANTED: three who still serve lose their seats: rings 20 of 20", (all(got), "M0, M1, M2" in got[-1][0]), (True, True))
got = lived([(seats(range(20), "20261"), range(20))] * 20)
check("PLANTED: both lists lose the same half: rings 20 of 20", (all(got), "20 of 40 seats" in got[-1][0]), (True, True))
gone = [m for m in range(40) if m not in (0, 4, 8)]
got = lived([(seats(gone, "20261", title=lambda m: False), now)] * 3)
check("PLANTED: the titles go in the same check as the people: rings", all(any("Role" in x for x in g) for g in got))
got = lived([(seats(gone, "20261", title=lambda m: False), now), (seats(gone[:18], "20261"), now)])
check("PLANTED: both at once, then half the list with its titles back: rings", "the list shrank" in " ".join(got[1]))
got = lived([(seats(range(3, 40), "20271", title=lambda m: m % 9 == 0), range(3, 43))] * 12)
check("a new session's list with other chairs: quiet", got, [[]] * 12)
got = lived([(seats(range(10), "20271"), range(40))] * 12)
check("PLANTED: a new session's list that is a fragment: rings 12 of 12", all(got))
check("nobody to compare with: rings", bool(S.judge(seats(range(20)), [seats(range(40)) for _ in range(9)])[0]))

f, _ = run(base, prof(580, party=300))
check("a half-empty column in a full-size list still fails", any(x.startswith("Party filled") for x in f))
f, _ = run(base + [a, b], prof(472, party=200))
check("a half-empty column in a shorter list still fails", any(x.startswith("Party filled") for x in f))
half = [prof(580, party=113) for _ in range(S.LEARN_MIN)]            # CA's Role column: 113 of 580, then 84 of 472
short = [prof(472, party=84) for _ in range(3)]
short[0]["flags"] = short[1]["flags"] = ["Party"]
short[2]["rows_accepted"] = True
f, _ = run(half + short, prof(472, party=84))
check("…and stays quiet", f, [])
f, _ = run(half + short, prof(472, party=60))
check("…but a later fall from that level still fails", any(x.startswith("Party filled in 60 rows, down from 84") for x in f))
f, _ = run(base + old + [prof(580)] * 3, prof(560))
check("after an acceptance, a full column in a list that grew and shrank a little is quiet", f, [])
back = [json.loads(json.dumps(prof(580))) for _ in range(2)]
f, _ = run(base + old + back, prof(472))
check("…and a big fall is one line about the list, not one per column", (len(f), "the list shrank" in f[0]), (1, True))
f, _ = run(base, prof(570))
check("ten members leaving is normal", f, [])


class WS:
    def __init__(self, v):
        self.v = v

    def get_all_values(self):
        return self.v


class Book:
    def __init__(self, tabs):
        self.t = tabs

    def worksheet(self, n):
        import gspread
        if n not in self.t:
            raise gspread.exceptions.WorksheetNotFound(n)
        return WS(self.t[n])


NOW = dt.datetime(2026, 12, 26, tzinfo=dt.timezone.utc)


def empty(why):
    return S.run(lambda _i: Book({"Committee_Roster": [HDR]}), "id", "Committee_Roster", NOW, (OSError,), write=False,
                 bill_tab=False, why_empty=why)


r = empty(lambda: "both committee feeds are for 2027-2028")
check("an empty roster with proof is not due (no pass, no incident)", (r["state"], "2027-2028" in r["detail"]), ("not_yet_due", True))
check("an empty roster without proof fails", [empty(lambda: "")["state"], empty(None)["state"]], ["failing", "failing"])

print("package versions are fixed")
sys.path.insert(0, os.path.join(ROOT, "tools"))
import prepush_audit as A  # noqa: E402
import tempfile  # noqa: E402

real: list = []
A.check_pinned_installs(real)
check("every job here installs fixed versions", real, [])
with tempfile.TemporaryDirectory() as tmp:
    os.makedirs(os.path.join(tmp, ".github", "workflows"))
    with open(os.path.join(tmp, "constraints.txt"), "w", encoding="utf-8") as fh:
        fh.write("# x\npandas==2.3.3\n")
    with open(os.path.join(tmp, ".github", "workflows", "a.yml"), "w", encoding="utf-8") as fh:
        fh.write("  run: pip install pandas\n  run: pip install -c constraints.txt pandas\n"
                 "  run: pip install -c constraints.txt polars\n  run: pip install x==1\n")
    planted: list = []
    A.check_pinned_installs(planted, tmp)
check("a loose install, and one missing from the list, are refused", [x.split(" ")[0] for x in planted],
      [".github/workflows/a.yml:1", ".github/workflows/a.yml:3"])

print("OK" if not FAILS else f"{FAILS} FAILED")
sys.exit(1 if FAILS else 0)
