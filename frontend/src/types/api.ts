// Types for the schedule API (FastAPI backend, see http://localhost:8000/openapi.json).
// Written by hand to match the OpenAPI schemas. Nullable fields are `| null`.
// Date-time fields are strings without timezone, e.g. "2010-06-27T08:00:00".

export interface ProjectInfo {
  /** Internal project ID from the file (P6 proj_id). */
  unique_id?: number | null;
  /** Project ID / short name as shown in the scheduling tool. */
  project_id?: string | null;
  name?: string | null;
  /** Format MPXJ detected, e.g. XER, PMXML, MPP, MSPDI. */
  file_type?: string | null;
  /** Application that wrote the file, e.g. Primavera, Microsoft Project. */
  file_application?: string | null;
  /** Data date / status date. */
  data_date?: string | null;
  planned_start?: string | null;
  /** Scheduled finish date of the project. */
  finish?: string | null;
  must_finish_by?: string | null;
  default_calendar_id?: number | null;
  /** ID of the baseline project the file links to, if any. */
  baseline_project_id?: number | null;
  /** How the activity 'critical' flag was obtained. */
  critical_rule: string;
  /**
   * MS Project files only: 'unique_id' when activity_id holds the task's Unique ID (the file has
   * no P6 activity IDs), else 'activity_id'. Null for P6 files.
   */
  activity_id_source?: 'unique_id' | 'activity_id' | null;
  /** MS Project files only: whether total float was read from the file or calculated by MPXJ. */
  total_float_source?: string | null;
}

export interface Summary {
  /** Activities, milestones included (WBS nodes excluded). */
  activities: number;
  milestones: number;
  wbs_nodes: number;
  relationships: number;
  /** Counts for FS, SS, FF and SF. */
  relationships_by_type: Record<string, number>;
  calendars: number;
  critical_activities: number;
  activities_by_status: Record<string, number>;
  resources: number;
  resource_assignments: number;
  /** True only if the file contains a real baseline. */
  has_baseline: boolean;
  has_actual_dates: boolean;
  /** Any actual date or percent complete above 0. */
  has_progress: boolean;
}

export interface ImportDetail {
  id: string;
  filename: string;
  /** Upload time (UTC). */
  uploaded_at: string;
  file_size_bytes: number;
  project: ProjectInfo;
  summary: Summary;
  /** Notes about missing or ignored data. */
  warnings?: string[];
}

export interface Activity {
  /** Internal ID from the file (P6 task_id, MS Project UID). */
  unique_id?: number | null;
  /**
   * Used to match activities between versions. P6: the Activity ID. MS Project: the task's
   * Unique ID, unless the file carries P6 activity IDs.
   */
  activity_id?: string | null;
  /** MS Project only: the task's ID (row number). Changes when rows move. Null for P6 files. */
  task_id?: number | null;
  /** MS Project only: the task's own outline number, e.g. '2.1'. Null for P6 files. */
  outline_number?: string | null;
  name?: string | null;
  /** unique_id of the parent WBS node. */
  wbs_id?: number | null;
  wbs_code?: string | null;
  /** Activity type, e.g. TASK_DEPENDENT, START_MILESTONE (null if the format has none). */
  type?: string | null;
  is_milestone: boolean;
  /** NOT_STARTED, IN_PROGRESS or COMPLETED (null if the format has none). */
  status?: string | null;
  calendar_id?: number | null;
  /** Current start (what a Gantt bar should use). */
  start?: string | null;
  /** Current finish (what a Gantt bar should use). */
  finish?: string | null;
  planned_start?: string | null;
  planned_finish?: string | null;
  early_start?: string | null;
  early_finish?: string | null;
  late_start?: string | null;
  late_finish?: string | null;
  actual_start?: string | null;
  actual_finish?: string | null;
  /** Null unless the file contains a real baseline. */
  baseline_start?: string | null;
  /** Null unless the file contains a real baseline. */
  baseline_finish?: string | null;
  /** P6 original (planned) duration; MS Project duration. */
  original_duration_hours?: number | null;
  remaining_duration_hours?: number | null;
  actual_duration_hours?: number | null;
  /** Null unless the file contains a real baseline. */
  baseline_duration_hours?: number | null;
  /** Activity % complete (follows the activity's percent complete type). */
  percent_complete?: number | null;
  percent_complete_type?: string | null;
  physical_percent_complete?: number | null;
  total_float_hours?: number | null;
  free_float_hours?: number | null;
  /** Calculated by MPXJ from total float; see project.critical_rule. */
  critical: boolean;
}

