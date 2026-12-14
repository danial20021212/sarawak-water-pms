"""Compare two imports, or one import against its own baseline.

Pure functions over stored ParsedSchedule objects; nothing is written.

Rules:
- Activities are matched by activity_id, relationships by (predecessor activity_id,
  successor activity_id) and then type, calendars by name + content, WBS nodes by code.
  Internal IDs are never used for matching: they change between exports.
- A value that is null on either side gives a null difference; null -> value still counts
  as a change.
- Dates differ in calendar days, durations and float in working hours (and working days when
  the activity's calendar has a fixed number of hours per day).
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime

from .schemas import (
    Activity,
    ActivityChange,
    ActivityRef,
    Calendar,
    CalendarChange,
    CalendarDiff,
    CalendarRef,
    CompareResult,
    CompareSummary,
    DateChange,
    HoursChange,
    ImportDetail,
    ImportRef,
    ParsedSchedule,
    PercentChange,
    Relationship,
    RelationshipAmbiguous,
    RelationshipChange,
    RelationshipDiff,
    RelationshipRef,
    UnmatchedActivity,
    ValueChange,
    VarianceResult,
    VarianceSummary,
    WbsDiff,
    WbsNode,
    WbsRef,
    WbsRename,
)

# (name in the response, kind). Order = order in the response.
ACTIVITY_FIELDS = [
    ("start", "date"),
    ("finish", "date"),
    ("original_duration", "hours"),
    ("remaining_duration", "hours"),
    ("total_float", "hours"),
    ("critical", "value"),
    ("percent_complete", "percent"),
    ("status", "value"),
    ("actual_start", "date"),
    ("actual_finish", "date"),
    ("name", "value"),
    ("wbs_code", "value"),
    ("calendar", "value"),
]
# What a planner enters. Everything else (start, finish, float, critical) is a scheduling result.
INPUT_FIELDS = {"original_duration", "remaining_duration", "percent_complete", "status",
                "actual_start", "actual_finish", "name", "wbs_code", "calendar"}
BASELINE_FIELDS = ["start", "finish", "original_duration"]


def _is_msp(data: ParsedSchedule) -> bool:
    return data.project.file_application == "Microsoft"


class _Side:
    """One schedule prepared for comparison."""

    def __init__(self, data: ParsedSchedule, label: str):
        self.data = data
        self.label = label
        self.calendars = {c.unique_id: c for c in data.calendars}
        counts = Counter(a.activity_id for a in data.activities)
        self.by_id = {a.activity_id: a for a in data.activities
                      if a.activity_id is not None and counts[a.activity_id] == 1}
        self.duplicates = {aid for aid, n in counts.items() if aid is not None and n > 1}
        self.order = [a.activity_id for a in data.activities if a.activity_id in self.by_id]
        self.default_calendar_used = False

    def calendar_name(self, a: Activity) -> str | None:
        """The activity's own calendar (what the file says), used for the 'calendar' field."""
        cal = self.calendars.get(a.calendar_id)
        return cal.name if cal is not None else None

    def effective_calendar(self, a: Activity) -> Calendar | None:
        """The calendar the activity is scheduled on. MS Project: a task with no calendar of its
        own uses the project calendar."""
        if a.calendar_id is None and _is_msp(self.data):
            cal = self.calendars.get(self.data.project.default_calendar_id)
            if cal is not None:
                self.default_calendar_used = True
            return cal
        return self.calendars.get(a.calendar_id)

    def effective_calendar_name(self, a: Activity) -> str | None:
        cal = self.effective_calendar(a)
        return cal.name if cal is not None else None

    def hours_per_day(self, a: Activity) -> float | None:
        cal = self.effective_calendar(a)
        return cal.hours_per_day if cal is not None else None

    def values(self, a: Activity) -> dict:
        return {
            "start": a.start, "finish": a.finish,
            "original_duration": a.original_duration_hours,
            "remaining_duration": a.remaining_duration_hours,
            "total_float": a.total_float_hours,
            "critical": a.critical, "percent_complete": a.percent_complete, "status": a.status,
            "actual_start": a.actual_start, "actual_finish": a.actual_finish,
            "name": a.name, "wbs_code": a.wbs_code, "calendar": self.calendar_name(a),
        }


