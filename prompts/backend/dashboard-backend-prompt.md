# Backend task: dashboard summary endpoints

You are working in the backend at `c:\sarawakwater\sarawak-water-web\p6-extract` (FastAPI + MPXJ). The frontend is a separate project and a separate session. Do not touch it.

Before writing any code, read `README.md`, `app/main.py`, `app/compare.py`, `app/projects.py`, `app/schemas.py` and `app/storage.py`. Then tell me in a few lines which existing functions you will reuse. Do not duplicate the compare or variance logic. The dashboard must call it.

## Goal

Add read-only endpoints that give a project manager (not a planner) a plain summary of one project, and of all projects. The frontend will only display these numbers. It will not calculate anything, so every number, status and sentence is produced here.

## Endpoints

1. `GET /api/projects/{id}/dashboard?version=N`
   Default is the latest version. Unknown project or version returns 404.
2. `GET /api/dashboard`
   Returns one short summary per project (same logic as above, fewer fields). Standalone imports that belong to no project are not included.

Do not change the output of any existing endpoint. All 145 existing tests must still pass.

## Reference for "delayed"

Two comparisons, each may be null:
- `vs_previous`: this version against the previous version of the project (null for version 1).
- `vs_baseline`: this version's finish against its own stored baseline finish (null if the version has no real baseline).

The status uses the baseline if there is one, otherwise the previous version, otherwise there is no reference. Say which one was used in the response.

## Status (configurable thresholds)

`schedule_status` is one of `on_track`, `delayed`, `critical`, `not_assessed`.

- `slip_days` = current project finish minus the reference project finish, in calendar days, using the same method `/compare` already uses for the project finish.
- `on_track` if slip_days <= delayed_after_days
- `delayed` if slip_days > delayed_after_days and <= critical_after_days
- `critical` if slip_days > critical_after_days
- `not_assessed` if there is no reference. Never guess a status.

Thresholds come from environment variables `SCHEDULE_DELAYED_AFTER_DAYS` (default 0) and `SCHEDULE_CRITICAL_AFTER_DAYS` (default 30). Validate them (integers, critical >= delayed) and fail clearly at startup if they are wrong. Return the thresholds used inside the response. The defaults are placeholders that the client will confirm, so keep them in one place.

A finish that moved earlier is `on_track`.

## Response for the project dashboard

Use these field names unless the existing code style clearly calls for something else (tell me if you change any):

- `project`: id, name
- `version`: number, import_id, source_file, source_type, data_date, planned_start, planned_finish, data_age_days
  - `data_age_days` = today minus data_date in calendar days, null if no data date. "Today" must be injectable so tests are deterministic.
- `schedule_status`, `status_reason` (one plain sentence), `reference` ({type: "baseline" | "previous_version" | null, version: number or null, finish}), `slip_days`, `thresholds`
- `headline`: one plain sentence for a non-planner. Templates, no AI:
  - not assessed: "This is the first version of {name}. There is nothing to compare it with yet. Add the contractor's next update to see what changed."
  - later: "The finish date has moved {n} day(s) later than {version k | the baseline}: {old date} to {new date}. {a} activities now finish later than before and {b} were edited by the planner."
  - unchanged: "The finish date is unchanged at {date} compared with {version k | the baseline}."
  - earlier: same as later but "earlier".
  - Dates in the sentence are YYYY-MM-DD, no timezone conversion. Singular and plural must be correct.
- `kpis`: activity_count, milestone_count, critical_count, and against the reference: delayed_count, edited_count, became_critical_count, no_longer_critical_count. These come from the existing compare or variance code. Null when there is no reference, never 0.
- `progress`:
  - `buckets`: complete (percent 100), in_progress (above 0 and below 100), not_started (0), unknown (null percent). Count non-milestone activities only.
  - `overall_percent`: duration-weighted (percent x original_duration_hours / total original_duration_hours) over non-milestone activities that have both values. Null if there are none.
  - `method`: a short text saying exactly how it is calculated, so the UI can show it.
- `needs_attention`: up to 5 activities, same reference as the status. Pick finish-later ones, ordered by finish slip descending. Each has activity_id, task_id, name, finish_slip_days, became_critical, change_source ("input" or "recalculated"), total_float_hours. Empty list when there is no reference.
- `upcoming_milestones`: milestones that are not 100% complete, ordered by current finish, max 5. Each has activity_id, task_id, name, finish, percent_complete, total_float_hours, critical, `finish_change_days` (versus the reference, null if unavailable), `overdue` (finish earlier than the data date and not complete, null if no data date). Also `milestones_total` and `milestones_complete`.
- `versions`: every version of the project in order. Each has number, import_id, source_file, data_date, project_finish, added_at (null if not stored), `finish_change_days` against the version before it (null for version 1), changed_count, edited_count.
- `warnings`: anything already known for this version (identical-file warning, baseline notes, and so on), as plain strings.

## Response for `GET /api/dashboard`

A list of projects, each with: project id and name, latest version number, source_type, data_date, data_age_days, planned_finish, schedule_status, slip_days, headline, critical_count, delayed_count. Same logic, shared code.

## Rules

- No database, no auth, no new dependencies, no Docker.
- Never invent values. Null means unknown. Do not show 0 where the truth is "can't tell".
- Keep the file's own dates and IDs. No timezone conversion.
- For MS Project, return `task_id` (row number) next to `activity_id`, as the other endpoints do.
- Update `README.md` with the new endpoints, the status rule, the environment variables and the defaults, and the progress method.

## Tests

Add `tests/test_dashboard.py`. Include at least:
- status boundaries: slip exactly at each threshold, one above, one below, and an earlier finish
- no reference gives `not_assessed` and a null `slip_days`
- baseline takes priority over the previous version
- thresholds changed through the environment variables, and invalid values rejected
- progress buckets and the weighted percent on a small hand-made fixture where you can state the expected number by hand
- `needs_attention` order and its limit of 5
- `upcoming_milestones` skips completed ones, `overdue` is right, and `finish_change_days` is right
- version 1 only, two versions, and three versions
- 404 for an unknown project or version
- the portfolio endpoint matches the project endpoint for the same project
- real files: Cleopatra v1 then v2 (`.xer`), and construction-build `.mpp` then `.xml`

## Test hygiene

Use a throwaway storage folder (temporary `SCHEDULE_STORAGE_DIR`) and another port for any live check. Never touch `p6-extract\storage`, which is the real storage. Print the exact path of anything before you delete it, and only delete temp folders you created.

## When done, report

1. The list of endpoints and any field names that differ from this prompt.
2. The full JSON for Cleopatra v2 (project dashboard) and for construction-build v2, plus the portfolio JSON for a throwaway storage holding both.
3. Total test count and how many are new.
4. For construction-build, the progress bucket counts and the overall percent, and a one-line check of how they match the activity percentages in the file.
5. Anything you were unsure about or chose to leave out.