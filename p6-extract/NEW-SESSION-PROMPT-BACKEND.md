# Handoff: backend of the Sarawak Water schedule prototype

You are working in the **backend**: `c:\sarawakwater\sarawak-water-web\p6-extract` (FastAPI + MPXJ), on Windows, in the VS Code bash terminal (Git Bash). Tasks will come later in separate messages.

## 1. Project

This is a prototype Project Management System for Sarawak Water. It imports contractor schedules (Primavera P6 `.xer` / `.xml`, MS Project `.mpp` / `.xml`), shows them, compares versions and summarises them on a dashboard.

- **The backend (yours)** parses files with MPXJ, stores imports as JSON files, groups imports into projects and versions, compares versions, compares a version with its own baseline, and builds the dashboard summaries. It runs on port 8000.
- **The frontend** is a separate project in a separate session: `c:\sarawakwater\sarawak-water-web\frontend` (React + Vite + TypeScript, dev server on port 5173). It only displays what the backend returns. Do not edit it.

## 2. Stack and versions (checked 2026-12-14)

- Python 3.11.8 in a local venv at `.venv` (`include-system-site-packages = false`).
- Java 21.0.8, `JAVA_HOME=C:\Program Files\Java\jdk-21`. JPype starts the JVM inside the Python process.
- Packages pinned in `requirements.txt`:
  - mpxj 16.12.0, JPype1 1.8.1
  - fastapi 0.167.0 (starlette 1.10.0), uvicorn[standard] 0.56.0, pydantic 2.14.4, python-multipart 0.0.34
  - pytest 9.2.0, httpx 0.29.0
- No database, no auth, no Docker. Storage is JSON files on disk.
- There is no linter or formatter config and no build step.

## 3. Run, test, inspect (from `p6-extract`)

```bash
# tests (all; pytest.ini sets testpaths=tests and -p no:faulthandler)
./.venv/Scripts/python.exe -m pytest -q
./.venv/Scripts/python.exe -m pytest -q tests/test_dashboard.py      # one file

# dump any schedule file to the console (read-only)
./.venv/Scripts/python.exe scripts/inspect_file.py "sample-files/cleopatra elmohandesen.xer"

# the server (this is how the USER runs it on port 8000; do not start it on 8000 yourself)
./.venv/Scripts/python.exe -m uvicorn app.main:app --port 8000
```

- Always call `./.venv/Scripts/python.exe -m ...`. The `.venv/Scripts/*.exe` launchers point to an old path (`C:\p6-extract`) and fail.
- Swagger UI is at `http://localhost:<port>/docs`; the health check is `GET /api/health`.
- Environment variables (`app/config.py`):
  - `SCHEDULE_STORAGE_DIR`: default `./storage`. Read once, at import time.
  - `SCHEDULE_MAX_UPLOAD_MB`: default `50`.
  - `SCHEDULE_CORS_ORIGINS`: default `http://localhost:5173`, comma-separated.
  - `SCHEDULE_DELAYED_AFTER_DAYS`: default `0`.
  - `SCHEDULE_CRITICAL_AFTER_DAYS`: default `30`.
  - The two thresholds are placeholders. They must be whole numbers ≥ 0 with critical ≥ delayed, otherwise start-up fails with a message naming the variable.
- Test status: **199 tests collected on 2026-12-14; the last full run (2026-12-13) gave 199 passed.** Run it yourself before you rely on that.

## 4. File map

- `app/main.py`: FastAPI app, every endpoint, CORS, and the lifespan (checks the thresholds, then starts the JVM).
- `app/extractor.py`: MPXJ → Pydantic models. All extraction rules live here: baseline detection, critical, float, MS Project IDs, calendars.
- `app/compare.py`: `compare()` (two imports) and `variance()` (one import against its own baseline). Also matching, `change_source`, notes, and `finish_changes()` / `baseline_finish_changes()`.
- `app/dashboard.py`:
  - `project_dashboard()` and `portfolio()`: status, headline templates, KPIs, progress, needs_attention, milestones, version history.
  - Calls `compare()` / `variance()`, never re-implements them.
  - `get_today()` is a FastAPI dependency.