# ---------------------------------------------------------------- field differences

def _round(value: float) -> float:
    return round(value, 4)


def _date_change(old: datetime | None, new: datetime | None) -> DateChange:
    days = (new.date() - old.date()).days if old is not None and new is not None else None
    return DateChange(from_=old, to=new, difference_calendar_days=days)


def _hours_change(old: float | None, new: float | None, hours_per_day: float | None) -> HoursChange:
    diff = _round(new - old) if old is not None and new is not None else None
    days = _round(diff / hours_per_day) if diff is not None and hours_per_day else None
    return HoursChange(from_hours=old, to_hours=new, difference_hours=diff,
                       difference_working_days=days, hours_per_working_day=hours_per_day)


def _field_changes(old: dict, new: dict, fields: list[tuple[str, str]], hours_per_day: float | None) -> dict:
    changes = {}
    for name, kind in fields:
        a, b = old.get(name), new.get(name)
        if a == b:
            continue
        if kind == "date":
            changes[name] = _date_change(a, b)
        elif kind == "hours":
            changes[name] = _hours_change(a, b, hours_per_day)
        elif kind == "percent":
            diff = _round(b - a) if a is not None and b is not None else None
            changes[name] = PercentChange(from_=a, to=b, difference_points=diff)
        else:
            changes[name] = ValueChange(from_=a, to=b)
    return changes


def _common_hours_per_day(old_side: _Side, old: Activity, new_side: _Side, new: Activity) -> float | None:
    a, b = old_side.hours_per_day(old), new_side.hours_per_day(new)
    return a if a is not None and a == b else None


def _activity_ref(a: Activity) -> ActivityRef:
    return ActivityRef(activity_id=a.activity_id, task_id=a.task_id, unique_id=a.unique_id, name=a.name,
                       wbs_code=a.wbs_code,
                       start=a.start, finish=a.finish, original_duration_hours=a.original_duration_hours,
                       critical=a.critical)


def _unmatched(side: _Side, other: _Side, side_name: str) -> list[UnmatchedActivity]:
    result = []
    for a in side.data.activities:
        if a.activity_id is None:
            reason = "The activity has no activity_id."
        elif a.activity_id in side.duplicates:
            reason = f"activity_id '{a.activity_id}' is used by more than one activity in this import."
        elif a.activity_id in other.duplicates:
            reason = f"activity_id '{a.activity_id}' is used by more than one activity in the other import."
        else:
            continue
        result.append(UnmatchedActivity(side=side_name, reason=reason, **_activity_ref(a).model_dump()))
    return result


# ---------------------------------------------------------------- upstream tracing

def _upstream_inputs(side: _Side, relationships: list[Relationship], sources: set[str]) -> dict[str, list[str]]:
    """For each activity, the `sources` that are its predecessors, directly or further back.
    Bit sets over the network; repeated passes so loops in bad data still finish."""
    index = {aid: i for i, aid in enumerate(side.order)}
    preds: dict[int, set[int]] = defaultdict(set)
    for r in relationships:
        p, s = index.get(r.predecessor_activity_id), index.get(r.successor_activity_id)
        if p is not None and s is not None and p != s:
            preds[s].add(p)
    own = [1 << i if aid in sources else 0 for i, aid in enumerate(side.order)]
    up = [0] * len(side.order)
    for _ in range(len(side.order) + 1):
        changed = False
        for s in range(len(side.order)):
            value = 0
            for p in preds.get(s, ()):
                value |= up[p] | own[p]
            if value != up[s]:
                up[s], changed = value, True
        if not changed:
            break
    return {aid: [side.order[i] for i in range(len(side.order)) if up[n] >> i & 1]
            for n, aid in enumerate(side.order) if up[n]}


