"""Response models. Every value comes from the file; missing values are null.

Dates are naive (no timezone) and are exactly as stored in the file.
Durations, lags and floats are in hours.
"""
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field


class ProjectInfo(BaseModel):
    unique_id: int | None = Field(None, description="Internal project ID from the file (P6 proj_id).")
    project_id: str | None = Field(None, description="Project ID / short name as shown in the scheduling tool.")
    name: str | None = None
    file_type: str | None = Field(None, description="Format MPXJ detected, e.g. XER, PMXML, MPP, MSPDI.")
    file_application: str | None = Field(None, description="Application that wrote the file, e.g. Primavera, Microsoft Project.")
    data_date: datetime | None = Field(None, description="Data date / status date.")
    planned_start: datetime | None = None
    finish: datetime | None = Field(None, description="Scheduled finish date of the project.")
    must_finish_by: datetime | None = None
    default_calendar_id: int | None = None
    baseline_project_id: int | None = Field(None, description="ID of the baseline project the file links to, if any.")
    critical_rule: str = Field(..., description="How the activity 'critical' flag was obtained.")
    activity_id_source: str | None = Field(
        None, description="MS Project files only: 'unique_id' when activity_id holds the task's Unique ID "
                          "(the file has no P6 activity IDs), else 'activity_id'. Null for P6 files.")
    total_float_source: str | None = Field(
        None, description="MS Project files only: whether total float was read from the file or calculated "
                          "by MPXJ. Null for P6 files.")


class Summary(BaseModel):
    activities: int = Field(..., description="Activities, milestones included (WBS nodes excluded).")
    milestones: int
    wbs_nodes: int
    relationships: int
    relationships_by_type: dict[str, int] = Field(..., description="Counts for FS, SS, FF and SF.")
    calendars: int
    critical_activities: int
    activities_by_status: dict[str, int]
    resources: int
    resource_assignments: int
    has_baseline: bool = Field(..., description="True only if the file contains a real baseline.")
    has_actual_dates: bool
    has_progress: bool = Field(..., description="Any actual date or percent complete above 0.")


class ImportDetail(BaseModel):
    id: str
    filename: str
    uploaded_at: datetime = Field(..., description="Upload time (UTC).")
    file_size_bytes: int
    project: ProjectInfo
    summary: Summary
    warnings: list[str] = Field(default_factory=list, description="Notes about missing or ignored data.")


class Activity(BaseModel):
    unique_id: int | None = Field(None, description="Internal ID from the file (P6 task_id, MS Project UID).")
    activity_id: str | None = Field(
        None, description="Used to match activities between versions. P6: the Activity ID. MS Project: the "
                          "task's Unique ID (MS Project has no activity ID), unless the file carries P6 activity IDs.")
    task_id: int | None = Field(
        None, description="MS Project only: the task's ID (row number). Changes when rows are inserted, deleted "
                          "or moved. Null for P6 files.")
    outline_number: str | None = Field(
        None, description="MS Project only: the task's own outline number, e.g. '2.1'. Null for P6 files.")
    name: str | None = None
    wbs_id: int | None = Field(None, description="unique_id of the parent WBS node.")
    wbs_code: str | None = None
    type: str | None = Field(None, description="Activity type, e.g. TASK_DEPENDENT, START_MILESTONE (null if the format has none).")
    is_milestone: bool
    status: str | None = Field(None, description="NOT_STARTED, IN_PROGRESS or COMPLETED (null if the format has none).")
    calendar_id: int | None = None

    start: datetime | None = Field(None, description="Current start (what a Gantt bar should use).")
    finish: datetime | None = Field(None, description="Current finish (what a Gantt bar should use).")
    planned_start: datetime | None = None
    planned_finish: datetime | None = None
    early_start: datetime | None = None
    early_finish: datetime | None = None
    late_start: datetime | None = None
    late_finish: datetime | None = None
    actual_start: datetime | None = None
    actual_finish: datetime | None = None
    baseline_start: datetime | None = Field(None, description="Null unless the file contains a real baseline.")
    baseline_finish: datetime | None = Field(None, description="Null unless the file contains a real baseline.")

    original_duration_hours: float | None = Field(None, description="P6 original (planned) duration; MS Project duration.")
    remaining_duration_hours: float | None = None
    actual_duration_hours: float | None = None
    baseline_duration_hours: float | None = Field(None, description="Null unless the file contains a real baseline.")

    percent_complete: float | None = Field(None, description="Activity % complete (follows the activity's percent complete type).")
    percent_complete_type: str | None = None
    physical_percent_complete: float | None = None

    total_float_hours: float | None = None
    free_float_hours: float | None = None
    critical: bool = Field(..., description="Calculated by MPXJ from total float; see project.critical_rule.")


