# Handoff: frontend of the Sarawak Water schedule prototype

You are working in `c:\sarawakwater\sarawak-water-web\frontend`, the **frontend** of a prototype
Project Management System for Sarawak Water. You know nothing about it yet; this message is your
starting context. Tasks will come later, one at a time.

## 1. Project

The system imports contractor schedules (Primavera P6 `.xer` / `.xml`, MS Project `.mpp` / `.xml`),
shows them as a Gantt chart, compares versions and summarises them on a dashboard.
- **Backend** (`..\p6-extract`, FastAPI + MPXJ, port **8000**): parses files, stores JSON, and
  calculates everything (changes, slips, variance, status, sentences).
- **Frontend** (this folder, React + Vite, dev server on port **5173**): displays what the backend
  returns. It is read-only and calculates nothing of its own (see the exceptions in section 9).

## 2. Stack (from package.json and node_modules)

- React 19.3.1, react-dom 19.3.1, TypeScript 6.0.3, Vite 8.4.2, `@vitejs/plugin-react` 6.
- Tailwind CSS 4.3.5 via `@tailwindcss/vite` (no tailwind config file; classes only).
- `@svar-ui/react-gantt` 2.8.5: the free MIT build of SVAR Gantt.
- ESLint 10 (flat config: js recommended, typescript-eslint recommended, react-hooks, react-refresh/vite).
- Node 24.14.1, npm 11.11.0. No router, no state library, no test framework, no HTTP library.
- The folder is not a git repository.

## 3. Run, build, lint (VS Code bash terminal, Windows)

```bash
cd /c/sarawakwater/sarawak-water-web/frontend
npm run build      # tsc -b && vite build -> dist/
npm run lint       # eslint .
npm run dev        # vite on 5173 (strictPort) - this is the USER's server; do not start or stop it
```
- `.env` holds `VITE_API_URL=http://localhost:8000` (read in `src/api/client.ts`, typed in `src/env.d.ts`).
- `vite.config.ts` sets `server: { port: 5173, strictPort: true }`, because the backend's CORS
  default only allows `http://localhost:5173`.
- Backend (for reference; run from `..\p6-extract`):
  `./.venv/Scripts/python.exe -m uvicorn app.main:app --port 8000`.
  Settings come from environment variables: `SCHEDULE_STORAGE_DIR`, `SCHEDULE_CORS_ORIGINS`,
  `SCHEDULE_MAX_UPLOAD_MB`, `SCHEDULE_DELAYED_AFTER_DAYS` (0), `SCHEDULE_CRITICAL_AFTER_DAYS` (30).
- There are no frontend unit tests. "Done" means build and lint pass, plus browser checks (section 7).

## 4. File map (src/)

- `main.tsx`: mounts `<App/>` in StrictMode.
- `App.tsx`: the shell. Holds the section state (`dashboard` | `schedule`, default dashboard), the
  schedule sub-tab, the dashboard selection, the place-import dialog and the `sections` list given to Sidebar.
- `components/Sidebar.tsx`: generic left nav built from a `SidebarItem {id,label,icon,render}` list.
  Below `lg` (1024 px) it shows icons only (56 px, otherwise 224 px).
- `components/icons.tsx`: the sidebar icons.
- `pages/DashboardPage.tsx`: portfolio cards plus one project's dashboard (version select,
  404 → latest-version notice, Retry when the server is down, empty state).
- `components/DashboardParts.tsx`: the dashboard's cards, status pill, tiles, finish chart (SVG),
  attention list, milestones, progress bar and version history.
- `pages/SchedulePage.tsx`: Schedule section. Sub-tabs Gantt / Changes / Baseline variance (variance
  only when the import has a baseline, otherwise it falls back to the Gantt), picker and header.
- `pages/GanttPage.tsx`: Gantt toolbar, chart and activity panel, plus compare ghost bars.
- `components/ScheduleGantt.tsx`: the SVAR wrapper (columns, Day/Week/Month zoom, bar template,
  tooltip, ghost bars).
- `components/GanttToolbar.tsx`: zoom buttons, "Critical only", search, shown counts.
- `pages/ChangesPage.tsx`: version-to-version changes (headline, filters, ChangeTable, CompareParts).
- `pages/VariancePage.tsx`: current schedule against the baseline stored in the file.
- `components/ChangeTable.tsx`: the change and variance table and `WhyBadge` (input vs recalculated wording).
- `components/CompareParts.tsx`: unmatched activities, relationship, WBS and calendar diffs.
- `components/ActivityPanel.tsx`: the right-hand details panel for one activity.
- `components/PlaceImportDialog.tsx`: after an upload, suggests projects. The user creates a project,
  adds the import as a version, or keeps it standalone.
