"""Polite fetcher for Pennsylvania's bulk feeds (owner rules, 2026-10-31).

  * BULK FEEDS ONLY. A URL must match one of PA's feed templates (the Bill History export, the committee-schedule
    RSS, the data index). Anything else — above all a per-bill page under /legislation/bills/, which robots.txt
    protects from crawling — is refused before any request is made.
  * NO MORE OFTEN THAN THE FEEDS UPDATE. The export is hourly and the RSS is per publication; none of them send an
    ETag or Last-Modified (measured 2026-10-31), so conditional GET is impossible and the cap is time-based: a URL
    fetched in the last `min_interval` seconds (default 3600) is served from the on-disk cache, no request at all.
  * ONE REQUEST AT A TIME. A process-wide lock; callers fetch sequentially.
  * AN HONEST USER-AGENT naming the project and its public repo as the contact. Never altered, never a browser string.
  * A 403 (or 401/429) STOPS the intake: `FeedRefused` is raised, nothing is retried, no header is changed. A human
    decides what happens next (owner rule).
  * A TIMEOUT OR DROPPED CONNECTION IS TRIED AGAIN after `retry_waits` (60 s, then 240 s), at most MAX_RETRIES times
    in a whole run. The host never answered, so this is not a refusal. One retry was not enough: on 2026-12-26 03:08
    UTC the host was unreachable for the full minute and the run failed (audit #206). Measured: the PA intake failed on a bare urlopen timeout on
    2026-12-16 and 12-18, and the PA outside checks on 12-18 and 12-19 (~23:xx UTC), each time with the next scheduled
    run fine (a body cut off mid-transfer counts too). The last failure still raises. Every retry is counted (`retries_made`) so a run can report it. An HTTP
    answer of any code is never retried here.
"""
from __future__ import annotations

import hashlib
import http.client
import json
import os
import re
import socket
import threading
import time
import urllib.error
import urllib.request
from typing import Callable, Optional, Sequence

USER_AGENT = "bill-tracker-intake/0.1 (+https://github.com/tucker2331-design/bill-tracker)"   # contact = the repo (owner 2026-11-01)
DEFAULT_MIN_INTERVAL = 3600
RETRY_WAITS = (60.0, 240.0)   # seconds before the 2nd and 3rd try of one URL
MAX_RETRIES = 3               # per run, all URLs together: the job must end inside its 15-minute limit

# The only URLs this fetcher will request (anchored; www.palegis.us only).
_ALLOWED = (
    re.compile(r"^https://www\.palegis\.us/data$"),
    re.compile(r"^https://www\.palegis\.us/data/file\?documentType=BillHistoryData&session=\d{4}_\d$"),
    re.compile(r"^https://www\.palegis\.us/(house|senate)/rss/[a-z/-]+(\?[A-Za-z]+=[a-z-]+)?$"),
)
_LOCK = threading.Lock()


class FeedRefused(RuntimeError):
    """The host refused us (401/403/429). The intake stops; nothing is retried or disguised."""


def _is_transient(e: BaseException) -> bool:
    """A network failure where the host never answered: a timeout or a dropped/refused connection, by exception type
    (urllib wraps the socket error in URLError.reason). An HTTP answer (HTTPError, any code) is never transient here."""
    if isinstance(e, urllib.error.HTTPError):
        return False
    if isinstance(e, urllib.error.URLError):
        return isinstance(e.reason, BaseException) and _is_transient(e.reason)
    # IncompleteRead: the body was cut off mid-transfer (an http.client.HTTPException, NOT an OSError, so it needs
    # naming here — Gemini, #327). RemoteDisconnected is already a ConnectionResetError.
    return isinstance(e, (socket.timeout, TimeoutError, ConnectionResetError, ConnectionAbortedError,
                          ConnectionRefusedError, http.client.IncompleteRead))


class NotABulkFeed(ValueError):
    """The URL is not one of PA's bulk feeds — never requested."""


def _default_opener(req: urllib.request.Request, timeout: float):
    return urllib.request.urlopen(req, timeout=timeout)


class PoliteFetcher:
    def __init__(self, cache_dir: str, min_interval: float = DEFAULT_MIN_INTERVAL,
                 opener: Optional[Callable] = None, clock: Callable[[], float] = time.time,
                 sleep: Callable[[float], None] = time.sleep, spacing: float = 2.0,
                 retry_waits: Sequence[float] = RETRY_WAITS):
        self.cache_dir, self.min_interval = cache_dir, min_interval
        self.opener, self.clock, self.sleep, self.spacing = opener or _default_opener, clock, sleep, spacing
        self.retry_waits = tuple(retry_waits)
        self.requests_made = 0          # counted, so a run can prove how much it asked for
        self.retries_made = 0           # timeouts tried again (module docstring)
        self._last_request_at: Optional[float] = None
        os.makedirs(cache_dir, exist_ok=True)

    def _paths(self, url: str):
        key = hashlib.sha256(url.encode()).hexdigest()[:24]
        return os.path.join(self.cache_dir, key + ".body"), os.path.join(self.cache_dir, key + ".meta.json")

    def get(self, url: str, min_interval: Optional[float] = None) -> bytes:
        """`min_interval` may only LENGTHEN the cap for one URL (a closed session's export, which no longer changes:
        pa_legislators.py); a shorter one is refused, so no caller can ask more often than the feed rule allows."""
        if not any(p.match(url) for p in _ALLOWED):
            raise NotABulkFeed(f"refusing to request {url!r}: only PA's bulk feeds are fetched")
        if min_interval is not None and min_interval < self.min_interval:
            raise ValueError(f"min_interval {min_interval} is shorter than the fetcher's {self.min_interval}")
        interval = self.min_interval if min_interval is None else min_interval
        body_p, meta_p = self._paths(url)
        with _LOCK:
            meta = None
            if os.path.exists(meta_p) and os.path.exists(body_p):
                with open(meta_p, encoding="utf-8") as f:
                    meta = json.load(f)
                if self.clock() - meta["fetched_at"] < interval:
                    with open(body_p, "rb") as f:
                        return f.read()       # fresh enough: no request
            if self._last_request_at is not None:   # space consecutive requests
                wait = self.spacing - (self.clock() - self._last_request_at)
                if wait > 0:
                    self.sleep(wait)
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            for attempt in range(len(self.retry_waits) + 1):
                self._last_request_at = self.clock()
                self.requests_made += 1
                try:
                    with self.opener(req, 60) as resp:
                        body = resp.read()
                        status = getattr(resp, "status", 200)
                    break
                except urllib.error.HTTPError as e:
                    if e.code in (401, 403, 429):
                        raise FeedRefused(f"{url} answered HTTP {e.code}; intake stopped — no retry, no header change "
                                          f"(owner rule). A human decides what to do next.") from None
                    raise
                except (OSError, http.client.HTTPException) as e:   # URLError/timeouts are OSErrors; a cut-off
                    # body (IncompleteRead) is an HTTPException. Any other HTTPException (a garbled answer) raises.
                    if attempt == len(self.retry_waits) or self.retries_made >= MAX_RETRIES or not _is_transient(e):
                        raise
                    self.retries_made += 1
                    self.sleep(self.retry_waits[attempt])
            with open(body_p, "wb") as f:
                f.write(body)
            with open(meta_p, "w", encoding="utf-8") as f:
                json.dump({"url": url, "fetched_at": self.clock(), "status": status, "bytes": len(body)}, f)
            return body