class WbsNode(BaseModel):
    unique_id: int | None = Field(None, description="Internal ID from the file (P6 wbs_id).")
    code: str | None = Field(None, description="Full WBS code path.")
    short_code: str | None = Field(None, description="This node's own code segment.")
    name: str | None = None
    parent_id: int | None = None
    activity_count: int = Field(..., description="Activities directly under this node.")
    children: list["WbsNode"] = Field(default_factory=list)


class Relationship(BaseModel):
    unique_id: int | None = Field(None, description="Internal ID from the file (P6 task_pred_id).")
    predecessor_id: int | None = Field(None, description="unique_id of the predecessor activity.")
    predecessor_activity_id: str | None = None
    successor_id: int | None = Field(None, description="unique_id of the successor activity.")
    successor_activity_id: str | None = None
    type: str = Field(..., description="FS, SS, FF or SF.")
    lag: float | None = Field(None, description="Lag in its original unit; negative lags stay negative.")
    lag_unit: str | None = Field(None, description="Unit of 'lag', e.g. HOURS, DAYS, PERCENT.")
    lag_hours: float | None = Field(None, description="Lag in hours (null for percent lags).")


class TimeRange(BaseModel):
    start: str = Field(..., description="HH:MM")
    end: str = Field(..., description="HH:MM")


class WorkingDay(BaseModel):
    day: str = Field(..., description="MONDAY ... SUNDAY")
    working: bool
    hours: list[TimeRange]
    total_hours: float


class CalendarException(BaseModel):
    from_date: date
    to_date: date
    name: str | None = None
    working: bool = Field(..., description="False = holiday / non-working; True = extra working time.")
    hours: list[TimeRange] = Field(default_factory=list)
    calendar_id: int | None = Field(None, description="Calendar the exception is defined on.")
    calendar_name: str | None = None


class NonWorkingDate(BaseModel):
    date: date
    calendar_id: int | None = Field(None, description="Calendar the holiday comes from.")
    calendar_name: str | None = None
    inherited: bool


class Calendar(BaseModel):
    unique_id: int | None = None
    name: str | None = None
    type: str | None = Field(None, description="GLOBAL, PROJECT or RESOURCE.")
    is_project_default: bool
    base_calendar_id: int | None = Field(None, description="Calendar this one inherits from.")
    base_calendar_name: str | None = None
    hours_per_day: float | None = Field(
        None,
        description="Calculated from the working hours. Null if working days have different hours.",
    )
    working_week: list[WorkingDay] = Field(..., description="Effective weekly pattern, inherited days resolved.")
    holidays: list[CalendarException] = Field(..., description="Exceptions defined on this calendar.")
    inherited_holidays: list[CalendarException] = Field(..., description="Exceptions defined on base calendars.")
    non_working_dates: list[NonWorkingDate] = Field(
        ...,
        description="Every non-working exception date, own and inherited, one entry per day. "
        "An own exception overrides an inherited one on the same date. Weekly days off are in working_week.",
    )


class ParsedSchedule(BaseModel):
    project: ProjectInfo
    summary: Summary
    warnings: list[str]
    activities: list[Activity]
    wbs: list[WbsNode]
    relationships: list[Relationship]
    calendars: list[Calendar]