- `app/projects.py`: projects and versions (one JSON file per project, atomic write), suggestions, and `version_warnings()`.
- `app/storage.py`: import storage under `STORAGE_DIR/imports/<id>/` (`source.<ext>`, `meta.json`, `data.json`).
- `app/schemas.py`: every request and response model (the API contract).
- `app/config.py`: settings and `status_thresholds()` / `ConfigError`.
- `app/jvm.py`: starts the JVM once per process.
- `scripts/inspect_file.py`: command-line dump of a schedule file.
- `tests/conftest.py`: sets a temporary `SCHEDULE_STORAGE_DIR` before importing the app, starts the JVM on the main thread, shares session fixtures and removes the temp folder at the end.
- `tests/xer_raw.py`, `tests/msp_raw.py`: independent readers of the raw files, used to check the API against them.
- `tests/xer_edit.py`: writes hand-edited XER copies during the run.
- `tests/test_*.py`: test_api, test_baseline_files, test_compare, test_compare_rules, test_projects, test_msproject, test_dashboard.
- `sample-files/`: the 7 sample schedules. Tests depend on them; do not modify them.
- `README.md`: the full description of the rules, responses and known limits. Read it first.

## 5. The contract with the frontend

| Method | Path | Main fields |
|---|---|---|
| GET | `/api/health` | status, java_version, mpxj_version |
| POST | `/api/import` (multipart field `file`) → 201 | id, project info, summary counts, warnings |
| GET | `/api/imports`, `/api/imports/{id}` | same import detail |
| GET | `/api/imports/{id}/activities` \| `/wbs` \| `/relationships` \| `/calendars` | schedule data |
| GET | `/api/compare?from=&to=` | from_import, to_import, summary, changed/added/removed/unmatched_activities, relationships, calendars, wbs, notes |
| GET | `/api/imports/{id}/variance` | the same shape against the file's own baseline; 409 if there is no baseline |
| GET | `/api/imports/{id}/project-suggestions` | candidate projects, best first |
| POST | `/api/projects` `{import_id, name?, label?}` → 201 | project with versions |
| GET | `/api/projects`, `/api/projects/{id}` | projects |
| POST | `/api/projects/{id}/versions` `{import_id, label?}` → 201 | version plus warnings |
| GET | `/api/projects/{id}/versions/{n}/compare` | same as `/api/compare`, with n-1 → n |
| GET | `/api/projects/{id}/dashboard?version=n` | see below |
| GET | `/api/dashboard` | one item per project (latest version) |

Dashboard fields:
- as_of_date, project, version
- schedule_status (`on_track` / `delayed` / `critical` / `not_assessed`), status_reason, reference, slip_days, thresholds, headline
- vs_previous, vs_baseline, kpis
- progress (buckets, overall_percent, method)
- needs_attention, upcoming_milestones, milestones_total, milestones_complete
- versions, warnings, notes

Errors are `{"detail": "..."}` with these statuses: 400, 404, 409, 413, 415, 422 (the table is in the README).

For every other field, read `README.md` and `app/schemas.py`. The frontend keeps `frontend/src/types/api.ts` in sync with the backend **by hand**. If a task changes a response shape, list the exact change in your report so the frontend can be updated. Never change an existing response unless the task asks for it.

## 6. Rules that must stay true

