"""MS Project files: import, raw-value checks, baselines, variance, compare and suggestions.

b4ubuild_sample_07.mpp / b4ubuild_sample_2k-03.mpp: one programme saved as MPP 2007 and MPP 2000-03,
no baseline, no progress. construction-build.mpp / .xml: one programme as MPP and MSPDI, with
baseline 0 and progress (status date 2026-12-01). Expected values were checked by hand against
MPXJ's raw values and the XML text."""
from pathlib import Path

import pytest

from app import compare, storage

from .conftest import upload
from .msp_raw import read_raw

FILES = Path(__file__).resolve().parent.parent / "sample-files"
B07, B2K = FILES / "b4ubuild_sample_07.mpp", FILES / "b4ubuild_sample_2k-03.mpp"
CB_MPP, CB_XML = FILES / "construction-build.mpp", FILES / "construction-build.xml"
ALL = {"b07": B07, "b2k": B2K, "cbmpp": CB_MPP, "cbxml": CB_XML}


@pytest.fixture(scope="module")
def imp(client):
    """Import of each file: the import response plus its activities and relationships."""
    out = {}
    for key, path in ALL.items():
        detail = upload(client, path)
        base = f"/api/imports/{detail['id']}"
        out[key] = {"detail": detail, "activities": client.get(base + "/activities").json(),
                    "relationships": client.get(base + "/relationships").json()}
    return out


@pytest.fixture(scope="module")
def raw():
    return {key: read_raw(path) for key, path in ALL.items()}


def _compare(client, imp, old, new):
    r = client.get("/api/compare", params={"from": imp[old]["detail"]["id"], "to": imp[new]["detail"]["id"]})
    assert r.status_code == 200, r.text
    return r.json()


def _acts(imp, key):
    return {a["activity_id"]: a for a in imp[key]["activities"]}


def _preds(imp, key, activity_id):
    return sorted((r["predecessor_activity_id"], r["type"], r["lag_hours"])
                  for r in imp[key]["relationships"] if r["successor_activity_id"] == activity_id)


# ---------------------------------------------------------------- import

@pytest.mark.parametrize("key, file_type, counts, has_baseline, data_date", [
    ("b07", "MPP", (55, 14, 70, 8, 61), False, None),
    ("b2k", "MPP", (55, 14, 70, 8, 61), False, None),
    ("cbmpp", "MPP", (36, 4, 49, 18, 13), True, "2026-12-01T17:00:00"),
    ("cbxml", "MSPDI", (36, 4, 49, 18, 1), True, "2026-12-01T17:00:00"),
])
def test_import_summary(imp, key, file_type, counts, has_baseline, data_date):
    d = imp[key]["detail"]
    s, p = d["summary"], d["project"]
    assert p["file_type"] == file_type and p["file_application"] == "Microsoft"
    assert (s["activities"], s["milestones"], s["relationships"], s["wbs_nodes"], s["calendars"]) == counts
    assert s["has_baseline"] is has_baseline
    assert p["data_date"] == data_date
    assert p["activity_id_source"] == "unique_id"
    assert d["warnings"] == []


@pytest.mark.parametrize("key", ALL)
def test_activity_id_is_unique_id(imp, raw, key):
    acts = imp[key]["activities"]
    ids = [a["activity_id"] for a in acts]
    assert all(ids) and len(set(ids)) == len(ids)
    for a in acts:
        r = raw[key]["tasks"][a["unique_id"]]
        assert a["activity_id"] == str(a["unique_id"])
        assert a["task_id"] == r["id"]  # row number
        assert a["outline_number"] == r["outline"]
        assert a["wbs_code"] == r["parent_wbs"]


@pytest.mark.parametrize("key", ALL)
def test_activities_match_raw_file(imp, raw, key):
    has_baseline = imp[key]["detail"]["summary"]["has_baseline"]
    acts = imp[key]["activities"]
    assert len(acts) == raw[key]["activities"]
    for a in acts:
        r = raw[key]["tasks"][a["unique_id"]]
        expected = {
            "name": r["name"], "is_milestone": r["milestone"], "start": r["start"], "finish": r["finish"],
            "original_duration_hours": r["duration"], "remaining_duration_hours": r["remaining"],
            "percent_complete": r["percent"], "actual_start": r["actual_start"],
            "actual_finish": r["actual_finish"], "total_float_hours": r["total_slack"], "critical": r["critical"],
            "baseline_start": r["baseline_start"] if has_baseline else None,
            "baseline_finish": r["baseline_finish"] if has_baseline else None,
            "baseline_duration_hours": r["baseline_duration"] if has_baseline else None,
        }
        assert {k: a[k] for k in expected} == expected, a["activity_id"]