export interface WbsNode {
  /** Internal ID from the file (P6 wbs_id). */
  unique_id?: number | null;
  /** Full WBS code path. */
  code?: string | null;
  /** This node's own code segment. */
  short_code?: string | null;
  name?: string | null;
  parent_id?: number | null;
  /** Activities directly under this node. */
  activity_count: number;
  children?: WbsNode[];
}

export type RelationshipType = 'FS' | 'SS' | 'FF' | 'SF';

export interface Relationship {
  /** Internal ID from the file (P6 task_pred_id). */
  unique_id?: number | null;
  /** unique_id of the predecessor activity. */
  predecessor_id?: number | null;
  predecessor_activity_id?: string | null;
  /** unique_id of the successor activity. */
  successor_id?: number | null;
  successor_activity_id?: string | null;
  /** FS, SS, FF or SF. (The schema types it as a plain string.) */
  type: string;
  /** Lag in its original unit; negative lags stay negative. */
  lag?: number | null;
  /** Unit of 'lag', e.g. HOURS, DAYS, PERCENT. */
  lag_unit?: string | null;
  /** Lag in hours (null for percent lags). */
  lag_hours?: number | null;
}

export interface TimeRange {
  /** HH:MM */
  start: string;
  /** HH:MM */
  end: string;
}

export interface WorkingDay {
  /** MONDAY ... SUNDAY */
  day: string;
  working: boolean;
  hours: TimeRange[];
  total_hours: number;
}

export interface CalendarException {
  from_date: string;
  to_date: string;
  name?: string | null;
  /** False = holiday / non-working; True = extra working time. */
  working: boolean;
  hours?: TimeRange[];
  /** Calendar the exception is defined on. */
  calendar_id?: number | null;
  calendar_name?: string | null;
}

export interface NonWorkingDate {
  date: string;
  /** Calendar the holiday comes from. */
  calendar_id?: number | null;
  calendar_name?: string | null;
  inherited: boolean;
}

export interface Calendar {
  unique_id?: number | null;
  name?: string | null;
  /** GLOBAL, PROJECT or RESOURCE. */
  type?: string | null;
  is_project_default: boolean;
  /** Calendar this one inherits from. */
  base_calendar_id?: number | null;
  base_calendar_name?: string | null;
  /** Calculated from the working hours. Null if working days have different hours. */
  hours_per_day?: number | null;
  /** Effective weekly pattern, inherited days resolved. */
  working_week: WorkingDay[];
  /** Exceptions defined on this calendar. */
  holidays: CalendarException[];
  /** Exceptions defined on base calendars. */
  inherited_holidays: CalendarException[];
  /** Every non-working exception date, own and inherited, one entry per day. */
  non_working_dates: NonWorkingDate[];
}

export interface ValidationError {
  loc: (string | number)[];
  msg: string;
  type: string;
  input?: unknown;
  ctx?: Record<string, unknown>;
}

export interface HTTPValidationError {
  detail?: ValidationError[];
}

// ---------------------------------------------------------------- projects and versions

export interface ProjectVersion {
  /** 1, 2, 3 ... in the order the versions were added. */
  number: number
  import_id: string
  filename: string
  /** Project ID stored in that import's file. */
  p6_project_id?: string | null
  data_date?: string | null
  label?: string | null
  /** When the version was added (UTC). */
  added_at: string
}

