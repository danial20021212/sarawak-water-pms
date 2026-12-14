"""GET /api/compare and GET /api/imports/{id}/variance.

Cleopatra: v1 (original) -> v2 (A1050 48 h -> 160 h, rescheduled in P6). Reported values are
checked against the raw XER tables. What Cleopatra doesn't cover (added/removed activities,
relationship edits, progress, duplicates, nulls, calendars) uses hand-edited copies of the v1 XER
and edited copies of the parsed data."""
from datetime import date, datetime

import pytest

from app import compare, storage

from .conftest import SAMPLE, V2_XER, upload
from .xer_edit import XerFile
from .xer_raw import read_tables, xer_date, xer_float

MISSING = "0123456789abcdef0123456789abcdef"


def _compare(client, old_id, new_id):
    r = client.get(f"/api/compare?from={old_id}&to={new_id}")
    assert r.status_code == 200, r.text
    return r.json()


def _by_id(items):
    return {x["activity_id"]: x for x in items}


@pytest.fixture(scope="module")
def v1_v2(client, import_id, xer_v2_import):
    return _compare(client, import_id, xer_v2_import["id"])


@pytest.fixture(scope="module")
def v1_xml(client, import_id, xml_import):
    return _compare(client, import_id, xml_import["id"])


@pytest.fixture(scope="module")
def xml_variance(client, xml_import):
    r = client.get(f"/api/imports/{xml_import['id']}/variance")
    assert r.status_code == 200, r.text
    return r.json()


# ---------------------------------------------------------------- Cleopatra v1 -> v2

def test_cleopatra_summary(v1_v2):
    s = v1_v2["summary"]
    assert s["project_finish"]["from"] == "2011-03-22T16:00:00"
    assert s["project_finish"]["to"] == "2011-04-05T16:00:00"
    assert s["project_finish"]["difference_calendar_days"] == 14
    assert s["data_date"]["difference_calendar_days"] == 0
    assert (s["activities_added"], s["activities_removed"], s["activities_unmatched"]) == (0, 0, 0)
    assert s["activities_changed"] == 89
    assert s["activities_input_changed"] == 1
    assert s["activities_recalculated_only"] == 88
    assert s["input_changed_activity_ids"] == ["A1050"]
    assert s["activities_delayed"] == 85
    assert s["became_critical"] == ["A1050", "A1070"]
    assert s["no_longer_critical"] == ["A1040", "A1041"]
    for key in ("added", "removed", "modified", "ambiguous"):
        assert s[f"relationships_{key}"] == 0
        assert v1_v2["relationships"][key] == []
    # calendar IDs differ (866 -> 6591) but name and content are the same: no change
    assert v1_v2["calendars"] == {"added": [], "removed": [], "changed": [], "ambiguous": []}
    assert v1_v2["wbs"] == {"added": [], "removed": [], "renamed": []}


def test_cleopatra_a1050(v1_v2):
    a = _by_id(v1_v2["changed_activities"])["A1050"]
    assert a["change_source"] == "input"
    assert a["input_fields_changed"] == ["original_duration", "remaining_duration"]
    assert a["upstream_input_changes"] == []
    ch = a["changes"]
    assert "start" not in ch  # unchanged
    assert ch["original_duration"] == {
        "kind": "hours", "from_hours": 48.0, "to_hours": 160.0, "difference_hours": 112.0,
        "difference_working_days": 14.0, "hours_per_working_day": 8.0}
    assert ch["finish"] == {"kind": "date", "from": "2010-07-03T16:00:00", "to": "2010-07-19T16:00:00",
                            "difference_calendar_days": 16}
    assert ch["total_float"]["from_hours"] == 8.0 and ch["total_float"]["to_hours"] == 0.0
    assert ch["total_float"]["difference_hours"] == -8.0
    assert ch["critical"] == {"kind": "value", "from": False, "to": True}


