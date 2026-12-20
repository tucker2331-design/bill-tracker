"""tools/source_register.py: a new source can't ship without its assumptions written down (owner 2026-12-20)."""
import glob
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import source_register as R  # noqa: E402

fails = 0


def check(name, ok):
    global fails
    print(("PASS " if ok else "FAIL ") + name)
    fails += 0 if ok else 1


E = {"id": "X.feed", "state": "XX", "source": "a feed", "files": ["FEED.CSV"], "assumes": ["it changes"],
     "breaks_when": "it stops", "kind": "feed", "freshness_watched": False, "watched_by": [], "unwatched": "nothing yet"}
always = lambda p: True  # noqa: E731

check("finds a URL on a source host", "lis.virginia.gov/Schedule/api/x" in R.tokens('u = "https://lis.virginia.gov/Schedule/api/x"'))
check("finds a source file name", "VOTE.CSV" in R.tokens("read VOTE.CSV then"))
check("ignores infrastructure hosts", R.tokens('"https://www.googleapis.com/auth/spreadsheets" "https://api.github.com/repos"') == set())
check("registered and watched-or-explained: clean", R.problems([E], {"FEED.CSV": ["a.py"]}, always) == [])
check("an unregistered source fails, naming the file",
      any("unregistered source 'NEW.CSV'" in p and "b.py" in p for p in R.problems([E], {"FEED.CSV": ["a.py"], "NEW.CSV": ["b.py"]}, always)))
check("no watcher and no reason fails", any("no watcher" in p for p in R.problems([dict(E, unwatched="")], {"FEED.CSV": ["a.py"]}, always)))
check("a watcher file that does not exist fails",
      any("does not exist" in p for p in R.problems([dict(E, watched_by=[{"by": "gone.py", "what": "x"}])], {"FEED.CSV": ["a.py"]}, lambda p: False)))
check("an entry matching nothing fails (stale)", any("matches nothing" in p for p in R.problems([E], {}, always)))
check("a feed must say whether its freshness is watched",
      any("freshness_watched" in p for p in R.problems([{k: v for k, v in E.items() if k != "freshness_watched"}], {"FEED.CSV": ["a.py"]}, always)))
check("an unknown kind fails", any("kind must be" in p for p in R.problems([dict(E, kind="thing")], {"FEED.CSV": ["a.py"]}, always)))
U = dict(E, id="X.api", files=[], urls=["api.example.org/v1/list"])
check("an exact endpoint matches", R.problems([U], {"api.example.org/v1/list": ["a.py"]}, always) == [])
check("the same endpoint with a query string matches", R.matches(U, "api.example.org/v1/list?x=1"))
check("a different endpoint under the same path does not match (Codex P2)",
      any("unregistered source 'api.example.org/v1/listAll'" in p
          for p in R.problems([U], {"api.example.org/v1/list": ["a.py"], "api.example.org/v1/listAll": ["b.py"]}, always)))
H = dict(E, hosts=["files.example.org"])
check("a registered file on a registered host matches", R.matches(H, "files.example.org/x/FEED.CSV"))
check("a registered file on another host does not match", not R.matches(H, "elsewhere.example.org/FEED.CSV"))
check("an entry with neither urls nor files fails", any("urls" in p for p in R.problems([dict(E, files=[])], {"FEED.CSV": ["a.py"]}, always)))
reached = {os.path.relpath(p, ROOT) for p in R.scheduled_files()}
check("the scan follows scheduled jobs into the roster tool (Codex P2)", os.path.join("tools", "roster", "roster.py") in reached)
check("the scan never reaches a test file", not any(R._is_test(p) for p in reached))
import tempfile  # noqa: E402
with tempfile.NamedTemporaryFile("w", suffix=".py", dir=ROOT, delete=False) as bad:
    bad.write("def broken(:\n")
try:
    before = len(R.UNPARSED)
    check("a file that does not parse is recorded, not skipped", R._parse(bad.name) is None and len(R.UNPARSED) == before + 1)
finally:
    os.unlink(bad.name)
    del R.UNPARSED[before:]
check("every scanned pattern resolves to a file", all(glob.glob(os.path.join(ROOT, p)) for p in R.SCANNED))
check("the repo's own register is clean", R.problems(R.load(), R.code_tokens()) == [])
print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
