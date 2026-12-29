"""The forecast record: a changed entry is caught, a late forecast is never scored, a worse season rings and a normal one doesn't. No network."""
import os
import sys
import unittest
import unittest.mock
import urllib.error

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools", "forecast_log"))
import ledger  # noqa: E402
import score  # noqa: E402
import seals  # noqa: E402

S = "PA · out of first committee"


def book(n=3):
    rows = []
    for i in range(n):
        rows.append(ledger.entry(rows, f"2027-01-{10 + i}T10:00:00Z", S, [{"bill": f"B{i}", "filed": "2027-01-05", "p": {"round 5": .5 + i / 10}}]))
    return rows


class FakeGitHub:
    def __init__(self):
        self.commits, self.refs, self.hour = [], {}, 0

    def __call__(self, method, path, body=None):
        if method == "GET" and path.startswith("git/ref/"):
            if path[len("git/ref/"):] not in self.refs:
                raise urllib.error.HTTPError(path, 404, "no", {}, None)
            return {"object": {"sha": self.refs[path[len("git/ref/"):]]}}
        if path.startswith("commits?"):
            return [] if path.split("page=")[-1] != "1" else list(reversed(self.commits))
        if path == "git/commits":
            self.hour += 1
            self.commits.append({"commit": {"message": body["message"], "committer": {"date": f"2027-02-01T{self.hour:02}:00:00Z"}}})
            return {"sha": f"c{len(self.commits)}"}
        if path == "git/refs":
            self.refs[body["ref"][len("refs/"):]] = body["sha"]
        elif method == "PATCH":
            assert body["force"] is False
            self.refs[path[len("git/refs/"):]] = body["sha"]
        return {"sha": "tree", "tree": {"sha": "tree"}}


class Record(unittest.TestCase):
    def test_good_record_reads_back(self):
        rows = book()
        self.assertEqual(ledger.check(rows), [])
        self.assertEqual(ledger.read(rows)[2][2][0]["p"]["round 5"], .7)

    def test_any_change_is_caught(self):
        for how in ("forecast", "time", "removed", "swapped", "cut short"):
            rows = book()
            sealed = {i: (r[4], r[1]) for i, r in enumerate(rows, 1)}
            if how == "forecast":
                rows[1][6] = ledger.pack([{"bill": "B1", "p": {"round 5": .99}}])
            elif how == "time":
                rows[1][1] = "2027-01-01T00:00:00Z"
            elif how == "removed":
                del rows[1]
            elif how == "swapped":
                rows[0], rows[1] = rows[1], rows[0]
            else:
                del rows[2]
            self.assertTrue(ledger.check(rows, sealed), how)

    def test_a_whole_rewritten_record_is_caught_by_the_public_seals(self):
        sealed = {i: (r[4], r[1]) for i, r in enumerate(book(), 1)}
        fake = []
        for i in range(3):
            fake.append(ledger.entry(fake, f"2027-01-{10 + i}T10:00:00Z", S, [{"bill": "B", "p": {"round 5": .9}}]))
        self.assertEqual(ledger.check(fake), [])
        self.assertTrue(ledger.check(fake, sealed))

    def test_clock_never_runs_back(self):
        with self.assertRaises(RuntimeError):
            ledger.entry(book(), "2026-12-01T00:00:00Z", S, [])

    def test_a_long_entry_is_split_and_joined(self):
        many = [{"bill": f"B{i}", "p": {"r": float(x)}} for i, x in enumerate(np.random.default_rng(0).random(9000))]
        row = ledger.entry([], "2027-01-01T00:00:00Z", S, many)
        self.assertGreater(len(row), 7)
        self.assertLessEqual(max(map(len, row)), ledger.CELL)
        self.assertEqual(ledger.read([row])[0][2], many)

    def test_seals_round_trip_and_count_from_githubs_time(self):
        gh, rows = FakeGitHub(), book()
        self.assertEqual(seals.read("pa", gh), ("", {}))
        head = seals.add("pa", [ledger.line(rows[0])], "", gh)
        seals.add("pa", [ledger.line(r) for r in rows[1:]], head, gh)
        _, public = seals.read("pa", gh)
        self.assertEqual(ledger.check(rows, public), [])
        self.assertEqual([r[0] for r in ledger.read(rows, public)], ["2027-02-01T01:00:00Z", "2027-02-01T02:00:00Z", "2027-02-01T02:00:00Z"])
        self.assertNotIn("B1", gh.commits[1]["commit"]["message"])

    def test_other_github_errors_are_not_an_empty_record(self):
        def down(*_a, **_k):
            raise urllib.error.HTTPError("x", 502, "bad gateway", {}, None)
        with self.assertRaises(urllib.error.HTTPError):
            seals.read("pa", down)


