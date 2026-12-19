"""Goldens for tools/verification/site_probe.py — the live-site probe, network-free.

A fake site answers like the real one did on 2026-12-19 (measured: root HTML, the five security headers, two hashed
files, /api/sheet 401 without a session, the SPA fallback answering a missing file with HTML 200). Each failure case
is a way the site can break that no sheet check would see; the deploy cases replay what was measured that day (the
VA site serving PR #320's commit before merge).
Run: python3 test_site_probe.py
"""
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools", "verification"))
import site_probe as P  # noqa: E402

_checks = 0


def ok(cond, msg):
    global _checks
    _checks += 1
    if not cond:
        raise AssertionError(msg)


NOW = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)
SHA = "1823c8094c630a934b09fcb95a75f2ff165aea39"
HEADERS = P.security_headers()            # the real worker/headers.js
ORIGIN = "https://site.example"


def page(state="VA", commit=SHA, stamp=True, assets=("/assets/index-a.js", "/assets/index-b.css")):
    meta = ""
    if stamp:
        content = json.dumps({"state": state, "commit": commit, "built": "2026-12-19T10:00:00Z"}).replace('"', "&quot;")
        meta = f'<meta name="bt-build" content="{content}">'
    tags = "".join(f'<script type="module" crossorigin src="{a}"></script>' if a.endswith(".js")
                   else f'<link rel="stylesheet" crossorigin href="{a}">' for a in assets)
    return f"<!doctype html><html><head>{meta}{tags}</head><body><div id=root></div></body></html>".encode()


def district(state="VA"):
    return json.dumps({"v": 1, "state": state, "districts": {"1": {}}}).encode()


def site(state="VA", **over):
    """A fake fetch answering like the live site. `over` maps a path to (status, content-type, body), or to an
    exception class to raise."""
    sec = {k.lower(): v for k, v in HEADERS.items()}
    html = {"content-type": "text/html", **sec}
    routes = {
        "/": (200, html, page(state)),
        "/assets/index-a.js": (200, {"content-type": "text/javascript"}, b"x"),
        "/assets/index-b.css": (200, {"content-type": "text/css"}, b"x"),
        "/api/sheet?tab=Bill_Tracker": (401, {"content-type": "application/json"}, b'{"error":"sign in"}'),
        "/legislators": (200, html, page(state)),
        "/districts/lower.json": (200, {"content-type": "application/json"}, district(state)),
        "/districts/upper.json": (200, {"content-type": "application/json"}, district(state)),
    }
    for k, v in over.items():
        routes[k] = v

    def fetch(url):
        path = url[len(ORIGIN):]
        r = routes.get(path, (200, html, page(state)))       # the SPA fallback: anything else is the app's HTML
        if isinstance(r, type) and issubclass(r, BaseException):
            raise r("boom")
        return r
    return fetch


FILES = ["lower.json", "upper.json"]


def judge(fetch, state="VA", files=FILES):
    return P.judge_site(state, fetch, ORIGIN, HEADERS, "Bill_Tracker", files)


# ── the real inputs the probe reads from the repo ─────────────────────────────────────────────────────────────────
ok(len(HEADERS) == 5 and HEADERS["X-Frame-Options"] == "DENY"
   and HEADERS["Content-Security-Policy"] == "frame-ancestors 'none'", f"headers read from worker/headers.js: {HEADERS}")
ok(P.wrangler_for("VA") == "wrangler.toml" and P.wrangler_for("PA") == "wrangler.pa.toml"
   and P.wrangler_for("CA") == "wrangler.ca.toml" and P.wrangler_for("NY") is None,
   "each state's wrangler file is found by its BILL_TRACKER_STATE (NY has none)")
ok(P.site_origin("VA") == f"https://bill-tracker.{P.WORKERS_SUBDOMAIN}.workers.dev"
   and P.site_origin("PA") == f"https://bill-tracker-pa.{P.WORKERS_SUBDOMAIN}.workers.dev"
   and P.site_origin("NY") is None, "the address comes from the wrangler name")
os.environ["SITE_ORIGIN_CA"] = "http://localhost:1/"
ok(P.site_origin("CA") == "http://localhost:1", "an override wins (a custom domain), without its trailing slash")
del os.environ["SITE_ORIGIN_CA"]
with tempfile.TemporaryDirectory() as d:          # a renamed Worker is followed without editing the probe
    with open(os.path.join(d, "wrangler.va.toml"), "w", encoding="utf-8") as f:
        f.write('name = "bill-tracker-va"\n[vars]\nBILL_TRACKER_STATE = "VA"\n')
    ok(P.site_origin("VA", d) == f"https://bill-tracker-va.{P.WORKERS_SUBDOMAIN}.workers.dev", "the VA rename is followed")