# ---------------------------------------------------------------- comparison and variance
# "from" is a Python keyword, so those fields are named from_ and serialised as "from".

class _FromTo(BaseModel):
    model_config = ConfigDict(validate_by_name=True, validate_by_alias=True, serialize_by_alias=True)


class DateChange(_FromTo):
    kind: Literal["date"] = "date"
    from_: datetime | None = Field(None, alias="from")
    to: datetime | None = None
    difference_calendar_days: int | None = Field(
        None, description="to.date - from.date in calendar days. Null if either side is null.")


class HoursChange(BaseModel):
    kind: Literal["hours"] = "hours"
    from_hours: float | None = None
    to_hours: float | None = None
    difference_hours: float | None = Field(None, description="Working hours. Null if either side is null.")
    difference_working_days: float | None = Field(
        None, description="difference_hours / hours_per_working_day. Null if that is unknown.")
    hours_per_working_day: float | None = Field(
        None, description="From the activity's calendar; null if unknown or different on the two sides.")


class PercentChange(_FromTo):
    kind: Literal["percent"] = "percent"
    from_: float | None = Field(None, alias="from")
    to: float | None = None
    difference_points: float | None = Field(None, description="Percentage points. Null if either side is null.")


class ValueChange(_FromTo):
    kind: Literal["value"] = "value"
    from_: bool | str | None = Field(None, alias="from")
    to: bool | str | None = None


FieldChange = Annotated[DateChange | HoursChange | PercentChange | ValueChange, Field(discriminator="kind")]


class ImportRef(BaseModel):
    id: str
    filename: str
    file_type: str | None = None
    project_id: str | None = None
    project_name: str | None = None
    data_date: datetime | None = None
    has_baseline: bool


class ActivityRef(BaseModel):
    activity_id: str | None = None
    task_id: int | None = Field(
        None, description="MS Project only: the task's row number (not used for matching). Null for P6 files.")
    unique_id: int | None = None
    name: str | None = None
    wbs_code: str | None = None
    start: datetime | None = None
    finish: datetime | None = None
    original_duration_hours: float | None = None
    critical: bool | None = None


class UnmatchedActivity(ActivityRef):
    side: Literal["from", "to"]
    reason: str


class ActivityChange(BaseModel):
    activity_id: str
    task_id: int | None = Field(
        None, description="MS Project only: the task's row number on the 'to' side (not used for matching). Null for P6 files.")
    name: str | None = Field(None, description="Name on the 'to' side.")
    change_source: Literal["input", "recalculated"] = Field(
        ..., description="input: something the planner enters changed on this activity (duration, "
        "progress, calendar, name, WBS, incoming relationships). recalculated: only scheduler results "
        "changed (dates, float, critical).")
    input_fields_changed: list[str] = Field(default_factory=list)
    upstream_input_changes: list[str] = Field(
        default_factory=list,
        description="Predecessors (direct or further back, in the 'to' network) that were edited or added.")
    changes: dict[str, FieldChange] = Field(..., description="Only fields that changed.")


class RelationshipRef(BaseModel):
    predecessor_activity_id: str | None = None
    successor_activity_id: str | None = None
    type: str
    lag: float | None = None
    lag_unit: str | None = None
    lag_hours: float | None = None


class RelationshipChange(_FromTo):
    predecessor_activity_id: str
    successor_activity_id: str
    from_: RelationshipRef = Field(..., alias="from")
    to: RelationshipRef
    type_changed: bool
    lag_changed: bool
    lag_difference_hours: float | None = None


class RelationshipAmbiguous(_FromTo):
    predecessor_activity_id: str
    successor_activity_id: str
    from_: list[RelationshipRef] = Field(..., alias="from")
    to: list[RelationshipRef]
    reason: str


class RelationshipDiff(BaseModel):
    added: list[RelationshipRef] = Field(default_factory=list)
    removed: list[RelationshipRef] = Field(default_factory=list)
    modified: list[RelationshipChange] = Field(default_factory=list)
    ambiguous: list[RelationshipAmbiguous] = Field(default_factory=list)