export interface Project {
  id: string
  name?: string | null
  /** Project ID from the file of version 1. */
  p6_project_id?: string | null
  /** UTC. */
  created_at: string
  versions: ProjectVersion[]
}

export interface CreateProjectRequest {
  /** Becomes version 1. */
  import_id: string
  /** Defaults to the project name in the file. */
  name?: string | null
  /** Optional label for version 1, e.g. 'Original programme'. */
  label?: string | null
}

export interface AddVersionRequest {
  import_id: string
  label?: string | null
}

export interface VersionAdded {
  project: Project
  version: ProjectVersion
  /** Things to check; the version was added anyway. */
  warnings?: string[]
}

export interface ProjectSuggestion {
  /** id of the project in this system. */
  project_id: string
  project_name?: string | null
  p6_project_id?: string | null
  latest_version: number
  latest_import_id: string
  /** The import's P6 project ID equals the project's. */
  project_id_match: boolean
  /**
   * activity_id_and_name when either side has no project ID (MS Project): an activity counts as
   * shared only if its activity_id and its name are the same.
   */
  matched_on: 'activity_id' | 'activity_id_and_name'
  /** Activity IDs in both / activity IDs in either, x 100, against the latest version. */
  shared_activity_ids_percent: number
  shared_activity_ids: number
  only_in_import: number
  only_in_project: number
  /** Source file byte-identical (SHA-256) to the latest version's. Null if a stored file is missing. */
  identical_to_latest: boolean | null
}

export interface ProjectSuggestions {
  import_id: string
  p6_project_id?: string | null
  /** id of the project that already contains this import. */
  already_in_project?: string | null
  /** Best match first. Nothing is added automatically. */
  suggestions: ProjectSuggestion[]
  note: string
}

// ---------------------------------------------------------------- comparison
// Field changes are a union discriminated by `kind`. The schema marks `kind` as optional
// (it has a default), but the backend always sends it, so it is required here.

export interface DateChange {
  kind: 'date'
  from?: string | null
  to?: string | null
  /** to.date - from.date in calendar days. Null if either side is null. */
  difference_calendar_days?: number | null
}

export interface HoursChange {
  kind: 'hours'
  from_hours?: number | null
  to_hours?: number | null
  /** Working hours. Null if either side is null. */
  difference_hours?: number | null
  /** difference_hours / hours_per_working_day. Null if that is unknown. */
  difference_working_days?: number | null
  /** From the activity's calendar; null if unknown or different on the two sides. */
  hours_per_working_day?: number | null
}

export interface PercentChange {
  kind: 'percent'
  from?: number | null
  to?: number | null
  /** Percentage points. Null if either side is null. */
  difference_points?: number | null
}

export interface ValueChange {
  kind: 'value'
  from?: boolean | string | null
  to?: boolean | string | null
}

export type FieldChange = DateChange | HoursChange | PercentChange | ValueChange

export interface ActivityChange {
  activity_id: string
  /** MS Project only: the task's row number on the 'to' side (not used for matching). Null for P6. */
  task_id?: number | null
  /** Name on the 'to' side. */
  name?: string | null
  /** input: the planner changed something on this activity. recalculated: only scheduler results changed. */
  change_source: 'input' | 'recalculated'
  input_fields_changed?: string[]
  /** Predecessors (direct or further back, in the 'to' network) that were edited or added. */
  upstream_input_changes?: string[]
  /** Only fields that changed. */
  changes: Record<string, FieldChange>
}

export interface ActivityRef {
  activity_id?: string | null
  /** MS Project only: the task's row number (not used for matching). Null for P6 files. */
  task_id?: number | null
  unique_id?: number | null
  name?: string | null
  wbs_code?: string | null
  start?: string | null
  finish?: string | null
  original_duration_hours?: number | null
  critical?: boolean | null
}

export interface UnmatchedActivity extends ActivityRef {
  side: 'from' | 'to'
  reason: string
}

export interface RelationshipRef {
  predecessor_activity_id?: string | null
  successor_activity_id?: string | null
  type: string
  lag?: number | null
  lag_unit?: string | null
  lag_hours?: number | null
}