# ── reading the page ──────────────────────────────────────────────────────────────────────────────────────────────
stamp, assets = P.read_page(page().decode())
ok(stamp == {"state": "VA", "commit": SHA, "built": "2026-12-19T10:00:00Z"}, f"stamp read: {stamp}")
ok(assets == [("/assets/index-a.js", "script"), ("/assets/index-b.css", "style")], f"assets read: {assets}")
ok(P.read_page('<meta name="bt-build" content="not json">')[0] is None, "a garbled stamp reads as none")
ok(P.read_page('<meta name="bt-build" content="[1]">')[0] is None, "a stamp that is not an object reads as none")
ok(P.read_page('<script src="https://accounts.google.com/gsi/client"></script>')[1] == [],
   "an outside script (Google sign-in) is not one of the site's own files")
with open(os.path.join(P.ROOT, "web", "vite.config.ts"), encoding="utf-8") as f:
    vite = f.read()
ok("name: 'bt-build'" in vite, "the build writes the stamp the probe reads (web/vite.config.ts)")

# ── check:site ────────────────────────────────────────────────────────────────────────────────────────────────────
st, fails, oks, stamp = judge(site())
ok(st == "ok" and not fails and stamp["commit"] == SHA, f"healthy site: {st} {fails}")
ok(oks == ["built for VA", "2 files load", "security headers", "sign-in gate shut (401)", "deep links", "district files"],
   f"what passed, in order: {oks}")

st, fails, _, _ = judge(site(state="PA"))
ok(st == "failing" and any("built for 'PA', not VA" in f for f in fails)
   and any("/districts/lower.json is not this state's" in f for f in fails), f"the wrong state's build: {fails}")

st, fails, _, _ = judge(site(**{"/": (200, {"content-type": "text/html", **{k.lower(): v for k, v in HEADERS.items()}},
                                     page(stamp=False))}))
ok(st == "failing" and any("no build stamp" in f for f in fails), f"no stamp fails: {fails}")

st, fails, _, _ = judge(site(**{"/assets/index-a.js": (404, {"content-type": "text/html"}, b"")}))
ok(st == "failing" and fails == ["/assets/index-a.js answered 404 text/html"], f"a missing script: {fails}")
st, fails, _, _ = judge(site(**{"/assets/index-a.js": (200, {"content-type": "text/html"}, b"<html>")}))
ok(st == "failing" and "/assets/index-a.js answered 200 text/html" in fails,
   f"a script answered by the SPA fallback (HTML 200) fails: {fails}")
st, fails, _, _ = judge(site(**{"/assets/index-b.css": OSError}))
ok(st == "failing" and fails == ["/assets/index-b.css could not be fetched (OSError)"], f"an unfetchable file: {fails}")

st, fails, _, _ = judge(site(**{"/": (200, {"content-type": "text/html"}, page())}))
ok(st == "failing" and fails == ["security headers missing or changed: " + ", ".join(HEADERS)], f"no headers: {fails}")
changed = {k.lower(): v for k, v in HEADERS.items()}
changed["x-frame-options"] = "SAMEORIGIN"
st, fails, _, _ = judge(site(**{"/": (200, {"content-type": "text/html", **changed}, page())}))
ok(fails == ["security headers missing or changed: X-Frame-Options"], f"one changed header: {fails}")

for code in (200, 500, 404):
    st, fails, _, _ = judge(site(**{"/api/sheet?tab=Bill_Tracker": (code, {"content-type": "application/json"}, b"{}")}))
    ok(st == "failing" and any(f.startswith(f"CRITICAL: the bill tab answered {code} WITHOUT") for f in fails),
       f"the sign-in gate answering {code} fails: {fails}")
st, _, oks, _ = judge(site(**{"/api/sheet?tab=Bill_Tracker": (403, {}, b"")}))
ok(st == "ok" and "sign-in gate shut (403)" in oks, "403 is a shut gate too")

st, fails, _, _ = judge(site(**{"/legislators": (500, {"content-type": "text/plain"}, b"error")}))
ok(st == "failing" and fails == ["a deep link (/legislators) answered 500"], f"a broken deep link: {fails}")