class CalendarRef(BaseModel):
    name: str | None = None
    hours_per_day: float | None = None


class CalendarChange(BaseModel):
    name: str
    hours_per_day: HoursChange | None = Field(None, description="Set only if the hours per working day changed.")
    working_week_changed: bool
    non_working_dates_added: list[date] = Field(default_factory=list)
    non_working_dates_removed: list[date] = Field(default_factory=list)
    working_exceptions_changed: bool


class CalendarDiff(BaseModel):
    added: list[CalendarRef] = Field(default_factory=list)
    removed: list[CalendarRef] = Field(default_factory=list)
    changed: list[CalendarChange] = Field(default_factory=list)
    ambiguous: list[str] = Field(
        default_factory=list, description="Names used by more than one calendar with different content.")


class WbsRef(BaseModel):
    code: str
    name: str | None = None


class WbsRename(BaseModel):
    code: str
    name: ValueChange


class WbsDiff(BaseModel):
    added: list[WbsRef] = Field(default_factory=list)
    removed: list[WbsRef] = Field(default_factory=list)
    renamed: list[WbsRename] = Field(default_factory=list)


class CompareSummary(BaseModel):
    project_finish: DateChange
    data_date: DateChange
    activities_added: int
    activities_removed: int
    activities_changed: int
    activities_input_changed: int = Field(..., description="Changed activities with change_source 'input'.")
    activities_recalculated_only: int = Field(..., description="Changed activities with change_source 'recalculated'.")
    input_changed_activity_ids: list[str]
    activities_delayed: int = Field(..., description="Matched activities whose finish is later than before.")
    activities_unmatched: int = Field(..., description="Activities left out because their activity_id is duplicated or missing.")
    became_critical: list[str]
    no_longer_critical: list[str]
    relationships_added: int
    relationships_removed: int
    relationships_modified: int
    relationships_ambiguous: int


class CompareResult(BaseModel):
    from_import: ImportRef
    to_import: ImportRef
    summary: CompareSummary
    changed_activities: list[ActivityChange]
    added_activities: list[ActivityRef]
    removed_activities: list[ActivityRef]
    unmatched_activities: list[UnmatchedActivity]
    relationships: RelationshipDiff
    calendars: CalendarDiff
    wbs: WbsDiff
    notes: list[str]


class VarianceSummary(BaseModel):
    project_finish: DateChange = Field(
        ..., description="'from' is the latest activity baseline finish (the file has no project-level "
        "baseline finish in the extracted data); 'to' is the project's scheduled finish.")
    activities_compared: int
    activities_changed: int
    activities_input_changed: int
    activities_recalculated_only: int
    input_changed_activity_ids: list[str]
    activities_delayed: int = Field(..., description="Activities whose finish is later than their baseline finish.")
    activities_not_in_baseline: int
    activities_unmatched: int


class VarianceResult(BaseModel):
    import_: ImportRef = Field(..., alias="import", serialization_alias="import")
    baseline_source: str
    fields_compared: list[str]
    summary: VarianceSummary
    changed_activities: list[ActivityChange]
    not_in_baseline: list[ActivityRef]
    unmatched_activities: list[UnmatchedActivity]
    notes: list[str]

    model_config = ConfigDict(validate_by_name=True, validate_by_alias=True, serialize_by_alias=True)


# ---------------------------------------------------------------- projects and versions

class ProjectVersion(BaseModel):
    number: int = Field(..., description="1, 2, 3 ... in the order the versions were added.")
    import_id: str
    filename: str
    p6_project_id: str | None = Field(None, description="Project ID stored in that import's file.")
    data_date: datetime | None = None
    label: str | None = None
    added_at: datetime = Field(..., description="When the version was added (UTC).")


class Project(BaseModel):
    id: str
    name: str | None = None
    p6_project_id: str | None = Field(None, description="Project ID from the file of version 1.")
    created_at: datetime = Field(..., description="UTC.")
    versions: list[ProjectVersion]