def test_cleopatra_everything_else_is_recalculated(v1_v2):
    """Only A1050 was edited. Everything downstream of it moved; A1040/A1041 lost criticality
    and A1010 gained float because the critical path and project finish moved."""
    for a in v1_v2["changed_activities"]:
        if a["activity_id"] == "A1050":
            continue
        assert a["change_source"] == "recalculated", a["activity_id"]
        assert a["input_fields_changed"] == []
        assert set(a["changes"]) <= {"start", "finish", "total_float", "critical"}, a["activity_id"]
        expected_upstream = [] if a["activity_id"] in ("A1010", "A1040", "A1041") else ["A1050"]
        assert a["upstream_input_changes"] == expected_upstream, a["activity_id"]
    unchanged = {r["task_code"] for r in read_tables(str(SAMPLE))["TASK"]} - set(_by_id(v1_v2["changed_activities"]))
    assert unchanged == {"A1000", "A1020", "A1030"}


def test_cleopatra_changes_match_raw_files(v1_v2):
    """Every reported value, and every unchanged activity, against the two raw XER files."""
    raw_old = {r["task_code"]: r for r in read_tables(str(SAMPLE))["TASK"]}
    raw_new = {r["task_code"]: r for r in read_tables(str(V2_XER))["TASK"]}
    columns = {"start": "early_start_date", "finish": "early_end_date", "original_duration": "target_drtn_hr_cnt",
               "remaining_duration": "remain_drtn_hr_cnt", "total_float": "total_float_hr_cnt"}
    changed = _by_id(v1_v2["changed_activities"])
    for code in raw_old:
        old, new = raw_old[code], raw_new[code]
        for field, column in columns.items():
            reported = changed.get(code, {"changes": {}})["changes"].get(field)
            if "date" in column:
                if reported is None:
                    assert xer_date(old[column]) == xer_date(new[column]), (code, field)
                else:
                    assert datetime.fromisoformat(reported["from"]) == xer_date(old[column]), (code, field)
                    assert datetime.fromisoformat(reported["to"]) == xer_date(new[column]), (code, field)
                    assert reported["difference_calendar_days"] == \
                        (xer_date(new[column]).date() - xer_date(old[column]).date()).days
            else:
                if reported is None:
                    assert xer_float(old[column]) == xer_float(new[column]), (code, field)
                else:
                    assert reported["from_hours"] == xer_float(old[column]), (code, field)
                    assert reported["to_hours"] == xer_float(new[column]), (code, field)
        assert old["status_code"] == new["status_code"]


def test_cleopatra_xml_gives_same_result_as_xer(v1_v2, v1_xml):
    """v1 XER -> v2 XML must equal v1 XER -> v2 XER: no false changes from the file format
    (project-root WBS node, the baseline's duplicate calendar, different internal IDs)."""
    ignore = {"from_import", "to_import", "notes"}
    assert {k: v for k, v in v1_xml.items() if k not in ignore} == {k: v for k, v in v1_v2.items() if k not in ignore}
    notes = " ".join(v1_xml["notes"])
    assert "calculated by MPXJ (P6 XML files store no float)" in notes
    assert "Calendar 'Elmohandeseen Building' appears more than once" in notes


def test_cleopatra_notes_say_what_mpxj_calculated(v1_v2):
    notes = " ".join(v1_v2["notes"])
    assert "critical: Calculated by MPXJ from total float" in notes
    assert "Total float: read from the file, in both imports." in notes
    assert "project-root WBS node" in notes


# ---------------------------------------------------------------- variance

def test_variance_xml_against_its_baseline(xml_variance, xml_import):
    assert xml_variance["import"]["id"] == xml_import["id"]
    assert "baseline project 4510" in xml_variance["baseline_source"]
    assert xml_variance["fields_compared"] == ["start", "finish", "original_duration"]
    s = xml_variance["summary"]
    assert s["project_finish"]["from"] == "2011-03-22T16:00:00"
    assert s["project_finish"]["to"] == "2011-04-05T16:00:00"
    assert s["project_finish"]["difference_calendar_days"] == 14
    assert s["activities_compared"] == 92
    assert s["activities_not_in_baseline"] == 0
    assert s["input_changed_activity_ids"] == ["A1050"]
    assert s["activities_delayed"] == 85

    a = _by_id(xml_variance["changed_activities"])["A1050"]
    assert a["change_source"] == "input"
    assert a["changes"]["original_duration"]["from_hours"] == 48.0  # baseline duration
    assert a["changes"]["original_duration"]["to_hours"] == 160.0
    assert a["changes"]["original_duration"]["difference_hours"] == 112.0
    assert a["changes"]["original_duration"]["difference_working_days"] == 14.0
    assert a["changes"]["finish"]["difference_calendar_days"] == 16
    assert set(a["changes"]) == {"finish", "original_duration"}


