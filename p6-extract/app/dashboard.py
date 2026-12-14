"""Dashboard summaries for a project manager: status, headline, KPIs, progress, milestones.

Read-only. Comparisons come from compare.compare() (against the previous version) and
compare.variance() (against the file's own baseline); nothing here re-implements them.

Rules:
- The reference is the baseline stored in the version's file if it has one, else the previous
  version, else nothing: then the status is not_assessed. A status is never guessed.
- slip_days = the project finish change compare/variance report (calendar days).
- Null means "can't tell", never 0.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction

from . import compare, config, projects, storage
from .schemas import (
    CompareResult,
    DashboardAttention,
    DashboardComparison,
    DashboardKpis,
    DashboardMilestone,
    DashboardProgress,
    DashboardProgressBuckets,
    DashboardProjectRef,
    DashboardReference,
    DashboardThresholds,
    DashboardVersionHistory,
    DashboardVersionInfo,
    ImportDetail,
    ParsedSchedule,
    PortfolioItem,
    Project,
    ProjectDashboard,
    ProjectVersion,
    VarianceResult,
)

ATTENTION_LIMIT = 5
MILESTONE_LIMIT = 5


def get_today() -> date:
    """'Today' for data_age_days: the server's local date. Tests replace it."""
    return date.today()


# ---------------------------------------------------------------- loading (one request)

class _Cache:
    """Imports and comparisons loaded during one request. Imports never change, so a result
    is reused for the same pair."""

    def __init__(self):
        self.imports: dict[str, tuple[ImportDetail, ParsedSchedule]] = {}
        self.compares: dict[tuple[str, str], CompareResult] = {}
        self.variances: dict[str, VarianceResult] = {}

    def load(self, version: ProjectVersion) -> tuple[ImportDetail, ParsedSchedule]:
        if version.import_id not in self.imports:
            detail, data = storage.load_detail(version.import_id), storage.load_data(version.import_id)
            if detail is None or data is None:
                raise projects.ProjectError(500, f"Import '{version.import_id}' of version {version.number} "
                                                 "is missing from storage.")
            self.imports[version.import_id] = (detail, data)
        return self.imports[version.import_id]

    def compare(self, old: ProjectVersion, new: ProjectVersion) -> CompareResult:
        key = (old.import_id, new.import_id)
        if key not in self.compares:
            self.compares[key] = compare.compare(*self.load(old), *self.load(new))
        return self.compares[key]

    def variance(self, version: ProjectVersion) -> VarianceResult:
        if version.import_id not in self.variances:
            self.variances[version.import_id] = compare.variance(*self.load(version))
        return self.variances[version.import_id]


# ---------------------------------------------------------------- wording

def _count(n: int, singular: str, plural: str | None = None) -> str:
    return f"{n} {singular if n == 1 else plural or singular + 's'}"


def _day(value: datetime | None) -> str:
    return value.date().isoformat() if value is not None else "unknown"


def _ref_label(ref: DashboardReference) -> str:
    return "the baseline" if ref.type == "baseline" else f"version {ref.version}"


# ---------------------------------------------------------------- assessment (shared by both endpoints)

@dataclass
class _Assessment:
    project: Project
    version: ProjectVersion
    detail: ImportDetail
    data: ParsedSchedule
    previous: ProjectVersion | None
    vs_previous: DashboardComparison | None
    vs_baseline: DashboardComparison | None
    reference: DashboardReference
    reference_result: CompareResult | VarianceResult | None
    slip_days: int | None
    status: str
    status_reason: str
    headline: str
    thresholds: DashboardThresholds
    version_info: DashboardVersionInfo
    kpis: DashboardKpis
    notes: list[str] = field(default_factory=list)


def _comparison(result: CompareResult | VarianceResult, previous: ProjectVersion | None) -> DashboardComparison:
    s = result.summary
    is_compare = isinstance(result, CompareResult)
    return DashboardComparison(
        version=previous.number if previous is not None else None,
        reference_finish=s.project_finish.from_, current_finish=s.project_finish.to,
        slip_days=s.project_finish.difference_calendar_days,
        changed_count=s.activities_changed, delayed_count=s.activities_delayed,
        edited_count=s.activities_input_changed,
        became_critical_count=len(s.became_critical) if is_compare else None,
        no_longer_critical_count=len(s.no_longer_critical) if is_compare else None,
    )


