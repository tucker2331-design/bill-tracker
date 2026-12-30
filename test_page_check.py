"""The daily page check never lets a missing answer pass for a clean day (tools/page_check/report.py, docs/testing/page_check.md). Each fault is planted here.
The faults on the pages themselves are planted in tools/page_check/open_all.regression.mjs, which needs a browser."""
import contextlib
import datetime
import io
import json
import os
import re
import sys
import tempfile

import yaml

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "tools", "page_check"))
import report as R  # noqa: E402

bad = 0


def ok(cond, what):
    global bad
    bad += not cond
    print(("ok   " if cond else "FAIL ") + what)


def good(st, **over):
    n = {"bills": 1200, "war-room": 1200, "legislators": 150}
    return {"state": st, "steps": {"expected": n, "opened": {**n, **over}}, "problems": []}


ALL = R.states()
ok({"VA", "PA", "CA"} <= set(ALL), f"every site is found from its own settings file: {ALL}")
sent = []
R.watch.post = lambda hook, text: sent.append(text)
R.watch.patiently.__defaults__ = (lambda s: None,)      # no waiting between tries


def run(results, hook="x"):
    """The messages a day with these result files sends, and the exit code."""
    sent.clear()
    with tempfile.TemporaryDirectory() as d:
        for st, got in results.items():
            with open(os.path.join(d, f"{st}.json"), "w", encoding="utf-8") as f:
                f.write(got if isinstance(got, str) else json.dumps(got))
        with contextlib.redirect_stdout(io.StringIO()):
            return R.tell(d, "RUN", hook), list(sent)


day = {st: good(st) for st in ALL}
ok(run(day) == (0, []), "a clean day sends nothing")
code, msgs = run({st: g for st, g in day.items() if st != "PA"})
ok(code == 0 and len(msgs) == 1 and "PA, the check stopped partway or never started" in msgs[0], f"a state with no result is told: {msgs}")
_, msgs = run({})
ok(len(msgs) == 1 and all(st in msgs[0] for st in ALL), "no state answered: one message naming them all")
_, msgs = run({**day, "PA": '{"state": "PA", "prob'})
ok(len(msgs) == 1 and "PA, the check stopped" in msgs[0], "a result cut off in the middle is told")
_, msgs = run({**day, "PA": good("VA")})
ok(len(msgs) == 1 and "PA, the check stopped" in msgs[0], "another state's result does not stand in for it")
_, msgs = run({**day, "PA": good("PA", bills=1100)})
ok(len(msgs) == 1 and "only 1,100 of 1,200 bill pages were opened" in msgs[0], f"fewer pages than the sheet lists is told: {msgs}")
short = good("PA")
del short["steps"]["expected"]["legislators"]
ok("no member pages were opened" in run({**day, "PA": short})[1][0], "a kind of page nobody opened is told")
_, msgs = run({**day, "PA": {"state": "PA", "steps": None, "problems": [{"where": "steps", "what": "step failed: the Bill_Tracker tab gave 0 rows and says it holds 0"}]}})
ok(len(msgs) == 1 and "none of its bill or member pages were opened: step failed: the Bill_Tracker tab gave 0 rows" in msgs[0], f"an empty or unreadable list is told once, with the reason: {msgs}")

broken = {**good("PA"), "problems": [{"where": f"/bills/HB{i}", "what": "the page is empty"} for i in range(900)] + [{"where": "phone /calendar", "what": "scrolls sideways by 12px"}, {"where": "desktop /calendar", "what": "scrolls sideways by 9px"}]}
_, msgs = run({**day, "PA": broken})
ok(len(msgs) == 2 and "900 pages: the page is empty (such as /bills/HB0, /bills/HB1, /bills/HB2)" in msgs[0] and "1 page: scrolls sideways" in msgs[1], f"one message per problem, not one per page: {msgs}")
_, msgs = run({st: {**good(st), "problems": [{"where": "/bills/X1", "what": f"links to a page that does not exist: /legislators/{st}"}]} for st in ALL})
ok(len(msgs) == 1 and all(f"{st}, 1 page" in msgs[0] for st in ALL), "the same problem in every state is one message")
_, msgs = run({**day, "PA": {**good("PA"), "problems": [{"where": "/", "what": "script error: " + w} for w in "abcdefghij"]}})
ok(len(msgs) == R.AT_MOST and "5 more problems" in msgs[-1], f"many problems: the last message says how many are left: {msgs[-1]}")
ok(run({**day, "PA": broken}, hook=None) == (0, []), "a test run sends nothing")
ok(run({**day, "PA": broken}, hook="") == (1, []) and run(day, hook="") == (1, []), "a real run whose Slack address is gone fails, on a clean day too")