def _build_changes(old_side: _Side, new_side: _Side, old_values, fields, extra_inputs: dict[str, list[str]],
                   relationships: list[Relationship], added_ids: set[str]):
    """Changed activities for activity_ids present once on both sides.
    old_values(activity) gives the 'from' values; extra_inputs adds input changes found elsewhere
    (relationships, calendar content)."""
    pending = []
    for aid in new_side.order:
        old = old_side.by_id.get(aid)
        if old is None:
            continue
        new = new_side.by_id[aid]
        hpd = _common_hours_per_day(old_side, old, new_side, new)
        changes = _field_changes(old_values(old), new_side.values(new), fields, hpd)
        inputs = [f for f in changes if f in INPUT_FIELDS] + extra_inputs.get(aid, [])
        if changes or inputs:
            pending.append((aid, new, changes, inputs))

    sources = {aid for aid, _, _, inputs in pending if inputs} | added_ids
    upstream = _upstream_inputs(new_side, relationships, sources)
    return [
        ActivityChange(
            activity_id=aid, task_id=new.task_id, name=new.name,
            change_source="input" if inputs else "recalculated",
            input_fields_changed=inputs,
            upstream_input_changes=upstream.get(aid, []),
            changes=changes,
        )
        for aid, new, changes, inputs in pending
    ]


def _unstored_fields(old: _Side, new: _Side, old_file: str, new_file: str) -> tuple[list, list[str]]:
    """ACTIVITY_FIELDS minus those one file doesn't store: null on every activity there, while the
    other file has a value on every activity (e.g. remaining_duration in an MSPDI file without
    RemainingDuration). A field the other file has on only some activities is still compared:
    actual dates appear on started activities only, so 'all null' there means no progress yet."""
    fields, notes = [], []
    for name, kind in ACTIVITY_FIELDS:
        old_vals = [old.values(a)[name] for a in old.data.activities]
        new_vals = [new.values(a)[name] for a in new.data.activities]
        missing = None
        if all(v is None for v in old_vals) and all(v is not None for v in new_vals):
            missing, other = old_file, new_file
        elif all(v is None for v in new_vals) and all(v is not None for v in old_vals):
            missing, other = new_file, old_file
        if missing is None:
            fields.append((name, kind))
        else:
            notes.append(f"{name} is not compared: '{missing}' doesn't store it (null on every activity), "
                         f"while '{other}' has it on every activity.")
    return fields, notes


# ---------------------------------------------------------------- relationships

def _lag_key(r: Relationship):
    return ("hours", r.lag_hours) if r.lag_hours is not None else ("unit", r.lag, r.lag_unit)


def _rel_ref(r: Relationship) -> RelationshipRef:
    return RelationshipRef(predecessor_activity_id=r.predecessor_activity_id,
                           successor_activity_id=r.successor_activity_id,
                           type=r.type, lag=r.lag, lag_unit=r.lag_unit, lag_hours=r.lag_hours)


def _rel_change(old: Relationship, new: Relationship) -> RelationshipChange:
    diff = (_round(new.lag_hours - old.lag_hours)
            if old.lag_hours is not None and new.lag_hours is not None else None)
    return RelationshipChange(
        predecessor_activity_id=new.predecessor_activity_id, successor_activity_id=new.successor_activity_id,
        from_=_rel_ref(old), to=_rel_ref(new), type_changed=old.type != new.type,
        lag_changed=_lag_key(old) != _lag_key(new), lag_difference_hours=diff,
    )


