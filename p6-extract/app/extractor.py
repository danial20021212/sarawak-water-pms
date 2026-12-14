"""Read a schedule file with MPXJ and turn it into the models in schemas.py.

Rules applied here:
- Missing values stay None (never 0 or "").
- Dates are copied as they are (MPXJ gives LocalDateTime, which has no timezone).
- Baseline values are kept only when the file has a real baseline (see _baseline_is_real).
"""
from __future__ import annotations

from collections import Counter
from datetime import date, datetime, timedelta

import jpype

from . import jvm
from .schemas import (
    Activity,
    Calendar,
    CalendarException,
    NonWorkingDate,
    ParsedSchedule,
    ProjectInfo,
    Relationship,
    Summary,
    TimeRange,
    WbsNode,
    WorkingDay,
)

UNSUPPORTED_MESSAGE = (
    "The file was not recognised as a schedule. Supported: Primavera P6 (.xer, .xml) "
    "and Microsoft Project (.mpp, .xml)."
)

# A calendar exception longer than this is treated as bad data and not expanded day by day.
MAX_EXCEPTION_DAYS = 3660


class ScheduleReadError(Exception):
    """The file could not be read as a schedule. The message is safe to show to users."""


# ---------------------------------------------------------------- small converters

def _str(value) -> str | None:
    if value is None:
        return None
    text = str(value)
    return text if text != "" else None


def _int(value) -> int | None:
    return None if value is None else int(value)


def _float(value) -> float | None:
    return None if value is None else float(value)


def _dt(value) -> datetime | None:
    return None if value is None else datetime.fromisoformat(str(value))


def _date(value) -> date | None:
    return None if value is None else date.fromisoformat(str(value))


def _enum(value) -> str | None:
    return None if value is None else str(value.name())


class _Java:
    """Java classes, loaded once the JVM is running."""

    def __init__(self) -> None:
        self.TimeUnit = jpype.JClass("org.mpxj.TimeUnit")
        self.DayOfWeek = jpype.JClass("java.time.DayOfWeek")
        self.LocalDate = jpype.JClass("java.time.LocalDate")
        self.UniversalProjectReader = jpype.JClass("org.mpxj.reader.UniversalProjectReader")
        self.FileInputStream = jpype.JClass("java.io.FileInputStream")
        self.TaskField = jpype.JClass("org.mpxj.TaskField")


def _hours(duration, props, java: _Java) -> float | None:
    """Duration in hours, or None when missing or a percentage."""
    if duration is None:
        return None
    units = duration.getUnits()
    if units in (java.TimeUnit.PERCENT, java.TimeUnit.ELAPSED_PERCENT):
        return None
    if units != java.TimeUnit.HOURS:
        duration = duration.convertUnits(java.TimeUnit.HOURS, props)
    return round(float(duration.getDuration()), 4)


def _ranges(hours) -> tuple[list[TimeRange], float]:
    """Time ranges of a ProjectCalendarHours / exception, and their total in hours."""
    if hours is None:
        return [], 0.0
    result, total = [], 0.0
    for r in hours:
        start, end = r.getStart(), r.getEnd()
        result.append(TimeRange(start=str(start)[:5], end=str(end)[:5]))
        minutes = (end.getHour() * 60 + end.getMinute()) - (start.getHour() * 60 + start.getMinute())
        if minutes <= 0:  # range ends at midnight
            minutes += 24 * 60
        total += minutes / 60
    return result, round(total, 4)


# ---------------------------------------------------------------- reading

