"""Google Sheets read/write limit: wait and retry instead of losing the write.

WHY (2026-11-01 22:24 UTC, measured): the bill job and the calendar job started in the same minute and share one
service account. Google's per-minute read quota answered HTTP 429, and the bill job lost its Action_Where and
Bill_Summaries writes AND its own heartbeat (Metrics_History) -- so Health could not even see that the cycle had
failed. The quota is per MINUTE, so waiting it out is the correct response, not giving up.

WHAT: an HTTP client for gspread (`authorize(creds)` -> `gspread.authorize(creds, http_client=client_class())`) that retries ONLY a
429 (rate limit), with waits of 5, 10, 20 and 40 s (75 s in all: past one full quota minute). Anything else -- and a
429 that survives every retry -- raises exactly as before, into each caller's existing alert path.

ALSO A GOOGLE OUTAGE BLIP, ON REPEATABLE CALLS ONLY (2026-12-24 23:05 UTC, measured): one HTTP 503 "service is currently
unavailable" on opening the sheet failed the whole PA run. A 500/502/503/504 is now waited out the same way when the
call is a GET or a PUT (reading, or setting cells to given values: doing it twice leaves the same sheet). A POST is
never repeated on a 5xx: Google may have applied it, and an append done twice is a duplicate row.

NOT gspread's own BackOffHTTPClient: it is marked "not production ready", retries 5xx and 408 too, keeps its backoff
counter on the CLASS (never reset between requests), and retries silently.

VISIBLE (Standard #4, no silent fallback): every retry is printed, and `retries()` / `exhausted()` give the cycle's
counts so each worker raises an INFO alert ("hit the limit N times, recovered") or the failure's own WARN.
"""
from __future__ import annotations

import time
from functools import lru_cache
from typing import Any, Callable, List

# gspread is imported LAZILY (inside client_class / authorize): calendar_worker and bill_tracker import this module at
# load time, and their tests replace gspread with a stub that has no submodules (test_pr_c3_helper_v2.py). A 429 is
# recognised by the error's own HTTP status, not by its class, so the retry needs no gspread import at all.

WAITS_S: List[int] = [5, 10, 20, 40]
SERVER_ERRORS = frozenset({500, 502, 503, 504})
REPEATABLE = frozenset({"get", "put"})   # HTTP methods whose repeat leaves the same sheet
_counts = {"retries": 0, "exhausted": 0, "server_retries": 0}


def retries() -> int:
    return _counts["retries"]


def server_retries() -> int:
    """Google 5xx answers waited out this run (counted apart from the rate limit: a different cause)."""
    return _counts["server_retries"]


def exhausted() -> int:
    return _counts["exhausted"]


def _status(err: BaseException) -> int:
    try:
        return int(err.response.status_code)
    except (AttributeError, TypeError, ValueError):
        return 0   # unknown status: not a rate limit we can prove -> never retried


def call_with_retry(fn: Callable[[], Any], sleep: Callable[[float], None] = time.sleep, label: str = "",
                    repeatable: bool = False) -> Any:
    """Run fn(); on a 429 -- or, when `repeatable`, a Google 5xx -- wait and retry per WAITS_S. Pure apart from `sleep`
    (injected for tests)."""
    for attempt in range(len(WAITS_S) + 1):
        try:
            return fn()
        except Exception as err:   # anything but a provable 429 re-raises untouched, into the caller's own alert path
            code = _status(err)
            if code != 429 and not (repeatable and code in SERVER_ERRORS):
                raise
            what = "rate limit (429)" if code == 429 else f"server error ({code})"
            if attempt == len(WAITS_S):
                _counts["exhausted"] += 1
                print(f"⚠️ Sheets {what} persisted after {len(WAITS_S)} retries{label} — giving up on this call")
                raise
            _counts["retries" if code == 429 else "server_retries"] += 1
            print(f"⏳ Sheets {what}{label}: waiting {WAITS_S[attempt]}s, retry {attempt + 1} of {len(WAITS_S)}")
            sleep(WAITS_S[attempt])
    raise AssertionError("unreachable")


@lru_cache(maxsize=1)
def client_class():
    """The retrying gspread HTTP client CLASS. gspread.authorize takes a class and builds it itself
    (gspread 6: Client.__init__ does `self.http_client = http_client(auth, session)`)."""
    from gspread.http_client import HTTPClient

    class RetryingHTTPClient(HTTPClient):
        def request(self, *args: Any, **kwargs: Any):
            method = kwargs.get("method", args[0] if args else "")
            return call_with_retry(lambda: super(RetryingHTTPClient, self).request(*args, **kwargs), label=f" on {method}",
                                   repeatable=str(method).lower() in REPEATABLE)

    return RetryingHTTPClient


def authorize(credentials):
    """gspread.authorize with the retrying client -- the one way the workers open Sheets."""
    import gspread
    return gspread.authorize(credentials, http_client=client_class())


SETTLE_WAIT_S = 65   # past one whole quota minute, after every other write of the run has finished


def settle(pending: List[tuple], status: dict, errors: tuple, state: str, sleep: Callable[[float], None] = time.sleep) -> List[str]:
    """One last try, at the end of the run, for the side tabs whose write failed earlier. Returns the tabs still not written.

    WHY (audit #212): on 2026-12-26 Pennsylvania's Action_Where write hit the shared limit, every retry inside call_with_retry
    was used up, and the run still finished green: the failure lived in one heartbeat field that no screen reads. Now the
    tab gets one more try once the rush is over, and if it still fails the JOB fails, which Health and the guard do show.

    `pending`: (status key, tab name, write) triples; each write returns the status text to record. `status` is updated in place."""
    if not pending:
        return []
    print(f"⏳ {state}: {len(pending)} tab(s) not written yet; one more try in {SETTLE_WAIT_S}s")
    sleep(SETTLE_WAIT_S)
    failed = []
    for key, tab, write in pending:
        try:
            status[key] = write() or "ok"
            print(f"::notice::{state} {tab} written on the last try")
        except errors as e:
            status[key] = f"write failed: {type(e).__name__}"
            failed.append(tab)
            print(f"::error::{state} {tab} was NOT written this run ({type(e).__name__}: {e}); the previous tab stays")
    return failed