- `components/SchedulePicker.tsx`, `components/ProjectHeader.tsx`: the import picker with upload, and
  the header for the selected import.
- `lib/useWorkspace.ts`: shared Schedule state (imports, projects, the selected import with its
  activities/WBS/relationships/calendars, compare state, lookups including `ids`).
- `lib/toGantt.ts`: maps WBS, activities and relationships to SVAR tasks and links (`act-<id>`,
  `wbs-<id>`), applies filters and search.
- `lib/displayId.ts`: how IDs are shown (P6 "Activity ID", or the MS Project row number as "ID").
- `lib/changes.ts`: reads and formats the backend's change data (labels, headline sentences).
- `lib/format.ts`: dates, numbers and durations. `DASH = '–'` for null. Dates are never timezone-converted.
- `lib/dashboardText.ts`: dashboard wording and status colour maps.
- `api/client.ts`: every backend call (fetch, plus XHR for upload progress) and `ApiError`.
- `types/api.ts`: hand-written API types.

## 5. Contract with the backend

The frontend calls these endpoints (all in `src/api/client.ts`):
- `POST /api/import` (multipart, field `file`), `GET /api/imports`, `GET /api/imports/{id}`
- `GET /api/imports/{id}/activities | wbs | relationships | calendars | variance | project-suggestions`
- `GET /api/compare?from=&to=`, `GET /api/projects`, `GET /api/projects/{id}`, `POST /api/projects`,
  `POST /api/projects/{id}/versions`, `GET /api/projects/{id}/versions/{n}/compare`
- `GET /api/dashboard`, `GET /api/projects/{id}/dashboard?version=N` (no `version` = latest)

Errors come back as `{"detail": "..."}` (a string, or a list of validation errors for 422).
`client.ts` turns them into `ApiError(status, message)`; status 0 means unreachable.
`src/types/api.ts` is **kept in sync with the backend by hand** from `..\p6-extract\app\schemas.py`
(read-only for you) and `..\p6-extract\README.md`. There is no code generation. Use no `any`.
The frontend's own `README.md` is the stock Vite template; the real documentation is the backend README.

## 6. Rules that must stay true

- Display only. Never recompute a status, slip, count, percentage or sentence the backend gives.
- Read-only. The contractor owns the programme, so there is no editing of schedule dates.
- Never invent values. Null means "can't tell": show "–", never 0.
- No timezone conversion. API dates (`"2010-06-27T08:00:00"`) are split into parts and shown as given.
- The matching key is `activity_id` (P6: the Activity ID; MS Project: the Unique ID). When
  `project.activity_id_source === 'unique_id'`, show `task_id` (row number) under the header "ID",
  with "UID x" as the fallback; matching still uses `activity_id`.
- Placing an upload in a project is by suggestion only. The user confirms; nothing merges silently.
- Plain React state and fetch, no router. **Ask before adding any dependency.**
- SVAR free build only: `markers` and `progressLine` are paid-only, so there is no data-date line.
  Ghost bars use SVAR's semi-internal `getState()._scales` and `cellWidth`.
- Lint rule `react-refresh/only-export-components`: component files export only components (and
  types). Put helpers in `src/lib`.
- Never edit anything under `..\p6-extract`.

## 7. How to test safely