class Scoring(unittest.TestCase):
    TABLE = [.05, .15, .25, .35, .45, .55, .65, .75, .85, .95]

    def test_only_forecasts_made_before_the_day_count(self):
        k = ("HB 1", "v", "")
        asked = {k: [("2027-02-01T10:00:00Z", .9), ("2027-02-03T10:00:00Z", .1)]}
        self.assertEqual(score.judge(asked, {k: (1, "2027-02-03")}, self.TABLE)["right"], 1.0)
        got = score.judge(asked, {k: (1, "2027-02-01")}, self.TABLE)
        self.assertEqual((got["answered"], got["answered before a forecast was public"]), (0, 1))
        self.assertEqual(score.judge({}, {k: (1, "2027-02-03")}, self.TABLE)["answered but never asked"], 1)

    def test_a_late_evening_forecast_counts_for_the_next_morning(self):
        k = ("HB 1", "v", "")
        for at, counted in (("2027-02-02T03:30:00Z", 1), ("2027-02-02T05:30:00Z", 0)):     # 10:30 pm on the 1st, and half past midnight on the 2nd, in Richmond
            self.assertEqual(score.judge({k: [(at, .9)]}, {k: (1, "2027-02-02")}, self.TABLE)["answered"], counted)

    def test_once_only_streams_keep_the_first_answer(self):
        e = [("2027-01-10T00:00:00Z", S, [{"bill": "B", "filed": "f", "p": {"round 5": .2}}]), ("2027-01-11T00:00:00Z", S, [{"bill": "B", "filed": "f", "p": {"round 5": .9}}])]
        self.assertEqual(score.questions(e)[f"{S} · round 5"][("B", "f", "")], [("2027-01-10T00:00:00Z", .2)])

    def test_rings_when_worse_and_not_when_the_same(self):
        g = np.random.default_rng(1)
        p = g.random(1500)
        y = (g.random(1500) < score.share(self.TABLE, p)).astype(int)
        self.assertLess(score.worse(p, y, range(1500), self.TABLE, .025)[0], score.WARN)
        self.assertGreater(score.worse(g.permutation(p), y, range(1500), self.TABLE, .025)[0], score.WARN)

    def test_a_forecast_that_stops_being_sure_rings_before_any_vote(self):
        asked = lambda c: {(f"HB {i}", "v", ""): [("2027-02-01T10:00:00Z", c)] for i in range(80)}  # noqa: E731
        self.assertTrue(score.judge(asked(.6), {}, self.TABLE, 0, .5)["vague"])
        self.assertFalse(score.judge(asked(.9), {}, self.TABLE, 0, .5)["vague"])

    def test_everything_wrong_rings(self):
        asked = {(f"HB {i}", "v", ""): [("2027-02-01T10:00:00Z", .9)] for i in range(80)}
        got = score.judge(asked, {k: (0, "2027-02-03") for k in asked}, self.TABLE, 0, 0, .05)
        self.assertTrue(got["warn"], got)
        self.assertFalse(score.judge(asked, {k: (1, "2027-02-03") for k in asked}, self.TABLE, 0, 0, .05)["warn"])

    def test_a_dry_run_checks_what_it_just_made(self):
        import contextlib
        import io
        import run
        rows = [{"bill": f"B{i}", "filed": "2027-01-05", "p": {k: .6 for k in ("round 4", "round 5", "round 6")}} for i in range(80)]
        with unittest.mock.patch.dict(os.environ, clear=True), contextlib.redirect_stdout(io.StringIO()) as said:
            code = run.keep("pa", None, True, lambda _entries, _day: ([(S, rows)], {}, {S: {}}, {}))
        self.assertEqual(code, 1)                   # 80 forecasts, none of them sure
        self.assertIn('"asked": 80', said.getvalue())

    def test_a_trial_never_touches_the_record(self):
        with World() as w:
            self.assertEqual(w.run([(S, [w.row])], trial=True), 0)
        self.assertEqual((sorted(w.tabs), list(w.gh.refs)), (["Forecast_Log_Trial", "Forecast_Score_Trial"], ["seals/pa-trial"]))

    def test_pennsylvania_waits_until_a_bill_is_old_enough(self):
        filed = {b: "2027-01-10" for b in ("fast", "slow", "never", "odd")} | {"young": "2027-04-01"}
        got = score.pa_answers(filed, {"fast": "2027-02-01", "slow": "2027-09-01", "never": "", "odd": "unknown", "young": ""}, "2027-04-20")
        self.assertEqual({k[0]: v for k, v in got.items()}, {"fast": (1, "2027-02-01"), "slow": (0, "2027-04-10"), "never": (0, "2027-04-10")})


