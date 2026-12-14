# Schedule Backend: test new files, then add version comparison

## Context (this is a new session; the backend already exists)

The folder `C:\p6-extract` is a working FastAPI backend that imports Primavera P6 / MS Project files with MPXJ (Python `mpxj` + JPype) and returns activities, WBS, relationships and calendars as JSON. A React Gantt page already uses it. **Do not rewrite it.** First read `README.md`, `app/*.py` and `tests/` so you know what is there.

It is for a project management system with these requirements:
- Import and update of the contractor's programme from MS Project (.mpp, .xml) and Primavera P6 (.xer, .xml): activities, durations, dependencies, baseline, critical path
- **Delay identification and variance reporting**
- **Change tracking and version history**

The two bold requirements are what we build now. They come down to one feature: comparing two versions of the same programme.

Existing rules that stay in force:
- Never invent values. Missing stays `null`, not 0.
- Dates have no timezone and are exactly as in the file.
- Baseline fields are only filled if the file has a real baseline.
- Keep the file's own IDs. Durations, lags and floats are in hours.
- The venv is local, nothing is installed system-wide, and don't delete anything without asking me.

Known from earlier work:
- The baseline-linking code (`_select_project` in `extractor.py`) was never run on a real file.
- P6 XML files don't store float or the critical flag, so MPXJ calculates them (free float came out wrong in an earlier test).
- P6 Professional XER files can't contain a baseline, but XML files can.

## Test files (in `sample-files/`)

If they are not there, stop and tell me. Quote paths because of the spaces.
1. `cleopatra elmohandesen.xer`: the original programme (v1), no baseline.
2. `cleopatra v2.xer`: the revised programme, no baseline.
3. `cleopatra v2 baseline.xml`: the same revised programme as P6 XML, with the original as its baseline.

The only change made between v1 and v2 is **A1050 "Form work for columns"**: original duration 6 days (48 h) → 20 days (160 h), so +14 days, then rescheduled in P6. I verified the baseline in P6 itself: baseline duration 6 days, revised 20 days.

## Part A: test the existing backend with the new files (no new features)

Upload all three through the API and report, per file:
- file type, `has_baseline`, summary counts, warnings
- A1050: start, finish, original duration, total float, critical, and baseline start/finish/duration if present
- the project finish date
- for the XER files, check the values against the raw file with the existing `tests/xer_raw.py` reader. For the XML, check A1050 and the baseline against the raw XML.

Expected: the XML has `has_baseline: true` and A1050 baseline duration 48 h; the two XER files have `has_baseline: false`. If the baseline isn't detected in the XML, find out how MPXJ represents it in this file (print the projects and their baseline links) and fix `extractor.py`. Add a test for it. Don't change anything that already works.

**Stop and show me the Part A results before continuing.**

## Part B: version comparison and variance

1. **Compare two imports.** `GET /api/compare?from={importId}&to={importId}`. Match activities by `activity_id`. Return:
   - **Summary:** project finish date from → to and the shift in days, counts of added, removed and changed activities, activities that became critical or stopped being critical, and the number of delayed activities (finish later than before).
   - **Per activity, only if changed:** start, finish, original and remaining duration, total float, critical, percent complete, status, actual dates. Each with the from value, the to value and the difference. Dates in calendar days, durations and float in hours. If either side is `null`, the difference is `null`.
   - **Added and removed activities.**
   - **Relationships:** added, removed, and changed type or lag. Match them by predecessor and successor activity ID plus type.
2. **Variance against the file's own baseline.** `GET /api/imports/{id}/variance`. Use the same comparison logic with the baseline fields as the "from" side. If the import has no baseline, return a clear message, not empty data.
3. **Projects and versions.** The user decides which imports belong together; never merge silently.
   - A project has an ordered list of versions, and each version points to an import.
   - After an upload, suggest matching existing projects. Use the file's project ID, and the percentage of activity IDs shared with each project's latest version. Show the percentage.
   - Endpoints to create a project from an import, to add an import to a project as the next version, to list projects and their versions, and to compare a version with the previous one.
   - Keep the existing `/api/import` and `/api/imports/*` endpoints working as they are.

## Tests

- Compare `cleopatra elmohandesen.xer` → `cleopatra v2.xer`. The expected result: A1050's original duration goes 48 → 160 h (+112 h, which is +14 days), and its finish moves later. List every other activity that changed and explain why it changed, such as successors moving. Check the values against the raw XER files.
- Variance for `cleopatra v2 baseline.xml`: A1050 shows +112 h (+14 days) against its baseline.
- Cross-check: for A1050, the compare result and the variance result must agree on the duration change.
- Also test: comparing a file with itself (no changes), a missing import (404), and the added/removed activity logic with a small hand-made XER or XML.

## Steps

1. Read the existing project, then do Part A. **Stop and show me the results.**
2. Give me a short plan for Part B: endpoint shapes, response models, how projects and versions are stored, and how the match suggestion works. **Stop for my approval.**
3. Build item 1 (compare) and item 2 (variance) with tests. Show me the results for the Cleopatra files.
4. Build item 3 (projects and versions) with tests.
5. Update the README.

## Working rules

- Run the code and tests, and fix errors. Don't report anything as working unless you ran it.
- Keep it simple: no database, auth, Docker or frontend changes.
- At the end, tell me what the comparison found for the Cleopatra files, and anything the data can't show.