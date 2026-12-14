# Gantt Chart Page (React Vite frontend)

Build the Gantt chart page of a project management web app. It shows a contractor's schedule imported from Primavera P6 / MS Project through an existing backend API.

## Context

- This folder is a React + Vite app (TypeScript) with Tailwind already set up.
- The project is fresh. Add a simple layout with two tabs: Dashboard (empty for now) and Gantt.
- The backend is already built and running at `http://localhost:8000` (FastAPI). Do not change it. Swagger: `http://localhost:8000/docs`, OpenAPI JSON: `http://localhost:8000/openapi.json`. Read the OpenAPI JSON first to get the exact field names.
- Put the API base URL in `.env` as `VITE_API_URL=http://localhost:8000`.
- Test file: `C:\p6-extract\sample-files\cleopatra elmohandesen.xer` (the name has a space).

## Gantt library

Use **SVAR React Gantt** (`@svar-ui/react-gantt`), the free MIT version only. Do not use any PRO feature (baselines, critical path, auto-scheduling, MS Project import/export). Before using any prop or API, check it exists in the installed package version (docs or the package's type definitions). Don't guess.

## API used

- `POST /api/import`: upload a file (multipart, field `file`). Returns the import id, project info, summary and warnings.
- `GET /api/imports`: list of previous imports.
- `GET /api/imports/{id}`: project info, summary, warnings
- `GET /api/imports/{id}/activities`, `/wbs`, `/relationships`, `/calendars`

## What the page does

1. **Pick a schedule:** an upload button (.xer, .xml, .mpp) and a dropdown of previous imports. Show upload progress and the backend's error message if the upload fails (415, 413, 422, etc.).
2. **Header:** project name, data date, planned start, finish, and summary counts (activities, milestones, relationships, critical activities). Show the backend's `warnings` in a small notice.
3. **Gantt chart:**
   - WBS nodes are summary rows (nested as in `/wbs`), with activities under their `wbs_id`. WBS nodes have no dates of their own, so let the summary rows span their children.
   - Activities are bars from `start` to `finish`. Milestones show as milestones.
   - Dependencies come from `/relationships`: FS, SS, FF and SF mapped to SVAR's link types. Show the lag in the tooltip or details panel. Negative lags are real, so keep them.
   - Critical activities (`critical: true`) are drawn in red with CSS or a custom template. Other bars use a normal colour.
   - Grid columns: Activity ID, Name, Start, Finish, Duration (days), Total Float (days). Convert hours to days with the calendar's `hours_per_day` (the project default calendar). If `hours_per_day` is null, show hours.
   - Clicking an activity opens a side panel with all its fields: all date types, durations, float, % complete, status, calendar, predecessors and successors.
4. **Baseline:** only if `summary.has_baseline` is true, show baseline start/finish columns and a variance (finish − baseline finish, in days). Otherwise hide them completely. The sample file has no baseline, but the code must still handle one.
5. **Controls:** zoom (day / week / month), expand/collapse all, "critical only" filter, and search by activity ID or name.
6. **Read-only for now:** no editing, dragging or saving back to the backend.

## Rules

- **Types:** write TypeScript types for the API responses by hand in `src/types/api.ts`, matching the OpenAPI schemas exactly (nullable fields as `| null`). No codegen dependency, and no `any`.
- **IDs:** WBS ids and activity ids come from different tables and could clash. Prefix them in the Gantt (e.g. `wbs-11135`, `act-87771`).
- **Dates:** dates from the API have no timezone (`2010-06-27T08:00:00`). Display them exactly as given, with no timezone shift. Don't add `Z` or convert to UTC.
- **Missing values:** show `null` as "–", never 0.
- Keep it simple: plain React state and `fetch`. No Redux, React Query, router library or UI kit unless clearly needed. Ask before adding other dependencies.

## Steps

1. Look at the existing project and the OpenAPI JSON. Tell me your plan (components, how API data maps to SVAR tasks and links) and **stop for my approval**.
2. Build it.
3. Run `npm run build` and fix any type errors. Then test with the Cleopatra file in the browser. Check that the page shows 92 activities (3 milestones), 18 WBS nodes, 107 links and 87 critical activities, and that it has no console errors. Report what you checked and anything that doesn't display correctly.