class CreateProjectRequest(BaseModel):
    import_id: str = Field(..., description="Becomes version 1.")
    name: str | None = Field(None, description="Defaults to the project name in the file.")
    label: str | None = Field(None, description="Optional label for version 1, e.g. 'Original programme'.")


class AddVersionRequest(BaseModel):
    import_id: str
    label: str | None = None


class VersionAdded(BaseModel):
    project: Project
    version: ProjectVersion
    warnings: list[str] = Field(default_factory=list, description="Things to check; the version was added anyway.")


class ProjectSuggestion(BaseModel):
    project_id: str = Field(..., description="id of the project in this system.")
    project_name: str | None = None
    p6_project_id: str | None = None
    latest_version: int
    latest_import_id: str
    project_id_match: bool = Field(..., description="The import's P6 project ID equals the project's.")
    matched_on: Literal["activity_id", "activity_id_and_name"] = Field(
        ..., description="activity_id_and_name when either side has no project ID (MS Project): an activity "
                         "counts as shared only if its activity_id and its name are the same.")
    shared_activity_ids_percent: float = Field(
        ..., description="Activity IDs in both / activity IDs in either, x 100, against the latest version.")
    shared_activity_ids: int
    only_in_import: int
    only_in_project: int
    identical_to_latest: bool | None = Field(
        ..., description="The import's source file is byte-identical (SHA-256) to the source file of the "
                         "project's latest version. Null if a stored source file is missing.")


class ProjectSuggestions(BaseModel):
    import_id: str
    p6_project_id: str | None = None
    already_in_project: str | None = Field(None, description="id of the project that already contains this import.")
    suggestions: list[ProjectSuggestion] = Field(..., description="Best match first. Nothing is added automatically.")
    note: str


# ---------------------------------------------------------------- dashboard
# Read-only summaries for a project manager. Every number, status and sentence is produced here;
# null means "can't tell", never 0.

class DashboardProjectRef(BaseModel):
    id: str
    name: str | None = None


class DashboardVersionInfo(BaseModel):
    number: int
    import_id: str
    source_file: str = Field(..., description="Name of the uploaded file.")
    source_type: str | None = Field(None, description="Format MPXJ detected: XER, PMXML, MPP or MSPDI.")
    data_date: datetime | None = None
    planned_start: datetime | None = Field(None, description="The project's start in this version.")
    planned_finish: datetime | None = Field(
        None, description="The project's scheduled finish in this version (project.finish of the import).")
    data_age_days: int | None = Field(
        None, description="Today minus the data date, in calendar days (today = as_of_date). Null if there is "
                          "no data date.")


class DashboardThresholds(BaseModel):
    delayed_after_days: int = Field(..., description="SCHEDULE_DELAYED_AFTER_DAYS.")
    critical_after_days: int = Field(..., description="SCHEDULE_CRITICAL_AFTER_DAYS.")


class DashboardReference(BaseModel):
    type: Literal["baseline", "previous_version"] | None = Field(
        None, description="What the status is measured against: the baseline stored in this version's file "
                          "if it has one, else the previous version, else nothing (null).")
    version: int | None = Field(None, description="Number of the previous version; null for the baseline.")
    finish: datetime | None = Field(
        None, description="The reference's project finish (baseline: the latest activity baseline finish).")


class DashboardComparison(BaseModel):
    """One of the two comparisons behind the status, taken from compare or variance."""
    version: int | None = Field(None, description="Previous version's number; null for the baseline.")
    reference_finish: datetime | None = None
    current_finish: datetime | None = None
    slip_days: int | None = Field(None, description="current_finish - reference_finish in calendar days.")
    changed_count: int
    delayed_count: int
    edited_count: int
    became_critical_count: int | None = Field(None, description="Null against the baseline (no baseline critical flags).")
    no_longer_critical_count: int | None = Field(None, description="Null against the baseline.")


