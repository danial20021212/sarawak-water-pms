"""Schedule review checks: plain code, no AI.

Input: p6-extract's compare result for version N against N-1 (GET /api/projects/{id}/versions/{n}/compare)
and the activities of both versions (GET /api/imports/{id}/activities), as JSON dicts.

Every check returns:
    key, title, status ("done" | "insufficient_data"), reason (why data is insufficient, else null),
    count (null when insufficient_data, never a guessed 0), counts (sub-counts, same rule), items, notes.
Every number the letter may use is in this output: the AI is not allowed to count.
"""
from collections import Counter

DONE = "done"
INSUFFICIENT = "insufficient_data"


def _check(key: str, title: str) -> dict:
    return {"key": key, "title": title, "status": DONE, "reason": None, "count": 0, "counts": {},
            "items": [], "notes": []}


def _insufficient(check: dict, reason: str) -> dict:
    check.update(status=INSUFFICIENT, reason=reason, count=None,
                 counts={k: None for k in check["counts"]}, items=[])
    return check


def by_id(activities: list[dict] | None) -> dict[str, dict]:
    """Activities by activity_id; ids used more than once are left out (compare doesn't match them either)."""
    if activities is None:
        return {}
    counts = Counter(a.get("activity_id") for a in activities)
    return {a["activity_id"]: a for a in activities if a.get("activity_id") is not None
            and counts[a["activity_id"]] == 1}


def _not_compared(compare: dict, field: str) -> str | None:
    """compare() leaves out a field one file doesn't store, with a note starting '<field> is not compared'."""
    return next((n for n in compare.get("notes", []) if n.startswith(f"{field} is not compared")), None)


def _all_null(activities: list[dict], field: str) -> bool:
    return bool(activities) and all(a.get(field) is None for a in activities)


def _ref(a: dict) -> dict:
    return {"activity_id": a.get("activity_id"), "task_id": a.get("task_id"), "name": a.get("name")}


def _is_not_started(a: dict) -> bool | None:
    """True / False, or None when the file can't tell (no status, no actual start, no percent complete)."""
    if a.get("actual_start") is not None:
        return False
    if a.get("status") is not None:
        return a["status"] == "NOT_STARTED"
    pct = a.get("percent_complete")
    return None if pct is None else pct <= 0


# ---------------------------------------------------------------- the checks

def critical_duration_cuts(compare, old, new, old_by, new_by) -> dict:
    c = _check("critical_duration_cuts",
               "Original duration reduced on an activity that is critical in either version")
    if old is None or new is None:
        return _insufficient(c, "The activities of both versions are needed to know which are critical.")
    if (note := _not_compared(compare, "original_duration")) or _all_null(old, "original_duration_hours") \
            or _all_null(new, "original_duration_hours"):
        return _insufficient(c, note or "One version has no original durations.")
    unknown = 0
    for ch in compare.get("changed_activities", []):
        d = ch["changes"].get("original_duration")
        if d is None:
            continue
        if d["from_hours"] is None or d["to_hours"] is None:
            unknown += 1
            continue
        if d["to_hours"] >= d["from_hours"]:
            continue
        o, n = old_by.get(ch["activity_id"]), new_by.get(ch["activity_id"])
        crit_before, crit_after = (o or {}).get("critical"), (n or {}).get("critical")
        if not (crit_before or crit_after):
            continue
        c["items"].append({**_ref(n or o or ch), "from_hours": d["from_hours"], "to_hours": d["to_hours"],
                           "difference_hours": d["difference_hours"],
                           "difference_working_days": d["difference_working_days"],
                           "critical_in_previous": crit_before, "critical_in_current": crit_after,
                           "change_source": ch["change_source"]})
    c["count"] = len(c["items"])
    if unknown:
        c["notes"].append(f"{unknown} activities have an original duration on one side only and were not assessed.")
    return c