class World:
    """A stand-in for the sheet, GitHub's seals and Slack, so a whole run can be made, and broken, without a network."""
    row = {"bill": "B1", "filed": "2027-01-05", "p": {k: .9 for k in ("round 4", "round 5", "round 6")}}

    def __init__(self, slack=True):
        self.tabs, self.gh, self.slack, self.sent, self.day = {}, FakeGitHub(), slack, [], "2027-01-10"

    def __enter__(self):
        import contextlib
        import datetime
        import io
        import gspread
        import run
        import sheet_replace
        import watch
        w = self

        class Tab:
            col_count = 20

            def __init__(self):
                self.grid, self.cells = [], {}

            def update(self, values, **_k):
                self.grid = [list(v) for v in values]

            def get_all_values(self):
                return [[str(x) for x in r] for r in self.grid]

            def append_rows(self, rows, **_k):
                self.grid += rows

            def acell(self, a):
                return unittest.mock.Mock(value=self.cells.get(a))

        class Sheet:
            def worksheet(self, title):
                if title not in w.tabs:
                    raise gspread.exceptions.WorksheetNotFound(title)
                return w.tabs[title]

            def add_worksheet(self, title, **_k):
                w.tabs[title] = Tab()
                return w.tabs[title]

        def replace(_s, title, _rows, cells=None):
            w.tabs.setdefault(title, Tab()).cells = cells or {}

        def post(_hook, text):
            if not w.slack:
                raise OSError("down")
            w.sent.append(text)
        read, add = seals.read, seals.add
        self.sheet, self.mod = Sheet(), run
        self.on = [unittest.mock.patch.dict(os.environ, {"GITHUB_TOKEN": "x", "SLACK_WEBHOOK_URL": "hook"}), contextlib.redirect_stdout(io.StringIO()),
                   unittest.mock.patch.object(seals, "read", lambda n: read(n, w.gh)), unittest.mock.patch.object(seals, "add", lambda n, ln, h: add(n, ln, h, w.gh)),
                   unittest.mock.patch.object(sheet_replace, "replace_or_create", replace), unittest.mock.patch.object(watch, "post", post), unittest.mock.patch.object(run.time, "sleep", lambda _s: None),
                   unittest.mock.patch.object(run, "_now", lambda: datetime.datetime.fromisoformat(w.day + "T10:45:00+00:00"))]
        for x in self.on:
            x.__enter__()
        return self

    def __exit__(self, *a):
        for x in reversed(self.on):
            x.__exit__(*a)

    def run(self, made=(), found=None, trial=False, make=None):
        return self.mod.keep("pa", self.sheet, False, make or (lambda _e, _d: (list(made), {"x": 1}, {S: {}}, dict(found or {}))), trial)

    def days(self):
        return [rows[0] for _at, s, rows in ledger.read(self.tabs["Forecast_Log"].get_all_values()[1:]) if s == "PA · day"]


def export(path, bills, says=None, made="January 10, 2027 5:30:14 AM EST"):
    """A small export in the state's own shape. bills: {number: [(sequence, name, district)]}"""
    import zipfile
    body = "".join(f'<bill id="20270HB{n:04}"><body>H</body><type>B</type><number>{n:04}</number><sponsors>' + "".join(
        f'<sponsor sequenceNumber="{q:02}" party="D" body="H" districtNumber="{d}">{who}</sponsor>' for q, who, d in sp) + "</sponsors></bill>" for n, sp in bills.items())
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("x.xml", f'<historyExport exportDate="{made}" totalDocuments="{len(bills) if says is None else says}">{body}</historyExport>')
    return path