def read_schedule(path: str) -> ParsedSchedule:
    """Read the file at `path` (any format MPXJ's UniversalProjectReader supports)."""
    jvm.attach_current_thread()
    java = _Java()
    # Open the stream ourselves so it is always closed: on Windows an open handle
    # would stop the upload folder from being deleted after a failed import.
    stream = java.FileInputStream(path)
    try:
        projects = [p for p in java.UniversalProjectReader().readAll(stream) if p is not None]
    except jpype.JException as exc:
        message = _str(exc.getMessage()) or exc.getClass().getSimpleName()
        raise ScheduleReadError(f"The file could not be read: {message}") from exc
    finally:
        stream.close()
    if not projects:
        raise ScheduleReadError(UNSUPPORTED_MESSAGE)

    warnings: list[str] = []
    if path.lower().endswith(".xer") and not _has_xer_end_marker(path):
        warnings.append("The XER file has no %E end marker; it may be truncated.")
    project = _select_project(projects, warnings)
    parsed = _extract(project, java, warnings)
    if parsed.summary.activities == 0:
        raise ScheduleReadError("The file contains no activities; it may be empty or truncated.")
    return parsed


def _has_xer_end_marker(path: str) -> bool:
    with open(path, "rb") as f:
        f.seek(0, 2)
        f.seek(max(0, f.tell() - 64))
        return b"%E" in f.read()


def _select_project(projects, warnings: list[str]):
    """Pick the main project. If another project in the file is its baseline, attach it."""
    by_uid = {}
    for p in projects:
        uid = p.getProjectProperties().getUniqueID()
        if uid is not None:
            by_uid[int(uid)] = p

    main, baseline = projects[0], None
    for p in projects:
        baseline_uid = p.getProjectProperties().getBaselineProjectUniqueID()
        candidate = by_uid.get(int(baseline_uid)) if baseline_uid is not None else None
        if candidate is not None and candidate is not p:
            main, baseline = p, candidate
            break

    if baseline is not None and not any(b is not None for b in main.getBaselines()):
        main.setBaseline(baseline)

    used = 2 if baseline is not None else 1
    if len(projects) > used:
        name = _str(main.getProjectProperties().getName())
        warnings.append(f"The file contains {len(projects)} projects; only '{name}' was imported.")
    return main


def _is_primavera(props) -> bool:
    return _str(props.getFileApplication()) == "Primavera"


def _baseline_is_real(project, props, tasks) -> bool:
    """Primavera: MPXJ copies planned dates into the baseline fields when no baseline project
    is attached, so only trust them if one is. MS Project: baseline 0 is real only if a task has a
    baseline start or finish (without a baseline, MS Project stores a 0-day baseline duration)."""
    if _is_primavera(props):
        return any(b is not None for b in project.getBaselines())
    return any(t.getBaselineStart() is not None or t.getBaselineFinish() is not None for t in tasks)


def _other_baselines(tasks) -> list[int]:
    """MS Project baselines 1-10 that hold dates. Only baseline 0 is extracted."""
    return [n for n in range(1, 11)
            if any(t.getBaselineStart(n) is not None or t.getBaselineFinish(n) is not None for t in tasks)]


def _stored(tasks, field) -> int:
    """How many tasks have `field` stored in the file. Call before any getter that may calculate it."""
    return sum(1 for t in tasks if t.getCachedValue(field) is not None)


def _msp_sources(tasks, props, java: _Java) -> tuple[str, str]:
    """MS Project: were critical and total float read from the file or calculated by MPXJ?
    Must run before Task.getCritical() / getTotalSlack() are called, as those cache calculated values."""
    n, f = len(tasks), java.TaskField
    if _stored(tasks, f.TOTAL_SLACK) == n:
        float_source = "read from the file"
    elif _stored(tasks, f.START_SLACK) == n and _stored(tasks, f.FINISH_SLACK) == n:
        float_source = "calculated by MPXJ from the start and finish slack stored in the file"
    else:
        float_source = "calculated by MPXJ from the early and late dates"
    if _stored(tasks, f.CRITICAL) == n:
        critical = "Read from the file (MS Project's Critical flag)"
    else:
        limit = _hours(props.getCriticalSlackLimit(), props, java)
        critical = "Calculated by MPXJ from total float" + (
            f" (MS Project critical slack limit: {limit:g} h)" if limit is not None else "")
    return critical, float_source