def test_variance_and_compare_agree(v1_v2, xml_variance):
    """v1 -> v2 compare and v2's variance against its baseline (= v1) describe the same change."""
    compared = _by_id(v1_v2["changed_activities"])
    varied = _by_id(xml_variance["changed_activities"])
    assert compared["A1050"]["changes"]["original_duration"] == varied["A1050"]["changes"]["original_duration"]
    assert compared["A1050"]["changes"]["finish"] == varied["A1050"]["changes"]["finish"]
    for aid, v in varied.items():
        for field in ("start", "finish"):
            assert v["changes"].get(field) == compared[aid]["changes"].get(field), (aid, field)
    assert xml_variance["summary"]["project_finish"] == v1_v2["summary"]["project_finish"]


@pytest.mark.parametrize("which", ["v1", "v2"])
def test_variance_without_baseline_is_409(client, import_id, xer_v2_import, which):
    iid = import_id if which == "v1" else xer_v2_import["id"]
    r = client.get(f"/api/imports/{iid}/variance")
    assert r.status_code == 409
    detail = r.json()["detail"]
    assert "has no baseline" in detail
    assert ("baseline project 4510" in detail) == (which == "v2")


def test_variance_unknown_import_404(client):
    assert client.get(f"/api/imports/{MISSING}/variance").status_code == 404


# ---------------------------------------------------------------- simple cases

def test_compare_with_itself(client, import_id):
    result = _compare(client, import_id, import_id)
    s = result["summary"]
    assert s["activities_changed"] == s["activities_added"] == s["activities_removed"] == 0
    assert s["activities_delayed"] == 0 and s["became_critical"] == s["no_longer_critical"] == []
    assert result["changed_activities"] == []
    assert result["relationships"] == {"added": [], "removed": [], "modified": [], "ambiguous": []}


@pytest.mark.parametrize("query", [f"from={MISSING}&to=VALID", f"from=VALID&to={MISSING}", "from=VALID&to=bad-id"])
def test_compare_missing_import_404(client, import_id, query):
    r = client.get("/api/compare?" + query.replace("VALID", import_id))
    assert r.status_code == 404
    assert "not found" in r.json()["detail"]


def test_compare_requires_both_ids(client, import_id):
    assert client.get(f"/api/compare?from={import_id}").status_code == 422


# ---------------------------------------------------------------- hand-edited XER files

@pytest.fixture(scope="module")
def edited(client, import_id, tmp_path_factory):
    """v1 with: A3670 removed, A9000 added after A1050, A1050->A1060 lag 16 -> 24 h,
    A1060->A1070 FS -> SS, A1050->A1070 FS replaced by SS + FF (ambiguous), A1080 renamed,
    progress on A1030 (in progress, 40%) and A1040 (complete)."""
    x = XerFile(SAMPLE)
    x.remove_task("A3670")
    x.add_task("A1050", task_id="999001", task_code="A9000", task_name="Site inspection",
               target_drtn_hr_cnt="16", remain_drtn_hr_cnt="16")
    x.add_pred("A1050", "A9000", "PR_FS", 0, "999101")
    x.pred("A1050", "A1060")["lag_hr_cnt"] = "24"
    x.pred("A1060", "A1070")["pred_type"] = "PR_SS"
    x.pred("A1050", "A1070")["pred_type"] = "PR_SS"
    x.add_pred("A1050", "A1070", "PR_FF", 0, "999102")
    x.task("A1080")["task_name"] = "Form work for retaining walls (revised)"
    x.task("A1030").update(status_code="TK_Active", act_start_date="2010-06-21 08:00", complete_pct_type="CP_Phys",
                           phys_complete_pct="40", remain_drtn_hr_cnt="16")
    x.task("A1040").update(status_code="TK_Complete", act_start_date="2010-06-22 08:00",
                           act_end_date="2010-06-26 16:00", complete_pct_type="CP_Phys",
                           phys_complete_pct="100", remain_drtn_hr_cnt="0")
    path = x.write(tmp_path_factory.mktemp("xer") / "edited.xer")
    new = upload(client, path)
    return {"raw": x, "result": _compare(client, import_id, new["id"]), "id": new["id"]}


