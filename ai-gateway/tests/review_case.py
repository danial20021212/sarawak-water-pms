"""A small synthetic project in p6-extract's response shapes (compare + activities), with one thing
for each check to find:

- A100 critical, original 56 -> 40 h (and remaining 56 -> 40): critical duration cut
- A130 critical, not started, remaining 40 -> 32 h, original unchanged: remaining cut
- A110 float 104 -> -24 h, becomes critical: new negative float, became critical
- A160 float -8 -> -8 h: already negative
- A170 added (float -16): added, new negative float
- A120 removed (with its link A120 -> A130)
- A140 in progress, actual start 2010-06-21 -> 2010-06-22
- A150 critical -> not critical (float 0 -> 32 h)
- link A100 -> A110 SS 16 h -> FS 8 h; link A170 -> A100 added
- project finish 2011-03-22 -> 2011-04-05 (+14 days)
"""
import copy

PROJECT_ID = "e" * 32
IMPORTS = {1: "0" * 32, 2: "1" * 32, 3: "2" * 32}


def _act(aid, name, *, dur, rem=None, flt=0.0, crit=None, status="NOT_STARTED", start="2010-07-01T08:00:00",
         finish="2010-07-07T16:00:00", actual_start=None, task_id=None):
    return {"unique_id": int(aid[1:]) * 10, "activity_id": aid, "task_id": task_id, "outline_number": None,
            "name": name, "wbs_id": 1, "wbs_code": "CLEO.1", "type": "TASK_DEPENDENT", "is_milestone": False,
            "status": status, "calendar_id": 1, "start": start, "finish": finish,
            "actual_start": actual_start, "actual_finish": None, "baseline_start": None, "baseline_finish": None,
            "original_duration_hours": dur, "remaining_duration_hours": dur if rem is None else rem,
            "percent_complete": 0.0, "total_float_hours": flt, "free_float_hours": 0.0,
            "critical": (flt <= 0) if crit is None else crit}


OLD = [
    _act("A100", "Form work for walls", dur=56.0),
    _act("A110", "Rebar for columns", dur=24.0, flt=104.0),
    _act("A120", "E&M works", dur=16.0, flt=40.0),
    _act("A130", "Pouring for slab", dur=40.0, flt=0.0),
    _act("A140", "Excavation", dur=48.0, flt=72.0, status="IN_PROGRESS", actual_start="2010-06-21T08:00:00"),
    _act("A150", "Rebar for slab", dur=24.0, flt=0.0),
    _act("A160", "Backfill", dur=8.0, flt=-8.0),
]
NEW = [
    _act("A100", "Form work for walls", dur=40.0),
    _act("A110", "Rebar for columns", dur=24.0, flt=-24.0),
    _act("A130", "Pouring for slab", dur=40.0, rem=32.0, flt=0.0),
    _act("A140", "Excavation", dur=48.0, flt=72.0, status="IN_PROGRESS", actual_start="2010-06-22T08:00:00"),
    _act("A150", "Rebar for slab", dur=24.0, flt=32.0),
    _act("A160", "Backfill", dur=8.0, flt=-8.0),
    _act("A170", "Waterproofing", dur=24.0, flt=-16.0),
]


def _hours(f, t, hpd=8.0):
    return {"kind": "hours", "from_hours": f, "to_hours": t, "difference_hours": t - f,
            "difference_working_days": (t - f) / hpd, "hours_per_working_day": hpd}


def _ref(a):
    return {k: a[k] for k in ("activity_id", "task_id", "unique_id", "name", "wbs_code", "start", "finish",
                              "original_duration_hours", "critical")}


def _rel(p, s, t, lag):
    return {"predecessor_activity_id": p, "successor_activity_id": s, "type": t, "lag": lag, "lag_unit": "HOURS",
            "lag_hours": lag}