def _critical_rule(props) -> str:
    rule = "Calculated by MPXJ from total float"
    if _is_primavera(props):
        getter = getattr(props, "getCriticalActivityType", None)
        kind = _enum(getter()) if getter else None
        if kind:
            rule += f" (P6 critical activity type: {kind}"
            limit = getattr(props, "getCriticalSlackLimit", None)
            value = limit() if limit else None
            rule += f", limit {value})" if value is not None else ")"
    return rule


def _extract(project, java: _Java, warnings: list[str]) -> ParsedSchedule:
    props = project.getProjectProperties()
    primavera = _is_primavera(props)

    tasks = [t for t in project.getTasks() if not t.getNull()]
    wbs_tasks = [t for t in tasks if t.getSummary()]
    activity_tasks = [t for t in tasks if not t.getSummary()]
    baseline_real = _baseline_is_real(project, props, tasks)

    critical_rule, float_source, id_source = _critical_rule(props), None, None
    if not primavera:
        critical_rule, float_source = _msp_sources(activity_tasks, props, java)
        # MS Project has no activity ID; its row number (ID) changes on insert/delete/move, the Unique ID doesn't.
        id_source = "activity_id" if any(_str(t.getActivityID()) for t in tasks) else "unique_id"
        other = _other_baselines(tasks)
        if other:
            warnings.append(
                f"The file has data in MS Project baseline(s) {', '.join(map(str, other))}. "
                "Only baseline 0 is extracted.")
    use_uid = id_source == "unique_id"

    activities = [_activity(t, props, java, baseline_real, use_uid) for t in activity_tasks]
    relationships = [_relationship(r, props, java, use_uid) for r in project.getRelations()]
    default_cal_uid = _int(props.getDefaultCalendarUniqueID())
    calendars = [_calendar(c, default_cal_uid, java) for c in project.getCalendars()]
    wbs = _wbs_tree(wbs_tasks, activities)

    if not baseline_real and any(t.getBaselineStart() is not None for t in activity_tasks):
        warnings.append(
            "The file has no baseline project. MPXJ filled the baseline fields from the planned "
            "dates; they are returned as null."
        )
    linked_baseline = _int(props.getBaselineProjectUniqueID())
    if not baseline_real and linked_baseline is not None:
        warnings.append(
            f"The file links to baseline project {linked_baseline}, but that baseline is not "
            "included in the file. Baseline fields are null."
        )

    resources = [r for r in project.getResources() if r.getUniqueID() is not None and r.getName() is not None]
    assignments = list(project.getResourceAssignments())
    if not resources and not assignments:
        warnings.append("The file contains no resources or resource assignments.")

    rel_types = Counter(r.type for r in relationships)
    has_actuals = any(a.actual_start or a.actual_finish for a in activities)
    summary = Summary(
        activities=len(activities),
        milestones=sum(a.is_milestone for a in activities),
        wbs_nodes=len(wbs_tasks),
        relationships=len(relationships),
        relationships_by_type={k: rel_types.get(k, 0) for k in ("FS", "SS", "FF", "SF")},
        calendars=len(calendars),
        critical_activities=sum(a.critical for a in activities),
        activities_by_status=dict(Counter(a.status or "UNKNOWN" for a in activities)),
        resources=len(resources),
        resource_assignments=len(assignments),
        has_baseline=any(a.baseline_start or a.baseline_finish for a in activities),
        has_actual_dates=has_actuals,
        has_progress=has_actuals or any((a.percent_complete or 0) > 0 for a in activities),
    )

    planned_start = props.getPlannedStart()
    finish = props.getScheduledFinish()
    if not primavera:  # MS Project stores the project start/finish directly
        planned_start = planned_start or props.getStartDate()
        finish = finish or props.getFinishDate()

    info = ProjectInfo(
        unique_id=_int(props.getUniqueID()),
        project_id=_str(props.getProjectID()),
        name=_str(props.getName()) or _str(props.getProjectTitle()),
        file_type=_str(props.getFileType()),
        file_application=_str(props.getFileApplication()),
        data_date=_dt(props.getStatusDate()),
        planned_start=_dt(planned_start),
        finish=_dt(finish),
        must_finish_by=_dt(props.getMustFinishBy()),
        default_calendar_id=default_cal_uid,
        baseline_project_id=_int(props.getBaselineProjectUniqueID()),
        critical_rule=critical_rule,
        activity_id_source=id_source,
        total_float_source=float_source,
    )
    return ParsedSchedule(
        project=info,
        summary=summary,
        warnings=warnings,
        activities=activities,
        wbs=wbs,
        relationships=relationships,
        calendars=calendars,
    )