def refuse(hook, text):
    raise OSError("no")


R.watch.post = refuse
ok(run({**day, "PA": broken})[0] == 1, "Slack refusing a message fails the step, which the watcher then sees")

NOW = datetime.datetime(2027, 1, 5, 18, tzinfo=datetime.timezone.utc)


def seen(*runs):
    """look() for runs given newest first as (hours ago, did it tell, how it ended, is it a real run)."""
    rows = [{"id": i, "head_branch": "main", "event": "schedule" if real else "workflow_dispatch", "display_title": "x · test run", "status": "completed" if end else "in_progress",
             "conclusion": end, "created_at": (NOW - datetime.timedelta(hours=h)).isoformat(), "html_url": f"RUN{i}"} for i, (h, _t, end, real) in enumerate(runs)]
    steps = {i: t for i, (_h, t, *_r) in enumerate(runs)}

    def get(path, _token):
        if "/jobs" not in path:
            return {"workflow_runs": rows}
        t = steps[int(path.split("/")[-2])]
        return {"jobs": [{"steps": [] if t is None else [{"name": R.TELLS, "conclusion": "success" if t else "failure"}]}]}
    return R.look("o/r", "t", NOW, get)


ok(seen((5, True, "success", True)) == {}, "it ran today: nothing to say")
ok(seen((5, True, "failure", True)) == {}, "it ran, found problems and told them: nothing more to say")
ok(list(seen()) == ["missed-never"], "it never ran at all")
ok(list(seen((40, True, "success", True)))[0].startswith("missed-2027"), "its last run was 40 hours ago")
ok(list(seen((5, False, "failure", True), (29, True, "success", True))) == ["untold-0"], "Slack refused today's messages")
ok(list(seen((5, None, "cancelled", True), (29, True, "success", True))) == ["untold-0"], "today's run was stopped before it could say anything")
ok(list(seen((1, True, "success", False)))[0] == "missed-never", "a test run is not a day's check")
ok(seen((0.2, None, None, True), (24, True, "success", True)) == {}, "one still running is not judged yet")
ok(list(seen(*[(24 * i + 5, None, "failure", True) for i in range(9)])) == ["missed-never"], "days of runs that never told anything")

with open(os.path.join(ROOT, ".github", "workflows", R.JOB), encoding="utf-8") as f:
    wf = yaml.safe_load(f)
ok(sorted(wf["jobs"]["open"]["strategy"]["matrix"]["state"]) == ALL, "the job opens every state that has a site")
ok(any(s.get("name") == R.TELLS for s in wf["jobs"]["tell"]["steps"]), "the watcher looks for the step the job really has")
ok(wf["jobs"]["tell"]["if"] == "always()" and wf["jobs"]["open"]["name"].endswith("(${{ matrix.state }})"), "it tells even when a state's job died, and each job names its state")
with open(os.path.join(ROOT, "tools", "page_check", "open_all.mjs"), encoding="utf-8") as f:
    kinds = re.search(r"KINDS = (\[.*?\])", f.read())
ok(kinds and json.loads(kinds.group(1)) == list(R.KINDS), "both halves know the same kinds of page")
print(f"\n{bad} FAILED" if bad else "\nALL PASS")
sys.exit(1 if bad else 0)
