# Frontend task: the Dashboard tab

You are working in the frontend at `c:\sarawakwater\sarawak-water-web\frontend` (React 19, Vite, TypeScript, Tailwind 4). The backend is a separate project and a separate session. It is finished for this task. You may read `c:\sarawakwater\sarawak-water-web\p6-extract\app\schemas.py` (read only) to confirm types. Do not edit anything under `p6-extract`.

Before writing code, read `src/App.tsx`, `src/pages/DashboardPage.tsx` (currently empty), `src/lib/useWorkspace.ts`, `src/lib/displayId.ts`, `src/types/api.ts` and two existing components (for styling and wording conventions). Tell me in a few lines which existing helpers you will reuse (date formatting, the ID display, tab switching, project and version selection).

## Goal

Fill the empty Dashboard tab with a plain-language summary a project manager (not a planner) understands in five seconds. A status banner and a headline sentence come first. Numbers and details come second.

## Rule that must not break

The frontend only displays what the backend returns. It never works out a status, a slip, a count, a percentage or a sentence. Allowed: formatting dates, adding a sign or a plural, mapping a value to a pixel position when drawing, and choosing a colour from `schedule_status`. A null is shown as "–", never as 0.

## Backend endpoints (already built)

- `GET /api/dashboard` returns a list with one summary per project (latest version).
- `GET /api/projects/{id}/dashboard?version=N` returns the full dashboard of one project. The default is the latest version, and an unknown project or version gives 404.

Add these to `src/types/api.ts` (it is kept in sync by hand):

```ts
export type ScheduleStatus = "on_track" | "delayed" | "critical" | "not_assessed";

export interface DashboardProjectRef { id: string; name: string | null }
export interface DashboardVersionInfo {
  number: number; import_id: string; source_file: string; source_type: string | null;
  data_date: string | null; planned_start: string | null; planned_finish: string | null;
  data_age_days: number | null;
}
export interface DashboardThresholds { delayed_after_days: number; critical_after_days: number }
export interface DashboardReference {
  type: "baseline" | "previous_version" | null; version: number | null; finish: string | null;
}
export interface DashboardComparison {
  version: number | null; reference_finish: string | null; current_finish: string | null;
  slip_days: number | null; changed_count: number; delayed_count: number; edited_count: number;
  became_critical_count: number | null; no_longer_critical_count: number | null;
}
export interface DashboardKpis {
  activity_count: number; milestone_count: number; critical_count: number;
  delayed_count: number | null; edited_count: number | null;
  became_critical_count: number | null; no_longer_critical_count: number | null;
}
export interface DashboardProgress {
  buckets: { complete: number; in_progress: number; not_started: number; unknown: number };
  overall_percent: number | null; method: string;
}
export interface DashboardAttention {
  activity_id: string; task_id: number | null; name: string | null;
  finish_slip_days: number | null; became_critical: boolean | null;
  change_source: "input" | "recalculated"; total_float_hours: number | null;
}
export interface DashboardMilestone {
  activity_id: string | null; task_id: number | null; name: string | null; finish: string | null;
  percent_complete: number | null; total_float_hours: number | null; critical: boolean;
  finish_change_days: number | null; overdue: boolean | null;
}
export interface DashboardVersionHistory {
  number: number; import_id: string; source_file: string; label: string | null;
  data_date: string | null; project_finish: string | null; added_at: string | null;
  finish_change_days: number | null; changed_count: number | null; edited_count: number | null;
}
export interface ProjectDashboard {
  as_of_date: string; project: DashboardProjectRef; version: DashboardVersionInfo;
  schedule_status: ScheduleStatus; status_reason: string; reference: DashboardReference;
  slip_days: number | null; thresholds: DashboardThresholds; headline: string;
  vs_previous: DashboardComparison | null; vs_baseline: DashboardComparison | null;
  kpis: DashboardKpis; progress: DashboardProgress;
  needs_attention: DashboardAttention[]; upcoming_milestones: DashboardMilestone[];
  milestones_total: number; milestones_complete: number;
  versions: DashboardVersionHistory[]; warnings: string[]; notes: string[];
}
export interface PortfolioItem {
  project: DashboardProjectRef; latest_version: number; source_type: string | null;
  data_date: string | null; data_age_days: number | null; planned_finish: string | null;
  schedule_status: ScheduleStatus; slip_days: number | null; headline: string;
  critical_count: number; delayed_count: number | null;
}
```

If `schemas.py` disagrees with any of these, follow `schemas.py` and tell me.

Facts about the data:
- The reference for the status is the baseline if the file has one, otherwise the previous version, otherwise none. `reference.type` says which. Wording that mentions the reference must follow it: "the baseline" or "version {reference.version}".
- For MS Project files `task_id` is the row number. Show it as the ID with the existing `displayId` helper, as the other tabs do.
- `needs_attention` is already sorted and limited by the backend, and so is `upcoming_milestones`.

## Layout

Use the same look as the other tabs: cards, the same fonts and spacing. Check the labels against the wording rules below.