@pytest.mark.parametrize("key", ALL)
def test_relationships_match_raw_file(imp, raw, key):
    api = sorted((r["predecessor_activity_id"], r["successor_activity_id"], r["type"], r["lag_hours"])
                 for r in imp[key]["relationships"])
    expected = sorted((str(p), str(uid), t, lag) for uid, task in raw[key]["tasks"].items()
                      for p, t, lag in task["preds"])
    assert api == expected


@pytest.mark.parametrize("key", ["b07", "b2k"])
def test_b4ubuild_hand_checked(imp, key):
    """Five tasks (row ID -> Unique ID: 10 -> 275, 28 -> 11, 32 -> 15, 40 -> 281, 55 -> 33)."""
    a = _acts(imp, key)
    assert (a["275"]["task_id"], a["275"]["outline_number"], a["275"]["wbs_code"]) == (10, "2.1", "2")
    assert (a["275"]["start"], a["275"]["finish"]) == ("2008-06-02T08:00:00", "2008-06-20T17:00:00")
    assert (a["275"]["original_duration_hours"], a["275"]["total_float_hours"], a["275"]["critical"]) == (120, 32, False)
    assert _preds(imp, key, "275") == [("2", "FS", 0.0)]
    assert (a["11"]["task_id"], a["11"]["start"], a["11"]["original_duration_hours"]) == (28, "2008-07-11T08:00:00", 8)
    assert _preds(imp, key, "11") == [("10", "FS", 24.0)]  # FS + 3 days
    assert _preds(imp, key, "15") == [("11", "FS", 0.0), ("13", "FS", 0.0), ("293", "FS", 16.0)]
    assert (a["281"]["task_id"], a["281"]["total_float_hours"]) == (40, 208)
    assert _preds(imp, key, "281") == [("19", "FS", 16.0)]
    assert (a["33"]["task_id"], a["33"]["finish"], a["33"]["original_duration_hours"], a["33"]["critical"]) == \
        (55, "2008-08-28T17:00:00", 120, True)
    assert all(x["percent_complete"] == 0.0 for x in a.values())


@pytest.mark.parametrize("key", ["cbmpp", "cbxml"])
def test_construction_hand_checked(imp, key):
    a = _acts(imp, key)
    t5 = a["5"]  # complete
    assert (t5["actual_start"], t5["actual_finish"], t5["percent_complete"]) == \
        ("2026-09-28T08:00:00", "2026-10-01T17:00:00", 100.0)
    assert (t5["baseline_start"], t5["baseline_finish"], t5["baseline_duration_hours"]) == \
        ("2026-09-28T08:00:00", "2026-10-01T17:00:00", 32.0)
    t20 = a["20"]  # in progress
    assert (t20["percent_complete"], t20["actual_start"], t20["actual_finish"], t20["critical"]) == \
        (34.0, "2026-11-27T08:00:00", None, True)
    assert _preds(imp, key, "38") == [("30", "FS", -24.0), ("33", "FS", 0.0)]  # FS - 3 days
    t43 = a["43"]  # slipped against the baseline
    assert (t43["original_duration_hours"], t43["baseline_duration_hours"]) == (344.0, 320.0)
    assert (t43["finish"], t43["baseline_finish"]) == ("2026-12-09T17:00:00", "2026-12-04T17:00:00")
    assert (t43["percent_complete"], t43["total_float_hours"]) == (84.0, 304.0)
    assert _preds(imp, key, "52") == [("47", "SS", 0.0), ("48", "FS", 0.0)]
    assert a["53"]["is_milestone"] and a["53"]["finish"] == "2027-02-25T17:00:00"
    # Remaining duration: in the MPP, not in this XML (no RemainingDuration elements).
    expected_remaining = (31.6783, 55.0) if key == "cbmpp" else (None, None)
    assert (t20["remaining_duration_hours"], t43["remaining_duration_hours"]) == expected_remaining


def test_status_is_null_in_ms_project(imp):
    """MS Project has no activity status field; MPXJ gives none and nothing is derived."""
    for key in ALL:
        assert {a["status"] for a in imp[key]["activities"]} == {None}


# ---------------------------------------------------------------- baseline

@pytest.mark.parametrize("key", ["b07", "b2k"])
def test_no_baseline_means_null_baseline_fields(client, imp, raw, key):
    """MS Project stores a 0-day baseline duration when no baseline is set; it must come out null."""
    assert all(t["baseline_duration"] == 0.0 for t in raw[key]["tasks"].values())  # the placeholder
    for a in imp[key]["activities"]:
        assert (a["baseline_start"], a["baseline_finish"], a["baseline_duration_hours"]) == (None, None, None)
    r = client.get(f"/api/imports/{imp[key]['detail']['id']}/variance")
    assert r.status_code == 409 and "has no baseline" in r.json()["detail"]


