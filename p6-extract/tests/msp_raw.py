"""Raw values of an MS Project file, read straight with MPXJ (no app code), for checking the API.

Durations are converted to hours here by hand from the file's minutes per day / week."""
from pathlib import Path

import jpype

UNIT_HOURS = {"MINUTES": 1 / 60, "HOURS": 1.0}
STORED = ("TOTAL_SLACK", "CRITICAL", "START_SLACK", "FINISH_SLACK")


def _s(v):
    return None if v is None else str(v)


def _dt(v):
    """MPXJ LocalDateTime as the API writes it (seconds always present)."""
    if v is None:
        return None
    text = str(v)
    return text if len(text) > 16 else text + ":00"


def read_raw(path: Path) -> dict:
    reader = jpype.JClass("org.mpxj.reader.UniversalProjectReader")()
    task_field = jpype.JClass("org.mpxj.TaskField")
    project = reader.read(str(path))
    props = project.getProjectProperties()
    per_day = float(props.getMinutesPerDay()) / 60
    per_week = float(props.getMinutesPerWeek()) / 60

    def hours(d):
        if d is None:
            return None
        unit = str(d.getUnits().name())
        factor = {"DAYS": per_day, "WEEKS": per_week, **UNIT_HOURS}[unit]
        return round(float(d.getDuration()) * factor, 4)

    tasks = list(project.getTasks())
    activities = [t for t in tasks if not t.getSummary()]
    # Count stored values before any getter below calculates (and caches) them.
    stored = {f: sum(1 for t in activities if t.getCachedValue(getattr(task_field, f)) is not None) for f in STORED}
    by_uid = {}
    for t in tasks:
        parent = t.getParentTask()
        by_uid[int(t.getUniqueID())] = dict(
            id=int(t.getID()), name=_s(t.getName()), outline=_s(t.getOutlineNumber()), wbs=_s(t.getWBS()),
            summary=bool(t.getSummary()), milestone=bool(t.getMilestone()),
            parent_wbs=_s(parent.getWBS()) if parent is not None else None,
            start=_dt(t.getStart()), finish=_dt(t.getFinish()),
            duration=hours(t.getDuration()), remaining=hours(t.getRemainingDuration()),
            percent=None if t.getPercentageComplete() is None else float(t.getPercentageComplete()),
            actual_start=_dt(t.getActualStart()), actual_finish=_dt(t.getActualFinish()),
            total_slack=hours(t.getTotalSlack()), critical=bool(t.getCritical()),
            baseline_start=_dt(t.getBaselineStart()), baseline_finish=_dt(t.getBaselineFinish()),
            baseline_duration=hours(t.getBaselineDuration()),
            other_baselines=[n for n in range(1, 11) if t.getBaselineStart(n) is not None
                             or t.getBaselineFinish(n) is not None],
            preds=sorted((int(r.getPredecessorTask().getUniqueID()), str(r.getType()), hours(r.getLag()))
                         for r in t.getPredecessors()),
        )
    return dict(
        status_date=_dt(props.getStatusDate()), activities=len(activities), stored=stored, tasks=by_uid,
        calendars=[(_s(c.getName()), _s(c.getType())) for c in project.getCalendars()],
    )