def _status(slip: int | None, t: DashboardThresholds) -> str:
    if slip is None:
        return "not_assessed"
    if slip <= t.delayed_after_days:
        return "on_track"
    if slip <= t.critical_after_days:
        return "delayed"
    return "critical"


def _status_reason(status: str, slip: int | None, ref: DashboardReference, current: DashboardComparison | None,
                   t: DashboardThresholds) -> str:
    if ref.type is None:
        return ("Not assessed: this version's file has no baseline and there is no earlier version to "
                "compare it with.")
    label = _ref_label(ref)
    if slip is None:
        missing = label if current is not None and current.reference_finish is None else "this version"
        return f"Not assessed: {missing} has no project finish date, so the slip can't be worked out."
    if slip < 0:
        return f"On track: the finish is {_count(-slip, 'day')} earlier than {label}."
    if slip == 0:
        return f"On track: the finish is the same as {label}."
    tolerance = f"the {t.delayed_after_days}-day tolerance"
    if status == "on_track":
        return f"On track: the finish is {_count(slip, 'day')} later than {label}, within {tolerance}."
    if status == "delayed":
        return (f"Delayed: the finish is {_count(slip, 'day')} later than {label}, more than {tolerance} "
                f"and not more than the {t.critical_after_days}-day limit for critical.")
    return (f"Critical: the finish is {_count(slip, 'day')} later than {label}, more than the "
            f"{t.critical_after_days}-day limit for critical.")


def _headline(name: str | None, ref: DashboardReference, current: DashboardComparison | None,
              slip: int | None, has_later_versions: bool) -> str:
    name = name or "this project"
    if ref.type is None:
        text = f"This is the first version of {name}. There is nothing to compare it with yet."
        if not has_later_versions:
            text += " Add the contractor's next update to see what changed."
        return text
    label = _ref_label(ref)
    if slip is None:
        missing = label if current.reference_finish is None else "this version"
        return f"The finish date can't be compared with {label} because {missing} has no project finish date."
    a, b = current.delayed_count, current.edited_count
    activities = (f"{_count(a, 'activity', 'activities')} now {'finishes' if a == 1 else 'finish'} later than "
                  f"before and {b} {'was' if b == 1 else 'were'} edited by the planner.")
    if slip == 0:
        text = f"The finish date is unchanged at {_day(current.current_finish)} compared with {label}."
        return f"{text} {activities}" if a or b else text
    direction = "later" if slip > 0 else "earlier"
    return (f"The finish date has moved {_count(abs(slip), 'day')} {direction} than {label}: "
            f"{_day(current.reference_finish)} to {_day(current.current_finish)}. {activities}")


def _find_version(project: Project, number: int | None) -> ProjectVersion:
    if number is None:
        return project.versions[-1]
    for v in project.versions:
        if v.number == number:
            return v
    raise projects.ProjectError(404, f"Project '{project.id}' has no version {number}.")