def not_started_remaining_cuts(compare, old, new, old_by, new_by) -> dict:
    c = _check("not_started_remaining_cuts",
               "Remaining duration reduced on a not-started activity, critical in either version, whose "
               "original duration did not change")
    if old is None or new is None:
        return _insufficient(c, "The activities of both versions are needed.")
    if (note := _not_compared(compare, "remaining_duration")) or _all_null(old, "remaining_duration_hours") \
            or _all_null(new, "remaining_duration_hours"):
        return _insufficient(c, note or "One version has no remaining durations.")
    unknown_state = 0
    for ch in compare.get("changed_activities", []):
        d = ch["changes"].get("remaining_duration")
        if d is None or "original_duration" in ch["changes"]:
            continue
        if d["from_hours"] is None or d["to_hours"] is None or d["to_hours"] >= d["from_hours"]:
            continue
        o, n = old_by.get(ch["activity_id"]), new_by.get(ch["activity_id"])
        if n is None or not ((o or {}).get("critical") or n.get("critical")):
            continue
        started = _is_not_started(n)
        if started is None:
            unknown_state += 1
            continue
        if not started:
            continue
        c["items"].append({**_ref(n), "from_hours": d["from_hours"], "to_hours": d["to_hours"],
                           "difference_hours": d["difference_hours"],
                           "difference_working_days": d["difference_working_days"],
                           "original_duration_hours": n.get("original_duration_hours"),
                           "critical_in_previous": (o or {}).get("critical"), "critical_in_current": n.get("critical")})
    c["count"] = len(c["items"])
    if unknown_state:
        c["notes"].append(f"{unknown_state} activities with a reduced remaining duration have no status, actual "
                          "start or percent complete, so it is not known whether they have started.")
    return c


def _added_removed(compare: dict, key: str, title: str, list_key: str) -> dict:
    c = _check(key, title)
    c["items"] = [{"activity_id": a.get("activity_id"), "task_id": a.get("task_id"), "name": a.get("name"),
                   "start": a.get("start"), "finish": a.get("finish"),
                   "original_duration_hours": a.get("original_duration_hours"), "critical": a.get("critical")}
                  for a in compare.get(list_key, [])]
    c["count"] = len(c["items"])
    unmatched = compare["summary"].get("activities_unmatched") or 0
    if unmatched:
        c["notes"].append(f"{unmatched} activities could not be matched (duplicated or missing activity ID) and "
                          "are not counted here.")
    return c


def actual_dates_changed(compare, old, new, old_by, new_by) -> dict:
    c = _check("actual_dates_changed", "Actual start or finish that had a value before and is now different or empty")
    c["counts"] = {"changed": 0, "removed": 0}
    for field in ("actual_start", "actual_finish"):
        if note := _not_compared(compare, field):
            return _insufficient(c, note)
    for ch in compare.get("changed_activities", []):
        for field in ("actual_start", "actual_finish"):
            d = ch["changes"].get(field)
            if d is None or d["from"] is None:
                continue  # first time recorded: not a change to a recorded date
            removed = d["to"] is None
            c["items"].append({**_ref(ch), "field": field, "from": d["from"], "to": d["to"],
                               "difference_calendar_days": d["difference_calendar_days"], "removed": removed})
            c["counts"]["removed" if removed else "changed"] += 1
    c["count"] = len(c["items"])
    if old is not None and not any(a.get("actual_start") or a.get("actual_finish") for a in old):
        c["notes"].append("The previous version has no actual dates, so no recorded date could change.")
    return c


def negative_float(compare, old, new, old_by, new_by) -> dict:
    c = _check("negative_float", "Activities in the current version with total float below 0 hours")
    c["counts"] = {"new": 0, "already_negative": 0, "unknown_before": 0}
    if new is None:
        return _insufficient(c, "The current version's activities are needed.")
    if _all_null(new, "total_float_hours"):
        return _insufficient(c, "The current version has no total float values.")
    for a in new:
        f = a.get("total_float_hours")
        if f is None or f >= 0:
            continue
        aid = a.get("activity_id")
        before = old_by.get(aid) if old is not None else None
        prev = before.get("total_float_hours") if before else None
        if old is None:
            new_since = None
        elif before is None:
            new_since = True  # not in the previous version at all
        elif prev is None:
            new_since = None
        else:
            new_since = prev >= 0
        c["items"].append({**_ref(a), "total_float_hours": f, "previous_total_float_hours": prev,
                           "new_since_previous": new_since, "critical": a.get("critical")})
        c["counts"]["new" if new_since else "already_negative" if new_since is False else "unknown_before"] += 1
    c["count"] = len(c["items"])
    missing = sum(1 for a in new if a.get("total_float_hours") is None)
    if missing:
        c["notes"].append(f"{missing} activities in the current version have no total float and were not assessed.")
    return c