def test_added_and_removed_activities(edited):
    r = edited["result"]
    assert r["summary"]["activities_added"] == 1 and r["summary"]["activities_removed"] == 1
    assert [a["activity_id"] for a in r["added_activities"]] == ["A9000"]
    assert r["added_activities"][0]["name"] == "Site inspection"
    assert r["added_activities"][0]["original_duration_hours"] == 16.0
    assert [a["activity_id"] for a in r["removed_activities"]] == ["A3670"]
    assert r["removed_activities"][0]["name"] == "E&M works for slab"
    assert "A9000" not in _by_id(r["changed_activities"]) and "A3670" not in _by_id(r["changed_activities"])


def test_relationship_added_and_removed(edited):
    rels = edited["result"]["relationships"]
    added = {(r["predecessor_activity_id"], r["successor_activity_id"], r["type"]) for r in rels["added"]}
    removed = {(r["predecessor_activity_id"], r["successor_activity_id"], r["type"]) for r in rels["removed"]}
    assert added == {("A1050", "A9000", "FS")}
    raw = read_tables(str(SAMPLE))
    codes = {r["task_id"]: r["task_code"] for r in raw["TASK"]}
    expected = {(codes[r["pred_task_id"]], codes[r["task_id"]], r["pred_type"][3:]) for r in raw["TASKPRED"]
                if "A3670" in (codes[r["pred_task_id"]], codes[r["task_id"]])}
    assert removed == expected == {("A3670", "A3660", "FS"), ("A3650", "A3670", "SS")}


def test_relationship_lag_change_is_modified(edited):
    modified = {(r["predecessor_activity_id"], r["successor_activity_id"]): r
                for r in edited["result"]["relationships"]["modified"]}
    lag = modified[("A1050", "A1060")]
    assert lag["type_changed"] is False and lag["lag_changed"] is True
    assert lag["from"]["lag_hours"] == 16.0 and lag["to"]["lag_hours"] == 24.0
    assert lag["lag_difference_hours"] == 8.0


def test_relationship_type_change_is_modified(edited):
    rels = edited["result"]["relationships"]
    modified = {(r["predecessor_activity_id"], r["successor_activity_id"]): r for r in rels["modified"]}
    typ = modified[("A1060", "A1070")]
    assert typ["type_changed"] is True and typ["lag_changed"] is False
    assert (typ["from"]["type"], typ["to"]["type"]) == ("FS", "SS")
    assert typ["lag_difference_hours"] == 0.0
    # not reported as removed + added
    pairs = {(r["predecessor_activity_id"], r["successor_activity_id"]) for r in rels["added"] + rels["removed"]}
    assert ("A1060", "A1070") not in pairs and ("A1050", "A1060") not in pairs
    assert edited["result"]["summary"]["relationships_modified"] == 2


def test_relationship_several_per_pair_is_ambiguous(edited):
    amb = edited["result"]["relationships"]["ambiguous"]
    assert len(amb) == 1
    assert (amb[0]["predecessor_activity_id"], amb[0]["successor_activity_id"]) == ("A1050", "A1070")
    assert [r["type"] for r in amb[0]["from"]] == ["FS"]
    assert sorted(r["type"] for r in amb[0]["to"]) == ["FF", "SS"]


def test_relationship_and_rename_edits_are_input_changes(edited):
    changed = _by_id(edited["result"]["changed_activities"])
    assert changed["A1060"]["input_fields_changed"] == ["relationships"]  # its incoming lag changed
    assert "relationships" in changed["A1070"]["input_fields_changed"]
    assert changed["A3660"]["input_fields_changed"] == ["relationships"]  # its predecessor A3670 was removed
    a1080 = changed["A1080"]
    assert a1080["change_source"] == "input" and a1080["input_fields_changed"] == ["name"]
    assert a1080["changes"]["name"]["from"] == "Form work for retaining walls"
    assert a1080["changes"]["name"]["to"] == "Form work for retaining walls (revised)"


