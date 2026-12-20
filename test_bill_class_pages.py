#!/usr/bin/env python3
"""LegislationClass paging (audit #192). Offline, fake LIS.

Measured 2026-12-14 (VA bill job log, session 20261): "LegislationClass: 1000 of 3645 bills classified". LIS caps a
page at PageSize; the job read page 1 only, so 2,645 bills showed ungrouped all session."""
import json
import sys

import bill_tracker as bt

FAILURES = []


def check(label, got, want):
    ok = got == want
    print(f"  {'✓' if ok else '✗'} {label}")
    if not ok:
        print(f"      got: {got!r}  want: {want!r}")
        FAILURES.append(label)


class Resp:
    def __init__(self, payload, status=200):
        self.status_code, self._p = status, payload
        self.content = json.dumps(payload).encode() if status == 200 else b"<html>"

    def json(self):
        return self._p


class LIS:
    """Pages like LIS: PageSize rows per call. ignore_page=True models a LIS that ignores PageNumber."""
    def __init__(self, n, ignore_page=False, fail_on=None):
        self.rows = [{"LegislationNumber": f"HB{i}", "LegislationClass": "Legislation"} for i in range(1, n + 1)]
        self.ignore_page, self.fail_on, self.calls = ignore_page, fail_on, 0

    def post(self, url, headers=None, json=None, timeout=None):
        import json as _j
        self.calls += 1
        pg = _j.loads(headers["X-Pagination"])
        if pg["PageNumber"] == self.fail_on:
            return Resp(None, status=503)
        lo = 0 if self.ignore_page else (pg["PageNumber"] - 1) * pg["PageSize"]
        return Resp({"Legislations": self.rows[lo:lo + pg["PageSize"]]})


print("a full session (3,645 bills, as 20261)")
lis = LIS(3645)
cls, pages, note = bt.fetch_bill_classes(lis, "20261", 3645)
check("every bill classified (was 1,000)", len(cls), 3645)
check("four pages, four calls", (pages, lis.calls), (4, 4))
check("no note", note, "")

print("an exact multiple: 2,000 bills")
lis = LIS(2000)
cls, pages, note = bt.fetch_bill_classes(lis, "20271", 2000)
check("all 2,000; the empty third page ends it", (len(cls), lis.calls), (2000, 3))

print("a small session (300 bills, as 20262)")
lis = LIS(300)
check("one call", (len(bt.fetch_bill_classes(lis, "20262", 300)[0]), lis.calls), (300, 1))

print("LIS ignores PageNumber (returns page 1 again)")
lis = LIS(3645, ignore_page=True)
cls, pages, note = bt.fetch_bill_classes(lis, "20261", 3645)
check("stops at the repeat; keeps page 1", (len(cls), pages), (1000, 1))
check("and says so", "LIS ignored PageNumber" in note, True)

print("page 2 fails")
lis = LIS(3645, fail_on=2)
cls, pages, note = bt.fetch_bill_classes(lis, "20261", 3645)
check("keeps what was read (fail-open)", (len(cls), pages), (1000, 1))
check("and names the page", note.startswith("page 2: HTTP 503"), True)

print("the loop is bounded by the universe")
lis = LIS(10_000)
bt.fetch_bill_classes(lis, "20261", 1500)
check("1,500 bills -> at most 2 pages asked", lis.calls, 2)

if FAILURES:
    print(f"\nFAILED {len(FAILURES)}: {FAILURES}")
    sys.exit(1)
print("\nALL PASS")
