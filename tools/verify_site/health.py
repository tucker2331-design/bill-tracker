#!/usr/bin/env python3
"""Reads every site's Health tab the way a signed-in person sees it and says what is NEW. No AI, no paid service.

  python3 tools/verify_site/health.py [--build] [--out DIR]     --build builds each state's site from this checkout first

A line is KNOWN only while states/health_known.json explains it and its recheck date has not passed; anything else is NEW. The
sites come from the wrangler files, so a new state is read without an edit here. The routine that acts on this: the `health` skill.
Exit 0 = every tab was read (new lines or not: a finding is not a failed job); 2 = a tab could not be read."""
from __future__ import annotations

import concurrent.futures
import datetime
import glob
import json
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
KNOWN = os.path.join(ROOT, "states", "health_known.json")


def sites(root: str = ROOT) -> list[str]:
    out = set()
    for f in glob.glob(os.path.join(root, "wrangler*.toml")):
        with open(f, encoding="utf-8") as fh:
            out |= set(re.findall(r"""^\s*BILL_TRACKER_STATE\s*=\s*["']([A-Z]+)["']""", fh.read(), re.M))
    return sorted(out)


def explains(entry: dict, line: dict) -> bool:
    # from the start and never into a longer number: "2 · limit 0" must not explain "12 · limit 0"
    return (entry["name"], entry["status"]) == (line["name"], line["status"]) and bool(
        re.match(re.escape(entry["detail_starts"]) + r"(?!\d)" if entry["detail_starts"] else "", line["detail"]))


def judge(lines: list[dict], known: list[dict], today: str) -> dict:
    """new = nobody has explained it, or the explanation is past its recheck date; gone = explained lines no longer shown."""
    new, ok = [], []
    for x in lines:
        hit = next((k for k in known if explains(k, x)), None)
        if hit is None:
            new.append(x)
        elif today > hit["recheck_by"]:
            new.append({**x, "recheck": f"known, but its recheck date {hit['recheck_by']} has passed: {hit['why']}"})
        else:
            ok.append(x)
    return {"new": new, "known": ok, "gone": [k["name"] for k in known if not any(explains(k, x) for x in lines)]}


def read(state: str, out: str, build: bool) -> dict:
    dist = os.path.join(ROOT, "web", "dist" if state == "VA" else f"dist-{state.lower()}")
    if build:
        dist = os.path.join(out, f"site_{state}")
        b = subprocess.run(["npx", "vite", "build", "--outDir", dist, "--emptyOutDir"], cwd=os.path.join(ROOT, "web"),
                           env={**os.environ, "VITE_STATE": state}, capture_output=True, text=True, timeout=400)
        if b.returncode:
            return {"error": "the site did not build: " + (b.stderr or b.stdout)[-400:]}
    lines = os.path.join(out, f"{state}.json")
    if os.path.exists(lines):
        os.remove(lines)          # never judge the last run's reading
    r = subprocess.run(["node", "--no-warnings", "tools/verify_site/run.mjs", "--state", state, "--dist", dist, "--out", os.path.join(out, state),
                        "--steps", "tools/verify_site/steps/health_lines.mjs"], cwd=ROOT, env={**os.environ, "HEALTH_LINES": lines},
                       capture_output=True, text=True, timeout=400)
    if not os.path.exists(lines):
        return {"error": "the Health tab could not be read: " + (r.stdout + r.stderr)[-600:]}
    with open(lines, encoding="utf-8") as fh:
        got = json.load(fh)
    pages = [x.strip() for x in r.stdout.splitlines() if x.startswith("       ")]
    got["opened"] = len(re.findall(r"^(?:ok  |FAIL) (?:desktop|phone) ", r.stdout, re.M))
    got["notes"] = sorted({re.sub(r"^note \S+\s+", "", x) for x in r.stdout.splitlines() if x.startswith("note ")})
    if r.returncode and not pages:
        pages = [(r.stdout + r.stderr)[-300:]]
    got["lines"] += [{"where": "pages", "name": "Page check", "status": "failed", "detail": p} for p in pages]
    return got


def attempt(state: str, out: str, build: bool) -> dict:
    try:
        return read(state, out, build)
    except (subprocess.TimeoutExpired, OSError, ValueError) as e:
        return {"error": f"{type(e).__name__}: {str(e)[:300]}"}


def main(argv: list[str]) -> int:
    if argv[-1:] == ["--out"]:
        print("--out needs a folder")
        return 2
    out = os.path.abspath(argv[argv.index("--out") + 1]) if "--out" in argv else tempfile.mkdtemp(prefix="health_")
    os.makedirs(out, exist_ok=True)
    with open(KNOWN, encoding="utf-8") as fh:
        known = json.load(fh)["sites"]
    states, today = sites(), datetime.datetime.now(datetime.timezone.utc).date().isoformat()
    if not states:
        print("❌ [API_FAILURE] no wrangler file names a site")
        return 2
    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        got = dict(zip(states, pool.map(lambda s: attempt(s, out, "--build" in argv), states)))
    new = unread = 0
    for s in states:
        if "error" in got[s]:
            unread += 1
            print(f"{s}: ❌ NOT READ [API_FAILURE] {got[s]['error']}")
            continue
        v = judge(got[s]["lines"], known.get(s, []), today)
        new += len(v["new"])
        print(f"{s}: {got[s]['verdict']} · {len(v['new'])} new · {len(v['known'])} known · {got[s]['opened']} page views opened")
        for n in got[s]["notes"]:
            print(f"   note  {n}")
        for x in v["new"]:
            print(f"   NEW   [{x['where']}] {x['name']} · {x['status']} · {x['detail'][:300]}" + (f" · {x['recheck']}" if "recheck" in x else ""))
        for x in v["known"]:
            print(f"   known [{x['where']}] {x['name']} · {x['status']}")
        for n in v["gone"]:
            print(f"   gone  {n}: no longer on the tab")
    print(f"HEALTH-RESULT sites={len(states)} new={new} unread={unread}")
    return 2 if unread else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