def _compare_pair(old: list[Relationship], new: list[Relationship], diff: RelationshipDiff) -> None:
    single_pair = len(old) <= 1 and len(new) <= 1
    # 1. identical (type and lag) on both sides: unchanged
    old_left, new_left = list(old), []
    for r in new:
        match = next((o for o in old_left if o.type == r.type and _lag_key(o) == _lag_key(r)), None)
        if match is not None:
            old_left.remove(match)
        else:
            new_left.append(r)
    # 2. same type, exactly one on each side: the lag changed
    for t in {r.type for r in new_left}:
        olds = [o for o in old_left if o.type == t]
        news = [r for r in new_left if r.type == t]
        if len(olds) == 1 and len(news) == 1:
            diff.modified.append(_rel_change(olds[0], news[0]))
            old_left.remove(olds[0])
            new_left.remove(news[0])
    # 3. what is left
    if old_left and new_left:
        if single_pair:  # one relationship on each side whose type changed
            diff.modified.append(_rel_change(old_left[0], new_left[0]))
        else:
            first = new_left[0]
            diff.ambiguous.append(RelationshipAmbiguous(
                predecessor_activity_id=first.predecessor_activity_id,
                successor_activity_id=first.successor_activity_id,
                from_=[_rel_ref(r) for r in old_left], to=[_rel_ref(r) for r in new_left],
                reason="Several relationships link these two activities and they can't be matched "
                       "one to one by type and lag.",
            ))
    else:
        diff.removed.extend(_rel_ref(r) for r in old_left)
        diff.added.extend(_rel_ref(r) for r in new_left)


def _compare_relationships(old: _Side, new: _Side) -> tuple[RelationshipDiff, int]:
    """Relationships touching an unmatched (duplicate / missing) activity_id are left out."""
    def group(side: _Side, other: _Side):
        groups, skipped = defaultdict(list), 0
        for r in side.data.relationships:
            ids = (r.predecessor_activity_id, r.successor_activity_id)
            if any(i is None or i in side.duplicates or i in other.duplicates for i in ids):
                skipped += 1
            else:
                groups[ids].append(r)
        return groups, skipped

    old_groups, skipped_old = group(old, new)
    new_groups, skipped_new = group(new, old)
    diff = RelationshipDiff()
    order = list(new_groups) + [k for k in old_groups if k not in new_groups]
    for key in order:
        _compare_pair(old_groups.get(key, []), new_groups.get(key, []), diff)
    return diff, skipped_old + skipped_new


def _relationship_inputs(diff: RelationshipDiff) -> dict[str, list[str]]:
    """Activities whose incoming relationships changed."""
    succ = {r.successor_activity_id for r in diff.added + diff.removed}
    succ |= {r.successor_activity_id for r in diff.modified + diff.ambiguous}
    return {s: ["relationships"] for s in succ if s is not None}


# ---------------------------------------------------------------- calendars

def _working_exceptions(cal: Calendar) -> tuple:
    return tuple(sorted((str(e.from_date), str(e.to_date), tuple((h.start, h.end) for h in e.hours))
                        for e in cal.holidays + cal.inherited_holidays if e.working))


def _calendar_content(cal: Calendar) -> tuple:
    week = tuple((d.day, d.working, tuple((h.start, h.end) for h in d.hours)) for d in cal.working_week)
    days = tuple(sorted(d.date for d in cal.non_working_dates))
    return (cal.hours_per_day, week, days, _working_exceptions(cal))


def _calendars_by_name(data: ParsedSchedule) -> tuple[dict[str, Calendar], set[str], list[str]]:
    """Calendars by name. Same name + same content = one calendar (e.g. the baseline project's copy
    in P6 XML). Same name + different content = ambiguous."""
    groups: dict[str, list[Calendar]] = defaultdict(list)
    for c in data.calendars:
        groups[c.name or ""].append(c)
    unique, ambiguous, merged = {}, set(), []
    for name, cals in groups.items():
        contents = {_calendar_content(c) for c in cals}
        if len(contents) > 1:
            ambiguous.add(name)
        else:
            unique[name] = cals[0]
            if len(cals) > 1:
                merged.append(name)
    return unique, ambiguous, merged


