# Attic

Old files kept for reference. Nothing here runs: no job, page, test or tool uses them. Don't build on them.

| File | What it was | Moved |
|---|---|---|
| `committee_word_match_experiment.py` | a one-off script that tried matching committee names by their words (was `Test_api_2.py`; not a real test) | 2026-12-29 |
| `backend_worker_3col_backup.py` | an early copy of `backend_worker.py` that wrote three columns, before the sites existed | 2026-12-29 |

A file moves here only once nothing names it: workflows, imports, tests, settings, tools, and any outside service that starts it.
Which other old files are still in place, and why: `docs/failures/legacy_calendar_versions.md`.

## Finished one-time jobs (`jobs/`)
Each was started by hand to answer one question while Virginia's calendar was being built. GitHub only runs jobs in `.github/workflows/`, so these can't
run from here. The scripts they ran are still in `tools/`. To use one again, move its file back; the last commit with all six in place is `a6d4420f`.

| File | What it was for | Last run |
|---|---|---|
| `c7_1a_audit.yml` | checked the math for inferring that an action was a meeting | 2026-05-11 |
| `c7_1d_audit.yml` | sorted the meeting actions that had no time by cause | 2026-05-31 |
| `c7_1b_full_validate.yml` | checked the action sorter against every flagged row | 2026-06-01 |
| `c7_1b_namespace.yml` | listed every action code Virginia uses | none on record |
| `legevent_sizing_audit.yml` | measured how big the action data would be | none on record |
| `dump_unrecovered_meeting_outcomes.yml` | listed the meeting outcomes the old reader missed | none on record |
