#!/usr/bin/env python3
"""Is site_probe.SITE_INPUTS really everything a site is built from? Builds every site from ONLY those files and
compares it, file by file, with the normal build. (2026-12-29)

WHY. check:deploy watches SITE_INPUTS, and Cloudflare skips a push that touches only site_build_skips.txt. If the site
starts reading a file that is not in the list, a change to it could be skipped with no alarm. A missing file here
either stops the build or changes the output; both fail. The one thing ignored is the build time in the stamp.

Run by CI (structural_tests.yml, web-build) after the normal builds: python3 tools/verification/site_inputs_check.py
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Dict, List

import site_probe as P

BUILDS = {"VA": "dist", "PA": "dist-pa", "CA": "dist-ca"}
BUILT = re.compile(rb"(&quot;|\")built\1:\1[^&\"]*\1")


def read(folder: str) -> Dict[str, bytes]:
    out = {}
    for base, _, names in os.walk(folder):
        for n in names:
            with open(os.path.join(base, n), "rb") as f:
                out[os.path.relpath(os.path.join(base, n), folder)] = f.read()
    if "index.html" in out:
        out["index.html"] = BUILT.sub(b"", out["index.html"])
    return out


def differences(a: Dict[str, bytes], b: Dict[str, bytes]) -> List[str]:
    return sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k))


def git(*args: str) -> str:
    return subprocess.run(["git", "-C", P.ROOT, *args], check=True, capture_output=True, text=True).stdout


def main() -> int:
    paths = list(P.SITE_INPUTS) + [w for w in map(P.wrangler_for, BUILDS) if w]
    commit = git("rev-parse", "HEAD").strip()
    bad = 0
    with tempfile.TemporaryDirectory(prefix="site-inputs-") as copy:
        for f in git("ls-files", "-z", "--", *paths).split("\0"):
            if f:
                os.makedirs(os.path.dirname(os.path.join(copy, f)), exist_ok=True)
                shutil.copy2(os.path.join(P.ROOT, f), os.path.join(copy, f))
        web = os.path.join(copy, "web")
        os.symlink(os.path.join(P.ROOT, "web", "node_modules"), os.path.join(web, "node_modules"))
        vite = [os.path.join("node_modules", ".bin", "vite"), "build", "--logLevel", "warn"]
        jobs = {s: vite + ["--outDir", d] for s, d in BUILDS.items()}
        # the Worker is bundled by Cloudflare's own tool; bundling it here proves it imports nothing outside worker/
        jobs["worker"] = vite + ["--ssr", "../worker/index.js", "--outDir", "worker-out"]
        env = {**os.environ, "WORKERS_CI_COMMIT_SHA": commit}
        running = {n: subprocess.Popen(cmd, cwd=web, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                       env={**env, "VITE_STATE": n if n in BUILDS else "VA"})
                   for n, cmd in jobs.items()}
        for name, proc in running.items():
            log = proc.communicate()[0]
            if proc.returncode:
                bad += 1
                print(f"{name}: does not build from SITE_INPUTS alone:\n{log[-2000:]}")
                continue
            if name not in BUILDS:
                print(f"{name}: builds from SITE_INPUTS alone")
                continue
            normal, only = read(os.path.join(P.ROOT, "web", BUILDS[name])), read(os.path.join(web, BUILDS[name]))
            diff = differences(normal, only)
            if diff or "index.html" not in normal:
                bad += 1
                print(f"{name}: built from SITE_INPUTS alone, {len(diff)} of {len(normal)} files differ: {diff[:5]}")
            else:
                print(f"{name}: built from SITE_INPUTS alone, all {len(normal)} files identical")
    if bad:
        print("The site is built from a file site_probe.SITE_INPUTS does not list. Add it there, and make sure no rule "
              "in site_build_skips.txt covers it (then Cloudflare's list needs the same change).")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
