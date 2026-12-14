"""The review checks (plain code) on the synthetic case, and insufficient data."""
from app import checks, review
from tests.review_case import case


def _run(compare=None, old=..., new=...):
    _, c, o, n = case()
    return {x["key"]: x for x in checks.run_checks(compare or c, o if old is ... else old, n if new is ... else new)}


def _ids(check):
    return [i["activity_id"] for i in check["items"]]


def test_every_check_is_present_in_order():
    assert [c["key"] for c in checks.run_checks(*case()[1:])] == review.CHECK_KEYS


def test_project_finish():
    c = _run()["project_finish"]
    assert (c["status"], c["count"]) == ("done", 1)
    assert c["items"] == [{"from": "2011-03-22T16:00:00", "to": "2011-04-05T16:00:00", "difference_calendar_days": 14}]


def test_critical_duration_cuts():
    c = _run()["critical_duration_cuts"]
    assert (c["status"], c["count"]) == ("done", 1)
    [item] = c["items"]
    assert item["activity_id"] == "A100"
    assert (item["from_hours"], item["to_hours"], item["difference_hours"], item["difference_working_days"]) == \
        (56.0, 40.0, -16.0, -2.0)
    assert (item["critical_in_previous"], item["critical_in_current"]) == (True, True)


def test_duration_cut_on_a_non_critical_activity_is_not_counted():
    _, compare, old, new = case()
    for a in old + new:
        if a["activity_id"] == "A100":
            a["critical"] = False
    assert _run(compare, old, new)["critical_duration_cuts"]["count"] == 0


def test_duration_increase_is_not_a_cut():
    _, compare, old, new = case()
    compare["changed_activities"][0]["changes"]["original_duration"].update(from_hours=40.0, to_hours=56.0)
    assert _run(compare, old, new)["critical_duration_cuts"]["count"] == 0


def test_remaining_cut_on_not_started_activity_with_unchanged_original():
    c = _run()["not_started_remaining_cuts"]
    assert (c["count"], _ids(c)) == (1, ["A130"])  # A100's remaining also fell, but its original changed too
    assert c["items"][0]["original_duration_hours"] == 40.0


def test_remaining_cut_on_a_started_activity_is_not_counted():
    _, compare, old, new = case()
    next(a for a in new if a["activity_id"] == "A130").update(status="IN_PROGRESS",
                                                                 actual_start="2010-06-25T08:00:00")
    assert _run(compare, old, new)["not_started_remaining_cuts"]["count"] == 0


def test_added_and_removed():
    r = _run()
    assert (r["activities_added"]["count"], _ids(r["activities_added"])) == (1, ["A170"])
    assert (r["activities_removed"]["count"], _ids(r["activities_removed"])) == (1, ["A120"])


def test_actual_date_changed():
    c = _run()["actual_dates_changed"]
    assert (c["count"], c["counts"]) == (1, {"changed": 1, "removed": 0})
    assert c["items"][0] | {} == {"activity_id": "A140", "task_id": None, "name": "Excavation", "field": "actual_start",
                                  "from": "2010-06-21T08:00:00", "to": "2010-06-22T08:00:00",
                                  "difference_calendar_days": 1, "removed": False}


def test_actual_date_removed_counts_and_first_recording_does_not():
    _, compare, old, new = case()
    compare["changed_activities"][3]["changes"]["actual_start"].update(to=None, difference_calendar_days=None)
    compare["changed_activities"].append({
        "activity_id": "A150", "task_id": None, "name": "Rebar for slab", "change_source": "input",
        "input_fields_changed": ["actual_start"], "upstream_input_changes": [],
        "changes": {"actual_start": {"kind": "date", "from": None, "to": "2010-06-26T08:00:00",
                                     "difference_calendar_days": None}}})
    c = _run(compare, old, new)["actual_dates_changed"]
    assert (c["count"], c["counts"], _ids(c)) == (1, {"changed": 0, "removed": 1}, ["A140"])