def _assess(project: Project, version: ProjectVersion, today: date, cache: _Cache) -> _Assessment:
    delayed_after, critical_after = config.status_thresholds()
    thresholds = DashboardThresholds(delayed_after_days=delayed_after, critical_after_days=critical_after)
    detail, data = cache.load(version)
    earlier = [v for v in project.versions if v.number < version.number]
    previous = earlier[-1] if earlier else None

    previous_result = cache.compare(previous, version) if previous is not None else None
    baseline_result = cache.variance(version) if detail.summary.has_baseline else None
    vs_previous = _comparison(previous_result, previous) if previous_result is not None else None
    vs_baseline = _comparison(baseline_result, None) if baseline_result is not None else None

    if vs_baseline is not None:
        current, result = vs_baseline, baseline_result
        reference = DashboardReference(type="baseline", version=None, finish=vs_baseline.reference_finish)
    elif vs_previous is not None:
        current, result = vs_previous, previous_result
        reference = DashboardReference(type="previous_version", version=previous.number,
                                       finish=vs_previous.reference_finish)
    else:
        current, result, reference = None, None, DashboardReference()

    slip = current.slip_days if current is not None else None
    status = _status(slip, thresholds)
    has_later = any(v.number > version.number for v in project.versions)
    data_date = detail.project.data_date
    version_info = DashboardVersionInfo(
        number=version.number, import_id=version.import_id, source_file=detail.filename,
        source_type=detail.project.file_type, data_date=data_date,
        planned_start=detail.project.planned_start, planned_finish=detail.project.finish,
        data_age_days=(today - data_date.date()).days if data_date is not None else None,
    )
    kpis = DashboardKpis(
        activity_count=detail.summary.activities, milestone_count=detail.summary.milestones,
        critical_count=detail.summary.critical_activities,
        delayed_count=current.delayed_count if current else None,
        edited_count=current.edited_count if current else None,
        became_critical_count=current.became_critical_count if current else None,
        no_longer_critical_count=current.no_longer_critical_count if current else None,
    )
    notes = []
    if reference.type == "baseline":
        notes.append("Compared with the baseline stored in this version's file: became_critical_count and "
                     "no_longer_critical_count are null because the baseline has no critical flags, and an "
                     "activity counts as edited when its duration differs from its baseline duration.")
        notes.append("The baseline finish is the latest activity baseline finish.")
    return _Assessment(
        project=project, version=version, detail=detail, data=data, previous=previous,
        vs_previous=vs_previous, vs_baseline=vs_baseline, reference=reference, reference_result=result,
        slip_days=slip, status=status,
        status_reason=_status_reason(status, slip, reference, current, thresholds),
        headline=_headline(project.name, reference, current, slip, has_later),
        thresholds=thresholds, version_info=version_info, kpis=kpis, notes=notes,
    )


# ---------------------------------------------------------------- project dashboard parts

def _progress(data: ParsedSchedule) -> DashboardProgress:
    tasks = [a for a in data.activities if not a.is_milestone]
    pct = [a.percent_complete for a in tasks]
    buckets = DashboardProgressBuckets(
        complete=sum(1 for p in pct if p is not None and p >= 100),
        in_progress=sum(1 for p in pct if p is not None and 0 < p < 100),
        not_started=sum(1 for p in pct if p is not None and p <= 0),
        unknown=sum(1 for p in pct if p is None),
    )
    weighted = [a for a in tasks if a.percent_complete is not None and a.original_duration_hours is not None]
    total = sum(a.original_duration_hours for a in weighted)
    overall = None
    if weighted and total > 0:
        # Exact arithmetic, then half up (47.15 -> 47.2, as a spreadsheet's ROUND gives).
        exact = (sum(Fraction(str(a.percent_complete)) * Fraction(str(a.original_duration_hours)) for a in weighted)
                 / sum(Fraction(str(a.original_duration_hours)) for a in weighted))
        overall = float((Decimal(exact.numerator) / Decimal(exact.denominator))
                        .quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))
    method = (f"Duration-weighted: sum(percent complete x original duration) / sum(original duration), over the "
              f"{len(weighted)} of {len(tasks)} non-milestone activities that have both values "
              f"(total {total:g} h). Percent complete is each activity's own value from the file. "
              "Rounded half up to 1 decimal place.")
    if overall is None:
        method += " Null: no activity has both values" + (" (their durations add up to 0 h)." if weighted else ".")
    return DashboardProgress(buckets=buckets, overall_percent=overall, method=method)


def _needs_attention(a: _Assessment) -> list[DashboardAttention]:
    if a.reference_result is None:
        return []
    by_id = {x.activity_id: x for x in a.data.activities if x.activity_id is not None}
    became = (set(a.reference_result.summary.became_critical)
              if isinstance(a.reference_result, CompareResult) else None)
    later = []
    for c in a.reference_result.changed_activities:
        finish = c.changes.get("finish")
        if finish is None or finish.from_ is None or finish.to is None or finish.to <= finish.from_:
            continue
        later.append(DashboardAttention(
            activity_id=c.activity_id, task_id=c.task_id, name=c.name,
            finish_slip_days=finish.difference_calendar_days,
            became_critical=(c.activity_id in became) if became is not None else None,
            change_source=c.change_source,
            total_float_hours=by_id[c.activity_id].total_float_hours if c.activity_id in by_id else None,
        ))
    # Planner edits first, then knock-on changes; each group by slip descending, ties in schedule order.
    later.sort(key=lambda x: (x.change_source != "input", -(x.finish_slip_days or 0)))
    return later[:ATTENTION_LIMIT]