@pytest.mark.parametrize("key", ["cbmpp", "cbxml"])
def test_baseline_0_is_real(imp, raw, key):
    assert not any(t["other_baselines"] for t in raw[key]["tasks"].values())  # only baseline 0 in the file
    acts = imp[key]["activities"]
    assert all(a["baseline_start"] and a["baseline_finish"] for a in acts)
    assert all(a["baseline_duration_hours"] > 0 for a in acts if not a["is_milestone"])


@pytest.mark.parametrize("key", ["cbmpp", "cbxml"])
def test_variance(client, imp, key):
    r = client.get(f"/api/imports/{imp[key]['detail']['id']}/variance")
    assert r.status_code == 200, r.text
    v = r.json()
    assert v["summary"]["activities_compared"] == 36 and v["summary"]["activities_not_in_baseline"] == 0
    assert v["summary"]["input_changed_activity_ids"] == ["43"] and v["summary"]["activities_changed"] == 1
    assert v["summary"]["project_finish"]["difference_calendar_days"] == 0
    change = v["changed_activities"][0]["changes"]
    assert change["finish"]["difference_calendar_days"] == 5
    d = change["original_duration"]
    assert (d["from_hours"], d["to_hours"], d["difference_hours"]) == (320.0, 344.0, 24.0)
    assert (d["difference_working_days"], d["hours_per_working_day"]) == (3.0, 8.0)  # project calendar
    assert any("project calendar" in n for n in v["notes"])


# ---------------------------------------------------------------- critical and float

def test_float_and_critical_sources(imp, raw):
    """MPP stores start/finish slack but not total slack or the critical flag; this XML stores both."""
    for key in ("b07", "b2k", "cbmpp"):
        stored, n = raw[key]["stored"], raw[key]["activities"]
        assert stored["TOTAL_SLACK"] == 0 and stored["CRITICAL"] == 0
        assert stored["START_SLACK"] == stored["FINISH_SLACK"] == n
        p = imp[key]["detail"]["project"]
        assert p["total_float_source"] == "calculated by MPXJ from the start and finish slack stored in the file"
        assert p["critical_rule"] == "Calculated by MPXJ from total float (MS Project critical slack limit: 0 h)"
    stored, n = raw["cbxml"]["stored"], raw["cbxml"]["activities"]
    assert stored["TOTAL_SLACK"] == stored["CRITICAL"] == n
    p = imp["cbxml"]["detail"]["project"]
    assert p["total_float_source"] == "read from the file"
    assert p["critical_rule"] == "Read from the file (MS Project's Critical flag)"


def test_p6_files_have_no_ms_project_fields(client, import_id):
    p = client.get(f"/api/imports/{import_id}").json()["project"]
    assert p["activity_id_source"] is None and p["total_float_source"] is None
    acts = client.get(f"/api/imports/{import_id}/activities").json()
    assert all(a["task_id"] is None and a["outline_number"] is None for a in acts)
    assert any(a["activity_id"] == "A1050" for a in acts)


# ---------------------------------------------------------------- compare

def test_b4ubuild_formats_compare_equal(client, imp):
    """Same programme saved as MPP 2000-03 and MPP 2007: nothing changed, not even the WBS root."""
    c = _compare(client, imp, "b2k", "b07")
    s = c["summary"]
    assert (s["activities_changed"], s["activities_added"], s["activities_removed"], s["activities_unmatched"]) == \
        (0, 0, 0, 0)
    assert c["relationships"] == {"added": [], "removed": [], "modified": [], "ambiguous": []}
    assert c["wbs"] == {"added": [], "removed": [], "renamed": []}  # root = project summary task, not compared
    assert c["calendars"] == {"added": [], "removed": [], "changed": [], "ambiguous": []}
    notes = " ".join(c["notes"])
    assert "matched by Unique ID" in notes and "project summary task" in notes
    assert "Internal IDs are not used" not in notes and "P6 XML" not in notes
    assert "calculated by MPXJ from the start and finish slack stored in the file" in notes


