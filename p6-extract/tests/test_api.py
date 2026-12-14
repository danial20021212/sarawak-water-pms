"""Uploads the cleopatra XER and checks the API against values in the file."""
from datetime import date, datetime
from pathlib import Path

import pytest

from app import config, storage

from .conftest import SAMPLE
from .xer_raw import PRED_TYPES, STATUSES, TASK_TYPES, read_tables, xer_date, xer_float

RAW = read_tables(str(SAMPLE))


def dt(value):
    return datetime.fromisoformat(value) if value else None


def by_activity_id(activities):
    return {a["activity_id"]: a for a in activities}


# ---------------------------------------------------------------- health / import

def test_health(client):
    body = client.get("/api/health").json()
    assert body["status"] == "ok"
    assert body["java_version"]
    assert body["mpxj_version"]


def test_import_project_info(imported):
    project = imported["project"]
    assert imported["filename"] == "cleopatra elmohandesen.xer"
    assert project["unique_id"] == 799
    assert project["project_id"] == "Mohndsen required pl"
    assert project["name"] == "Cleopatra elmohandeseen"
    assert project["file_type"] == "XER"
    assert project["data_date"] == "2010-06-20T00:00:00"  # last_recalc_date
    assert project["planned_start"] == "2010-06-20T00:00:00"  # plan_start_date
    assert project["finish"] == "2011-03-22T16:00:00"  # scd_end_date
    assert project["must_finish_by"] is None  # plan_end_date is empty
    assert project["default_calendar_id"] == 866
    assert project["baseline_project_id"] is None
    assert "total float" in project["critical_rule"]


def test_import_summary_counts(imported):
    s = imported["summary"]
    assert s["activities"] == len(RAW["TASK"]) == 92
    assert s["milestones"] == 3
    assert s["wbs_nodes"] == len(RAW["PROJWBS"]) == 18
    assert s["relationships"] == len(RAW["TASKPRED"]) == 107
    assert s["relationships_by_type"] == {"FS": 81, "SS": 26, "FF": 0, "SF": 0}
    assert s["calendars"] == len(RAW["CALENDAR"]) == 2
    assert s["critical_activities"] == 87
    assert s["activities_by_status"] == {"NOT_STARTED": 92}
    assert s["resources"] == 0
    assert s["resource_assignments"] == 0
    assert s["has_baseline"] is False
    assert s["has_actual_dates"] is False
    assert s["has_progress"] is False


def test_import_warnings(imported):
    text = " ".join(imported["warnings"])
    assert "no baseline project" in text
    assert "no resources" in text
    assert "%E" not in text  # the file is complete


def test_list_and_get_import(client, import_id, imported):
    ids = [i["id"] for i in client.get("/api/imports").json()]
    assert import_id in ids
    assert client.get(f"/api/imports/{import_id}").json() == imported


# ---------------------------------------------------------------- activities

def test_activities_match_raw_file(client, import_id):
    activities = {a["unique_id"]: a for a in client.get(f"/api/imports/{import_id}/activities").json()}
    assert len(activities) == 92
    for row in RAW["TASK"]:
        a = activities[int(row["task_id"])]
        assert a["activity_id"] == row["task_code"]
        assert a["name"] == row["task_name"]
        assert a["wbs_id"] == int(row["wbs_id"])
        assert a["calendar_id"] == int(row["clndr_id"])
        assert a["type"] == TASK_TYPES[row["task_type"]]
        assert a["status"] == STATUSES[row["status_code"]]
        assert a["is_milestone"] == (row["task_type"] in ("TT_Mile", "TT_FinMile"))
        assert dt(a["early_start"]) == xer_date(row["early_start_date"])
        assert dt(a["early_finish"]) == xer_date(row["early_end_date"])
        assert dt(a["late_start"]) == xer_date(row["late_start_date"])
        assert dt(a["late_finish"]) == xer_date(row["late_end_date"])
        assert dt(a["planned_start"]) == xer_date(row["target_start_date"])
        assert dt(a["planned_finish"]) == xer_date(row["target_end_date"])
        assert dt(a["actual_start"]) == xer_date(row["act_start_date"])
        assert dt(a["actual_finish"]) == xer_date(row["act_end_date"])
        assert a["original_duration_hours"] == xer_float(row["target_drtn_hr_cnt"])
        assert a["remaining_duration_hours"] == xer_float(row["remain_drtn_hr_cnt"])
        assert a["total_float_hours"] == xer_float(row["total_float_hr_cnt"])
        assert a["free_float_hours"] == xer_float(row["free_float_hr_cnt"])
        # Project rule: critical = total float <= 0h (CT_TotFloat, threshold 0)
        assert a["critical"] == (float(row["total_float_hr_cnt"]) <= 0)


