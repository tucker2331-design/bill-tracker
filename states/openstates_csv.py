"""Open States' per-session bulk CSV files (data.openstates.org, CC0): a polite, cached download.

What it reads: one zip per state session (bills, votes, vote_people, vote_sources, ...), the only bulk route to
roll-call votes for states whose own feeds publish none (PA: legislators/pa_history.rollcalls). The file names carry
an id we cannot derive, so the URLs are static config in the job that reads them (legislators/pa_job.OPENSTATES_FILES).

Rules (the same spirit as states/pa_fetch for the legislature's own feeds):
  * ONLY these files: a URL must match `ALLOWED` before any request is made.
  * NO MORE OFTEN THAN NEEDED: a file fetched less than `max_age` seconds ago is served from the on-disk cache (the
    caller sets the age: a closed session's file barely changes, the current one changes daily).
  * ONE REQUEST AT A TIME, an honest User-Agent naming the project, no retry on an HTTP answer: a 401/403/429 raises
    `Refused` and a human decides (owner rule for every outside source).
  * A FILE THAT IS NOT A ZIP IS AN ERROR, never cached: an error page saved as the votes would be read as "no votes".
"""
from __future__ import annotations

import hashlib
import io
import threading
import zipfile
import json
import os
import re
import time
import urllib.error
import urllib.request
from typing import Callable, Optional

from states.pa_fetch import USER_AGENT

_LOCK = threading.Lock()

ALLOWED = re.compile(r"^https://data\.openstates\.org/csv/latest/[A-Z]{2}_\d{4}-\d{4}_csv_[A-Za-z0-9]+\.zip$")


class Refused(RuntimeError):
    """Open States refused us (401/403/429). Nothing is retried or disguised."""


def _open(req: urllib.request.Request, timeout: float):
    return urllib.request.urlopen(req, timeout=timeout)


def get(url: str, cache_dir: str, max_age: float, opener: Optional[Callable] = None,
        clock: Callable[[], float] = time.time) -> bytes:
    """Serialize cache checks and downloads, including callers sharing this module across threads."""
    with _LOCK:
        return _get(url, cache_dir, max_age, opener, clock)


def _get(url: str, cache_dir: str, max_age: float, opener: Optional[Callable],
         clock: Callable[[], float]) -> bytes:
    """The file's bytes, from the cache when it is younger than `max_age` seconds, else one request."""
    if not ALLOWED.match(url):
        raise ValueError(f"refusing to request {url!r}: only Open States' per-session CSV files are fetched")
    os.makedirs(cache_dir, exist_ok=True)
    key = hashlib.sha256(url.encode()).hexdigest()[:24]
    body_p, meta_p = os.path.join(cache_dir, key + ".zip"), os.path.join(cache_dir, key + ".meta.json")
    if os.path.exists(meta_p) and os.path.exists(body_p):
        with open(meta_p, encoding="utf-8") as f:
            meta = json.load(f)
        if clock() - meta["fetched_at"] < max_age:
            with open(body_p, "rb") as f:
                return f.read()
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with (opener or _open)(req, 300) as resp:
            body = resp.read()
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 429):
            raise Refused(f"{url} answered HTTP {e.code}; no retry, no header change (owner rule)") from None
        raise
    if body[:2] != b"PK" or not zipfile.is_zipfile(io.BytesIO(body)):
        raise ValueError(f"DATA_ANOMALY: {url} did not answer with a zip ({len(body)} bytes, starts {body[:20]!r})")
    tmp = body_p + ".part"
    with open(tmp, "wb") as f:
        f.write(body)
    os.replace(tmp, body_p)
    with open(meta_p, "w", encoding="utf-8") as f:
        json.dump({"url": url, "fetched_at": clock(), "bytes": len(body)}, f)
    return body
