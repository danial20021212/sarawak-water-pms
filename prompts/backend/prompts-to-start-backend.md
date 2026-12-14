# Schedule Import Backend

Act as a senior backend developer. Build a simple, working backend that imports contractor work programmes and extracts the schedule data so a React web app can later show it as a Gantt chart.

**Test file:** `sample-files/cleopatra elmohandesen.xer` (Primavera P6 export; the file name has a space, so quote the path).

## Context

This is for a Project Management System with these requirements:
- Import contractor programmes from Microsoft Project (.mpp, .xml) and Primavera P6 (.xer, .xml): activities, durations, dependencies, baseline and critical path
- Gantt chart and timeline visualisation
- Milestone dependency management
- Delay identification and variance reporting
- Change tracking and version history

Right now we only build the **import and extraction backend**. Focus on .xer first, but use a reader that also handles the other formats.

## Stack

- Python, FastAPI, Uvicorn, Pydantic, Pytest
- MPXJ (`mpxj` PyPI package) with JPype1, using `UniversalProjectReader`
- Use a project-local virtual environment. Don't install anything system-wide. If Java is missing, stop and tell me.

## What to extract

Per project:
- Project info: name, ID, data date, planned start, finish
- WBS hierarchy
- Activities and milestones: ID, name, WBS, type, status
- Dates: planned/early start and finish, late start and finish, actual start and finish, baseline start and finish
- Durations: original, remaining, actual
- Percent complete
- Dependencies: predecessor, successor, type (FS/SS/FF/SF), lag (keep negative lags negative)
- Total float, free float, critical flag
- Calendars: name, working days, hours per day, holidays

## Rules

- Never invent values. Missing stays `null`, not 0.
- Keep dates as they are in the file (no timezone conversion).
- Only fill baseline fields if the file contains a real baseline. If MPXJ fills a value itself (not from the file), don't present it as file data.
- Keep the original IDs from the file (e.g. Activity ID).

## API

```text
GET  /api/health
POST /api/import                       # upload a file, returns import id + summary
GET  /api/imports
GET  /api/imports/{id}                 # project info + summary counts
GET  /api/imports/{id}/activities
GET  /api/imports/{id}/wbs             # nested tree
GET  /api/imports/{id}/relationships
GET  /api/imports/{id}/calendars
```

- Store uploads and parsed JSON in a local `storage/` folder (no database yet).
- Swagger UI at http://localhost:8000/docs.
- Clear error messages for unsupported or broken files. Reasonable file size limit.
- Allow CORS from `http://localhost:5173` (future React app).

## Steps

1. Check Python and Java, set up the venv, and install the packages.
2. Write a short test script that reads the cleopatra file with MPXJ and prints the counts (activities, milestones, WBS, relationships by type, calendars) and a few sample activities. **Stop and show me the result before continuing.**
3. Build the FastAPI backend and endpoints.
4. Write Pytest tests that upload the cleopatra file and check counts and a few activities and relationships against the values in the file.
5. Write a short README: how to install, run and test.

## Working rules

- Create real files in this workspace (use it as the project root), run the code and tests, and fix errors.
- Don't report anything as working unless you ran it.
- Keep it simple. No frontend, database, auth or Docker yet.
- At the end, tell me which data was found in the cleopatra file and which wasn't (e.g. baseline, progress, resources).

Start with step 1.