def _unused_resource_calendars(data: ParsedSchedule) -> tuple[set[str], set[str]]:
    """(names of resource calendars no activity uses, all calendar names). A name counts only if
    every calendar with that name is a resource calendar."""
    used = {a.calendar_id for a in data.activities if a.calendar_id is not None}
    groups: dict[str, list[Calendar]] = defaultdict(list)
    for c in data.calendars:
        groups[c.name or ""].append(c)
    unused = {name for name, cals in groups.items()
              if all(c.type == "RESOURCE" for c in cals) and not any(c.unique_id in used for c in cals)}
    return unused, set(groups)


def _compare_calendars(old: ParsedSchedule, new: ParsedSchedule):
    """Calendars by name and content. Resource calendars that no activity uses are left out (MS
    Project files carry one per resource): skipped when every file that has the name doesn't use it."""
    old_cals, old_amb, old_merged = _calendars_by_name(old)
    new_cals, new_amb, new_merged = _calendars_by_name(new)
    (old_unused, old_names), (new_unused, new_names) = _unused_resource_calendars(old), _unused_resource_calendars(new)

    def skip(name: str) -> bool:
        return (name not in old_names or name in old_unused) and (name not in new_names or name in new_unused)

    ambiguous = {n for n in old_amb | new_amb if not skip(n)}
    diff = CalendarDiff(ambiguous=sorted(ambiguous))
    changed_names = set()
    for name, cal in new_cals.items():
        if name in ambiguous or skip(name):
            continue
        before = old_cals.get(name)
        if before is None:
            diff.added.append(CalendarRef(name=cal.name, hours_per_day=cal.hours_per_day))
            continue
        if _calendar_content(before) == _calendar_content(cal):
            continue
        changed_names.add(name)
        old_days = {d.date for d in before.non_working_dates}
        new_days = {d.date for d in cal.non_working_dates}
        old_week = _calendar_content(before)[1]
        diff.changed.append(CalendarChange(
            name=name,
            hours_per_day=(_hours_change(before.hours_per_day, cal.hours_per_day, None)
                           if before.hours_per_day != cal.hours_per_day else None),
            working_week_changed=old_week != _calendar_content(cal)[1],
            non_working_dates_added=sorted(new_days - old_days),
            non_working_dates_removed=sorted(old_days - new_days),
            working_exceptions_changed=_working_exceptions(before) != _working_exceptions(cal),
        ))
    for name, cal in old_cals.items():
        if name not in new_cals and name not in ambiguous and not skip(name):
            diff.removed.append(CalendarRef(name=cal.name, hours_per_day=cal.hours_per_day))
    merged = ([n for n in old_merged if n not in old_unused], [n for n in new_merged if n not in new_unused])
    unused_counts = (sum(1 for c in old.calendars if (c.name or "") in old_unused),
                     sum(1 for c in new.calendars if (c.name or "") in new_unused))
    return diff, changed_names, merged, unused_counts


# ---------------------------------------------------------------- WBS

def _walk(nodes: list[WbsNode]):
    for n in nodes:
        yield n
        yield from _walk(n.children)


def _wbs_by_code(data: ParsedSchedule) -> tuple[dict[str, WbsNode], str | None, set[str]]:
    """WBS nodes by code, without the project-root node: XER has one (code = project ID), P6 XML
    doesn't; MS Project has its project summary task (Unique ID 0, named after the file's title)."""
    root_code = data.project.project_id
    nodes, skipped_root = defaultdict(list), None
    for n in _walk(data.wbs):
        if n.code is None:
            continue
        if root_code is not None and n.code == root_code and n.parent_id is None:
            skipped_root = "xer"
            continue
        if _is_msp(data) and n.unique_id == 0 and n.parent_id is None:
            skipped_root = "msp"
            continue
        nodes[n.code].append(n)
    duplicates = {c for c, ns in nodes.items() if len(ns) > 1}
    return {c: ns[0] for c, ns in nodes.items() if c not in duplicates}, skipped_root, duplicates