st, fails, _, _ = judge(site(**{"/districts/upper.json": (200, {"content-type": "text/html"}, page())}))
ok(st == "failing" and len(fails) == 1 and "upper.json" in fails[0], f"a district file served as the app: {fails}")
st, fails, _, _ = judge(site(**{"/districts/upper.json": (200, {"content-type": "application/json"}, b"{bad")}))
ok(st == "failing" and len(fails) == 1, f"a district file that is not JSON: {fails}")
st, fails, oks, _ = judge(site(**{"/districts/lower.json": (404, {}, b"")}), files=[])
ok(st == "ok" and "district files" not in oks, "a state without district files in the repo is not asked for them")

st, fails, oks, stamp = judge(site(**{"/": OSError}))
ok(st == "unknown" and stamp is None and "could not be reached" in fails[0] and not oks,
   f"an unreachable site is unknown, never a pass: {st} {fails}")
st, fails, _, _ = judge(site(**{"/": (503, {"content-type": "text/html"}, b"down")}))
ok(st == "failing" and fails == ["the page answered 503 text/html"], f"a 503 page fails: {fails}")
st, fails, _, _ = judge(site(**{"/": (200, {"content-type": "text/html", **{k.lower(): v for k, v in HEADERS.items()}},
                                     page(assets=()))}))
ok(st == "failing" and any("names no script" in f for f in fails), f"an empty build fails: {fails}")
st, fails, _, _ = judge(site(**{"/": (200, {"content-type": "text/html", **{k.lower(): v for k, v in HEADERS.items()}},
                                     page(assets=("/assets/index-b.css",)))}))
ok(st == "failing" and any("names no script" in f for f in fails), f"a stylesheet without a script fails (Codex #321): {fails}")
import re as _re  # noqa: E402
outside = set(_re.findall(r"new URL\('\.\./([^']+)'", vite))
ok(outside and outside <= set(P.SITE_INPUTS), f"every file the build reads from outside web/ is a deploy input (Codex #321): {outside}")
import http.client as _hc  # noqa: E402
import urllib.request as _ur  # noqa: E402
_real = _ur.urlopen
_ur.urlopen = lambda *a, **k: (_ for _ in ()).throw(_hc.IncompleteRead(b""))
try:
    for fn, arg in ((P.http_fetch, "https://x.example/"), (P.github_get, "repos/o/r")):
        try:
            fn(arg)
            ok(False, f"{fn.__name__}: IncompleteRead should raise")
        except OSError:
            ok(True, "")
finally:
    _ur.urlopen = _real

# ── check:deploy ──────────────────────────────────────────────────────────────────────────────────────────────────
STAMP = {"state": "VA", "commit": SHA}
st, d = P.judge_deploy(STAMP, "on_main", "2026-12-19T10:00:00Z", [], NOW)
ok(st == "ok" and "no site change on main since" in d, f"up to date: {d}")
st, d = P.judge_deploy(STAMP, "not_on_main", "2026-12-19T10:34:00Z", [], NOW)
ok(st == "failing" and "NOT on main" in d and "1823c80" in d, f"a branch build in production fails: {d}")
st, d = P.judge_deploy(STAMP, "missing", None, [], NOW)
ok(st == "failing" and "not on GitHub" in d, f"an unknown commit fails: {d}")
st, d = P.judge_deploy({"state": "VA"}, "on_main", "2026-12-19T10:00:00Z", [], NOW)
ok(st == "failing" and "no readable commit" in d, f"a stamp without a commit fails: {d}")
st, d = P.judge_deploy({"commit": "unknown"}, "on_main", "x", [], NOW)
ok(st == "failing" and "no readable commit" in d, "the build's own 'unknown' commit fails")
fresh = [("a" * 40, (NOW - timedelta(minutes=20)).isoformat())]
st, d = P.judge_deploy(STAMP, "on_main", "2026-12-19T10:00:00Z", fresh, NOW)
ok(st == "ok" and "deploying" in d and "under 3 h" in d, f"a change 20 minutes old is still deploying: {d}")
stale = [("b" * 40, (NOW - timedelta(hours=5)).isoformat().replace("+00:00", "Z")),
         ("c" * 40, (NOW - timedelta(hours=1)).isoformat().replace("+00:00", "Z"))]
st, d = P.judge_deploy(STAMP, "on_main", "2026-12-19T06:00:00Z", stale, NOW)
ok(st == "failing" and "2 site changes" in d and "bbbbbbb" in d and "waiting 5 h" in d, f"a change 5 h old fails: {d}")
edge = [("d" * 40, (NOW - P.DEPLOY_GRACE).isoformat())]
ok(P.judge_deploy(STAMP, "on_main", "x", edge, NOW)[0] == "ok", "exactly the grace is still OK (strictly older fails)")
ok(P.RELATION == {"ahead": "on_main", "identical": "on_main", "behind": "not_on_main", "diverged": "not_on_main"},
   "GitHub's compare (base = live, head = main) mapped as measured: 'behind' = the live commit is not on main")