def test_no_invented_values(client, import_id):
    for a in client.get(f"/api/imports/{import_id}/activities").json():
        assert a["baseline_start"] is None
        assert a["baseline_finish"] is None
        assert a["baseline_duration_hours"] is None
        assert a["actual_start"] is None
        assert a["actual_finish"] is None
        assert a["actual_duration_hours"] is None  # not 0


def test_sample_activities(client, import_id):
    acts = by_activity_id(client.get(f"/api/imports/{import_id}/activities").json())

    a = acts["A1050"]
    assert a["name"] == "Form work for columns"
    assert a["wbs_code"] == "Mohndsen required pl.1.-2 L"
    assert a["start"] == "2010-06-27T08:00:00"
    assert a["finish"] == "2010-07-03T16:00:00"
    assert a["late_start"] == "2010-06-28T08:00:00"
    assert a["late_finish"] == "2010-07-04T16:00:00"
    assert a["original_duration_hours"] == 48.0
    assert a["total_float_hours"] == 8.0
    assert a["free_float_hours"] == 0.0
    assert a["critical"] is False
    assert a["percent_complete"] == 0.0

    m = acts["A1000"]
    assert m["name"] == "start project"
    assert m["type"] == "START_MILESTONE" and m["is_milestone"] is True
    assert m["start"] == m["finish"] == "2010-06-20T08:00:00"
    assert m["original_duration_hours"] == 0.0
    assert m["critical"] is True

    f = acts["A1010"]
    assert f["type"] == "FINISH_MILESTONE"
    assert f["finish"] == "2010-06-28T16:00:00"
    assert f["late_finish"] == "2011-03-22T16:00:00"
    assert f["total_float_hours"] == 1752.0


# ---------------------------------------------------------------- relationships

def test_relationships_match_raw_file(client, import_id):
    rels = {r["unique_id"]: r for r in client.get(f"/api/imports/{import_id}/relationships").json()}
    assert len(rels) == 107
    for row in RAW["TASKPRED"]:
        r = rels[int(row["task_pred_id"])]
        assert r["predecessor_id"] == int(row["pred_task_id"])
        assert r["successor_id"] == int(row["task_id"])
        assert r["type"] == PRED_TYPES[row["pred_type"]]
        assert r["lag_hours"] == float(row["lag_hr_cnt"])


def test_sample_relationships(client, import_id):
    rels = client.get(f"/api/imports/{import_id}/relationships").json()
    pairs = {(r["predecessor_activity_id"], r["successor_activity_id"]): r for r in rels}

    ss = pairs[("A1050", "A1060")]
    assert ss["type"] == "SS" and ss["lag_hours"] == 16.0

    negative = [r for r in rels if r["lag_hours"] < 0]
    assert len(negative) == 1
    assert negative[0]["predecessor_activity_id"] == "A1190"
    assert negative[0]["successor_activity_id"] == "A1191"
    assert negative[0]["type"] == "FS"
    assert negative[0]["lag"] == -16.0 and negative[0]["lag_unit"] == "HOURS"


# ---------------------------------------------------------------- WBS

def _walk(nodes):
    for n in nodes:
        yield n
        yield from _walk(n["children"])


def test_wbs_tree(client, import_id):
    tree = client.get(f"/api/imports/{import_id}/wbs").json()
    assert len(tree) == 1
    root = tree[0]
    assert root["unique_id"] == 11135 and root["name"] == "Cleopatra elmohandeseen"
    assert [c["short_code"] for c in root["children"]] == ["GEN", "ENG", "1"]

    nodes = list(_walk(tree))
    assert len(nodes) == 18
    raw = {int(r["wbs_id"]): r for r in RAW["PROJWBS"]}
    for n in nodes:
        row = raw[n["unique_id"]]
        assert n["name"] == row["wbs_name"]
        assert n["short_code"] == row["wbs_short_name"]
        expected_parent = None if row["proj_node_flag"] == "Y" else int(row["parent_wbs_id"])
        assert n["parent_id"] == expected_parent
    assert sum(n["activity_count"] for n in nodes) == 92

    construction = next(n for n in nodes if n["unique_id"] == 11137)
    assert len(construction["children"]) == 14


# ---------------------------------------------------------------- calendars