def _compare_wbs(old: ParsedSchedule, new: ParsedSchedule):
    old_nodes, old_root, old_dup = _wbs_by_code(old)
    new_nodes, new_root, new_dup = _wbs_by_code(new)
    dup = old_dup | new_dup
    diff = WbsDiff()
    for code, n in new_nodes.items():
        if code in dup:
            continue
        before = old_nodes.get(code)
        if before is None:
            diff.added.append(WbsRef(code=code, name=n.name))
        elif before.name != n.name:
            diff.renamed.append(WbsRename(code=code, name=ValueChange(from_=before.name, to=n.name)))
    diff.removed = [WbsRef(code=c, name=n.name) for c, n in old_nodes.items() if c not in new_nodes and c not in dup]
    return diff, {r for r in (old_root, new_root) if r}, dup


# ---------------------------------------------------------------- notes

def _float_source(detail: ImportDetail) -> str:
    if detail.project.total_float_source:
        return detail.project.total_float_source
    kind = detail.project.file_type
    if kind == "XER":
        return "read from the file"
    if kind == "PMXML":
        return "calculated by MPXJ (P6 XML files store no float)"
    return "as provided by MPXJ (not verified for this format)"


def _calculated_notes(old: ImportDetail, new: ImportDetail, old_label: str, new_label: str) -> list[str]:
    notes = []
    rules = {old.project.critical_rule, new.project.critical_rule}
    if len(rules) == 1:
        notes.append(f"critical: {rules.pop()}, in both imports.")
    else:
        notes.append(f"critical ({old_label}): {old.project.critical_rule}. "
                     f"critical ({new_label}): {new.project.critical_rule}.")
    sources = {_float_source(old), _float_source(new)}
    if len(sources) == 1:
        notes.append(f"Total float: {sources.pop()}, in both imports.")
    else:
        notes.append(f"Total float ({old_label}, {old.project.file_type}): {_float_source(old)}. "
                     f"Total float ({new_label}, {new.project.file_type}): {_float_source(new)}.")
    return notes


def _msp_id_notes(old: ImportDetail, new: ImportDetail) -> list[str]:
    notes = []
    if "unique_id" in (old.project.activity_id_source, new.project.activity_id_source):
        notes.append("MS Project activities are matched by Unique ID (activity_id holds the Unique ID). "
                     "task_id, the row number, is not used: it changes when rows are inserted, deleted or moved.")
    for label, d in (("from", old), ("to", new)):
        if d.project.file_application == "Microsoft" and d.project.activity_id_source is None:
            notes.append(f"The '{label}' import is an MS Project file imported before activity_id held the "
                         "Unique ID; its activity_id is the row number. Import the file again to compare it.")
    return notes


def _import_ref(detail: ImportDetail) -> ImportRef:
    return ImportRef(id=detail.id, filename=detail.filename, file_type=detail.project.file_type,
                     project_id=detail.project.project_id, project_name=detail.project.name,
                     data_date=detail.project.data_date, has_baseline=detail.summary.has_baseline)


def _counts(changes: list[ActivityChange]) -> dict:
    inputs = [c.activity_id for c in changes if c.change_source == "input"]
    return dict(activities_changed=len(changes), activities_input_changed=len(inputs),
                activities_recalculated_only=len(changes) - len(inputs), input_changed_activity_ids=inputs)


def _delayed(old_side: _Side, new_side: _Side, old_finish) -> int:
    count = 0
    for aid, new in new_side.by_id.items():
        old = old_side.by_id.get(aid)
        before = old_finish(old) if old is not None else None
        if before is not None and new.finish is not None and new.finish > before:
            count += 1
    return count


# ---------------------------------------------------------------- public