def logic_links(compare, old, new, old_by, new_by) -> dict:
    c = _check("logic_links", "Logic links added, removed, or with a changed type or lag")
    c["counts"] = {"added": 0, "removed": 0, "type_changed": 0, "lag_changed": 0, "ambiguous": 0}
    rels = compare.get("relationships", {})
    added_ids = {a.get("activity_id") for a in compare.get("added_activities", [])}
    removed_ids = {a.get("activity_id") for a in compare.get("removed_activities", [])}

    def link(r, change, **extra):
        p, s = r.get("predecessor_activity_id"), r.get("successor_activity_id")
        return {"change": change, "predecessor_activity_id": p, "successor_activity_id": s, **extra,
                "touches_added_activity": p in added_ids or s in added_ids,
                "touches_removed_activity": p in removed_ids or s in removed_ids}

    for r in rels.get("added", []):
        c["items"].append(link(r, "added", type=r["type"], lag_hours=r.get("lag_hours")))
        c["counts"]["added"] += 1
    for r in rels.get("removed", []):
        c["items"].append(link(r, "removed", type=r["type"], lag_hours=r.get("lag_hours")))
        c["counts"]["removed"] += 1
    for m in rels.get("modified", []):
        c["items"].append(link(m, "modified", from_type=m["from"]["type"], to_type=m["to"]["type"],
                               from_lag_hours=m["from"].get("lag_hours"), to_lag_hours=m["to"].get("lag_hours"),
                               lag_difference_hours=m.get("lag_difference_hours"),
                               type_changed=m["type_changed"], lag_changed=m["lag_changed"]))
        c["counts"]["type_changed"] += int(m["type_changed"])
        c["counts"]["lag_changed"] += int(m["lag_changed"])
    for a in rels.get("ambiguous", []):
        c["items"].append(link(a, "ambiguous", reason=a.get("reason")))
        c["counts"]["ambiguous"] += 1
    c["count"] = len(c["items"])
    c["notes"].append("count = links added + removed + modified + ambiguous. A modified link whose type and lag "
                      "both changed is counted once in count and in both type_changed and lag_changed.")
    c["notes"].extend(n for n in compare.get("notes", []) if "relationships were not compared" in n)
    return c


def _field_change(field: str, d: dict) -> dict:
    """One changed input field as {field, unit, from, to, difference, ...}, from p6-extract's FieldChange."""
    kind = d.get("kind")
    if kind == "hours":
        return {"field": field, "unit": "hours", "from": d.get("from_hours"), "to": d.get("to_hours"),
                "difference": d.get("difference_hours"),
                "difference_working_days": d.get("difference_working_days")}
    if kind == "date":
        return {"field": field, "unit": "calendar_days", "from": d.get("from"), "to": d.get("to"),
                "difference": d.get("difference_calendar_days")}
    if kind == "percent":
        return {"field": field, "unit": "percentage_points", "from": d.get("from"), "to": d.get("to"),
                "difference": d.get("difference_points")}
    return {"field": field, "unit": None, "from": d.get("from"), "to": d.get("to"), "difference": None}


def planner_edits(compare, old, new, old_by, new_by) -> dict:
    c = _check("planner_edits", "Activities the planner edited (change_source 'input'), with each changed "
                                "input field")
    if "changed_activities" not in compare:
        return _insufficient(c, "The compare result has no changed activities list.")
    rels = compare.get("relationships", {})
    incoming: dict[str, list[dict]] = {}
    for change, key in (("added", "added"), ("removed", "removed")):
        for r in rels.get(key, []):
            incoming.setdefault(r.get("successor_activity_id"), []).append(
                {"change": change, "predecessor_activity_id": r.get("predecessor_activity_id"),
                 "type": r.get("type"), "lag_hours": r.get("lag_hours")})
    for m in rels.get("modified", []):
        incoming.setdefault(m.get("successor_activity_id"), []).append(
            {"change": "modified", "predecessor_activity_id": m.get("predecessor_activity_id"),
             "from_type": m["from"].get("type"), "to_type": m["to"].get("type"),
             "from_lag_hours": m["from"].get("lag_hours"), "to_lag_hours": m["to"].get("lag_hours"),
             "lag_difference_hours": m.get("lag_difference_hours")})
    for a in rels.get("ambiguous", []):
        incoming.setdefault(a.get("successor_activity_id"), []).append(
            {"change": "ambiguous", "predecessor_activity_id": a.get("predecessor_activity_id")})

    fields_count: Counter = Counter()
    for ch in compare["changed_activities"]:
        if ch.get("change_source") != "input":
            continue
        changes = []
        for field in ch.get("input_fields_changed", []):
            fields_count[field] += 1
            d = ch.get("changes", {}).get(field)
            if d is not None:
                changes.append(_field_change(field, d))
            elif field == "relationships":
                changes.append({"field": field, "unit": None, "from": None, "to": None, "difference": None,
                                "incoming_links": incoming.get(ch["activity_id"], [])})
            else:  # e.g. calendar_content: the activity's calendar changed; no from/to per activity
                changes.append({"field": field, "unit": None, "from": None, "to": None, "difference": None})
        c["items"].append({**_ref(ch), "input_fields_changed": ch.get("input_fields_changed", []),
                           "changes": changes})
    c["count"] = len(c["items"])
    c["counts"] = dict(sorted(fields_count.items()))
    if fields_count.get("relationships"):
        c["notes"].append("Field 'relationships' means the activity's incoming logic links changed; the links "
                          "are listed in incoming_links and in the logic_links check.")
    if fields_count.get("calendar_content"):
        c["notes"].append("Field 'calendar_content' means the content of the activity's calendar changed; the "
                          "compare result gives no from/to value per activity.")
    return c