export interface RelationshipChange {
  predecessor_activity_id: string
  successor_activity_id: string
  from: RelationshipRef
  to: RelationshipRef
  type_changed: boolean
  lag_changed: boolean
  lag_difference_hours?: number | null
}

export interface RelationshipAmbiguous {
  predecessor_activity_id: string
  successor_activity_id: string
  from: RelationshipRef[]
  to: RelationshipRef[]
  reason: string
}

export interface RelationshipDiff {
  added?: RelationshipRef[]
  removed?: RelationshipRef[]
  modified?: RelationshipChange[]
  ambiguous?: RelationshipAmbiguous[]
}

export interface CalendarRef {
  name?: string | null
  hours_per_day?: number | null
}

export interface CalendarChange {
  name: string
  /** Set only if the hours per working day changed. */
  hours_per_day?: HoursChange | null
  working_week_changed: boolean
  non_working_dates_added?: string[]
  non_working_dates_removed?: string[]
  working_exceptions_changed: boolean
}

export interface CalendarDiff {
  added?: CalendarRef[]
  removed?: CalendarRef[]
  changed?: CalendarChange[]
  /** Names used by more than one calendar with different content. */
  ambiguous?: string[]
}

export interface WbsRef {
  code: string
  name?: string | null
}

export interface WbsRename {
  code: string
  name: ValueChange
}

export interface WbsDiff {
  added?: WbsRef[]
  removed?: WbsRef[]
  renamed?: WbsRename[]
}

export interface ImportRef {
  id: string
  filename: string
  file_type?: string | null
  project_id?: string | null
  project_name?: string | null
  data_date?: string | null
  has_baseline: boolean
}

export interface CompareSummary {
  project_finish: DateChange
  data_date: DateChange
  activities_added: number
  activities_removed: number
  activities_changed: number
  /** Changed activities with change_source 'input'. */
  activities_input_changed: number
  /** Changed activities with change_source 'recalculated'. */
  activities_recalculated_only: number
  input_changed_activity_ids: string[]
  /** Matched activities whose finish is later than before. */
  activities_delayed: number
  /** Activities left out because their activity_id is duplicated or missing. */
  activities_unmatched: number
  became_critical: string[]
  no_longer_critical: string[]
  relationships_added: number
  relationships_removed: number
  relationships_modified: number
  relationships_ambiguous: number
}

export interface CompareResult {
  from_import: ImportRef
  to_import: ImportRef
  summary: CompareSummary
  changed_activities: ActivityChange[]
  added_activities: ActivityRef[]
  removed_activities: ActivityRef[]
  unmatched_activities: UnmatchedActivity[]
  relationships: RelationshipDiff
  calendars: CalendarDiff
  wbs: WbsDiff
  notes: string[]
}

export interface VarianceSummary {
  /** 'from' is the latest activity baseline finish; 'to' is the project's scheduled finish. */
  project_finish: DateChange
  activities_compared: number
  activities_changed: number
  activities_input_changed: number
  activities_recalculated_only: number
  input_changed_activity_ids: string[]
  /** Activities whose finish is later than their baseline finish. */
  activities_delayed: number
  activities_not_in_baseline: number
  activities_unmatched: number
}

export interface VarianceResult {
  import: ImportRef
  baseline_source: string
  fields_compared: string[]
  summary: VarianceSummary
  changed_activities: ActivityChange[]
  not_in_baseline: ActivityRef[]
  unmatched_activities: UnmatchedActivity[]
  notes: string[]
}

// ---------------------------------------------------------------- dashboard
// GET /api/dashboard and GET /api/projects/{id}/dashboard. Every status, count and sentence is
// produced by the backend; null means "can't tell". Matches schemas.py (Dashboard*, PortfolioItem).
// `notes` has a default in the schema but is always sent, so it is required here.

export type ScheduleStatus = 'on_track' | 'delayed' | 'critical' | 'not_assessed'

