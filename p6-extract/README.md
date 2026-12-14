# Schedule Import Backend

FastAPI service that imports contractor programmes (Primavera P6 `.xer` / `.xml`,
Microsoft Project `.mpp` / `.xml`) with [MPXJ](https://www.mpxj.org/) and returns
activities, WBS, relationships and calendars as JSON for a Gantt chart.

It also compares two versions of a programme (delay identification, variance reporting)
and keeps a version history per project (change tracking).

## Requirements

- Python 3.11 (3.10+ works)
- Java 11+ on PATH or `JAVA_HOME` set (tested with Java 21)

## Install

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Run

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8000
```

- Swagger UI: http://localhost:8000/docs
- CORS is open for `http://localhost:5173` (the React dev server).

Settings (environment variables):

| Variable | Default | Meaning |
|---|---|---|
| `SCHEDULE_STORAGE_DIR` | `./storage` | Where uploads, parsed JSON and projects are stored |
| `SCHEDULE_MAX_UPLOAD_MB` | `50` | Upload size limit |
| `SCHEDULE_CORS_ORIGINS` | `http://localhost:5173` | Comma-separated allowed origins |
| `SCHEDULE_DELAYED_AFTER_DAYS` | `0` | Dashboard: finish slip (calendar days) above which a project is `delayed` |
| `SCHEDULE_CRITICAL_AFTER_DAYS` | `30` | Dashboard: finish slip above which it is `critical` |

The two dashboard thresholds are placeholders until the client confirms them; the defaults are
set in one place (`app/config.py`). They must be whole numbers, 0 or more, with critical ≥
delayed; otherwise the server stops at start-up with a message naming the variable.

## Test

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

Sample files in `sample-files/`:

| File | Content |
|---|---|
| `cleopatra elmohandesen.xer` | original programme (v1), no baseline |
| `cleopatra v2.xer` | revised programme: A1050 "Form work for columns" 48 h → 160 h, rescheduled. Links to baseline project 4510 but can't contain it |
| `cleopatra v2 baseline.xml` | the same revised programme as P6 XML, with the original as its baseline |
| `b4ubuild_sample_07.mpp` | MS Project sample (house build), saved as MPP 2007; no baseline, no progress |
| `b4ubuild_sample_2k-03.mpp` | the same programme saved as MPP 2000–2003 |
| `construction-build.mpp` | MS Project programme (office building) with baseline 0 and progress, status date 2026-12-01 |
| `construction-build.xml` | the same programme as MS Project XML (MSPDI) |

The tests compare the API with the raw files: XER tables are read by a small independent
parser (`tests/xer_raw.py`), P6 XML with `xml.etree`, MS Project files with MPXJ directly
(`tests/msp_raw.py`, no app code). Cases the sample files don't cover
(added/removed activities, relationship edits, progress, duplicate IDs) use hand-edited copies
of the v1 XER, built by `tests/xer_edit.py` during the test run.

| Test file | Covers |
|---|---|
| `test_api.py` | import endpoints, v1 XER against the raw file, errors |
| `test_baseline_files.py` | P6 XML baseline detection, XML vs XER of the same programme, missing-baseline warning |
| `test_compare.py` | `/api/compare` and `/variance` on Cleopatra and synthetic cases |
| `test_projects.py` | projects, versions, suggestions |
| `test_msproject.py` | the four MS Project files against raw MPXJ values, baselines, variance, compare, suggestions |
| `test_compare_rules.py` | fields one file doesn't store, unused resource calendars, `task_id` in results, identical-file warning |
| `test_dashboard.py` | dashboard status boundaries and thresholds, reference choice, wording, progress, attention list, milestones, version history, portfolio, Cleopatra and construction-build |

To inspect any file from the command line:

```powershell
.\.venv\Scripts\python.exe scripts\inspect_file.py "sample-files/cleopatra elmohandesen.xer"
```

## API

| Method | Path | Returns |
|---|---|---|
| GET | `/api/health` | status, Java and MPXJ versions |
| POST | `/api/import` | upload (`multipart/form-data`, field `file`); import id, project info, summary, warnings |
| GET | `/api/imports` | all imports, newest first |
| GET | `/api/imports/{id}` | project info, summary counts, warnings |
| GET | `/api/imports/{id}/activities` | activities and milestones |
| GET | `/api/imports/{id}/wbs` | nested WBS tree |
| GET | `/api/imports/{id}/relationships` | predecessor/successor, FS/SS/FF/SF, lag |
| GET | `/api/imports/{id}/calendars` | working week, hours per day, holidays |
| GET | `/api/compare?from={id}&to={id}` | changes between two imports (see [Compare](#compare)) |
| GET | `/api/imports/{id}/variance` | current values against the baseline stored in the file (see [Variance](#variance)) |
| GET | `/api/imports/{id}/project-suggestions` | projects this import could be the next version of |
| POST | `/api/projects` | create a project; body `{"import_id", "name"?, "label"?}`; the import becomes version 1 |
| GET | `/api/projects` | all projects with their versions, oldest first |
| GET | `/api/projects/{id}` | one project |
| POST | `/api/projects/{id}/versions` | append a version; body `{"import_id", "label"?}` |
| GET | `/api/projects/{id}/versions/{n}/compare` | compare version n with version n-1 (same response as `/api/compare`) |
| GET | `/api/projects/{id}/dashboard?version={n}` | plain summary of one version for a project manager (see [Dashboard](#dashboard)); default the latest version |
| GET | `/api/dashboard` | one short summary per project (latest version); imports in no project are left out |

Example:

```powershell
curl.exe -F "file=@sample-files/cleopatra elmohandesen.xer" http://localhost:8000/api/import
curl.exe "http://localhost:8000/api/compare?from=<v1 id>&to=<v2 id>"
```

Errors (`{"detail": "..."}`):

| Status | When |
|---|---|
| 400 | empty upload; comparing version 1 (no previous version) |
| 404 | unknown import, project or version number (also for the dashboard) |
| 409 | variance for an import without a baseline; an import that is already in a project |
| 413 | upload too large |
| 415 | unsupported extension |
| 422 | file can't be read or has no activities; missing query parameter |

## Data rules

- Missing values are `null`, never `0`.
- Dates are naive (no timezone) and are exactly as in the file.
- Durations, lags and floats are in hours (`*_hours`). Relationships also keep the
  lag in its original unit (`lag`, `lag_unit`). Negative lags stay negative.
- IDs are the file's own: `unique_id` is the internal ID (P6 `task_id`, `wbs_id`,
  `task_pred_id`; MS Project Unique ID). `activity_id` is what versions are matched by: the
  P6 Activity ID, or for MS Project the task's Unique ID (see [MS Project](#ms-project)).
- **Baseline:** for P6 files, MPXJ copies the planned dates into the baseline fields when
  there is no baseline project. Baseline fields are therefore `null` unless the file
  contains a real baseline project. A warning is added when MPXJ's copied values were
  dropped, and another when the file links to a baseline project that isn't in the file
  (P6 XER exports such as `cleopatra v2.xer`). For P6 XML exported with its baseline, MPXJ
  attaches the baseline project itself. For MS Project files, baseline 0 is used, and only if
  a task has a baseline start or finish: without a baseline MS Project still stores a 0-day
  baseline duration, which is returned as `null`.
- **Critical:** XER files don't store a critical flag. MPXJ calculates it from total float
  using the project's setting (`project.critical_rule`). MS Project: read from the file when
  it stores the flag (MSPDI), otherwise calculated by MPXJ with the file's critical slack limit.
- **Float:** XER files store total and free float. P6 XML files don't; MPXJ calculates them.
  For the Cleopatra XML, every calculated value equals the XER export of the same programme.
  MS Project: see `project.total_float_source`.
- **Calendars:** `hours_per_day` is calculated from the working hours (null if working
  days differ). `holidays` are the calendar's own exceptions, `inherited_holidays` come
  from its base calendars, and `non_working_dates` is the combined day-by-day list
  (an own exception overrides an inherited one on the same date). Weekly days off are
  in `working_week`.

## Compare

`GET /api/compare?from={importId}&to={importId}` compares two imports. Nothing is stored;
the result is calculated from the two parsed imports each time.

### Matching

| Item | Matched by | Not used |
|---|---|---|
| Activities | `activity_id` (MS Project: the Unique ID) | P6 `unique_id` (the XER `task_id` column, which changes between exports); the `task_id` field (MS Project's row number) |
| Relationships | predecessor + successor `activity_id`, then type | `task_pred_id` |
| Calendars | name + content (working week, hours per day, non-working dates, working exceptions) | calendar ID |
| WBS nodes | full code; the project-root node is skipped (XER has one, P6 XML doesn't; MS Project's project summary task) | `wbs_id` |

Nothing is guessed:

- An `activity_id` used by more than one activity, or missing, is not matched. Those activities
  are listed in `unmatched_activities` with the reason, and relationships that touch them are
  not compared.
- One relationship per activity pair on each side: a different type or lag is **modified**
  (not removed + added). Several relationships between the same pair are matched by type and
  lag; what can't be matched one to one is reported as **ambiguous**.
- Calendars with the same name and content in one import count as one (P6 XML repeats the
  project calendar for the baseline project). The same name with different content is
  reported as ambiguous.
- Resource calendars (`type` `RESOURCE`; MS Project files have one per resource) are not
  reported as added, removed, changed or ambiguous unless an activity in that file uses the
  calendar (for a change: in either file). A note gives how many were left out. Other
  calendars are compared as before, used or not.

Comparing v1 XER → v2 XML gives the same result as v1 XER → v2 XER, apart from the import
references and `notes`.

### Compared activity fields

`start`, `finish`, `original_duration`, `remaining_duration`, `total_float`, `critical`,
`percent_complete`, `status`, `actual_start`, `actual_finish`, `name`, `wbs_code`, `calendar`
(by name). Only fields that changed are returned. `null → value` counts as a change.

A field that one file doesn't store at all is not compared: when it is `null` on every
activity in one file and has a value on every activity in the other (e.g. `remaining_duration`
in `construction-build.xml`), it is left out and a note names the field and the file. A field
that the other file has on only some activities is still compared: actual dates appear only
on started activities, so "no actual starts" in the earlier file means no progress yet, and the
first progress update is a real change.

Each change has a `kind`:

| kind | Fields | Shape |
|---|---|---|
| `date` | start, finish, actual dates | `from`, `to`, `difference_calendar_days` (to.date − from.date) |
| `hours` | durations, total float | `from_hours`, `to_hours`, `difference_hours` (working hours), `difference_working_days`, `hours_per_working_day` |
| `percent` | percent_complete | `from`, `to`, `difference_points` |
| `value` | critical, status, name, wbs_code, calendar | `from`, `to` |

Differences are `null` when either side is `null`. `difference_working_days` =
`difference_hours / hours_per_working_day`, from the activity's calendar; it is `null` when the
calendar has no fixed hours per day or the two sides' calendars differ. An MS Project task with
no calendar of its own uses the project calendar (MS Project's rule); the `calendar` field
still shows only the task's own calendar.

### change_source: why an activity changed

| Value | Meaning |
|---|---|
| `input` | something a planner enters changed on this activity: duration, remaining duration, percent complete, status, actual dates, name, WBS, calendar, the content of its calendar (`calendar_content`), or its incoming relationships (`relationships`). `input_fields_changed` lists them. |
| `recalculated` | only scheduling results changed (start, finish, total float, critical). |

`upstream_input_changes` lists the edited or added activities that are predecessors of this
one, directly or further back, in the "to" network. A recalculated activity with an empty
list changed for another reason, e.g. its float grew because the critical path moved.

### Response

```jsonc
{
  "from_import": {"id", "filename", "file_type", "project_id", "project_name", "data_date", "has_baseline"},
  "to_import":   { ... },
  "summary": {
    "project_finish": {"kind": "date", "from", "to", "difference_calendar_days"},
    "data_date":      { ... },
    "activities_added", "activities_removed", "activities_changed",
    "activities_input_changed",        // change_source "input"
    "activities_recalculated_only",    // change_source "recalculated"
    "input_changed_activity_ids",
    "activities_delayed",              // matched activities whose finish is later
    "activities_unmatched",
    "became_critical", "no_longer_critical",       // activity IDs
    "relationships_added", "relationships_removed", "relationships_modified", "relationships_ambiguous"
  },
  "changed_activities": [{"activity_id", "task_id", "name", "change_source", "input_fields_changed",
                          "upstream_input_changes", "changes": {"<field>": {...}}}],
  "added_activities":   [{"activity_id", "task_id", "unique_id", "name", "wbs_code", "start", "finish",
                          "original_duration_hours", "critical"}],
  "removed_activities": [ ... ],
  "unmatched_activities": [{"side": "from" | "to", "reason", "activity_id", "task_id", ...}],
  "relationships": {"added": [], "removed": [],
                    "modified":  [{"predecessor_activity_id", "successor_activity_id", "from", "to",
                                   "type_changed", "lag_changed", "lag_difference_hours"}],
                    "ambiguous": [{"predecessor_activity_id", "successor_activity_id", "from": [], "to": [], "reason"}]},
  "calendars": {"added", "removed", "ambiguous",
                "changed": [{"name", "hours_per_day", "working_week_changed",
                             "non_working_dates_added", "non_working_dates_removed", "working_exceptions_changed"}]},
  "wbs": {"added", "removed", "renamed"},
  "notes": []
}
```

`task_id` is MS Project's row number (on the "to" side for changed activities), for display
only; it is `null` for P6 files. Variance results carry it the same way.

### notes

Plain-text notes for the user, always including:

- how `critical` was obtained: calculated by MPXJ from total float with the P6 rule, or for
  MS Project read from the file / calculated with the critical slack limit;
- where total float comes from for each side: read from the file (XER, MSPDI), calculated by
  MPXJ (P6 XML), or calculated by MPXJ from the start and finish slack stored in the file (MPP);
- how items were matched and which units are used.

And when they apply: MS Project matching by Unique ID, the project calendar used for tasks
without one, an MS Project import made before activity_id held the Unique ID (import it
again), fields one file doesn't store, resource calendars left out, unmatched activities,
relationships left out, merged duplicate calendars, the skipped project-root WBS node,
duplicate WBS codes.

### Cleopatra v1 → v2

The UI can say "1 activity edited, 85 delayed as a result":

- Project finish 2011-03-22 → 2011-04-05 (+14 calendar days).
- 89 activities changed: 1 input (`A1050`), 88 recalculated. 85 delayed. A1050 and A1070
  became critical, A1040 and A1041 stopped being critical. No relationship, calendar or
  WBS changes (calendar IDs changed 866 → 6591; content is the same).
- A1050: original duration 48 → 160 h (+112 h, +14 working days), finish 2010-07-03 →
  2010-07-19 (+16 calendar days), total float 8 → 0 h, critical false → true.
- Most successors moved +14 calendar days; some moved more or less because their dates now
  fall on the other side of the project calendar's 2010 holidays (8–12 Sept, 13–18 Nov).

## Variance

`GET /api/imports/{id}/variance` compares the current values with the **baseline stored in
the same file**, using the same comparison logic. The "from" side is `baseline_start`,
`baseline_finish` and `baseline_duration_hours`; nothing is taken from other imports.

- Only `start`, `finish` and `original_duration` are compared (`fields_compared`): the
  baseline values available in the extracted data.
- `summary.project_finish.from` is the latest activity `baseline_finish`.
- Activities without any baseline value are listed in `not_in_baseline`.
- No baseline: **409** with a message, e.g. for `cleopatra v2.xer`: "…has no baseline… The
  file links to baseline project 4510, but that baseline is not included in the file…".

Response: `import`, `baseline_source`, `fields_compared`, `summary` (project_finish,
activities_compared, activities_changed, activities_input_changed,
activities_recalculated_only, input_changed_activity_ids, activities_delayed,
activities_not_in_baseline, activities_unmatched), `changed_activities` (same shape as
compare), `not_in_baseline`, `unmatched_activities`, `notes`.

For `cleopatra v2 baseline.xml`, A1050 shows original duration 48 → 160 h (+112 h, +14
working days) and finish +16 calendar days, the same as comparing v1 → v2.

## Projects and versions

The user decides which imports belong together; nothing is merged or added automatically.

- A project is an ordered list of versions; each version points to an import.
- `POST /api/projects` creates a project with the import as version 1. The name defaults to
  the project name in the file.
- `POST /api/projects/{id}/versions` appends the next version. The response has `warnings`
  (the version is still added) when the file's P6 project ID differs from the project's, its
  data date is earlier than the previous version's, or the uploaded file is byte-identical
  (SHA-256 of the stored source file) to the previous version's: "This file is identical to
  version N. Check that it is the update you meant to add."
- An import can be in one project only, and only once: otherwise **409**.
- Imports are never deleted or replaced. Versions don't create baselines: variance always
  uses the file's own baseline.
- `GET /api/projects/{id}/versions/{n}/compare` = `/api/compare` with version n-1 as "from".

**Suggestions** (`GET /api/imports/{id}/project-suggestions`) list projects the import could
belong to, best match first:

| Field | Meaning |
|---|---|
| `project_id_match` | the file's P6 project ID (text, e.g. `Mohndsen required pl`) equals the project's. The numeric P6 `proj_id` is not used: it changes between exports (799 → 4507 for Cleopatra). |
| `shared_activity_ids_percent` | activity IDs in both / activity IDs in either × 100, against the project's latest version |
| `matched_on` | `activity_id`, or `activity_id_and_name` when either side has no project ID (MS Project): an activity then counts as shared only if its name matches too, because Unique IDs start at 1 in every file |
| `shared_activity_ids`, `only_in_import`, `only_in_project` | the counts behind the percentage |
| `identical_to_latest` | the import's source file is byte-identical (SHA-256) to the latest version's; `null` if a stored source file is missing |

Projects with a matching ID come first, then by percentage. Projects with no ID match and no
shared activity IDs are left out. A project that already contains the import is not
suggested; `already_in_project` names it.

Example version entry:

```json
{"number": 2, "import_id": "f03b…", "filename": "cleopatra v2.xer",
 "p6_project_id": "Mohndsen required pl", "data_date": "2010-06-20T00:00:00",
 "label": "Revision 1", "added_at": "2026-12-12T20:26:43.622498Z"}
```

## Dashboard

Read-only summaries for a project manager, not a planner. The frontend only displays them:
every number, status and sentence is produced here. Nothing is stored.

### Reference and status

Two comparisons, each `null` when not available:

- `vs_previous`: this version against the previous version of the project (the same result as
  `/api/projects/{id}/versions/{n}/compare`); `null` for version 1.
- `vs_baseline`: this version against the baseline stored in its own file (the same result as
  `/api/imports/{id}/variance`); `null` if the file has no real baseline.

The **reference** for the status is the baseline if there is one, otherwise the previous
version, otherwise nothing. `reference` says which (`type` `baseline` / `previous_version` /
`null`, the previous version's `number`, and the reference's project `finish`).

`slip_days` = the project finish change that compare / variance report
(`summary.project_finish.difference_calendar_days`: current finish date minus reference finish
date, calendar days). Against the baseline, the reference finish is the latest activity
baseline finish.

| `schedule_status` | When |
|---|---|
| `on_track` | `slip_days` ≤ `SCHEDULE_DELAYED_AFTER_DAYS` (an earlier finish is always on track) |
| `delayed` | above that, and ≤ `SCHEDULE_CRITICAL_AFTER_DAYS` |
| `critical` | `slip_days` > `SCHEDULE_CRITICAL_AFTER_DAYS` |
| `not_assessed` | no reference, or the reference or this version has no project finish. Never guessed. |

Defaults: delayed after 0 days, critical after 30 days. The thresholds used are returned in
`thresholds`. `status_reason` is one sentence, e.g. "Delayed: the finish is 14 days later than
version 1, more than the 0-day tolerance and not more than the 30-day limit for critical."

### Headline

Templates (no AI). Dates are `YYYY-MM-DD` as in the file; "1 day", "1 activity … finishes",
"1 was" in the singular.

| Case | Headline |
|---|---|
| no reference | "This is the first version of {name}. There is nothing to compare it with yet. Add the contractor's next update to see what changed." (the last sentence is left out when the project already has later versions, i.e. `?version=1` of a longer project) |
| later | "The finish date has moved {n} days later than {version k \| the baseline}: {old} to {new}. {a} activities now finish later than before and {b} were edited by the planner." |
| earlier | the same with "earlier" |
| unchanged | "The finish date is unchanged at {date} compared with {version k \| the baseline}." followed by the same second sentence as "later" when `a` or `b` is above 0 (left out when both are 0) |
| no finish | "The finish date can't be compared with {reference} because {reference \| this version} has no project finish date." |

`a` = `kpis.delayed_count`, `b` = `kpis.edited_count`.

### Response: `GET /api/projects/{id}/dashboard`

| Field | Content |
|---|---|
| `as_of_date` | "today" used for `data_age_days` (the server's local date) |
| `project` | `id`, `name` |
| `version` | `number`, `import_id`, `source_file`, `source_type` (XER, PMXML, MPP, MSPDI), `data_date`, `planned_start`, `planned_finish` (the project's scheduled finish in this version, `project.finish`), `data_age_days` (today − data date, calendar days; `null` without a data date) |
| `schedule_status`, `status_reason`, `reference`, `slip_days`, `thresholds`, `headline` | see above |
| `vs_previous`, `vs_baseline` | `version`, `reference_finish`, `current_finish`, `slip_days`, `changed_count`, `delayed_count`, `edited_count`, `became_critical_count`, `no_longer_critical_count` |
| `kpis` | `activity_count`, `milestone_count`, `critical_count` (from the import summary); against the reference: `delayed_count` (activities finishing later), `edited_count` (`change_source` `input`), `became_critical_count`, `no_longer_critical_count`. `null` without a reference, never 0. Against the baseline the two critical counts are `null`: the baseline has no critical flags. |
| `progress` | see below |
| `needs_attention` | up to 5 activities whose finish moved later against the reference: first those with `change_source` `input` (edited by the planner), then the rest; within each group largest `finish_slip_days` first, ties in schedule order. Fields: `activity_id`, `task_id`, `name`, `finish_slip_days`, `became_critical` (`null` against the baseline), `change_source`, `total_float_hours` (current). Empty without a reference. |
| `upcoming_milestones` | up to 5 milestones not at 100 %, by current finish (no finish last): `activity_id`, `task_id`, `name`, `finish`, `percent_complete`, `total_float_hours`, `critical`, `finish_change_days` (against the reference, with compare / variance matching; `null` without a reference or if the milestone isn't in it), `overdue` (finish earlier than the data date and not complete; `null` without a data date or finish, or when the finish is past and percent complete is unknown) |
| `milestones_total`, `milestones_complete` | all milestones, and those at 100 % |
| `versions` | every version in order: `number`, `import_id`, `source_file`, `label`, `data_date`, `project_finish`, `added_at`, and against the version before it `finish_change_days`, `changed_count`, `edited_count` (`null` for version 1) |
| `warnings` | the import's own warnings (e.g. a baseline project that isn't in the file) and the add-version checks against the previous version (identical file, different project ID, earlier data date) |
| `notes` | what a number is based on when it isn't obvious (e.g. against the baseline) |

`task_id` is MS Project's row number, `null` for P6 files.

### Progress

Non-milestone activities only.

- `buckets`: `complete` (percent complete 100), `in_progress` (above 0, below 100),
  `not_started` (0), `unknown` (no percent complete in the file).
- `overall_percent` = Σ(percent complete × original duration) ÷ Σ(original duration), over the
  activities that have both values, rounded half up to 1 decimal place. `null` if none has
  both (or their durations add up to 0 h). Percent complete is the activity's own value (P6:
  per its percent complete type).
- `method` says this in words, with how many activities were included.

### Response: `GET /api/dashboard`

A list, one entry per project (oldest first), from the same code as the project dashboard for
its latest version: `project` (`id`, `name`), `latest_version`, `source_type`, `data_date`,
`data_age_days`, `planned_finish`, `schedule_status`, `slip_days`, `headline`,
`critical_count`, `delayed_count`.

### Sample results

| | Cleopatra v1 → v2 (XER) | construction-build .mpp → .xml |
|---|---|---|
| Reference | version 1 | the baseline (both files have baseline 0) |
| Status, slip | `delayed`, 14 days | `on_track`, 0 days |
| Delayed / edited | 85 / 1 | 1 / 1 (activity 43, +5 days against its baseline) |
| Headline | "…moved 14 days later than version 1: 2011-03-22 to 2011-04-05. 85 activities now finish later than before and 1 was edited by the planner." | "The finish date is unchanged at 2027-02-25 compared with the baseline. 1 activity now finishes later than before and 1 was edited by the planner." |
| `needs_attention` | A1050 (input, +16 days) first, then four +21-day knock-on activities | activity 43 (input, +5 days) |
| Progress | 89 not started, 0.0 % | 11 complete, 2 in progress, 19 not started; 47.2 % (90 528 / 1 920 = 47.15) |
| Milestones | 3, none complete | 4, 2 complete |

## MS Project

`.mpp` and MS Project XML (MSPDI) go through the same reader. What is different from P6:

| Field | MS Project |
|---|---|
| `activity_id` | the task's **Unique ID**, as text. MS Project has no activity ID. The Unique ID is assigned once and survives inserted, deleted and moved rows and saving in another format; it changes on cut and paste, or when a schedule is rebuilt in a new file. If a file does carry P6 activity IDs, those are used. `project.activity_id_source` says which (`unique_id` / `activity_id`). |
| `task_id` | the task's ID, the row number MS Project shows. Changes whenever rows are inserted, deleted or moved, so it is not used for matching. Null for P6. |
| `outline_number` | the task's own outline number (e.g. `2.1`). Null for P6. |
| `wbs_code` | the parent summary task's WBS code. Without a custom WBS mask, WBS codes are the outline numbers. |
| WBS | summary tasks become WBS nodes, not activities. The project summary task (Unique ID 0, code `0`, named after the file's title) is the root node; compare skips it. Summary-task dates aren't returned. |
| Baseline | baseline 0 ("Baseline"). Baselines 1–10 are not extracted; a warning says when a file has data in them. |
| `status`, `type` | `null`: MS Project has neither field, and nothing is derived. |
| `calendar_id` | `null` for tasks without a calendar of their own; they use the project calendar (`project.default_calendar_id`). |
| Calendars | include one calendar per resource (`type` `RESOURCE`). |
| Critical, float | MPP: neither total float nor the critical flag is stored; MPXJ calculates total float from the start and finish slack in the file, and critical = total float ≤ the file's critical slack limit. MSPDI: both are read when present. |

Results for the sample files (all values checked against MPXJ's raw values; the API matches
on every activity and relationship):

| | b4ubuild 07 / 2k-03 (.mpp) | construction-build .mpp | construction-build .xml |
|---|---|---|---|
| Activities / milestones / relationships | 55 / 14 / 70 | 36 / 4 / 49 | 36 / 4 / 49 |
| WBS nodes / calendars | 8 / 61 | 18 / 13 | 18 / 1 |
| `has_baseline`, variance | false, 409 | true, 200 | true, 200 |
| Data date | null (no status date) | 2026-12-01 17:00 | 2026-12-01 17:00 |
| Total float / critical | calculated by MPXJ | calculated by MPXJ | read from the file |

- b4ubuild 2k-03 → 07 (same programme, two MPP versions): compare finds no change at all.
- construction-build variance (both files): one change, activity 43 "Lift manufacture and
  delivery", duration 320 → 344 h (+3 working days), finish 2026-12-04 → 12-09 (+5 calendar
  days); project finish unchanged.
- construction-build .mpp → .xml: all 36 activities match by Unique ID, and dates, durations,
  progress, actual dates, baselines, critical flags and relationships are equal. Compare shows
  4 changed activities, all `recalculated`: total float differs on 4 completed tasks (5, 6, 12,
  44: 0 h in the MPP, 24 / 24 / 80 / 344 h in the XML). The MPP's late dates for them equal their
  actual dates; the XML stores slack as if they weren't done. Notes say that
  `remaining_duration` isn't compared (the XML has no `RemainingDuration`, nor early/late dates
  or actual duration) and that the MPP's 12 unused resource calendars are left out.

## Storage

There is no database.

- `storage/imports/<id>/`: `source.<ext>` (the upload), `meta.json` (summary) and
  `data.json` (everything extracted).
- `storage/projects/<id>.json`: one file per project with its versions. Written to a temporary
  file and renamed, so a crash never leaves half a file. Writes are serialised within one
  process; running several server processes on the same storage folder is not supported.

## Layout

```
app/
  main.py        FastAPI app and endpoints
  extractor.py   MPXJ -> Pydantic models (all extraction rules live here)
  compare.py     compare two imports, variance against the baseline
  dashboard.py   dashboard summaries (status, headline, KPIs) built on compare and variance
  projects.py    projects and versions (JSON files), suggestions
  schemas.py     response models
  storage.py     import storage
  jvm.py         JVM start-up for MPXJ
  config.py      settings
scripts/inspect_file.py   command-line dump of a schedule file
tests/                     pytest suite (xer_raw.py reads raw XER, xer_edit.py writes edited XER,
                           msp_raw.py reads MS Project files with MPXJ directly)
```

## Known limits

- Only the first project in a multi-project file is imported (a warning says so).
  `_select_project` in `extractor.py` would attach a baseline project if MPXJ returned it as
  a separate project. That path has still not run on a real file: for P6 XML, MPXJ attaches
  the baseline itself.
- P6 `.xer` and `.xml` and MS Project `.mpp` / `.xml` are tested with real files. The MS
  Project samples have no task calendars, constraints that matter, or relationships to
  summary tasks, so those cases are untested.
- MS Project: two versions of a programme only match if the Unique IDs are kept, i.e. the
  same file is edited and saved. A schedule rebuilt in a new file, or tasks cut and pasted, get
  new Unique IDs and show as removed + added.
- MS Project: baselines 1–10 are not extracted (only a warning). Summary-task dates and
  resource assignment details are not returned. A task's own WBS code is only available as
  `outline_number`, which differs from it when the file uses a custom WBS code mask
  (`wbs_code` is the parent's).
- Compare can't tell "not stored" from "empty" for a field present on only some activities
  of the other file (e.g. actual dates); those are compared, so a file that drops actual dates
  would show them going to `null`.
- A resource calendar counts as used only when an activity's own calendar is set to it; MS
  Project's scheduling on a resource's calendar through an assignment isn't considered.
- The identical-file check compares the stored upload bytes only: the same programme saved
  again (new save time) or in another format is not "identical".
- WBS nodes don't carry dates: P6 doesn't store them, and MPXJ's roll-ups are calculated.
- P6 XML: the baseline project's copy of the project calendar appears in `/calendars`
  (compare merges it), and the WBS tree has no project-root node.
- **Constraints are not extracted** (P6 `cstr_type` / `cstr_date`, MS Project constraint type / date). An activity whose only
  change is a constraint shows as `recalculated`.
- **Variance can't show activities deleted since the baseline**: baseline values are only
  carried on activities that still exist. Baseline float, critical flags, progress and
  relationships are not available either, so variance compares dates and duration only, and
  a relationship change since the baseline shows as `recalculated`.
- `difference_calendar_days` compares dates only; a change within the same day shows as 0.
- Dashboard: if the file has a baseline it is always the reference, even when the previous
  version gives a different picture (`vs_previous` is still returned). A baseline without any
  baseline finish gives `not_assessed`; there is no fall-back to the previous version.
- Dashboard: each request recalculates the comparisons it needs (one compare per pair of
  consecutive versions for `versions`). Fine for a few versions of a few hundred activities;
  not measured on large programmes.
- The Cleopatra files have no progress (both data dates are 2010-06-20); progress handling is
  tested with hand-edited files only.

## Open notes

- Cleopatra: A1050 got 14 working days longer and had 1 day (8 h) of total float, so simple
  arithmetic suggests a 13-working-day project slip. The scheduled finish moved 14 calendar days
  = 12 working days (two Fridays off), which matches the 96 h of float the old critical path
  (A1040, A1041) now has. The extracted data doesn't show why it is one day less; checking the
  driving path in P6 would explain it. Not investigated.