def project_finish(compare, old, new, old_by, new_by) -> dict:
    c = _check("project_finish", "Project finish date change (count is 1 if the finish moved, 0 if not)")
    pf = compare["summary"]["project_finish"]
    if pf.get("from") is None or pf.get("to") is None:
        return _insufficient(c, "One of the versions has no project finish date.")
    c["items"] = [{"from": pf["from"], "to": pf["to"], "difference_calendar_days": pf["difference_calendar_days"]}]
    c["count"] = int(pf["difference_calendar_days"] != 0)
    return c


def _critical_list(compare, key: str, title: str, ids: list[str], old_by, new_by) -> dict:
    c = _check(key, title)
    for aid in ids:
        n, o = new_by.get(aid, {}), old_by.get(aid, {})
        c["items"].append({"activity_id": aid, "task_id": n.get("task_id"), "name": n.get("name") or o.get("name"),
                           "total_float_hours": n.get("total_float_hours"),
                           "previous_total_float_hours": o.get("total_float_hours")})
    c["count"] = len(c["items"])
    rule = next((n for n in compare.get("notes", []) if n.startswith("critical")), None)
    if rule:
        c["notes"].append(rule)
    return c


def run_checks(compare: dict, old: list[dict] | None, new: list[dict] | None) -> list[dict]:
    old_by, new_by = by_id(old), by_id(new)
    args = (compare, old, new, old_by, new_by)
    s = compare["summary"]
    return [
        project_finish(*args),
        planner_edits(*args),
        critical_duration_cuts(*args),
        not_started_remaining_cuts(*args),
        _added_removed(compare, "activities_added", "Activities added", "added_activities"),
        _added_removed(compare, "activities_removed", "Activities removed", "removed_activities"),
        actual_dates_changed(*args),
        negative_float(*args),
        logic_links(*args),
        _critical_list(compare, "became_critical", "Activities that became critical",
                       s.get("became_critical", []), old_by, new_by),
        _critical_list(compare, "no_longer_critical", "Activities that are no longer critical",
                       s.get("no_longer_critical", []), old_by, new_by),
    ]


def project_summary(project: dict, compare: dict, old: list[dict] | None, new: list[dict] | None,
                    from_version: int, to_version: int) -> dict:
    """The project-level facts the letter may use (and the guardrail checks against)."""
    s, f, t = compare["summary"], compare["from_import"], compare["to_import"]
    return {
        "project_id": project.get("id"), "project_name": project.get("name"),
        "previous_version": from_version, "current_version": to_version,
        "previous_file": f.get("filename"), "current_file": t.get("filename"),
        "previous_data_date": f.get("data_date"), "current_data_date": t.get("data_date"),
        "previous_project_finish": s["project_finish"].get("from"),
        "current_project_finish": s["project_finish"].get("to"),
        "project_finish_difference_calendar_days": s["project_finish"].get("difference_calendar_days"),
        "previous_activity_count": len(old) if old is not None else None,
        "current_activity_count": len(new) if new is not None else None,
        "activities_changed": s.get("activities_changed"),
        "activities_edited_by_planner": s.get("activities_input_changed"),
        "activities_recalculated_only": s.get("activities_recalculated_only"),
        "activities_finishing_later": s.get("activities_delayed"),
        "activities_unmatched": s.get("activities_unmatched"),
    }