class Whole(unittest.TestCase):
    """Each way a day could be saved short, planted: every one is named, and none can be read as "no new co-sponsors"."""
    TWO = [(1, "Smith", "1"), (2, "Jones", "2")]

    def setUp(self):
        import tempfile
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.path = os.path.join(self.dir.name, "e.zip")

    def read(self, bills, **k):
        import whole
        return whole.read("2027_0", export(self.path, bills, **k))

    def found(self, got, saved, lost=None, now="2027-01-10T12:00:00Z"):
        import watch
        import whole
        changed, left, gone = whole.compare(got, saved)
        return changed, whole.problems(got, left, gone, {**{k: [] for k in ("waiting", "undated", "no answer", "unknown day")}, **(lost or {})}, watch.when(now))

    def test_a_quiet_day_has_no_problem_and_no_change(self):
        self.assertEqual(self.found(self.read({1: self.TWO}), {"2027_HB1": ["H|JONES|2"]}), ([], {}))

    def test_a_file_shorter_than_it_says_saves_nothing(self):
        for says in (2, ""):
            with self.assertRaisesRegex(RuntimeError, "nothing saved"):
                self.read({1: self.TWO}, says=says)

    def test_a_file_with_no_single_list_inside_saves_nothing(self):
        import zipfile
        import whole
        for names in ([], ["a.xml", "b.xml"], ["readme.txt"]):
            with zipfile.ZipFile(self.path, "w") as z:
                for n in names:
                    z.writestr(n, "<x/>")
            with self.assertRaisesRegex(RuntimeError, "nothing saved"):
                whole.read("2027_0", self.path)

    def test_an_unreadable_list_is_unknown_and_never_unchanged_or_empty(self):
        for broken in ([], [(1, "Smith", "1"), (3, "Lee", "3")], [(1, "Smith", "1"), (2, "Lee", "3"), (2, "Lee", "3")], [(1, "Smith", "1"), (2, "", "2")], [(1, "Smith", "1"), (2, "Lee", "")]):
            changed, bad = self.found(self.read({1: self.TWO, 2: broken}), {"2027_HB1": ["H|JONES|2"], "2027_HB2": ["H|LEE|3"]})
            self.assertEqual((changed, list(bad)), ([], ["unreadable 2027_HB2"]), broken)

    def test_no_cosponsors_is_an_answer(self):
        self.assertEqual(self.found(self.read({1: self.TWO[:1]}), {}), ([{"bill": "2027_HB1", "names": []}], {}))

    def test_a_bill_that_vanished_is_told_and_stays_told(self):
        got = self.read({1: self.TWO})
        changed, bad = self.found(got, {"2027_HB1": ["H|JONES|2"], "2027_HB2": ["H|LEE|3"]})
        self.assertEqual((changed, list(bad)), ([{"bill": "2027_HB2", "names": None}], ["gone 2027_HB2"]))
        self.assertEqual(self.found(got, {"2027_HB1": ["H|JONES|2"], "2027_HB2": None})[1].keys(), bad.keys())

    def test_many_gone_or_unreadable_saves_nothing(self):
        many = {n: self.TWO for n in range(1, 41)}
        saved = {f"2027_HB{n}": ["H|JONES|2"] for n in range(1, 41)}
        for bills in ({n: v for n, v in many.items() if n > 6}, many | {n: [] for n in range(1, 7)}):
            with self.assertRaisesRegex(RuntimeError, "nothing saved"):
                self.found(self.read(bills), saved)

    def test_lists_cut_short_on_many_bills_are_told(self):
        got = self.read({n: self.TWO[:1] for n in range(1, 41)})
        self.assertEqual(list(self.found(got, {f"2027_HB{n}": ["H|JONES|2"] for n in range(1, 41)})[1]), ["left"])
        self.assertEqual(self.found(got, {f"2027_HB{n}": ["H|JONES|2"] for n in range(1, 6)})[1], {})

    def test_an_old_or_undated_file_is_told(self):
        self.assertEqual(list(self.found(self.read({1: self.TWO}), {}, now="2027-01-14T12:00:00Z")[1]), ["stale"])
        self.assertEqual(list(self.found(self.read({1: self.TWO}, made="soon"), {})[1]), ["stamp"])

    def test_a_bill_with_no_forecast_is_told(self):
        lost = {"waiting": ["a"], "undated": ["b"], "no answer": ["c"], "unknown day": ["d"]}
        self.assertEqual(list(self.found(self.read({1: self.TWO}), {}, lost)[1]), ["waiting a", "undated b", "no answer c", "unknown day d"])

    def test_the_state_not_listing_its_session_is_told_after_three_days(self):
        import datetime
        import whole
        day = lambda d: whole.not_listed("2025_0", "2027_0", datetime.date(2027, 1, d))  # noqa: E731
        self.assertEqual((day(8), list(day(9))), ({}, ["not listed"]))

    def test_every_saved_day_leaves_a_mark_even_when_nothing_changed(self):
        with World() as w:
            codes = [w.run()]
            w.day = "2027-01-11"
            codes.append(w.run())
        self.assertEqual((codes, [d["day"] for d in w.days()], [d["saved"] for d in w.days()], w.sent), ([0, 0], ["2027-01-10", "2027-01-11"], [{}, {}], []))

    def test_a_problem_is_told_once_then_weekly_and_again_if_it_returns(self):
        bad = {"stale": ("stale", "", "old file"), "gone B7": ("gone", "B7", "bills on record are no longer in the state's file")}
        told = []
        with World() as w:
            for day, found in (("2027-01-10", bad), ("2027-01-11", bad), ("2027-01-17", bad), ("2027-01-18", {}), ("2027-01-19", bad)):
                w.day = day
                self.assertEqual(w.run(found=found), 0)
                told.append(len(w.sent))
        self.assertEqual(told, [1, 1, 2, 2, 3])
        self.assertIn("1 bills on record are no longer in the state's file: B7", w.sent[0])
        self.assertEqual([d["problems"] for d in w.days()], [["gone B7", "stale"]] * 3 + [[], ["gone B7", "stale"]])
        self.assertNotIn("B7", w.sent[1])                    # one bill's problem isn't repeated, but still counted
        self.assertIn("1 told earlier and still there", w.sent[1])

    def test_a_message_slack_refused_fails_the_run_and_is_sent_the_next_time(self):
        bad = {"stamp": ("stamp", "", "no date")}
        with World(slack=False) as w:
            self.assertEqual(w.run(found=bad), 1)
            self.assertEqual(len(w.days()), 1)              # the day itself is saved
            w.slack, w.day = True, "2027-01-11"
            self.assertEqual(w.run(), 0)                    # the problem showed on one day only, and is still sent
            w.day = "2027-01-12"
            self.assertEqual(w.run(), 0)
        self.assertEqual(len(w.sent), 1)
        self.assertIn("no date", w.sent[0])

    def test_the_sealed_day_names_a_forecast_gone_vague(self):
        rows = [{**World.row, "bill": f"B{i}", "p": {k: .6 for k in World.row["p"]}} for i in range(80)]
        with World() as w:
            self.assertEqual(w.run([(S, rows)]), 0)
        self.assertEqual((w.days()[0]["problems"], w.days()[0]["saved"], len(w.sent)), ([f"vague {S} · round {n}" for n in (4, 5, 6)], {S: 80}, 1))
        self.assertEqual(ledger.read(w.tabs["Forecast_Log"].get_all_values()[1:])[-1][1], "PA · day")

    def test_a_run_that_stops_halfway_loses_no_problem(self):
        import datetime
        import pa_live
        import run
        bad = {"left": ("left", "", "lists cut short")}
        with World() as w:                                      # stopped after the scores, before the day was closed
            with unittest.mock.patch.object(run.watch, "day_stream", lambda _n: 1 / 0), self.assertRaises(ZeroDivisionError):
                w.run(found=bad)
            self.assertEqual((w.days(), w.sent), ([], []))
            self.assertEqual(w.run(), 0)
        self.assertEqual(len(w.sent), 1)
        self.assertIn("lists cut short", w.sent[0])
        export(self.path, {n: self.TWO[:1] for n in range(1, 41)})                  # stopped after the short lists were saved
        full, short = ([{"bill": f"2027_HB{n}", "names": v} for n in range(1, 41)] for v in (["H|JONES|2"], []))
        entries = [("2027-01-09T10:45:00Z", run.LISTS, full), ("2027-01-09T10:45:00Z", "PA · day", [{}]), ("2027-01-10T10:45:00Z", run.LISTS, short)]
        with unittest.mock.patch.object(pa_live, "forecast", lambda *_a: ([], {"bills": 40, "waiting_for_committee": 40}, {"waiting": [], "undated": [], "no answer": []})), \
                unittest.mock.patch.object(pa_live, "outcomes", lambda *_a: ({}, {})), unittest.mock.patch.object(run, "watcher", dict):
            made, _c, _a, found = run.read_day(entries, "2027-01-10", "2027_0", self.path, datetime.datetime(2027, 1, 10, 12, tzinfo=datetime.timezone.utc))
        self.assertEqual((made[0][1], list(found)), ([], ["left"]))

    def test_a_day_that_could_not_be_read_leaves_no_mark(self):
        def make(_e, _d):
            raise RuntimeError("DATA_ANOMALY: nothing saved")
        with World() as w, self.assertRaises(RuntimeError):
            w.run(make=make)
        self.assertEqual((w.days(), w.gh.refs), ([], {}))

    def test_bills_that_do_not_add_up_save_nothing(self):
        import datetime
        import pa_live
        import run
        export(self.path, {1: self.TWO, 2: self.TWO})
        for counts in ({"bills": 2, "forecast now": 1}, {"bills": 1, "forecast now": 1}):
            with unittest.mock.patch.object(pa_live, "forecast", lambda *_a, c=counts: ([], dict(c), {"waiting": [], "undated": [], "no answer": []})), \
                    unittest.mock.patch.object(pa_live, "outcomes", lambda *_a: ({}, {})), self.assertRaisesRegex(RuntimeError, "accounted for"):
                run.read_day([], "2027-01-10", "2027_0", self.path, datetime.datetime.now(datetime.timezone.utc))

    def test_the_check_for_missed_days_is_itself_checked(self):
        import run
        import watch
        ran = {"created_at": "2027-01-09T10:00:00Z", "conclusion": "success"}
        for got, want in (([ran], []), ([{**ran, "created_at": "2027-01-08T10:00:00Z"}], ["watcher"]), ([{**ran, "conclusion": "failure"}], ["watcher"]), ([], ["watcher"]), (None, ["watcher unknown"])):
            with World(), unittest.mock.patch.dict(os.environ, {"GITHUB_REPOSITORY": "o/r"}), unittest.mock.patch.object(watch, "runs", lambda *_a, g=got: g if g is not None else {}["down"]):
                self.assertEqual(list(run.watcher()), want)