# ---------------------------------------------------------------- activities

def _activity_id(task, use_uid: bool = False) -> str | None:
    if use_uid:
        return _str(task.getUniqueID())
    return _str(task.getActivityID()) or _str(task.getID())


def _activity(t, props, java: _Java, baseline_real: bool, use_uid: bool) -> Activity:
    parent = t.getParentTask()
    original = t.getPlannedDuration()
    if original is None and not _is_primavera(props):
        original = t.getDuration()
    percent = t.getActivityPercentComplete()
    if percent is None:
        percent = t.getPercentageComplete()
    primavera = _is_primavera(props)

    return Activity(
        unique_id=_int(t.getUniqueID()),
        activity_id=_activity_id(t, use_uid),
        task_id=None if primavera else _int(t.getID()),
        outline_number=None if primavera else _str(t.getOutlineNumber()),
        name=_str(t.getName()),
        wbs_id=_int(parent.getUniqueID()) if parent is not None else None,
        wbs_code=_str(parent.getWBS()) if parent is not None else None,
        type=_enum(t.getActivityType()),
        is_milestone=bool(t.getMilestone()),
        status=_enum(t.getActivityStatus()),
        calendar_id=_int(t.getCalendarUniqueID()),
        start=_dt(t.getStart()),
        finish=_dt(t.getFinish()),
        planned_start=_dt(t.getPlannedStart()),
        planned_finish=_dt(t.getPlannedFinish()),
        early_start=_dt(t.getEarlyStart()),
        early_finish=_dt(t.getEarlyFinish()),
        late_start=_dt(t.getLateStart()),
        late_finish=_dt(t.getLateFinish()),
        actual_start=_dt(t.getActualStart()),
        actual_finish=_dt(t.getActualFinish()),
        baseline_start=_dt(t.getBaselineStart()) if baseline_real else None,
        baseline_finish=_dt(t.getBaselineFinish()) if baseline_real else None,
        original_duration_hours=_hours(original, props, java),
        remaining_duration_hours=_hours(t.getRemainingDuration(), props, java),
        actual_duration_hours=_hours(t.getActualDuration(), props, java),
        baseline_duration_hours=_hours(t.getBaselineDuration(), props, java) if baseline_real else None,
        percent_complete=_float(percent),
        percent_complete_type=_enum(t.getPercentCompleteType()),
        physical_percent_complete=_float(t.getPhysicalPercentComplete()),
        total_float_hours=_hours(t.getTotalSlack(), props, java),
        free_float_hours=_hours(t.getFreeSlack(), props, java),
        critical=bool(t.getCritical()),
    )


def _relationship(r, props, java: _Java, use_uid: bool) -> Relationship:
    pred, succ, lag = r.getPredecessorTask(), r.getSuccessorTask(), r.getLag()
    return Relationship(
        unique_id=_int(r.getUniqueID()),
        predecessor_id=_int(pred.getUniqueID()) if pred is not None else None,
        predecessor_activity_id=_activity_id(pred, use_uid) if pred is not None else None,
        successor_id=_int(succ.getUniqueID()) if succ is not None else None,
        successor_activity_id=_activity_id(succ, use_uid) if succ is not None else None,
        type=str(r.getType()),
        lag=_float(lag.getDuration()) if lag is not None else None,
        lag_unit=_enum(lag.getUnits()) if lag is not None else None,
        lag_hours=_hours(lag, props, java),
    )