def compare(old_detail: ImportDetail, old_data: ParsedSchedule,
            new_detail: ImportDetail, new_data: ParsedSchedule) -> CompareResult:
    old, new = _Side(old_data, "from"), _Side(new_data, "to")

    relationships, skipped_rels = _compare_relationships(old, new)
    calendars, changed_calendars, merged, unused_resource = _compare_calendars(old_data, new_data)
    wbs, skipped_root, wbs_dup = _compare_wbs(old_data, new_data)

    extra_inputs = _relationship_inputs(relationships)
    for aid, a in new.by_id.items():
        if aid in old.by_id and new.effective_calendar_name(a) in changed_calendars \
                and old.effective_calendar_name(old.by_id[aid]) == new.effective_calendar_name(a):
            extra_inputs.setdefault(aid, []).append("calendar_content")

    added_ids = [aid for aid in new.order if aid not in old.by_id and aid not in old.duplicates]
    removed_ids = [aid for aid in old.order if aid not in new.by_id and aid not in new.duplicates]
    fields, unstored_notes = _unstored_fields(old, new, old_detail.filename, new_detail.filename)
    changes = _build_changes(old, new, old.values, fields, extra_inputs,
                             new_data.relationships, set(added_ids))
    unmatched = _unmatched(old, new, "from") + _unmatched(new, old, "to")

    critical_before = {aid: a.critical for aid, a in old.by_id.items()}
    became = [aid for aid in new.order if aid in critical_before and new.by_id[aid].critical
              and not critical_before[aid]]
    stopped = [aid for aid in new.order if aid in critical_before and not new.by_id[aid].critical
               and critical_before[aid]]

    summary = CompareSummary(
        project_finish=_date_change(old_data.project.finish, new_data.project.finish),
        data_date=_date_change(old_data.project.data_date, new_data.project.data_date),
        activities_added=len(added_ids),
        activities_removed=len(removed_ids),
        **_counts(changes),
        activities_delayed=_delayed(old, new, lambda a: a.finish),
        activities_unmatched=len(unmatched),
        became_critical=became,
        no_longer_critical=stopped,
        relationships_added=len(relationships.added),
        relationships_removed=len(relationships.removed),
        relationships_modified=len(relationships.modified),
        relationships_ambiguous=len(relationships.ambiguous),
    )

    notes = _calculated_notes(old_detail, new_detail, "from", "to")
    msp_notes = _msp_id_notes(old_detail, new_detail)
    notes.append("Activities are matched by activity_id, relationships by predecessor and successor "
                 "activity_id, calendars by name and content, WBS nodes by code."
                 + ("" if msp_notes else " Internal IDs are not used."))
    notes.extend(msp_notes)
    notes.append("Dates differ in calendar days; durations and float in working hours, and in working days "
                 "when the activity's calendar has the same hours per day on both sides.")
    notes.extend(unstored_notes)
    if old.default_calendar_used or new.default_calendar_used:
        notes.append("MS Project tasks with no calendar of their own use the project calendar; working days "
                     "and calendar changes are worked out with it. The 'calendar' field shows only a task's "
                     "own calendar.")
    if unmatched:
        notes.append(f"{len(unmatched)} activities were not compared because their activity_id is duplicated "
                     "or missing; see unmatched_activities.")
    if skipped_rels:
        notes.append(f"{skipped_rels} relationships were not compared because they link an unmatched activity.")
    for label, names in zip(("from", "to"), merged):
        for name in names:
            notes.append(f"Calendar '{name}' appears more than once with the same content in the '{label}' "
                         "import; treated as one.")
    if any(unused_resource):
        notes.append(f"Resource calendars that no activity uses are not compared ({unused_resource[0]} in "
                     f"'from', {unused_resource[1]} in 'to').")
    if "xer" in skipped_root:
        notes.append("The project-root WBS node (only present in XER files) is not compared.")
    if "msp" in skipped_root:
        notes.append("MS Project's project summary task (the WBS root, named after the file's title) is not "
                     "compared.")
    if wbs_dup:
        notes.append(f"WBS codes used more than once are not compared: {', '.join(sorted(wbs_dup))}.")

    return CompareResult(
        from_import=_import_ref(old_detail),
        to_import=_import_ref(new_detail),
        summary=summary,
        changed_activities=changes,
        added_activities=[_activity_ref(new.by_id[a]) for a in added_ids],
        removed_activities=[_activity_ref(old.by_id[a]) for a in removed_ids],
        unmatched_activities=unmatched,
        relationships=relationships,
        calendars=calendars,
        wbs=wbs,
        notes=notes,
    )


