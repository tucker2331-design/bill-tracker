#!/usr/bin/env python3
"""Every bill gets its LegislationClass, however many there are (audit #192). Offline, fake LIS.

Measured 2026-12-14 (VA bill job log, session 20261): "LegislationClass: 1000 of 3645 bills classified". LIS caps a
answer at PageSize; the job read page 1 only, so 2,645 bills showed ungrouped all session. Asking for page 2 did not
help (2026-12-30): LIS ignores the page number. The bills are asked for by number instead."""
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
    """Like LIS (measured 2026-12-30): answers the bills NAMED in the request, at most PageSize of them, and ignores
    PageNumber. A bill can come back twice, as LIS really does (1,122 rows for 1,000 bills)."""
    def __init__(self, n, ignore_list=False, fail_on=None):
        self.rows = [{"LegislationNumber": f"HB{i}", "LegislationClass": "Legislation"} for i in range(1, n + 1)]
        self.ignore_list, self.fail_on, self.calls = ignore_list, fail_on, 0

    def post(self, url, headers=None, json=None, timeout=None):
        import json as _j
        self.calls += 1
        if self.calls == self.fail_on:
            return Resp(None, status=503)
        named = {x.strip() for f in json.get("LegislationNumbers") or [] for x in f["LegislationNumber"].split(",")}
        rows = [r for r in self.rows if self.ignore_list or not named or r["LegislationNumber"] in named]
        if not rows:
            return Resp(None, status=204)
        rows = rows[:_j.loads(headers["X-Pagination"])["PageSize"]]
        return Resp({"Legislations": rows + rows[:3]})


def bills(n):
    return [f"HB{i}" for i in range(1, n + 1)]


def read(lis, asked):
    cls, not_listed, groups, note = bt.fetch_bill_classes(lis, "20261", asked)
    return len(cls), groups, lis.calls, note, len(not_listed)


print("a full session (3,645 bills, as 20261)")
check("every bill classified in four calls (was 1,000 bills)", read(LIS(3645), bills(3645)), (3645, 4, 4, "", 0))
print("an exact multiple, and a small session")
check("2,000 bills: two calls", read(LIS(2000), bills(2000)), (2000, 2, 2, "", 0))
check("300 bills: one call", read(LIS(300), bills(300)), (300, 1, 1, "", 0))
check("no bills: no call", read(LIS(300), []), (0, 0, 0, "", 0))

print("bills LIS lists under their old session (carried over)")
check("have no class and are named as not listed here; not an error", read(LIS(1000), bills(1443)), (1000, 2, 2, "", 443))

print("LIS ignores the list and sends whatever it likes")
n, groups, calls, note, gone = read(LIS(3645, ignore_list=True), bills(3645)[1000:])
check("nothing we did not ask for is used", n, 0)
check("and says so, for every group; no bill is taken as carried from it", (note.count("LIS ignored the list"), gone), (3, 0))

print("one group fails")
n, groups, calls, note, gone = read(LIS(3645, fail_on=2), bills(3645))
check("only its own bills go without", (n, groups, calls), (2645, 3, 4))
check("they count as missing, not as carried", gone, 0)
check("and it is named", note, "group 2: HTTP 503, not a JSON object")

print("which bills without a class are a problem")
recs = [{"bill": b, "legislation_class": c} for b, c in (("HB1", "Legislation"), ("HB2", ""), ("HB3", ""), ("HB4", ""))]
meta = {"HB2": {"carried_over": True}, "HB3": {"carried_over": True}, "HB4": {"carried_over": False}}
check("carried in from last session: counted apart; its own bill that moves on, and any other: missing",
      bt.class_gaps(recs, meta, {"HB2", "HB4"}), {"class_missing": 2, "class_missing_carried": 1})

if FAILURES:
    print(f"\nFAILED {len(FAILURES)}: {FAILURES}")
    sys.exit(1)
print("\nALL PASS")
