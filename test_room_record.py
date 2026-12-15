"""Golden test for tools/calibration/room_record.py — the War Room's committee tiles, pinned to the cached LIS files.

The HB 1515 draft showed three room numbers with no script and no window; two could not be reproduced (owner
2026-12-15: "I need to know out of what"). These are the recounted values the page now shows, measured from
tools/historical_cache/va/20261. A change to the counting rule, or to the cached files, must move them here first.
Stdlib only, no network.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools", "calibration"))
from room_record import record  # noqa: E402

FAILS = []


def check(name, got, want):
    ok = got == want
    print(("PASS  " if ok else "FAIL  ") + name + ("" if ok else f"  — got {got!r}, want {want!r}"))
    if not ok:
        FAILS.append(name)


r = record("20261", "H20")
check("committee resolved from the referral refid", r["committee"], "Rules")
check("members' votes no, Rules + subcommittees, 2026", r["no_votes"], [68, 1698])
check("lowest no-share of the House committees", (r["no_rank_lowest_first"], r["vote_committees"]), (1, 14))
check("House bills first referred to Rules, reported", (r["reported"], r["bills"]), (17, 72))
check("other House committees, reported", r["other_reported"], [894, 1457])
check("left in committee, highest of the House", (r["left"], r["left_rank_highest_first"], r["chamber_committees"]), (37, 1, 14))
check("the remainder is shown, not hidden", r["neither"], 72 - 17 - 37)

print(f"\n{'❌' if FAILS else '✅'} room_record: {len(FAILS)} failure(s)")
sys.exit(1 if FAILS else 0)
