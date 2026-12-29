"""Every problem a job counts must be seen by somebody.

A job that counts what it could not read is only honest if the count reaches a person. This is the shared check for "something failed and nobody was
told" (docs/failures/bug_trends.md, `silent`; #212, #178): each saved count or status whose NAME says something went wrong is either
  * read by the site (web/src: Health's lines, or a page), or raised by the job's own alert, or
  * in EXPLAINED below: why nobody needs it, or
  * in UNSEEN below: a real gap, written down in docs/state/open_anti_patterns.md #27 until it is shown. A new one is refused, and one that is
    fixed must be taken off the list.
The name is all it goes by, so a problem saved under a harmless name slips past; name them for what went wrong.
Used by the tests of the three bill jobs, on each job's real saved numbers."""
from __future__ import annotations

import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROBLEM = re.compile(r"fail|unknown|unread|unrec|unmatch|unclass|unresolv|unclear|disagree|mismatch|missing|bad_|empty|skipped|_no_|without|absent|"
                     r"_stale|behind|_status|oversize|undefined|rejected|dropped|blank|wrong|not_in_|not_a_")
DETAIL = ("_sample", "_codes", "_by_reason", "_rate", "_note")   # names, shares and notes that go with a count

EXPLAINED = {
    "VA": {
        "docket_columns_unrecognised": "the job raises it where it reads the docket ('no recognisable bill/date column')",
        "summary_skipped_bad_bill": "the job raises it ('Summaries.csv drift')",
        "summary_unknown_types": "the job raises it ('Summaries.csv drift')",
        "events_no_id": "the bill then counts in history_behind_lis, which Health shows",
        "events_skipped_withdrawn": "LIS withdrew the action itself; leaving it out is right",
        "events_cache_unreadable_rows": "the job raises it where it reads the saved rows ('cached row(s) unreadable')",
        "outcome_carried_failed": "how a bill ended (carried over, then failed), not a problem",
        "feeds_stale_days": "the detail behind feeds_stale, which Health shows",
        "feeds_absent": "the detail behind feeds_stale, which Health shows",
    },
    "PA": {
        "undefined_actions": "PA's own 'undefined' action type, shown as PA wrote it",
        "links_duplicates_dropped": "the same link twice",
        "in_history_not_in_universe": "names behind a count of the same thing",
        "calendar_meetings_without_bills": "PA often lists no bills; the ones it does list and we lose are calendar_no_bills_not_from_source",
        "calendar_meetings_not_a_committee": "agencies and boards; an unnamed real committee is calendar_committee_not_in_roster",
        "roster_status": "a failed roster leaves bills_committee_without_roster out, and Health says 'no result'",
        "members_status": "a failure also sets members_directory_missing, which Health shows",
        "action_where_status": "a lost write turns the job's heartbeat to WARN",
        "legislators_status": "a lost write turns the job's heartbeat to WARN",
    },
    "CA": {
        "hearing_table_absent": "California's file has no hearing table between sessions; a filled agenda without it stops the run",
        "calendar_hearing_table_absent": "California's file has no hearing table between sessions; a filled agenda without it stops the run",
        "history_only_no_text": "names behind history_only_no_text_count",
        "history_only_no_text_count": "bills California lists with no text yet",
        "end_status_blank": "California leaves it blank for a bill that has not ended",
        "in_history_not_in_universe": "names behind in_history_not_in_universe_count",
        "rows_with_wrong_field_count": "the detail behind rows_with_wrong_field_count_total, which Health shows",
        "calendar_meetings_without_bills": "informational hearings; the ones with bills we lose are calendar_agenda_bills_unmatched",
        "calendar_duplicate_slots_dropped": "the same slot twice",
        "calendar_time_blank": "shown as 'Time TBA'",
        "roster_committees_not_in_pubinfo": "select and joint committees, which hear no bills",
        "roster_status": "a failed roster leaves bills_committee_without_roster out, and Health says 'no result'",
        "members_status": "a failure also sets members_directory_missing, which Health shows",
        "members_since_unknown": "shown on the member's page as not known",
        "members_email_missing": "the member's page leaves the line out",
        "members_capitol_phone_missing": "the member's page leaves the line out",
        "action_where_status": "a lost write turns the job's heartbeat to WARN",
        "legislators_status": "a lost write turns the job's heartbeat to WARN",
    },
}
UNSEEN = {   # docs/state/open_anti_patterns.md #27
    "VA": {"events_skipped_no_date", "events_vote_number_unclear", "copatron_skipped_no_bill", "floor_passage_both_missing",
           "summary_empty_text", "action_where_no_chamber"},
    "PA": {"roster_members_without_id", "roster_members_without_party", "roster_committee_names_empty", "calendar_meeting_dates_unreadable",
           "calendar_agenda_bills_unmatched"},
    "CA": {"in_history_not_in_universe_count", "calendar_floor_code_unknown", "calendar_floor_votes_without_session", "committee_house_unknown",
           "roster_members_unresolved", "roster_roles_unrecognised", "roster_members_unreadable", "members_sources_disagree",
           "sponsor_party_unknown", "members_window_dates_unreadable", "members_files_unreadable", "members_party_missing"},
}


def _site(state: str) -> str:
    """The site's code, without comments, tests, or the settings of the other states: a line in one state's Health is not in another's."""
    text = []
    for folder, dirs, files in os.walk(os.path.join(ROOT, "web", "src")):
        dirs[:] = [d for d in dirs if d != "__tests__"]
        for name in files:
            other = os.path.basename(folder) == "states" and re.fullmatch(r"[a-z]{2}\.ts", name) and name != f"{state.lower()}.ts"
            if name.endswith((".ts", ".tsx")) and not other:
                with open(os.path.join(folder, name), encoding="utf-8") as fh:
                    text.append(re.sub(r"(^|\s)//.*|/\*.*?\*/", "", fh.read(), flags=re.M))
    return "\n".join(text)


def _alerts(job: str) -> str:
    """The text of every `_alert(...)` call in the job, found by its brackets."""
    with open(os.path.join(ROOT, job), encoding="utf-8") as fh:
        src = fh.read()
    out = []
    for m in re.finditer(r"\b_alert\(", src):
        depth, i = 1, m.end()
        while depth and i < len(src):
            depth += {"(": 1, ")": -1}.get(src[i], 0)
            i += 1
        out.append(src[m.end():i])
    return "\n".join(out)


def unread(state: str, job: str, saved: dict) -> list[str]:
    """What is wrong with this job's saved numbers, in words; [] when every problem it counts is seen or explained."""
    seen, alerts = _site(state), _alerts(job)
    if len(seen) < 100_000:
        return ["the site's code was not read"]
    problems = {k for k in saved if PROBLEM.search(k) and not k.endswith(DETAIL)}
    visible = {k for k in problems if re.search(rf"\b{re.escape(k)}\b", seen) or re.search(rf"\b{re.escape(k)}\b", alerts)}
    known = set(EXPLAINED[state]) | UNSEEN[state]
    return ([f"{state}: nobody sees `{k}`: show it on Health, raise it, or explain it in tools/unread_counts.py" for k in sorted(problems - visible - known)]
            + [f"{state}: `{k}` is seen now: take it off the list in tools/unread_counts.py" for k in sorted(visible & UNSEEN[state])])
