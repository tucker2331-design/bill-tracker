"""Run every test with the clock moved ahead, so a date that will break something is found months before it arrives.

The spans count from today, so the check never needs a new date typed in. They cross a new year, a new two-year session and an odd and an even
election year whenever it runs. The tests are the ones the two test workflows run; nothing here keeps a list of its own.
Needs the package `libfaketime` (constraints.txt). Run: python3 tools/future_dates.py
"""
import concurrent.futures
import datetime
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOWS = ("golden_tests.yml", "structural_tests.yml")
DAYS = (14, 45, 200, 400, 760)
# Its subject is how old real files on disk are, and the disk keeps the real date. It tests our notes tool, not a site.
REAL_CLOCK = {"test_brain.py"}
# It puts a small file among the tools for a moment, and a test reading every tool at that moment trips on it, so it runs by itself.
ALONE = {"test_incident_log_wiring.py"}


def tests():
    found = set()
    for name in WORKFLOWS:
        with open(os.path.join(ROOT, ".github", "workflows", name), encoding="utf-8") as fh:
            found |= set(re.findall(r"^\s+(\S+\.py)(?: \\|; do)$", fh.read(), re.M))
    return sorted(found - REAL_CLOCK)


def clock(days):
    """The environment in which a program reads the date as `days` from now."""
    from libfaketime import get_reload_information
    _needed, env = get_reload_information()
    if not any("faketime" in str(v) for v in env.values()):
        raise RuntimeError("libfaketime gave no library to load")
    return {**os.environ, **env, "FAKETIME": f"+{days}d"}


def run(job):
    days, test = job
    got = subprocess.run([sys.executable, test], cwd=ROOT, env=clock(days), capture_output=True, text=True, timeout=600)
    return days, test, got.returncode, (got.stdout + got.stderr)[-1500:]


def main():
    today = datetime.datetime.now(datetime.timezone.utc).date()
    for days in DAYS:   # the clock must really move, or every pass below means nothing
        seen = subprocess.run([sys.executable, "-c", "import datetime as d; print(d.datetime.now(d.timezone.utc).date())"], env=clock(days),
                              capture_output=True, text=True, check=True).stdout.strip()
        if abs((datetime.date.fromisoformat(seen) - today).days - days) > 1:
            print(f"::error::the clock did not move: asked for {days} days ahead, got {seen}")
            return 1
    jobs = [(days, test) for days in DAYS for test in tests()]
    if len(jobs) < 50 * len(DAYS):
        print(f"::error::only {len(jobs)} runs planned: the workflows' test lists were not read")
        return 1
    with concurrent.futures.ThreadPoolExecutor(os.cpu_count() or 2) as pool:
        done = list(pool.map(run, [j for j in jobs if j[1] not in ALONE]))
    bad = [r for r in done + [run(j) for j in jobs if j[1] in ALONE] if r[2]]
    for days, test, _code, tail in bad:
        print(f"::error::{test} fails on {today + datetime.timedelta(days=days)} ({days} days ahead)\n{tail}\n")
    print(f"{len(jobs) - len(bad)} of {len(jobs)} passed: {len(tests())} tests on {len(DAYS)} dates, "
          + ", ".join(str(today + datetime.timedelta(days=d)) for d in DAYS))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