def test_calendars(client, import_id):
    cals = {c["unique_id"]: c for c in client.get(f"/api/imports/{import_id}/calendars").json()}
    assert set(cals) == {850, 866}

    base, project = cals[850], cals[866]
    assert base["name"] == "Gama projects calender" and base["type"] == "GLOBAL"
    assert base["base_calendar_id"] is None and base["is_project_default"] is False
    assert project["name"] == "Elmohandeseen Building" and project["type"] == "PROJECT"
    assert project["base_calendar_id"] == 850 and project["base_calendar_name"] == "Gama projects calender"
    assert project["is_project_default"] is True

    for cal in (base, project):
        assert cal["hours_per_day"] == 8.0
        week = {d["day"]: d for d in cal["working_week"]}
        assert week["FRIDAY"]["working"] is False and week["FRIDAY"]["hours"] == []
        for day in ("SATURDAY", "SUNDAY", "MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY"):
            assert week[day]["working"] is True
            assert week[day]["hours"] == [{"start": "08:00", "end": "16:00"}]


def test_calendar_holidays(client, import_id):
    cals = {c["unique_id"]: c for c in client.get(f"/api/imports/{import_id}/calendars").json()}
    base, project = cals[850], cals[866]

    # Exceptions in the file are Excel-style serial dates, e.g. d|40429 = 2010-09-08
    base_days = ["2010-09-08", "2010-09-09", "2010-11-15", "2010-11-16", "2010-11-17", "2010-11-18"]
    own_days = ["2010-09-11", "2010-09-12", "2010-11-13", "2010-11-14",
                "2010-11-15", "2010-11-16", "2010-11-17", "2010-11-18"]

    assert [h["from_date"] for h in base["holidays"]] == base_days
    assert base["inherited_holidays"] == []
    assert [h["from_date"] for h in project["holidays"]] == own_days
    assert [h["from_date"] for h in project["inherited_holidays"]] == base_days
    assert all(h["calendar_id"] == 850 for h in project["inherited_holidays"])
    assert all(h["working"] is False for h in project["holidays"] + project["inherited_holidays"])

    combined = project["non_working_dates"]
    assert [d["date"] for d in combined] == sorted(set(base_days + own_days))
    assert len(combined) == 10
    inherited = [d["date"] for d in combined if d["inherited"]]
    assert inherited == ["2010-09-08", "2010-09-09"]  # 11-15..11-18 are also defined on the project calendar
    assert date.fromisoformat(combined[0]["date"]) == date(2010, 9, 8)


# ---------------------------------------------------------------- errors

def _upload(client, name, content: bytes):
    return client.post("/api/import", files={"file": (name, content, "application/octet-stream")})


def _folders():
    return {p.name for p in storage.imports_dir().iterdir()}


def test_unsupported_extension(client):
    r = _upload(client, "plan.pdf", b"%PDF-1.4")
    assert r.status_code == 415
    assert "Unsupported file type" in r.json()["detail"]


def test_empty_file(client):
    r = _upload(client, "empty.xer", b"")
    assert r.status_code == 400
    assert "empty" in r.json()["detail"]


def test_garbage_file(client):
    r = _upload(client, "broken.xer", b"this is not a schedule file")
    assert r.status_code == 422
    assert "not recognised" in r.json()["detail"]


def test_truncated_xer(client):
    r = _upload(client, "truncated.xer", SAMPLE.read_bytes()[:3000])
    assert r.status_code == 422
    assert "no activities" in r.json()["detail"]


def test_file_too_large(client, monkeypatch):
    monkeypatch.setattr(config, "MAX_UPLOAD_MB", 0.01)  # about 10 KB; the sample is 57 KB
    r = _upload(client, "big.xer", SAMPLE.read_bytes())
    assert r.status_code == 413
    assert "limit" in r.json()["detail"]


def test_failed_imports_leave_no_files(client):
    before = _folders()
    _upload(client, "broken.xer", b"not a schedule")
    _upload(client, "empty.xer", b"")
    _upload(client, "truncated.xer", SAMPLE.read_bytes()[:3000])
    assert _folders() == before


@pytest.mark.parametrize("path", ["activities", "wbs", "relationships", "calendars", ""])
def test_unknown_import_404(client, path):
    url = "/api/imports/0123456789abcdef0123456789abcdef" + (f"/{path}" if path else "")
    r = client.get(url)
    assert r.status_code == 404
    assert "not found" in r.json()["detail"]


def test_invalid_import_id_404(client):
    assert client.get("/api/imports/not-a-valid-id/activities").status_code == 404


def test_cors_for_react_dev_server(client):
    r = client.get("/api/health", headers={"Origin": "http://localhost:5173"})
    assert r.headers["access-control-allow-origin"] == "http://localhost:5173"
    r = client.get("/api/health", headers={"Origin": "http://evil.example"})
    assert "access-control-allow-origin" not in r.headers


def test_uploaded_file_is_stored(import_id):
    folder = Path(config.STORAGE_DIR) / "imports" / import_id
    assert (folder / "source.xer").read_bytes() == SAMPLE.read_bytes()
    assert (folder / "meta.json").is_file()
    assert (folder / "data.json").is_file()