export interface DashboardProjectRef {
  id: string
  name: string | null
}

export interface DashboardVersionInfo {
  number: number
  import_id: string
  /** Name of the uploaded file. */
  source_file: string
  /** Format MPXJ detected: XER, PMXML, MPP or MSPDI. */
  source_type: string | null
  data_date: string | null
  planned_start: string | null
  /** The project's scheduled finish in this version. */
  planned_finish: string | null
  /** Today (as_of_date) minus the data date, calendar days. Null without a data date. */
  data_age_days: number | null
}

export interface DashboardThresholds {
  delayed_after_days: number
  critical_after_days: number
}

export interface DashboardReference {
  /** The baseline in this version's file, else the previous version, else null. */
  type: 'baseline' | 'previous_version' | null
  /** Previous version's number; null for the baseline. */
  version: number | null
  finish: string | null
}

export interface DashboardComparison {
  version: number | null
  reference_finish: string | null
  current_finish: string | null
  slip_days: number | null
  changed_count: number
  delayed_count: number
  edited_count: number
  /** Null against the baseline. */
  became_critical_count: number | null
  no_longer_critical_count: number | null
}

export interface DashboardKpis {
  activity_count: number
  milestone_count: number
  critical_count: number
  /** Null without a reference. */
  delayed_count: number | null
  edited_count: number | null
  became_critical_count: number | null
  no_longer_critical_count: number | null
}

export interface DashboardProgressBuckets {
  /** Non-milestone activities at 100 %. */
  complete: number
  in_progress: number
  not_started: number
  /** No percent complete in the file. */
  unknown: number
}

export interface DashboardProgress {
  buckets: DashboardProgressBuckets
  /** Duration-weighted percent complete; see method. */
  overall_percent: number | null
  method: string
}

export interface DashboardAttention {
  activity_id: string
  /** MS Project row number; null for P6 files. */
  task_id: number | null
  name: string | null
  finish_slip_days: number | null
  /** Null against the baseline. */
  became_critical: boolean | null
  change_source: 'input' | 'recalculated'
  total_float_hours: number | null
}

export interface DashboardMilestone {
  activity_id: string | null
  task_id: number | null
  name: string | null
  finish: string | null
  percent_complete: number | null
  total_float_hours: number | null
  critical: boolean
  /** Against the reference, calendar days. Null without a reference or if the milestone isn't in it. */
  finish_change_days: number | null
  overdue: boolean | null
}

export interface DashboardVersionHistory {
  number: number
  import_id: string
  source_file: string
  label: string | null
  data_date: string | null
  project_finish: string | null
  added_at: string | null
  /** Against the version before it; null for version 1. */
  finish_change_days: number | null
  changed_count: number | null
  edited_count: number | null
}

export interface ProjectDashboard {
  /** 'Today' used for data_age_days (a date, "YYYY-MM-DD"). */
  as_of_date: string
  project: DashboardProjectRef
  version: DashboardVersionInfo
  schedule_status: ScheduleStatus
  status_reason: string
  reference: DashboardReference
  slip_days: number | null
  thresholds: DashboardThresholds
  headline: string
  /** Null for version 1. */
  vs_previous: DashboardComparison | null
  /** Null if the file has no real baseline. */
  vs_baseline: DashboardComparison | null
  kpis: DashboardKpis
  progress: DashboardProgress
  /** Sorted and limited by the backend. */
  needs_attention: DashboardAttention[]
  /** Sorted and limited by the backend. */
  upcoming_milestones: DashboardMilestone[]
  milestones_total: number
  milestones_complete: number
  versions: DashboardVersionHistory[]
  warnings: string[]
  notes: string[]
}

export interface PortfolioItem {
  project: DashboardProjectRef
  latest_version: number
  source_type: string | null
  data_date: string | null
  data_age_days: number | null
  planned_finish: string | null
  schedule_status: ScheduleStatus
  slip_days: number | null
  headline: string
  critical_count: number
  delayed_count: number | null
}