# ── check_site end to end, with a fake GitHub ─────────────────────────────────────────────────────────────────────
class FakeGH:
    def __init__(self, status="ahead", known=True, commits=None, fail=None):
        self.status, self.known, self.commits, self.fail, self.calls = status, known, commits or {}, fail, []

    def __call__(self, path):
        self.calls.append(path)
        if self.fail:
            raise self.fail("github down")
        if "/compare/" in path:
            return {"status": self.status}
        if "/commits/" in path:
            return {"commit": {"committer": {"date": "2026-12-19T10:00:00Z"}}} if self.known else None
        p = path.split("path=")[1].split("&")[0]
        return self.commits.get(p, [])


def rows(gh, fetch=None, state="VA"):
    real = P.site_origin
    P.site_origin = lambda s, root=P.ROOT: ORIGIN
    try:
        return P.check_site(state, NOW, gh, "o/r", "Bill_Tracker", fetch or site(state))
    finally:
        P.site_origin = real


r = rows(FakeGH())
ok([x["check"] for x in r] == ["check:site", "check:deploy"] and [x["state"] for x in r] == ["ok", "ok"],
   f"healthy: {[(x['check'], x['state'], x['detail']) for x in r]}")
need = {"check", "label", "every", "last_success", "fails", "url", "last_run", "recent", "since", "state", "detail"}
ok(all(need <= set(x) for x in r), "rows carry every Guard_Status field")
ok(r[0]["url"] == ORIGIN and r[1]["url"] == ORIGIN, "rows link to the site")

gh = FakeGH(commits={"web": [{"sha": "e" * 40, "commit": {"committer": {"date": "2026-12-19T07:00:00Z"}}}],
                     "wrangler.toml": [{"sha": "e" * 40, "commit": {"committer": {"date": "2026-12-19T07:00:00Z"}}},
                                       {"sha": SHA, "commit": {"committer": {"date": "2026-12-19T10:00:00Z"}}}]})
r = rows(gh)
ok(r[1]["state"] == "failing" and "1 site change on main" in r[1]["detail"],
   f"a waiting change counted once across paths, the live commit itself excluded: {r[1]['detail']}")
ok(any("path=wrangler.toml" in c for c in gh.calls) and any("path=web&" in c for c in gh.calls)
   and any("path=worker&" in c for c in gh.calls), f"each site input is asked about: {gh.calls}")
ok(any("since=2026-12-19T10:00:00Z" in c for c in gh.calls), "only commits after the live build's are asked for")

r = rows(FakeGH(status="behind"))
ok(r[1]["state"] == "failing" and "NOT on main" in r[1]["detail"], f"live = an unmerged branch: {r[1]['detail']}")
gh = FakeGH(status="diverged")
r = rows(gh)
ok(r[1]["state"] == "failing" and not any("path=" in c for c in gh.calls),
   "a diverged build fails without asking for waiting changes")
r = rows(FakeGH(known=False))
ok(r[1]["state"] == "failing" and "not on GitHub" in r[1]["detail"], f"an unknown commit: {r[1]['detail']}")
for exc in (OSError, KeyError, ValueError):
    r = rows(FakeGH(fail=exc))
    ok(r[0]["state"] == "ok" and r[1]["state"] == "unknown" and "could not be read" in r[1]["detail"],
       f"GitHub failing with {exc.__name__} is unknown, never a pass: {r[1]}")
r = rows(None)
ok(r[1]["state"] == "unknown" and "no GitHub token" in r[1]["detail"], "no GitHub client: unknown")
r = rows(FakeGH(), fetch=site(**{"/": OSError}))
ok([x["state"] for x in r] == ["unknown", "unknown"], f"an unreachable site makes both rows unknown: {r}")
r = rows(FakeGH(), fetch=site(**{"/": (200, {"content-type": "text/html"}, page(stamp=False))}))
ok(r[1]["state"] == "failing" and "no stamp" in r[1]["detail"], "no stamp: the deploy cannot be judged, which fails")
r = P.check_site("NY", NOW, FakeGH(), "o/r", "NY_Bill_Tracker", site())
ok([x["state"] for x in r] == ["unknown", "unknown"] and "BILL_TRACKER_STATE" in r[0]["detail"],
   "a state with no site config is unknown, never a pass")

print(f"site_probe: {_checks} checks passed")
