---
tags: [state, live]
updated: 2026-12-30
status: active
answers: how do the waiting January fixes fit together | which fixes clash on the same lines | what can go wrong when two waiting fixes are joined
open_loop: use this on each January release day, then retire the page
---

# How the waiting January fixes join

On December 30 every waiting fix was put on one copy of the code, in calendar order. All three sites build. All tests passed except one, explained in the third row. Not in it: `no_freeze_at_updates` (after January 13) and `virginia_resolutions` (rebuilt after January 8); `one_held_calendar_one_message` was only tried against the January 7 branch and clashes there. The joined copy is in the project's files, `bug-hunt/joined-2026-12-30.bundle` (branch `local/joined`; tag `j2ok` is the January 2 part). It is a reference, never a thing to ship: no review bot has seen it.

## Where the wrong side would undo a fix

| Day | File | Keep |
|---|---|---|
| Jan 2 | `states/ca_adapter.py`, the search release (PR 453) against `california_first_meetings` | `hearing_rows(ex, session)`. PR 453's side still has `hearing_rows(ex, agenda, today)`, and with it California would stop updating at its first listed meeting. Keep PR 453's `set_for` and `listed_twice` lines too |
| Jan 2 | `web/src/App.tsx`, PR 453 against the old stars and links fix | the `key` on **both** `WarRoomBill` lines, with the bill's own session: `earlier.code` on one, `data.sessionCode` on the other. Without it an answer can be saved on the next bill |
| Jan 10 | `states/ca_adapter.py`, `COLUMNS_READ` | add every column the newer fixes read. From PR 453: `BILL_SUMMARY_VOTE_TBL.TRANS_UPDATE`. From the roll calls: `LEGISLATOR_NAME`, `LOCATION_CODE` and `VOTE_DATE_TIME` of `BILL_DETAIL_VOTE_TBL`. From the seats: `LEGISLATOR_TBL.ACTIVE_LEGISLATOR`. `test_ca_lost_columns.py` fails until they are listed, and its sample file needs rows in the detail vote table |
| Jan 10 | `tools/verification/state_checks.py`, `liveness_row` | both sets of arguments, with Pennsylvania's `closed` passed by name. By position it would land in California's `silent` |

## Clashes where both sides stay

- `.github/workflows/structural_tests.yml`: one long line lists the worker tests. Keep every name: `test_trouble` and `test_hourly` come from different releases, and a dropped name is a test that silently stops running.
- `ca_bill_tracker.py`, `CHECKS_AT_ZERO`: keep every name from each fix.
- `web/src/components/BillView.tsx` and `WarRoomBill.tsx`: the two-committees wording, `!earlier`, and PR 453's `sessionCode` on the summary.
- `web/src/views/Search.tsx`: PR 453's `searchText(...)` around the line that also holds `placesInDoubt`.
- `web/src/views/Landing.tsx`: `useToday` (from `today_left_open`) replaces PR 453's `useFeedOrAway` line. Both are for a page left open overnight.
- `worker/index.js`: `startHourly` and `wakeSchedules` each keep their own `try`.
- `bill_events_fill.py` and `bill_tracker.py`: keep the same-day votes side, plus the January 4 `silent` line and its `same_as`.

Which fix goes on which day: [[state/fixes_waiting]].
