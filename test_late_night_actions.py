#!/usr/bin/env python3
"""A bill acted on after midnight keeps its real time, or is counted. (scalability_audit G1, 2026-12-29)

The last-resort time lookup accepts only 7 am to 11 pm, because Virginia stamps paperwork at 4 and 5 am. The worry was a real
late-night vote losing its time with nothing said. It can't: the exact match on the bill's own event runs first and takes any
hour. A meeting still without a time is counted by the job (meeting_unsourced; Health's limit is 0), not tested here."""
import calendar_worker as cw

n = 0


def ok(cond, msg):
    global n
    n += 1
    if not cond:
        raise AssertionError(msg)


VOTE = "Read third time and passed House (64-Y 35-N)"


def found(clock):
    event = {"LegislationEventID": 1, "EventDate": f"2027-02-10T{clock}:00", "ChamberCode": "H", "Description": VOTE,
             "EventCode": "H7000", "VoteTally": "64-35", "Status": "", "CommitteeName": ""}
    return cw._resolve_via_legislation_event_api(
        http_session=None, bill_num="HB1", action_date_str="2027-02-10", outcome_text=VOTE, session_code_5d="20271",
        acting_chamber_code="H", legislation_id_cache={("HB1", "20271"): "9"},
        legislation_event_cache={("HB1", "20271"): [event]}, push_alert=lambda *a, **k: None)


for clock, shown in (("14:05", "2:05 PM"), ("23:30", "11:30 PM"), ("00:30", "12:30 AM"), ("01:15", "1:15 AM")):
    ok(found(clock) == (shown, clock, ""), f"{clock} keeps its own time: {found(clock)}")
ok(found("00:00") is None, "exactly midnight means Virginia gave a date and no time, so no time is made up")
ok(cw._plausible_meeting_time("2027-02-10T04:00:00") is None, "the last resort still refuses the 4 am paperwork stamp")
print(f"late_night_actions: {n} checks passed")