@pytest.mark.parametrize("old, new", [("cbmpp", "cbxml"), ("cbxml", "cbmpp")])
def test_construction_mpp_against_xml(client, imp, raw, old, new):
    """Every activity matches by Unique ID. remaining_duration isn't compared (the XML doesn't store
    it) and the MPP's unused resource calendars are left out, so the only difference is the total
    float the two files store for 4 completed tasks."""
    c = _compare(client, imp, old, new)
    s = c["summary"]
    assert (s["activities_added"], s["activities_removed"], s["activities_unmatched"]) == (0, 0, 0)
    assert s["project_finish"]["difference_calendar_days"] == 0 and s["became_critical"] == []
    assert s["no_longer_critical"] == []
    assert (s["activities_changed"], s["activities_input_changed"], s["activities_recalculated_only"]) == (4, 0, 4)
    mpp_float = {"5": 0.0, "6": 0.0, "12": 0.0, "44": 0.0}
    xml_float = {"5": 24.0, "6": 24.0, "12": 80.0, "44": 344.0}
    before, after = (mpp_float, xml_float) if old == "cbmpp" else (xml_float, mpp_float)
    found = {}
    for a in c["changed_activities"]:
        assert set(a["changes"]) == {"total_float"} and a["change_source"] == "recalculated"
        assert a["task_id"] == int(a["activity_id"])  # row number = Unique ID in this file
        f = a["changes"]["total_float"]
        found[a["activity_id"]] = (f["from_hours"], f["to_hours"])
    assert found == {k: (before[k], after[k]) for k in mpp_float}
    acts = _acts(imp, "cbmpp")
    assert all(acts[k]["percent_complete"] == 100.0 for k in found)
    assert c["relationships"] == {"added": [], "removed": [], "modified": [], "ambiguous": []}
    assert c["wbs"] == {"added": [], "removed": [], "renamed": []}
    assert c["calendars"] == {"added": [], "removed": [], "changed": [], "ambiguous": []}
    notes = c["notes"]
    assert ("remaining_duration is not compared: 'construction-build.xml' doesn't store it (null on every "
            "activity), while 'construction-build.mpp' has it on every activity.") in notes
    assert sum("is not compared:" in n for n in notes) == 1  # only remaining_duration
    resource = sum(1 for _, t in raw["cbmpp"]["calendars"] if t == "RESOURCE")
    counts = (resource, 0) if old == "cbmpp" else (0, resource)
    assert (f"Resource calendars that no activity uses are not compared ({counts[0]} in 'from', "
            f"{counts[1]} in 'to').") in notes


def test_unique_ids_same_in_mpp_and_xml(raw):
    mpp, xml = raw["cbmpp"]["tasks"], raw["cbxml"]["tasks"]
    assert set(mpp) == set(xml)
    assert all(mpp[u]["name"] == xml[u]["name"] and mpp[u]["id"] == xml[u]["id"] for u in mpp)


def test_working_days_use_project_calendar(imp):
    """Tasks have no calendar of their own; differences in working days use the project calendar."""
    import_id = imp["b07"]["detail"]["id"]
    detail, data = storage.load_detail(import_id), storage.load_data(import_id)
    edited = data.model_copy(deep=True)
    task = next(a for a in edited.activities if a.activity_id == "33")
    assert task.calendar_id is None
    task.original_duration_hours += 16
    result = compare.compare(detail, data, detail, edited)
    change = result.changed_activities[0].changes["original_duration"]
    assert (change.difference_hours, change.difference_working_days, change.hours_per_working_day) == (16, 2, 8)
    assert result.changed_activities[0].changes  # the 'calendar' field itself is not reported as changed
    assert "calendar" not in result.changed_activities[0].changes
    assert any("project calendar" in n for n in result.notes)


def test_old_ms_project_import_gets_a_note(imp):
    """An MS Project import stored before activity_id held the Unique ID: compare says so."""
    import_id = imp["b07"]["detail"]["id"]
    detail, data = storage.load_detail(import_id), storage.load_data(import_id)
    old = detail.model_copy(deep=True)
    old.project.activity_id_source = None
    notes = " ".join(compare.compare(old, data, detail, data).notes)
    assert "imported before activity_id held the Unique ID" in notes


# ---------------------------------------------------------------- suggestions

def test_ms_project_suggestions_need_matching_names(client, tmp_path):
    """Unique IDs start at 1 in every file, so without a project ID an activity only counts as shared
    when its name matches too. The two b4ubuild files match 100%; construction-build doesn't match."""
    b07, b2k, cb = upload(client, B07), upload(client, B2K), upload(client, CB_MPP)
    r = client.post("/api/projects", json={"import_id": b07["id"]})
    assert r.status_code == 201, r.text
    project_id = r.json()["id"]

    same = client.get(f"/api/imports/{b2k['id']}/project-suggestions").json()["suggestions"]
    mine = next(x for x in same if x["project_id"] == project_id)
    assert mine["matched_on"] == "activity_id_and_name" and mine["project_id_match"] is False
    assert (mine["shared_activity_ids_percent"], mine["shared_activity_ids"]) == (100.0, 55)

    shared_uids = {a["activity_id"] for a in client.get(f"/api/imports/{cb['id']}/activities").json()} & \
                  {a["activity_id"] for a in client.get(f"/api/imports/{b07['id']}/activities").json()}
    assert shared_uids  # the IDs alone would overlap ...
    other = client.get(f"/api/imports/{cb['id']}/project-suggestions").json()["suggestions"]
    assert project_id not in {x["project_id"] for x in other}  # ... but no names match