COMPARE = {
    "from_import": {"id": IMPORTS[2], "filename": "demo v2.xer", "file_type": "XER", "project_id": "DEMO",
                    "project_name": "Demo project", "data_date": "2010-06-20T00:00:00", "has_baseline": False},
    "to_import": {"id": IMPORTS[3], "filename": "demo v3.xer", "file_type": "XER", "project_id": "DEMO",
                  "project_name": "Demo project", "data_date": "2010-06-27T00:00:00", "has_baseline": False},
    "summary": {
        "project_finish": {"kind": "date", "from": "2011-03-22T16:00:00", "to": "2011-04-05T16:00:00",
                           "difference_calendar_days": 14},
        "data_date": {"kind": "date", "from": "2010-06-20T00:00:00", "to": "2010-06-27T00:00:00",
                      "difference_calendar_days": 7},
        "activities_added": 1, "activities_removed": 1, "activities_changed": 5, "activities_input_changed": 4,
        "activities_recalculated_only": 1, "input_changed_activity_ids": ["A100", "A110", "A130", "A140"],
        "activities_delayed": 3, "activities_unmatched": 0,
        "became_critical": ["A110"], "no_longer_critical": ["A150"],
        "relationships_added": 1, "relationships_removed": 1, "relationships_modified": 1,
        "relationships_ambiguous": 0,
    },
    "changed_activities": [
        {"activity_id": "A100", "task_id": None, "name": "Form work for walls", "change_source": "input",
         "input_fields_changed": ["original_duration", "remaining_duration"], "upstream_input_changes": [],
         "changes": {"original_duration": _hours(56.0, 40.0), "remaining_duration": _hours(56.0, 40.0)}},
        {"activity_id": "A110", "task_id": None, "name": "Rebar for columns", "change_source": "input",
         "input_fields_changed": ["relationships"], "upstream_input_changes": [],
         "changes": {"total_float": _hours(104.0, -24.0), "critical": {"kind": "value", "from": False, "to": True}}},
        {"activity_id": "A130", "task_id": None, "name": "Pouring for slab", "change_source": "input",
         "input_fields_changed": ["remaining_duration", "relationships"], "upstream_input_changes": [],
         "changes": {"remaining_duration": _hours(40.0, 32.0)}},
        {"activity_id": "A140", "task_id": None, "name": "Excavation", "change_source": "input",
         "input_fields_changed": ["actual_start"], "upstream_input_changes": [],
         "changes": {"actual_start": {"kind": "date", "from": "2010-06-21T08:00:00", "to": "2010-06-22T08:00:00",
                                      "difference_calendar_days": 1}}},
        {"activity_id": "A150", "task_id": None, "name": "Rebar for slab", "change_source": "recalculated",
         "input_fields_changed": [], "upstream_input_changes": [],
         "changes": {"total_float": _hours(0.0, 32.0), "critical": {"kind": "value", "from": True, "to": False}}},
    ],
    "added_activities": [_ref(NEW[6])],
    "removed_activities": [_ref(OLD[2])],
    "unmatched_activities": [],
    "relationships": {
        "added": [_rel("A170", "A100", "FS", 0.0)],
        "removed": [_rel("A120", "A130", "FS", 0.0)],
        "modified": [{"predecessor_activity_id": "A100", "successor_activity_id": "A110",
                      "from": _rel("A100", "A110", "SS", 16.0), "to": _rel("A100", "A110", "FS", 8.0),
                      "type_changed": True, "lag_changed": True, "lag_difference_hours": -8.0}],
        "ambiguous": [],
    },
    "calendars": {"added": [], "removed": [], "ambiguous": [], "changed": []},
    "wbs": {"added": [], "removed": [], "renamed": []},
    "notes": ["critical: Calculated by MPXJ from total float (P6 critical activity type: TOTAL_FLOAT, limit 0.0h), "
              "in both imports."],
}

PROJECT = {
    "id": PROJECT_ID, "name": "Demo project", "p6_project_id": "DEMO", "created_at": "2026-12-12T10:00:00Z",
    "versions": [{"number": n, "import_id": IMPORTS[n], "filename": f"demo v{n}.xer", "p6_project_id": "DEMO",
                  "data_date": "2010-06-20T00:00:00", "label": None, "added_at": "2026-12-12T10:00:00Z"}
                 for n in (1, 2, 3)],
}


def case():
    """Fresh copies (tests may change them)."""
    return copy.deepcopy(PROJECT), copy.deepcopy(COMPARE), copy.deepcopy(OLD), copy.deepcopy(NEW)


def install(fake_api) -> None:
    """Put the case into a FakeScheduleApi."""
    project, compare, old, new = case()
    fake_api.projects = fake_api.projects + [project]
    fake_api.compares[(PROJECT_ID, 3)] = compare
    fake_api.activities[IMPORTS[2]] = old
    fake_api.activities[IMPORTS[3]] = new