class DashboardKpis(BaseModel):
    activity_count: int = Field(..., description="Activities, milestones included.")
    milestone_count: int
    critical_count: int
    delayed_count: int | None = Field(None, description="Activities finishing later than in the reference. "
                                                        "Null without a reference.")
    edited_count: int | None = Field(None, description="Activities with a change_source 'input' change against the "
                                                       "reference. Null without a reference.")
    became_critical_count: int | None = Field(None, description="Null without a reference or against the baseline.")
    no_longer_critical_count: int | None = Field(None, description="Null without a reference or against the baseline.")


class DashboardProgressBuckets(BaseModel):
    complete: int = Field(..., description="Non-milestone activities at 100 %.")
    in_progress: int = Field(..., description="Above 0 and below 100 %.")
    not_started: int = Field(..., description="At 0 %.")
    unknown: int = Field(..., description="No percent complete in the file.")


class DashboardProgress(BaseModel):
    buckets: DashboardProgressBuckets
    overall_percent: float | None = Field(None, description="Duration-weighted percent complete; see method.")
    method: str


class DashboardAttention(BaseModel):
    activity_id: str
    task_id: int | None = Field(None, description="MS Project row number; null for P6 files.")
    name: str | None = None
    finish_slip_days: int | None = Field(None, description="Finish change against the reference, calendar days.")
    became_critical: bool | None = Field(None, description="Null against the baseline (no baseline critical flags).")
    change_source: Literal["input", "recalculated"]
    total_float_hours: float | None = None


class DashboardMilestone(BaseModel):
    activity_id: str | None = None
    task_id: int | None = Field(None, description="MS Project row number; null for P6 files.")
    name: str | None = None
    finish: datetime | None = None
    percent_complete: float | None = None
    total_float_hours: float | None = None
    critical: bool
    finish_change_days: int | None = Field(
        None, description="Finish change against the reference, calendar days. Null without a reference, or if "
                          "the milestone isn't in it.")
    overdue: bool | None = Field(
        None, description="Finish earlier than the data date and not complete. Null if there is no data date or "
                          "no finish, or (for a finish before the data date) no percent complete.")


class DashboardVersionHistory(BaseModel):
    number: int
    import_id: str
    source_file: str
    label: str | None = None
    data_date: datetime | None = None
    project_finish: datetime | None = None
    added_at: datetime | None = None
    finish_change_days: int | None = Field(None, description="Against the version before it; null for version 1.")
    changed_count: int | None = Field(None, description="Changed activities against the version before it.")
    edited_count: int | None = Field(None, description="Of those, with change_source 'input'.")


class ProjectDashboard(BaseModel):
    as_of_date: date = Field(..., description="'Today' used for data_age_days.")
    project: DashboardProjectRef
    version: DashboardVersionInfo
    schedule_status: Literal["on_track", "delayed", "critical", "not_assessed"]
    status_reason: str
    reference: DashboardReference
    slip_days: int | None = Field(None, description="Project finish minus the reference finish, calendar days.")
    thresholds: DashboardThresholds
    headline: str
    vs_previous: DashboardComparison | None = Field(None, description="Null for version 1.")
    vs_baseline: DashboardComparison | None = Field(None, description="Null if the file has no real baseline.")
    kpis: DashboardKpis
    progress: DashboardProgress
    needs_attention: list[DashboardAttention]
    upcoming_milestones: list[DashboardMilestone]
    milestones_total: int
    milestones_complete: int
    versions: list[DashboardVersionHistory]
    warnings: list[str]
    notes: list[str] = Field(default_factory=list, description="What a number is based on, when it isn't obvious.")


class PortfolioItem(BaseModel):
    project: DashboardProjectRef
    latest_version: int
    source_type: str | None = None
    data_date: datetime | None = None
    data_age_days: int | None = None
    planned_finish: datetime | None = None
    schedule_status: Literal["on_track", "delayed", "critical", "not_assessed"]
    slip_days: int | None = None
    headline: str
    critical_count: int
    delayed_count: int | None = None