Never use `..\p6-extract\storage` (the user's real data) or the user's servers on 8000 and 5173.
1. Make a new temp folder in your own scratchpad, for example `<scratchpad>/x-test-storage`.
2. Throwaway backend on **8010** (run in the background from `..\p6-extract`):
   `SCHEDULE_STORAGE_DIR="C:/…/x-test-storage" SCHEDULE_CORS_ORIGINS=http://localhost:5174 ./.venv/Scripts/python.exe -m uvicorn app.main:app --port 8010`
3. Throwaway Vite on **5174** (run in the background from this folder):
   `VITE_API_URL=http://localhost:8010 npx vite --port 5174 --strictPort --bypass-lock`
   `--bypass-lock` is needed because the user's Vite already runs from this folder.
4. Browser checks: drive headless Edge
   (`C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe --headless=new --remote-debugging-port=<p> --user-data-dir=<temp>`)
   through the Chrome DevTools Protocol, using Node 24's built-in `WebSocket`. No Puppeteer or
   Playwright is installed. To upload, call `DOM.setFileInputFiles` on `[data-testid=schedule-file]`.
   Read values through `data-testid` attributes (`grep -rn data-testid src`). Earlier helper scripts
   (`cdp.mjs`, `gantt-check.mjs`) lived in another session's scratchpad and may be gone; write your own.
5. Afterwards: stop only the processes you started (check each command line first), print the
   exact temp path, then delete only that folder.

Reference numbers (sample files in `..\p6-extract\sample-files`):
- **Gantt, Cleopatra v1** (`cleopatra elmohandesen.xer`): 92 activities, 3 milestones, 107 links,
  87 critical. The A1030 bar is 93 px wide at Day zoom. "Critical only" shows 87. Searching "A1030" shows 1.
- **Changes, Cleopatra v1 → v2** (`cleopatra v2.xer`): project finish +14 calendar days. 89 changed
  (1 edited, A1050; 88 recalculated), 85 delayed. Became critical: A1050, A1070. No longer
  critical: A1040, A1041.
- **Dashboard, Cleopatra v2**: Delayed, finish +14, 85 later, 1 edited.
- **construction-build** `.mpp` then `.xml`: 36 activities, 4 milestones, 49 relationships,
  13 critical, real baseline, data date 2026-12-01.
  - Variance: activity 43 is +3 working days and +5 calendar days against the baseline; the project
    finish is unchanged.
  - Dashboard: On track; progress 11 complete, 2 in progress, 19 not started, 47.2%.
- **b4ubuild_sample_07.mpp**: row numbers differ from Unique IDs (row 2 = UID 287), which makes it
  a good test of the "ID" display.
- Layout: the sidebar is 224 px at 1024 px width and above, 56 px below it. The page itself never
  scrolls, and the Gantt fills to the bottom.

## 8. Gotchas we hit

- The app opens on the Dashboard. Click `[data-testid=nav-schedule]` before any Gantt check.
- A new upload opens the place dialog (`[data-testid=place-dialog]`). Choose "Keep as standalone
  import", or place it, before checking the Gantt.
- SVAR prefixes DOM `data-id` with ":". Select rows and bars with `[data-id=":act-<id>"]`.
- SVAR only draws visible rows, so counts in a short window come out low. Use a tall window (1800×4600).
- Changing any prop on `<Gantt>` re-initialises its store. Keep props memoised and stable.
- SVG `<g>` elements have no `innerText`; use `textContent`.
- `npx vite` can leave a child `node` process holding the port after you stop it. Check with
  `Get-NetTCPConnection -LocalPort 5174 -State Listen` and
  `Get-CimInstance Win32_Process -Filter "ProcessId=<pid>"` (CommandLine), then stop only yours.
- The backend's CORS default is 5173 only, so a 5174 frontend needs `SCHEDULE_CORS_ORIGINS`.
- Python output with non-ASCII text fails on cp1252; set `PYTHONIOENCODING=utf-8`.
- Exporting a helper from a `.tsx` component file fails lint (react-refresh); move it to `src/lib`.

## 9. Known limits and unverified points

- Exceptions to "display only" that already exist:
  - The Gantt "Variance (d)" column and the panel's "Finish variance" compute `finish − baseline_finish`
    in calendar days in the browser (`daysBetween` in `lib/format.ts`).
  - Durations and float are converted from hours to days with the calendar's hours per day (`hoursToDays`).
  - Do not add more; ask if a task touches them.
- No data-date line (SVAR markers are paid-only). Ghost bars rely on `_scales`, which may break on
  an SVAR upgrade.
- No automated frontend tests are committed. Reference numbers come from browser runs.
- Dashboard thresholds (0 and 30 days) are backend placeholders, not agreed business rules.
- `dist/` is a build output and is gitignored.

## 10. Do not touch

- `..\p6-extract\storage` (real data) and anything else under `..\p6-extract`.
- `.env` (no permanent change; use `VITE_API_URL` on the command line for test servers).
- The user's servers on ports **8000** and **5173**: never start, stop or restart them.

## 11. How we work

- Prompts are written elsewhere and pasted to you. Report back in exactly the format the prompt asks for.
- Ask before adding a dependency. Make no destructive change without approval.
- Print the exact path before deleting anything, and delete only temp folders you created.
- Stop only processes you started, after checking their command line.
- Never invent or estimate test results. Report what actually ran, with its output; say what was
  skipped or failed.
- After code changes, run `npm run build` and `npm run lint` and report the result.

## 12. First step

Read `..\p6-extract\README.md`, `src/types/api.ts`, `src/api/client.ts`, `src/App.tsx` and the other
files in the map. Then reply with five short lines: what you understood, what you could not
verify, and what you would check first. Do not change anything until a task arrives.