def _baseline_values(a: Activity) -> dict:
    return {"start": a.baseline_start, "finish": a.baseline_finish, "original_duration": a.baseline_duration_hours}


def _in_baseline(side: _Side) -> dict[str, Activity]:
    """Activities variance compares: matched by activity_id and carrying any baseline value."""
    return {aid: a for aid, a in side.by_id.items() if any(v is not None for v in _baseline_values(a).values())}


def finish_changes(old_data: ParsedSchedule, new_data: ParsedSchedule) -> dict[str, int | None]:
    """Finish difference in calendar days, as compare() reports it, for every activity compare()
    matches, by activity_id. Null when either finish is null."""
    old, new = _Side(old_data, "from"), _Side(new_data, "to")
    return {aid: _date_change(old.by_id[aid].finish, a.finish).difference_calendar_days
            for aid, a in new.by_id.items() if aid in old.by_id}


def baseline_finish_changes(data: ParsedSchedule) -> dict[str, int | None]:
    """Finish against baseline finish in calendar days, as variance() reports it, for every
    activity variance() compares, by activity_id."""
    return {aid: _date_change(a.baseline_finish, a.finish).difference_calendar_days
            for aid, a in _in_baseline(_Side(data, "current")).items()}


def variance(detail: ImportDetail, data: ParsedSchedule) -> VarianceResult:
    """Current values against the baseline stored in the same file. Call only if it has one."""
    side = _Side(data, "current")
    in_baseline = _in_baseline(side)
    not_in_baseline = [side.by_id[aid] for aid in side.order if aid not in in_baseline]

    baseline_side = _Side(data, "baseline")
    baseline_side.by_id = in_baseline
    fields = [(n, k) for n, k in ACTIVITY_FIELDS if n in BASELINE_FIELDS]
    changes = _build_changes(baseline_side, side, _baseline_values, fields, {}, data.relationships, set())

    finishes = [a.baseline_finish for a in in_baseline.values() if a.baseline_finish is not None]
    baseline_finish = max(finishes) if finishes else None
    unmatched = _unmatched(side, side, "to")

    summary = VarianceSummary(
        project_finish=_date_change(baseline_finish, data.project.finish),
        activities_compared=len(in_baseline),
        **_counts(changes),
        activities_delayed=_delayed(baseline_side, side, lambda a: a.baseline_finish),
        activities_not_in_baseline=len(not_in_baseline),
        activities_unmatched=len(unmatched),
    )
    notes = [
        "The baseline side is the baseline stored in this file (baseline_start, baseline_finish, "
        "baseline_duration_hours). Nothing is derived from other imports.",
        "Only start, finish and original duration are compared: the baseline values available in the "
        "extracted data. Float, critical, progress and relationships of the baseline are not available, "
        "so a relationship change since the baseline shows as 'recalculated'.",
        "Baseline project finish = the latest activity baseline_finish.",
        "Activities deleted since the baseline can't be listed: baseline values are only carried on "
        "activities that still exist.",
        "Dates differ in calendar days; durations in working hours and working days (activity calendar).",
    ]
    if side.default_calendar_used or baseline_side.default_calendar_used:
        notes.append("MS Project tasks with no calendar of their own use the project calendar for working days.")
    if unmatched:
        notes.append(f"{len(unmatched)} activities have a duplicated or missing activity_id and were not compared.")
    return VarianceResult(
        import_=_import_ref(detail),
        baseline_source=f"Baseline stored in '{detail.filename}'"
        + (f" (baseline project {detail.project.baseline_project_id})"
           if detail.project.baseline_project_id is not None else ""),
        fields_compared=BASELINE_FIELDS,
        summary=summary,
        changed_activities=changes,
        not_in_baseline=[_activity_ref(a) for a in not_in_baseline],
        unmatched_activities=unmatched,
        notes=notes,
    )