def test_negative_float_new_and_already():
    c = _run()["negative_float"]
    assert (c["count"], c["counts"]) == (3, {"new": 2, "already_negative": 1, "unknown_before": 0})
    assert {i["activity_id"]: i["new_since_previous"] for i in c["items"]} == {"A110": True, "A160": False,
                                                                              "A170": True}


def test_logic_links():
    c = _run()["logic_links"]
    assert c["count"] == 3
    assert c["counts"] == {"added": 1, "removed": 1, "type_changed": 1, "lag_changed": 1, "ambiguous": 0}
    modified = next(i for i in c["items"] if i["change"] == "modified")
    assert (modified["from_type"], modified["to_type"], modified["from_lag_hours"], modified["to_lag_hours"],
            modified["lag_difference_hours"]) == ("SS", "FS", 16.0, 8.0, -8.0)
    removed = next(i for i in c["items"] if i["change"] == "removed")
    assert removed["touches_removed_activity"] is True
    added = next(i for i in c["items"] if i["change"] == "added")
    assert added["touches_added_activity"] is True


def test_became_and_no_longer_critical():
    r = _run()
    assert (r["became_critical"]["count"], _ids(r["became_critical"])) == (1, ["A110"])
    assert r["became_critical"]["items"][0]["total_float_hours"] == -24.0
    assert (r["no_longer_critical"]["count"], _ids(r["no_longer_critical"])) == (1, ["A150"])


# ---------------------------------------------------------------- insufficient data: null, never 0

def test_without_activities_the_activity_checks_are_insufficient():
    r = _run(old=None, new=None)
    for key in ("critical_duration_cuts", "not_started_remaining_cuts", "negative_float"):
        assert r[key]["status"] == "insufficient_data"
        assert r[key]["count"] is None and r[key]["items"] == []
        assert r[key]["reason"]
    assert r["negative_float"]["counts"] == {"new": None, "already_negative": None, "unknown_before": None}
    assert r["activities_added"]["status"] == "done"  # compare alone is enough


def test_a_field_compare_did_not_compare_is_insufficient():
    _, compare, old, new = case()
    compare["notes"].append("original_duration is not compared: 'x.xml' doesn't store it (null on every "
                            "activity), while 'y.xer' has it on every activity.")
    c = _run(compare, old, new)["critical_duration_cuts"]
    assert (c["status"], c["count"]) == ("insufficient_data", None)
    assert c["reason"].startswith("original_duration is not compared")


def test_no_float_in_current_version_is_insufficient():
    _, compare, old, new = case()
    for a in new:
        a["total_float_hours"] = None
    c = _run(compare, old, new)["negative_float"]
    assert (c["status"], c["count"]) == ("insufficient_data", None)


def test_missing_project_finish_is_insufficient():
    _, compare, old, new = case()
    compare["summary"]["project_finish"].update(to=None, difference_calendar_days=None)
    c = _run(compare, old, new)["project_finish"]
    assert (c["status"], c["count"]) == ("insufficient_data", None)


def test_unknown_float_before_is_counted_as_unknown():
    _, compare, old, new = case()
    next(a for a in old if a["activity_id"] == "A110")["total_float_hours"] = None
    c = _run(compare, old, new)["negative_float"]
    assert c["counts"] == {"new": 1, "already_negative": 1, "unknown_before": 1}


# ---------------------------------------------------------------- what Claude is sent

def test_claude_gets_at_most_10_items_but_the_full_count():
    project, compare, old, new = case()
    compare["added_activities"] = [dict(compare["added_activities"][0], activity_id=f"A9{i:02d}") for i in range(15)]
    cs = checks.run_checks(compare, old, new)
    import json
    msg = review.user_message(checks.project_summary(project, compare, old, new, 2, 3), cs)
    data = json.loads(msg.split("<review_data>\n", 1)[1].split("\n</review_data>", 1)[0])
    assert set(data) == {"project", "checks"}
    added = next(c for c in data["checks"] if c["key"] == "activities_added")
    assert (added["count"], added["items_total"], added["items_sent"], len(added["items"])) == (15, 15, 10, 10)