- The frontend only displays what the backend returns. Every status, slip, count, percentage and sentence is computed here.
- The contractor owns the programme, so the app is read-only for schedule dates. There is no endpoint that edits activities.
- Never invent values. Null means "can't tell" and is never 0. Counts that need a reference are null without one.
- Schedule dates are naive (no timezone) and exactly as in the file. Only server timestamps (`uploaded_at`, `added_at`, `created_at`) are UTC.
- Durations, lags and floats are in hours (`*_hours`). Negative lags stay negative. Keep the file's own IDs.
- The matching key is `activity_id`:
  - P6: the Activity ID.
  - MS Project: the task's Unique ID. `task_id` (the row number) is returned for display only, and is null for P6.
  - Not used for matching: the XER `task_id` column and the numeric `proj_id`, which change between exports.
- Baseline fields are filled only if the file has a real baseline:
  - P6: MPXJ copies planned dates into the baseline fields when there is no baseline project. Those copies are dropped.
  - MS Project: baseline 0 counts only if a task has a baseline start or finish.
- A new upload is matched to a project by suggestion only. The user confirms; nothing is merged or added silently. Imports are never deleted or replaced.
- Compare:
  - `change_source` is `input` (a planner-entered field or incoming relationship changed) or `recalculated`.
  - A field that is null on every activity in one file and has values in the other is not compared; a note says so.
  - Unused resource calendars are ignored.
- Dashboard:
  - The reference is the baseline in this version's file if there is one, otherwise the previous version, otherwise none (`not_assessed`).
  - `slip_days` = compare/variance `summary.project_finish.difference_calendar_days`.
  - on_track if slip ≤ delayed threshold, critical if slip > critical threshold, otherwise delayed.
  - The dashboard must call compare/variance, never duplicate them.
  - Headlines are fixed templates. No AI.

## 7. How to test safely

- **Never use `p6-extract\storage`.** It is the user's real data. Tests already use a temp folder (`schedule-tests-*` in `%LOCALAPPDATA%\Temp`), removed at session end.
- For a live check, use a throwaway folder and another port (8768 was used before):

```bash
D=$(./.venv/Scripts/python.exe -c "import tempfile; print(tempfile.mkdtemp(prefix='schedule-live-'))"); echo "$D"
SCHEDULE_STORAGE_DIR="$D" ./.venv/Scripts/python.exe -m uvicorn app.main:app --port 8768   # run in background
curl -s -F "file=@sample-files/cleopatra elmohandesen.xer" http://localhost:8768/api/import
curl -s -X POST -H "Content-Type: application/json" -d '{"import_id":"<id>"}' http://localhost:8768/api/projects
curl -s -X POST -H "Content-Type: application/json" -d '{"import_id":"<id2>"}' http://localhost:8768/api/projects/<pid>/versions
curl -s http://localhost:8768/api/projects/<pid>/dashboard
```

- To stop the server:
  - Find the PID with `netstat -ano | grep :8768`.
  - Check that its command line is your uvicorn on 8768.
  - Stop only that process.
- Print the temp folder's exact path before deleting it.
- To test "today", override the dependency: `app.dependency_overrides[dashboard.get_today] = lambda: date(...)`.
- There is no browser check on this side; the frontend session does those.

**Reference numbers** (files in `sample-files`; all asserted in the tests):
- Cleopatra v1 (`cleopatra elmohandesen.xer`):
  - 92 activities (milestones included), 3 milestones, 107 relationships, 87 critical.
- Cleopatra v1 → v2 (`cleopatra v2.xer`):
  - Project finish 2011-03-22 → 2011-04-05 (+14 calendar days).
  - 89 changed: 1 input (A1050: 48 → 160 h, finish +16 days), 88 recalculated. 85 delayed.
  - Became critical A1050 and A1070; no longer critical A1040 and A1041.
  - Dashboard v2: `delayed`, slip 14, 85 later, 1 edited.
  - needs_attention: A1050 (+16) first, then 4 activities at +21.
  - Progress: 89 not started, 0.0 %.