def _overdue(m, data_date: datetime | None) -> bool | None:
    if data_date is None or m.finish is None:
        return None
    if m.finish >= data_date:
        return False
    return None if m.percent_complete is None else m.percent_complete < 100


def _milestones(a: _Assessment, cache: _Cache) -> tuple[list[DashboardMilestone], int, int]:
    milestones = [x for x in a.data.activities if x.is_milestone]
    complete = sum(1 for m in milestones if m.percent_complete is not None and m.percent_complete >= 100)
    if a.reference.type == "baseline":
        changes = compare.baseline_finish_changes(a.data)
    elif a.reference.type == "previous_version":
        changes = compare.finish_changes(cache.load(a.previous)[1], a.data)
    else:
        changes = {}
    open_ones = [m for m in milestones if m.percent_complete is None or m.percent_complete < 100]
    open_ones.sort(key=lambda m: (m.finish is None, m.finish or datetime.min))
    data_date = a.detail.project.data_date
    items = [DashboardMilestone(
        activity_id=m.activity_id, task_id=m.task_id, name=m.name, finish=m.finish,
        percent_complete=m.percent_complete, total_float_hours=m.total_float_hours, critical=m.critical,
        finish_change_days=changes.get(m.activity_id), overdue=_overdue(m, data_date),
    ) for m in open_ones[:MILESTONE_LIMIT]]
    return items, len(milestones), complete


def _history(project: Project, cache: _Cache) -> list[DashboardVersionHistory]:
    items, previous = [], None
    for v in project.versions:
        detail, _ = cache.load(v)
        result = cache.compare(previous, v) if previous is not None else None
        items.append(DashboardVersionHistory(
            number=v.number, import_id=v.import_id, source_file=detail.filename, label=v.label,
            data_date=detail.project.data_date, project_finish=detail.project.finish, added_at=v.added_at,
            finish_change_days=result.summary.project_finish.difference_calendar_days if result else None,
            changed_count=result.summary.activities_changed if result else None,
            edited_count=result.summary.activities_input_changed if result else None,
        ))
        previous = v
    return items


def _warnings(a: _Assessment) -> list[str]:
    warnings = list(a.detail.warnings)
    if a.previous is not None:
        warnings.extend(projects.version_warnings(a.project, a.previous, a.version))
    return warnings


# ---------------------------------------------------------------- public

def _project_or_404(project_id: str) -> Project:
    project = projects.get(project_id)
    if project is None:
        raise projects.ProjectError(404, f"Project '{project_id}' not found.")
    return project


def project_dashboard(project_id: str, number: int | None, today: date) -> ProjectDashboard:
    project = _project_or_404(project_id)
    version = _find_version(project, number)
    cache = _Cache()
    a = _assess(project, version, today, cache)
    upcoming, total, complete = _milestones(a, cache)
    return ProjectDashboard(
        as_of_date=today,
        project=DashboardProjectRef(id=project.id, name=project.name),
        version=a.version_info,
        schedule_status=a.status, status_reason=a.status_reason, reference=a.reference,
        slip_days=a.slip_days, thresholds=a.thresholds, headline=a.headline,
        vs_previous=a.vs_previous, vs_baseline=a.vs_baseline,
        kpis=a.kpis, progress=_progress(a.data),
        needs_attention=_needs_attention(a),
        upcoming_milestones=upcoming, milestones_total=total, milestones_complete=complete,
        versions=_history(project, cache),
        warnings=_warnings(a), notes=a.notes,
    )


def portfolio(today: date) -> list[PortfolioItem]:
    """One summary per project (latest version), same assessment as the project dashboard."""
    items = []
    for project in projects.list_projects():
        a = _assess(project, project.versions[-1], today, _Cache())
        items.append(PortfolioItem(
            project=DashboardProjectRef(id=project.id, name=project.name),
            latest_version=a.version.number, source_type=a.version_info.source_type,
            data_date=a.version_info.data_date, data_age_days=a.version_info.data_age_days,
            planned_finish=a.version_info.planned_finish, schedule_status=a.status, slip_days=a.slip_days,
            headline=a.headline, critical_count=a.kpis.critical_count, delayed_count=a.kpis.delayed_count,
        ))
    return items