def test_progress_update(edited, client):
    """Actual dates, status and percent complete: values as written in the edited file."""
    changed = _by_id(edited["result"]["changed_activities"])
    a = changed["A1030"]
    assert a["change_source"] == "input"
    assert a["changes"]["status"] == {"kind": "value", "from": "NOT_STARTED", "to": "IN_PROGRESS"}
    assert a["changes"]["actual_start"]["from"] is None
    assert a["changes"]["actual_start"]["to"] == "2010-06-21T08:00:00"
    assert a["changes"]["actual_start"]["difference_calendar_days"] is None  # null on one side
    assert a["changes"]["percent_complete"] == {"kind": "percent", "from": 0.0, "to": 40.0, "difference_points": 40.0}
    assert a["changes"]["remaining_duration"]["difference_hours"] == -16.0
    assert "actual_finish" not in a["changes"]  # null on both sides: no change

    done = changed["A1040"]
    assert done["changes"]["status"]["to"] == "COMPLETED"
    assert done["changes"]["actual_finish"]["to"] == "2010-06-26T16:00:00"
    assert done["changes"]["percent_complete"]["to"] == 100.0
    assert done["changes"]["remaining_duration"]["to_hours"] == 0.0
    assert set(edited["result"]["summary"]["input_changed_activity_ids"]) >= {"A1030", "A1040", "A1060", "A1080"}


def test_upstream_includes_added_activity(edited):
    """Activities after the edits list them as upstream causes; A9000 has no successors."""
    changed = _by_id(edited["result"]["changed_activities"])
    for a in changed.values():
        assert "A9000" not in a["upstream_input_changes"]
        assert a["activity_id"] not in a["upstream_input_changes"]


def test_duplicate_activity_id(client, import_id, tmp_path):
    """A1041 renamed to A1040 in the new file: A1040 is no longer unique there, so neither
    is matched (nothing guessed); A1041 is removed."""
    x = XerFile(SAMPLE)
    x.task("A1041")["task_code"] = "A1040"
    new = upload(client, x.write(tmp_path / "duplicate.xer"))
    r = _compare(client, import_id, new["id"])
    unmatched = [(u["side"], u["activity_id"]) for u in r["unmatched_activities"]]
    assert sorted(unmatched) == [("from", "A1040"), ("to", "A1040"), ("to", "A1040")]
    assert all("more than one activity" in u["reason"] for u in r["unmatched_activities"])
    assert r["summary"]["activities_unmatched"] == 3
    assert [a["activity_id"] for a in r["removed_activities"]] == ["A1041"]
    assert r["added_activities"] == []
    assert "A1040" not in _by_id(r["changed_activities"])
    assert any("duplicated or missing" in n for n in r["notes"])
    assert any("relationships were not compared" in n for n in r["notes"])


# ---------------------------------------------------------------- edited parsed data (no file needed)

def _stored(import_id):
    return storage.load_detail(import_id), storage.load_data(import_id)


def _run(old, new):
    return compare.compare(old[0], old[1], new[0], new[1]).model_dump(mode="json", by_alias=True)


def test_null_on_one_side_gives_null_difference(import_id):
    old = _stored(import_id)
    detail, data = _stored(import_id)
    a = next(x for x in data.activities if x.activity_id == "A1050")
    a.total_float_hours = None
    a.finish = None
    r = _by_id(_run(old, (detail, data))["changed_activities"])["A1050"]
    assert r["changes"]["total_float"] == {"kind": "hours", "from_hours": 8.0, "to_hours": None,
                                           "difference_hours": None, "difference_working_days": None,
                                           "hours_per_working_day": 8.0}
    assert r["changes"]["finish"]["to"] is None and r["changes"]["finish"]["difference_calendar_days"] is None


def test_unknown_hours_per_day_gives_null_working_days(import_id):
    old = _stored(import_id)
    detail, data = _stored(import_id)
    next(c for c in data.calendars if c.unique_id == 866).hours_per_day = None
    next(x for x in data.activities if x.activity_id == "A1050").original_duration_hours = 64.0
    r = _by_id(_run(old, (detail, data))["changed_activities"])["A1050"]
    d = r["changes"]["original_duration"]
    assert d["difference_hours"] == 16.0
    assert d["difference_working_days"] is None and d["hours_per_working_day"] is None