- Cleopatra v2 `.xer` has no baseline (variance 409); `cleopatra v2 baseline.xml` has v1 as its baseline.
- construction-build `.mpp` → `.xml`:
  - 36 activities, 4 milestones, 49 relationships, 13 critical.
  - Real baseline; data date 2026-12-01 17:00.
  - Against the baseline: activity 43 duration 320 → 344 h (+3 working days), finish +5 calendar days. Project finish unchanged (2027-02-25).
  - Dashboard: `on_track`, slip 0, 1 delayed, 1 edited.
  - Headline: "The finish date is unchanged at 2027-02-25 compared with the baseline. 1 activity now finishes later than before and 1 was edited by the planner."
  - Progress: 11 complete, 2 in progress, 19 not started, 47.2 % (exactly 47.15, rounded half up).
  - Milestones: 4, 2 complete.
  - `.mpp` → `.xml` compare: 4 changed, all recalculated (total float on tasks 5, 6, 12, 44).
- b4ubuild 07 / 2k-03 `.mpp`: 55 activities, 14 milestones, 70 relationships, no baseline. 2k-03 → 07 compare finds no change.

## 8. Gotchas we hit

- The `.venv/Scripts/*.exe` launchers fail (the venv was moved from `C:\p6-extract`). Use `python.exe -m pytest` / `-m uvicorn`.
- The JVM can start only once per process. Starting it in a TestClient background thread makes the process hang on exit, so `conftest.py` starts it on the main thread.
- The JVM raises access violations internally. `pytest.ini` disables faulthandler, otherwise they print as fatal errors.
- "Log4j API could not find a logging provider" appears when MPXJ runs. It is harmless.
- `SCHEDULE_STORAGE_DIR` is read when `app.config` is imported. Set it before importing the app in any script.
- When editing a not-started XER task's dates in tests, MPXJ reads `restart_date` / `reend_date`. Set early/restart/reend/target together, as `tests/test_dashboard.py` does.
- Python `round(47.15, 1)` gives 47.1. Progress uses `Fraction(str(x))` and `Decimal` ROUND_HALF_UP.
- Invalid threshold values stop the server at start-up ("Application startup failed", exit code 3).
- `construction-build.xml` has no `RemainingDuration`, so that field is not compared (a note says so). Its float differs from the `.mpp` on 4 completed tasks; that is a file difference, not an edit.

## 9. Known limits and unverified points

- Only the first project in a multi-project file is imported. The separate-baseline-project path in `extractor._select_project` has never run on a real file.
- Constraints are not extracted. A constraint-only change shows as `recalculated`.
- Variance compares dates and original duration only, and can't show activities deleted since the baseline.
- MS Project versions match only if Unique IDs survive (the same file edited). Baselines 1–10 are not extracted. Task calendars, constraints and links to summary tasks are untested.
- Dashboard:
  - A baseline always wins as the reference, even when the previous version tells a different story.
  - Each request recalculates every comparison; performance on large programmes is not measured.
- The Cleopatra files have no progress; progress is tested with hand-edited files only.
- Open note, not to act on unless asked: Cleopatra A1050 suggests a 13-working-day slip, but the finish moved 12 working days (14 calendar days). Not investigated.

## 10. Do not touch

- `p6-extract\storage` (the real data).
- Any `.env` file (the frontend's `.env` holds `VITE_API_URL`).
- `sample-files/` and the `frontend` folder.
- The user's own servers on ports 8000 and 5173. Do not start, stop or restart them.
- No system-wide installs; the venv stays local.

## 11. How we work

- Prompts are written elsewhere and pasted to you. Do what the prompt asks, and report back in the format it asks for.
- Ask before adding a dependency, and before any destructive change.
- Before deleting anything, print the exact path. Only delete temp folders you created.
- Stop only processes you started, after checking their command line.
- Run the code and the tests before reporting. Never invent or estimate test results. Say exactly what you ran and what you did not.
- Keep it simple: no database, auth, Docker or frontend changes unless a task asks.

## 12. First reply

Read `README.md` and the files in the map above, then reply with five short lines:
- what you understood
- what you could not verify
- what you would check first

Do not change anything until the task arrives.
