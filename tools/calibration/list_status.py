"""Why a bill has no Members list, and when the lists were last checked: one cell beside the lists, for every state.

Owner, 2026-12-29: "are we going to cover up a potentially important signal bc it's not most of the time or are we going
to find a 100% solution". A page that only said "no member calls" gave the same answer for a bill waiting for a committee,
a member we could not match, and a job that had stopped. So every open bill the job looked at is either listed or named here
under its reason, and the page has one sentence for each reason (web/src/data/warroom_rules.ts NO_LIST; a test on each side
fails if a reason has no sentence).

The cell (N1): {"session", "checked_utc", "none": {reason: "HB1 HB2"}, "waiting": "HB3 HB4", "late": "HB4",
                "other_vote": "HB5"}
  checked_utc  the last run that finished, even when nothing had changed. The page says so when it is over two days old.
  waiting      the bill has had its vote and the source has not said who voted how; its list is the one made before.
  late         of those, the ones waiting for more than LATE_DAYS.
  other_vote   its recorded vote is out, and is not one the forecasts are for (to strike it, fold it into another bill or
               send it on, or by fewer than five members): 73 of the 2,094 Virginia bills voted on in 2026.
"""
import collections
import datetime
import json

CELL, COLUMN = "N1", 13
LATE_DAYS = 3
CELL_LIMIT = 49_000                    # a Google Sheets cell holds 50,000 characters; 4,000 bills need about 30,000
# ours to fix, not a stage a bill passes through: so Slack is told about each bill once and the page says only "No forecast for this bill"
TROUBLE = {"committee_not_listed", "committee_not_in_feed", "room_without_members", "role_not_recognised", "member_not_in_directory", "member_without_a_party", "model_gave_no_row"}
VANISHED_MIN = 10


def make(session, none, waiting=(), late=(), other_vote=(), now=None):
    """none: {bill: reason}."""
    by = collections.defaultdict(list)
    for b, why in sorted(none.items(), key=lambda x: (x[0][:2], int("".join(filter(str.isdigit, x[0])) or 0))):
        by[why].append(b)
    now = now or datetime.datetime.now(datetime.timezone.utc)
    out = {"session": session, "checked_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "none": {k: " ".join(v) for k, v in sorted(by.items())},
           "waiting": " ".join(sorted(waiting)), "late": " ".join(sorted(late)), "other_vote": " ".join(sorted(other_vote))}
    if len(text(out)) > CELL_LIMIT:
        raise RuntimeError(f"DATA_ANOMALY: the reasons for {len(none)} bills do not fit in one cell; nothing written")
    return out


def text(status):
    return json.dumps(status, separators=(",", ":"))


def read(grid):
    """The cell from a tab read whole; {} when it was never written. Anything unreadable stops the run."""
    head = grid[0] if grid else []
    return json.loads(head[COLUMN]) if len(head) > COLUMN and head[COLUMN].strip() else {}


def new_trouble(status, was):
    """Counted, plain sentences for what this run found and the last one had not. No bill twice, so Slack stays quiet."""
    old = was if was.get("session") == status["session"] else {}
    out = []
    for why in sorted(TROUBLE & set(status["none"])):
        new = set(status["none"][why].split()) - set(old.get("none", {}).get(why, "").split())
        if new:
            out.append(f"DATA_ANOMALY: {len(new)} more bill(s) got no list: {why} ({', '.join(sorted(new)[:5])})")
    new = set(status["late"].split()) - set(old.get("late", "").split())
    if new:
        out.append(f"TIMING_LAG: {len(new)} more bill(s) voted on over {LATE_DAYS} days ago, and who voted how is still missing ({', '.join(sorted(new)[:5])})")
    return out


def vanished(prev_open, lists, moved_on):
    """A reason to stop: most of yesterday's open lists are gone and their bills did not move on. That is a bad read, not news."""
    gone = [b for b in prev_open if b not in lists and b not in moved_on]
    if len(gone) >= VANISHED_MIN and len(gone) > len(prev_open) / 2:
        return [f"DATA_ANOMALY: {len(gone)} of yesterday's {len(prev_open)} open lists are gone though their bills are still waiting for a vote"]
    return []