def test_project_summary():
    project, compare, old, new = case()
    s = checks.project_summary(project, compare, old, new, 2, 3)
    assert s["previous_version"] == 2 and s["current_version"] == 3
    assert (s["previous_activity_count"], s["current_activity_count"]) == (7, 7)
    assert s["project_finish_difference_calendar_days"] == 14


# ---------------------------------------------------------------- planner_edits (step 3)

def test_planner_edits_lists_every_input_change_with_from_to_difference():
    c = _run()["planner_edits"]
    assert c["status"] == "done" and c["count"] == 4
    assert _ids(c) == ["A100", "A110", "A130", "A140"]   # A150 is recalculated only: not listed
    assert c["counts"] == {"actual_start": 1, "original_duration": 1, "relationships": 2, "remaining_duration": 2}
    a100, a110, a130, a140 = c["items"]
    assert a100["name"] == "Form work for walls"
    assert a100["input_fields_changed"] == ["original_duration", "remaining_duration"]
    assert a100["changes"] == [
        {"field": "original_duration", "unit": "hours", "from": 56.0, "to": 40.0, "difference": -16.0,
         "difference_working_days": -2.0},
        {"field": "remaining_duration", "unit": "hours", "from": 56.0, "to": 40.0, "difference": -16.0,
         "difference_working_days": -2.0}]
    # incoming logic: the link changes whose successor is this activity
    assert a110["changes"] == [{"field": "relationships", "unit": None, "from": None, "to": None, "difference": None,
                                "incoming_links": [{"change": "modified", "predecessor_activity_id": "A100",
                                                    "from_type": "SS", "to_type": "FS", "from_lag_hours": 16.0,
                                                    "to_lag_hours": 8.0, "lag_difference_hours": -8.0}]}]
    assert [ch["field"] for ch in a130["changes"]] == ["remaining_duration", "relationships"]
    assert a130["changes"][1]["incoming_links"] == [{"change": "removed", "predecessor_activity_id": "A120",
                                                     "type": "FS", "lag_hours": 0.0}]
    assert a140["changes"] == [{"field": "actual_start", "unit": "calendar_days", "from": "2010-06-21T08:00:00",
                                "to": "2010-06-22T08:00:00", "difference": 1}]
    assert any("incoming logic links" in n for n in c["notes"])


def test_planner_edits_other_field_kinds():
    _, compare, old, new = case()
    compare["changed_activities"] = [
        {"activity_id": "A140", "task_id": None, "name": "Excavation", "change_source": "input",
         "input_fields_changed": ["percent_complete", "status", "calendar_content"], "upstream_input_changes": [],
         "changes": {"percent_complete": {"kind": "percent", "from": 10.0, "to": 25.0, "difference_points": 15.0},
                     "status": {"kind": "value", "from": "NOT_STARTED", "to": "IN_PROGRESS"}}}]
    c = _run(compare)["planner_edits"]
    assert c["items"][0]["changes"] == [
        {"field": "percent_complete", "unit": "percentage_points", "from": 10.0, "to": 25.0, "difference": 15.0},
        {"field": "status", "unit": None, "from": "NOT_STARTED", "to": "IN_PROGRESS", "difference": None},
        {"field": "calendar_content", "unit": None, "from": None, "to": None, "difference": None}]
    assert any("calendar_content" in n for n in c["notes"])


def test_planner_edits_none():
    _, compare, old, new = case()
    for ch in compare["changed_activities"]:
        ch["change_source"], ch["input_fields_changed"] = "recalculated", []
    c = _run(compare)["planner_edits"]
    assert (c["status"], c["count"], c["counts"], c["items"]) == ("done", 0, {}, [])


def test_planner_edits_insufficient_without_changed_activities():
    _, compare, old, new = case()
    del compare["changed_activities"]
    c = checks.planner_edits(compare, old, new, checks.by_id(old), checks.by_id(new))
    assert c["status"] == "insufficient_data" and c["count"] is None and c["reason"]


def test_planner_edits_needs_only_the_compare_result():
    c = _run(old=None, new=None)["planner_edits"]
    assert c["status"] == "done" and c["count"] == 4
