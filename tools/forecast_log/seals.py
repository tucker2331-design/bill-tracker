"""The public half of the record: each entry's seal, in a commit on this repo's own ref `refs/seals/<name>`. GitHub sets the commit's time, not us.
Not a branch, so it starts no site build and no job. See it with: git fetch origin refs/seals/pa && git log FETCH_HEAD

ASSUMED, how it breaks, what notices: the ref only ever grows. If someone replaces it, the sheet and the ref no longer agree and ledger.check() says so.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request


def _ask(method: str, path: str, body: dict | None = None):
    req = urllib.request.Request(f"https://api.github.com/repos/{os.environ['GITHUB_REPOSITORY']}/{path}", method=method, data=json.dumps(body).encode() if body else None,
                                 headers={"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}", "Accept": "application/vnd.github+json", "User-Agent": "forecast-log"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def read(name: str, ask=_ask) -> tuple:
    """(newest commit or "", {entry number: (seal, time GitHub received it)}). Only "there is no such ref" reads as empty; any other failure raises."""
    try:
        head = ask("GET", f"git/ref/seals/{name}")["object"]["sha"]
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return "", {}
        raise
    out: dict = {}
    page = 1
    while True:
        got = ask("GET", f"commits?sha={head}&per_page=100&page={page}")
        for c in got:
            for ln in c["commit"]["message"].splitlines():
                if ln.startswith("{"):
                    d = json.loads(ln)
                    if d["entry"] in out:
                        raise RuntimeError(f"DATA_ANOMALY: entry {d['entry']} is sealed twice on refs/seals/{name}")
                    out[d["entry"]] = (d["seal"], c["commit"]["committer"]["date"])
        if len(got) < 100:
            return head, out
        page += 1


def add(name: str, lines: list, head: str, ask=_ask) -> str:
    """One commit holding `lines` (ledger.line), on top of `head`. Only the message matters."""
    tree = ask("GET", f"git/commits/{head}")["tree"]["sha"] if head else ask("POST", "git/trees", {"tree": [
        {"path": "README.md", "mode": "100644", "type": "blob", "content": "Seals of saved forecasts, one line each in the commit messages. See tools/forecast_log/.\n"}]})["sha"]
    new = ask("POST", "git/commits", {"message": f"{name}: {len(lines)} sealed\n\n" + "\n".join(lines), "tree": tree, "parents": [head] if head else []})["sha"]
    if head:
        ask("PATCH", f"git/refs/seals/{name}", {"sha": new, "force": False})
    else:
        ask("POST", "git/refs", {"ref": f"refs/seals/{name}", "sha": new})
    return new