def test_percent_lag_change(import_id):
    old_detail, old_data = _stored(import_id)
    detail, data = _stored(import_id)
    for d in (old_data, data):
        r = next(x for x in d.relationships if (x.predecessor_activity_id, x.successor_activity_id) == ("A1050", "A1060"))
        r.lag_unit, r.lag_hours = "PERCENT", None
        r.lag = 50.0 if d is old_data else 60.0
    m = _run((old_detail, old_data), (detail, data))["relationships"]["modified"]
    assert len(m) == 1 and m[0]["lag_changed"] is True and m[0]["lag_difference_hours"] is None
    assert (m[0]["from"]["lag"], m[0]["to"]["lag"]) == (50.0, 60.0)


def test_calendar_content_change(import_id):
    """Same calendar name, one extra holiday: reported in calendars.changed, and activities on that
    calendar get 'calendar_content' as an input change."""
    from app.schemas import NonWorkingDate
    old = _stored(import_id)
    detail, data = _stored(import_id)
    cal = next(c for c in data.calendars if c.unique_id == 866)
    cal.non_working_dates.append(NonWorkingDate(date=date(2010, 12, 25), calendar_id=866,
                                                calendar_name=cal.name, inherited=False))
    r = _run(old, (detail, data))
    assert r["calendars"]["changed"] == [{
        "name": "Elmohandeseen Building", "hours_per_day": None, "working_week_changed": False,
        "non_working_dates_added": ["2010-12-25"], "non_working_dates_removed": [],
        "working_exceptions_changed": False}]
    assert all(a["input_fields_changed"] == ["calendar_content"] for a in r["changed_activities"])
    assert r["summary"]["activities_input_changed"] == 92


def test_same_calendar_name_with_different_content_is_ambiguous(import_id):
    old = _stored(import_id)
    detail, data = _stored(import_id)
    copy = next(c for c in data.calendars if c.unique_id == 866).model_copy(deep=True)
    copy.unique_id, copy.hours_per_day = 999, 9.0
    data.calendars.append(copy)
    r = _run(old, (detail, data))
    assert r["calendars"]["ambiguous"] == ["Elmohandeseen Building"]
    assert r["calendars"]["changed"] == [] and r["calendars"]["added"] == []


def test_activity_without_activity_id_is_unmatched(import_id):
    old = _stored(import_id)
    detail, data = _stored(import_id)
    next(x for x in data.activities if x.activity_id == "A1050").activity_id = None
    r = _run(old, (detail, data))
    assert [(u["side"], u["unique_id"], u["reason"]) for u in r["unmatched_activities"]] == \
        [("to", 87771, "The activity has no activity_id.")]
    assert [a["activity_id"] for a in r["removed_activities"]] == ["A1050"]


def test_variance_activity_not_in_baseline_and_partial_nulls(xml_import):
    detail, data = _stored(xml_import["id"])
    acts = {a.activity_id: a for a in data.activities}
    acts["A1060"].baseline_start = acts["A1060"].baseline_finish = acts["A1060"].baseline_duration_hours = None
    acts["A1050"].baseline_finish = None
    r = compare.variance(detail, data).model_dump(mode="json", by_alias=True)
    assert [a["activity_id"] for a in r["not_in_baseline"]] == ["A1060"]
    assert r["summary"]["activities_not_in_baseline"] == 1 and r["summary"]["activities_compared"] == 91
    a = _by_id(r["changed_activities"])["A1050"]
    assert a["changes"]["finish"]["from"] is None and a["changes"]["finish"]["difference_calendar_days"] is None
    assert a["changes"]["original_duration"]["difference_hours"] == 112.0
    assert "A1060" not in _by_id(r["changed_activities"])


def test_calendar_hours_per_day_change(import_id):
    old = _stored(import_id)
    detail, data = _stored(import_id)
    next(c for c in data.calendars if c.unique_id == 866).hours_per_day = 10.0
    change = _run(old, (detail, data))["calendars"]["changed"][0]
    assert change["hours_per_day"]["from_hours"] == 8.0 and change["hours_per_day"]["to_hours"] == 10.0
    assert change["hours_per_day"]["difference_hours"] == 2.0