class Watch(unittest.TestCase):
    """A day the job never ran reaches Slack once; a slow day doesn't."""
    ROOT = os.path.dirname(os.path.abspath(__file__))

    def look(self, sealed=None, runs=(), now="2027-01-09T12:00:00Z", step="success", stream="PA · day"):
        import watch

        def get(path, _token):
            if "matching-refs" in path:
                return [{"ref": "refs/seals/pa-trial", "object": {"sha": "t"}}] + ([{"ref": "refs/seals/pa", "object": {"sha": "s"}}] if sealed else [])
            if "/commits?sha=s" in path:
                return [{"commit": {"message": 'pa: 1 sealed\n\n{"entry": 1, "stream": "%s"}' % stream, "committer": {"date": sealed}}}]
            if path.endswith("/jobs"):
                return {"jobs": [{"steps": [{"name": watch.TELLS, "conclusion": step}]}]}
            return {"workflow_runs": [{**r, "html_url": "RUN"} for r in runs]}
        return watch.look("o/r", "t", watch.when(now), get)

    @staticmethod
    def ran(at, result="success", event="schedule", title="PA · Votes · Update · live write"):
        return {"created_at": at, "conclusion": result, "event": event, "display_title": title, "head_branch": "main", "status": "completed" if result else "in_progress", "id": 1}

    def test_a_missed_day_is_told_and_a_slow_one_is_not(self):
        self.assertEqual(self.look("2027-01-08T03:06:00Z"), {})                                  # 32.9 h, the longest slow gap measured
        (text,) = self.look("2027-01-07T17:00:00Z").values()                                     # nothing on the 8th
        self.assertIn("Jan 7, 12:00 PM Eastern, 43 hours ago", text)
        self.assertEqual(list(self.look()), ["missed-never"])

    def test_a_run_that_says_it_worked_but_sealed_no_day_is_a_missed_day(self):
        self.assertEqual(len(self.look("2027-01-07T17:00:00Z", [self.ran("2027-01-09T10:45:00Z")])), 1)
        self.assertEqual(list(self.look("2027-01-09T10:45:00Z", stream="PA · co-sponsor lists")), ["missed-never"])     # saved something, never finished a day

    def test_a_failed_run_whose_own_message_was_lost_is_told(self):
        failed = [self.ran("2027-01-09T10:45:00Z", "failure"), self.ran("2027-01-08T10:45:00Z")]
        self.assertEqual(self.look("2027-01-08T10:50:00Z", failed), {})
        for step in ("failure", "skipped", None):
            self.assertEqual(list(self.look("2027-01-08T10:50:00Z", failed, step=step)), ["failed-1"], step)

    def test_not_being_able_to_check_is_told_and_a_deaf_slack_fails_the_run(self):
        import contextlib
        import io
        import tempfile
        import watch

        def down(*_a, **_k):
            raise OSError("down")
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()), unittest.mock.patch.object(watch.time, "sleep"), \
                unittest.mock.patch.dict(os.environ, {"SAY": d + "/say", "GITHUB_OUTPUT": d + "/out", "GITHUB_REPOSITORY": "o/r", "GITHUB_TOKEN": "t", "SLACK_WEBHOOK_URL": "hook"}), \
                unittest.mock.patch.object(watch, "look", down), unittest.mock.patch.object(watch, "post", down), \
                unittest.mock.patch.object(watch, "patiently", lambda do, what, _p=watch.patiently: _p(do, what, lambda _s: None)):
            self.assertEqual(watch.main(["look"]), 0)
            with open(d + "/say", encoding="utf-8") as f:
                self.assertIn("could not check", f.read())
            with open(d + "/out", encoding="utf-8") as f:
                self.assertIn("key=unreadable\n", f.read())
            self.assertEqual(watch.main(["say"]), 1)

    def test_it_watches_the_job_as_that_job_is_written(self):
        import watch
        with open(os.path.join(self.ROOT, ".github", "workflows", watch.JOB), encoding="utf-8") as f:
            job = f.read()
        self.assertIn(watch.NAME, job.splitlines()[0])
        self.assertIn(f"- name: {watch.TELLS}\n", job)
        self.assertTrue(os.path.exists(os.path.join(self.ROOT, ".github", "workflows", watch.SELF)))
        self.assertIn("""(github.event_name == 'schedule' || inputs.mode == 'write' || inputs.mode == 'scheduled') && '· live write'""", job)

    def test_the_second_clock_of_the_day_does_nothing(self):
        import once
        first = self.ran("2027-01-09T10:45:00Z", event="workflow_dispatch")
        def done(runs, now, me=2):
            return once.done_today(runs, me, once.watch.when(now))
        self.assertTrue(done([first], "2027-01-09T18:00:00Z"))                                   # GitHub's, hours later
        self.assertTrue(done([{**first, "conclusion": None, "status": "in_progress"}], "2027-01-09T10:48:00Z"))   # both at once: the list lags a run that has just ended
        self.assertTrue(done([first], "2027-01-10T04:30:00Z"))                                   # 11:30 that night, Eastern
        self.assertFalse(done([first], "2027-01-10T10:45:00Z"))                                  # the next morning
        self.assertFalse(done([first], "2027-01-09T10:46:00Z", me=1))                            # a run never counts itself
        for other in ({"conclusion": "failure"}, {"conclusion": "cancelled"}, {"display_title": "PA · Votes · Update · test run"}, {"conclusion": None, "status": "pending"}):
            self.assertFalse(done([{**first, **other}], "2027-01-09T18:00:00Z"), other)

    def test_every_working_step_waits_for_that_answer(self):
        with open(os.path.join(self.ROOT, ".github", "workflows", "forecast_log.yml"), encoding="utf-8") as f:
            steps = f.read().split("    steps:\n")[1].split("\n      - ")[1:]
        working = [s for s in steps if "Was today's run" not in s and "Tell Slack" not in s]
        self.assertEqual(len(working), 4)
        for s in working:
            self.assertIn("steps.once.outputs.go != 'no'", s)


if __name__ == "__main__":
    unittest.main()