def _wbs_tree(wbs_tasks, activities: list[Activity]) -> list[WbsNode]:
    counts = Counter(a.wbs_id for a in activities)
    nodes: dict[int, WbsNode] = {}
    order: list[tuple[WbsNode, object]] = []
    for t in wbs_tasks:
        parent = t.getParentTask()
        code = _str(t.getWBS())
        parent_code = _str(parent.getWBS()) if parent is not None else None
        short = code
        if code and parent_code and code.startswith(parent_code + "."):
            short = code[len(parent_code) + 1:]
        node = WbsNode(
            unique_id=_int(t.getUniqueID()),
            code=code,
            short_code=short,
            name=_str(t.getName()),
            parent_id=_int(parent.getUniqueID()) if parent is not None else None,
            activity_count=counts.get(_int(t.getUniqueID()), 0),
        )
        nodes[node.unique_id] = node
        order.append((node, parent))

    roots = []
    for node, _ in order:
        parent_node = nodes.get(node.parent_id) if node.parent_id is not None else None
        if parent_node is not None:
            parent_node.children.append(node)
        else:
            roots.append(node)
    return roots


# ---------------------------------------------------------------- calendars

def _exceptions(cal, java: _Java) -> list[CalendarException]:
    result = []
    for e in cal.getExpandedCalendarExceptions():
        hours, _ = _ranges(e) if e.getWorking() else ([], 0.0)
        result.append(
            CalendarException(
                from_date=_date(e.getFromDate()),
                to_date=_date(e.getToDate()),
                name=_str(e.getName()),
                working=bool(e.getWorking()),
                hours=hours,
                calendar_id=_int(cal.getUniqueID()),
                calendar_name=_str(cal.getName()),
            )
        )
    return result


def _days(exception: CalendarException):
    span = (exception.to_date - exception.from_date).days
    if span < 0 or span > MAX_EXCEPTION_DAYS:
        return []
    return [exception.from_date + timedelta(days=i) for i in range(span + 1)]


def _calendar(cal, default_uid: int | None, java: _Java) -> Calendar:
    week = []
    for day in java.DayOfWeek.values():
        working = bool(cal.isWorkingDay(day))
        hours, total = _ranges(cal.getHours(day)) if working else ([], 0.0)
        week.append(WorkingDay(day=str(day.name()), working=working, hours=hours, total_hours=total))
    totals = {d.total_hours for d in week if d.working}
    hours_per_day = totals.pop() if len(totals) == 1 else None

    own = _exceptions(cal, java)
    inherited: list[CalendarException] = []
    ancestors = []
    parent = cal.getParent()
    while parent is not None and parent not in ancestors:
        ancestors.append(parent)
        inherited.extend(_exceptions(parent, java))
        parent = parent.getParent()

    # Furthest ancestor first, own calendar last: a closer calendar overrides the same date.
    effective: dict[date, tuple[bool, CalendarException, bool]] = {}
    for exc in reversed(inherited):
        for d in _days(exc):
            effective[d] = (exc.working, exc, True)
    for exc in own:
        for d in _days(exc):
            effective[d] = (exc.working, exc, False)
    non_working = [
        NonWorkingDate(date=d, calendar_id=exc.calendar_id, calendar_name=exc.calendar_name, inherited=inh)
        for d, (working, exc, inh) in sorted(effective.items())
        if not working
    ]

    base = cal.getParent()
    uid = _int(cal.getUniqueID())
    return Calendar(
        unique_id=uid,
        name=_str(cal.getName()),
        type=_enum(cal.getType()),
        is_project_default=uid is not None and uid == default_uid,
        base_calendar_id=_int(base.getUniqueID()) if base is not None else None,
        base_calendar_name=_str(base.getName()) if base is not None else None,
        hours_per_day=hours_per_day,
        working_week=week,
        holidays=own,
        inherited_holidays=inherited,
        non_working_dates=non_working,
    )