1. **Project cards (portfolio).** A row of compact cards from `/api/dashboard`, one per project: name, a status pill, planned finish, "Data date {date} ({n} days ago)", critical count, activities finishing later, latest version. Click a card to select that project. Highlight the selected one. Default selection: the first project. One project still shows one card.
2. **Status banner** for the selected project. A coloured bar and pill with text (On track, Delayed, Critical, Not assessed; never colour alone), the `headline` as the largest text, and `status_reason` smaller and muted. A small note built from `thresholds`: "Delayed means the finish is more than {delayed_after_days} days later than {the reference}. Critical means more than {critical_after_days} days."
3. **Version line.** "Version {n} · {source_file} · data date {date} ({data_age_days} days ago)". A small "Version" select (from `versions`) that reloads the dashboard with `?version=`. The default is the latest.
4. **Key numbers** (tiles, each with one line of plain helper text):
   - Planned finish: `version.planned_finish`.
   - Finish compared with {reference}: from `slip_days`. Positive: "{n} days later". Zero: "No change". Negative: "{n} days earlier". Null: "–" with "Nothing to compare with yet".
   - Activities finishing later: `kpis.delayed_count`.
   - Edited by the planner: `kpis.edited_count`, helper "since {reference}".
   - Critical activities: `kpis.critical_count`, helper "No room to slip without moving the finish date".
   - Overall complete: `progress.overall_percent` with a "How is this calculated?" toggle showing `progress.method`.
5. **Finish date across versions.** A line chart in plain SVG (no chart library) using `versions[].project_finish`, with the version number on the x axis and the dates on the y axis. Label each point with its date. Between points show `finish_change_days` ("+14 days"). A project with one version shows one point and "Add another version to see how the finish date moves." Give the chart an accessible label.
6. **Needs attention.** Up to 5 rows: ID (via `displayId`), name, "+{finish_slip_days} days", and badges: "Edited" when `change_source` is "input", otherwise "Moved as a result"; "Became critical" when `became_critical` is true. Empty states: no reference gives "Nothing to compare with yet"; a reference with an empty list gives "No activity finishes later than before." Add a link "See all changes" that opens the Baseline variance tab when `reference.type` is "baseline", and the Changes tab when it is "previous_version". Use the existing tab and selection mechanism if it is cheap; otherwise just switch the tab and tell me.
7. **Upcoming milestones.** "{milestones_complete} of {milestones_total} milestones complete", then the list: name, finish date, "Overdue" badge when `overdue` is true, change text from `finish_change_days` ("+5 days", "No change", or "–"), and a "Critical" badge when `critical`. If the list is empty and all are complete: "All milestones are complete."
8. **Progress.** A stacked horizontal bar from `progress.buckets` (complete, in progress, not started, unknown) with counts in a legend. Bar widths are rendering only.
9. **Version history.** One row per version: "v{n} · {label or file name} · data date · finish {project_finish} · {finish_change_days} · {changed_count} changed, {edited_count} edited". Version 1 shows "first version".
10. **Warnings and notes.** `warnings` in an amber box, in the same style as the other tabs. `notes` in a collapsed "About these numbers" block.

## Wording

Write for a non-planner. No "float", "total float" or "recalculated" on this tab, except inside text that comes from the backend. Use "later", "earlier", "edited by the planner", "moved as a result". Singular and plural must be correct everywhere.

## States

- Loading: simple placeholder text. Error: a message and a Retry button, in the style of the other tabs. A backend that is not running should say so.
- No projects at all: "No projects yet. Upload a schedule on the Gantt tab and place it in a project." Imports that belong to no project do not appear on this tab.
- A 404 for a version: show the message and go back to the latest version.

## Rules

- Plain React state and fetch, as elsewhere. No new dependency. Ask first if you think you need one.
- Do not change `.env`. Do not touch the dev server on port 5173.
- Existing tabs must behave exactly as before.

## Checking your work

Use a throwaway backend, as in earlier rounds: temporary `SCHEDULE_STORAGE_DIR`, another port, and a second Vite port pointed at it with `VITE_API_URL`. Never use `p6-extract\storage`. Print the exact path of anything before you delete it, and only delete temp folders you created. Stop only the processes you started, after checking their command line.

Test in the browser against the throwaway backend, and for each case compare what the screen shows with the API JSON:

1. A Cleopatra project: `cleopatra elmohandesen.xer` as version 1, `cleopatra v2.xer` as version 2. Expect Delayed, "14 days later than version 1", 85 later, 1 edited, 87 critical, two chart points with "+14 days".
2. A construction-build project: the `.mpp` as version 1 and the `.xml` as version 2. Expect On track against the baseline, 47.2 % complete, the buckets 11 / 2 / 19, "2 of 4 milestones complete" with row-number IDs, and the activity 43 line under Needs attention.
3. A project with a single version: Not assessed, "Add another version" in the chart, empty Needs attention that says "Nothing to compare with yet".
4. Both projects in the cards, switching between them, and the version select showing version 1 of the Cleopatra project.
5. Empty storage: the "No projects yet" message.
6. The backend stopped: the error message and Retry.
7. Restart the throwaway backend with `SCHEDULE_DELAYED_AFTER_DAYS=15`. Cleopatra should now show On track and the threshold note should show 15. The frontend must not decide this itself.
8. Regression: the Gantt, Changes and Baseline variance tabs still show the same Cleopatra numbers (92 activities, 87 critical, the 14-day slip, 85 delayed).

Also check the console for errors, and run build and lint.

## When done, report

1. What you built, and which existing helpers you reused.
2. A table for cases 1 and 2: what the screen shows against the API values, field by field.
3. The result of each of the other cases.
4. How the "See all changes" link works, and anything you could not do.
5. Anything you were unsure about or chose to leave out.