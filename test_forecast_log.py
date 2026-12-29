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
            code = run.keep("pa", None, True, lambda _entries, _day: ([(S, rows)], {}, {S: {}}))
        self.assertEqual(code, 1)                   # 80 forecasts, none of them sure
        self.assertIn('"asked": 80', said.getvalue())

    def test_cosponsor_lists_stay_off_until_the_owner_says_yes(self):
        import run
        self.assertFalse(run.SAVE_LISTS)

    def test_a_trial_never_touches_the_record(self):
        import contextlib
        import io
        import run
        import sheet_replace
        tabs, gh, asked = {}, FakeGitHub(), []

        class Tab:
            col_count = 20

            def __init__(self):
                self.grid = []

            def update(self, values, **_k):
                self.grid = [list(v) for v in values]

            def get_all_values(self):
                return [[str(x) for x in r] for r in self.grid]

            def append_rows(self, rows, **_k):
                self.grid += rows

        class Sheet:
            def worksheet(self, title):
                import gspread
                if title not in tabs:
                    raise gspread.exceptions.WorksheetNotFound(title)
                return tabs[title]

            def add_worksheet(self, title, **_k):
                tabs[title] = Tab()
                return tabs[title]
        row = {"bill": "B1", "filed": "2027-01-05", "p": {k: .9 for k in ("round 4", "round 5", "round 6")}}
        read, add = seals.read, seals.add
        with unittest.mock.patch.dict(os.environ, {"GITHUB_TOKEN": "x"}), contextlib.redirect_stdout(io.StringIO()), \
                unittest.mock.patch.object(seals, "read", lambda n: asked.append(n) or read(n, gh)), unittest.mock.patch.object(seals, "add", lambda n, ln, h: add(n, ln, h, gh)), \
                unittest.mock.patch.object(sheet_replace, "replace_or_create", lambda _s, title, *_a, **_k: tabs.setdefault(title, None)):
            self.assertEqual(run.keep("pa", Sheet(), False, lambda _e, _d: ([(S, [row])], {}, {S: {}}), True), 0)
        self.assertEqual(sorted(tabs), ["Forecast_Log_Trial", "Forecast_Score_Trial"])
        self.assertEqual((set(asked), list(gh.refs)), ({"pa-trial"}, ["seals/pa-trial"]))

    def test_pennsylvania_waits_until_a_bill_is_old_enough(self):
        filed = {b: "2027-01-10" for b in ("fast", "slow", "never", "odd")} | {"young": "2027-04-01"}
        got = score.pa_answers(filed, {"fast": "2027-02-01", "slow": "2027-09-01", "never": "", "odd": "unknown", "young": ""}, "2027-04-20")
        self.assertEqual({k[0]: v for k, v in got.items()}, {"fast": (1, "2027-02-01"), "slow": (0, "2027-04-10"), "never": (0, "2027-04-10")})


class Watch(unittest.TestCase):
    """A day the job never ran reaches Slack once; a slow day doesn't."""
    ROOT = os.path.dirname(os.path.abspath(__file__))

    def ask(self, made, now="2027-01-09T12:00:00Z", read=None, say=None):
        import contextlib
        import io
        import watch
        sent = []
        with contextlib.redirect_stdout(io.StringIO()):
            got = watch.check(watch.when(now), "PAGE", read or (lambda: made), say or sent.append, lambda _s: None)
        return got, sent

    @staticmethod
    def ran(at, result="success", event="schedule", title="PA · Votes · Update · live write"):
        return {"created_at": at, "conclusion": result, "event": event, "display_title": title, "head_branch": "main", "status": "completed" if result else "in_progress", "id": 1}

    def test_a_missed_day_is_told_and_a_slow_one_is_not(self):
        self.assertEqual(self.ask([self.ran("2027-01-08T03:06:00Z")]), ((0, False), []))         # 32.9 h, the longest slow gap measured
        (code, told), sent = self.ask([self.ran("2027-01-07T17:00:00Z")])                        # nothing on the 8th
        self.assertEqual((code, told, len(sent)), (0, True, 1))
        self.assertIn("Jan 7, 12:00 PM Eastern, 43 hours ago", sent[0])
        self.assertTrue(self.ask([])[0][1])                                                      # never ran at all

    def test_only_a_real_finished_run_counts(self):
        old = self.ran("2027-01-07T17:00:00Z")
        for other in (self.ran("2027-01-09T01:00:00Z", "cancelled"), self.ran("2027-01-09T01:00:00Z", None), self.ran("2027-01-09T01:00:00Z", "timed_out"),
                      self.ran("2027-01-09T01:00:00Z", event="workflow_dispatch", title="PA · Votes · Update · test run")):
            self.assertTrue(self.ask([other, old])[0][1], other)
        for other in (self.ran("2027-01-09T01:00:00Z", "failure"), self.ran("2027-01-09T01:00:00Z", event="workflow_dispatch")):
            self.assertFalse(self.ask([other, old])[0][1], other)

    def test_not_being_able_to_check_is_told_too_and_a_deaf_slack_fails_the_run(self):
        def down(*_a):
            raise OSError("down")
        (code, told), sent = self.ask([], read=down)
        self.assertEqual((code, told), (0, True))
        self.assertIn("could not check", sent[0])
        self.assertEqual(self.ask([], say=down)[0], (1, False))

    def test_it_watches_the_job_as_that_job_is_written(self):
        import watch
        with open(os.path.join(self.ROOT, ".github", "workflows", watch.JOB), encoding="utf-8") as f:
            job = f.read()
        self.assertIn(watch.NAME, job.splitlines()[0])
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
