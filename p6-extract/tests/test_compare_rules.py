"""Compare rules added after the MS Project tests: fields one file doesn't store, unused resource
calendars, task_id in compare/variance results, and the identical-file warning."""
from pathlib import Path

import pytest

from app import compare, projects, storage

from .conftest import upload

FILES = Path(__file__).resolve().parent.parent / "sample-files"
B07, B2K = FILES / "b4ubuild_sample_07.mpp", FILES / "b4ubuild_sample_2k-03.mpp"
CB_MPP, CB_XML = FILES / "construction-build.mpp", FILES / "construction-build.xml"


def _load(import_id):
    return storage.load_detail(import_id), storage.load_data(import_id)


def _renamed(detail, filename):
    return detail.model_copy(update={"filename": filename})


@pytest.fixture(scope="module")
def p6(import_id):
    return _load(import_id)


@pytest.fixture(scope="module")
def cb(client):
    return _load(upload(client, CB_MPP)["id"])


@pytest.fixture(scope="module")
def b07(client):
    return _load(upload(client, B07)["id"])


# ---------------------------------------------------------------- 1. fields one file doesn't store

def test_field_null_everywhere_in_one_file_is_not_compared(p6):
    detail, data = p6
    new = data.model_copy(deep=True)
    for a in new.activities:
        a.remaining_duration_hours = None
    new.activities[0].original_duration_hours += 8
    result = compare.compare(_renamed(detail, "a.xer"), data, _renamed(detail, "b.xer"), new)
    assert all("remaining_duration" not in c.changes for c in result.changed_activities)
    assert "original_duration" in result.changed_activities[0].changes  # other fields still compared
    assert [n for n in result.notes if "is not compared:" in n] == [
        "remaining_duration is not compared: 'b.xer' doesn't store it (null on every activity), "
        "while 'a.xer' has it on every activity."]


def test_field_present_on_some_activities_is_still_compared(p6):
    """First progress: no actual starts in 'from', one in 'to'. That is a change, not a missing field."""
    detail, data = p6
    new = data.model_copy(deep=True)
    assert all(a.actual_start is None for a in data.activities)
    new.activities[0].actual_start = new.activities[0].start
    result = compare.compare(detail, data, detail, new)
    assert result.changed_activities[0].changes["actual_start"].to == new.activities[0].start
    assert not any("is not compared:" in n for n in result.notes)


def test_field_null_in_both_files_gives_no_note(p6):
    detail, data = p6
    assert all(a.actual_finish is None for a in data.activities)
    result = compare.compare(detail, data, detail, data.model_copy(deep=True))
    assert result.changed_activities == [] and not any("is not compared:" in n for n in result.notes)


def test_p6_compare_has_no_unstored_field_notes(client, import_id, xer_v2_import):
    c = client.get("/api/compare", params={"from": import_id, "to": xer_v2_import["id"]}).json()
    assert not any("is not compared:" in n or "Resource calendars" in n for n in c["notes"])
    assert c["summary"]["activities_changed"] == 89


# ---------------------------------------------------------------- 2. resource calendars

def _resource(data, name):
    return next(c for c in data.calendars if c.name == name and c.type == "RESOURCE")


def test_unused_resource_calendars_not_reported(cb):
    detail, data = cb
    new = data.model_copy(deep=True)
    new.calendars = [c for c in new.calendars if c.type != "RESOURCE"]  # all 12 gone
    _resource(data, "Site manager")  # exists in 'from'
    result = compare.compare(detail, data, detail, new)
    assert result.calendars.removed == [] and result.calendars.changed == []
    assert "Resource calendars that no activity uses are not compared (12 in 'from', 0 in 'to')." in result.notes


def test_resource_calendar_used_by_an_activity_is_reported(cb):
    detail, data = cb
    old = data.model_copy(deep=True)
    site = _resource(old, "Site manager")
    task = next(a for a in old.activities if a.activity_id == "5")
    task.calendar_id = site.unique_id  # task 5 now uses a resource calendar in 'from'
    new = data.model_copy(deep=True)
    new.calendars = [c for c in new.calendars if c.type != "RESOURCE"]
    result = compare.compare(detail, old, detail, new)
    assert [c.name for c in result.calendars.removed] == ["Site manager"]
    assert "Resource calendars that no activity uses are not compared (11 in 'from', 0 in 'to')." in result.notes
    change = next(c for c in result.changed_activities if c.activity_id == "5")
    assert change.changes["calendar"].from_ == "Site manager" and change.changes["calendar"].to is None


def test_resource_calendar_content_change(cb):
    """Changed content: not reported while no activity uses it; reported once one does."""
    detail, data = cb
    new = data.model_copy(deep=True)
    crane = _resource(new, "Tower crane")
    crane.working_week[0].working = not crane.working_week[0].working
    assert compare.compare(detail, data, detail, new).calendars.changed == []
    next(a for a in new.activities if a.activity_id == "10").calendar_id = crane.unique_id
    result = compare.compare(detail, data, detail, new)
    assert [c.name for c in result.calendars.changed] == ["Tower crane"]
    assert result.calendars.changed[0].working_week_changed is True


def test_unused_non_resource_calendar_still_reported(p6):
    """Behaviour for other calendars is unchanged: an unused project calendar that disappears is removed."""
    detail, data = p6
    used = {a.calendar_id for a in data.activities}
    unused = [c for c in data.calendars if c.unique_id not in used]
    assert unused and all(c.type != "RESOURCE" for c in unused)
    new = data.model_copy(deep=True)
    new.calendars = [c for c in new.calendars if c.unique_id in used]
    result = compare.compare(detail, data, detail, new)
    assert sorted(c.name for c in result.calendars.removed) == sorted(c.name for c in unused)


def test_b4ubuild_duplicate_resource_calendar_no_longer_noted(client):
    a, b = upload(client, B2K), upload(client, B07)
    c = client.get("/api/compare", params={"from": a["id"], "to": b["id"]}).json()
    assert not any("Concrete Subcontractor" in n for n in c["notes"])
    assert "Resource calendars that no activity uses are not compared (60 in 'from', 60 in 'to')." in c["notes"]
    assert c["calendars"] == {"added": [], "removed": [], "changed": [], "ambiguous": []}


# ---------------------------------------------------------------- 3. task_id in results

def test_task_id_in_changed_added_removed_and_unmatched(b07):
    detail, data = b07
    new = data.model_copy(deep=True)
    by_id = {a.activity_id: a for a in new.activities}
    by_id["275"].original_duration_hours += 8                      # changed (row 10)
    new.activities.remove(by_id["290"])                             # removed (row 8)
    extra = by_id["33"].model_copy(update={"activity_id": "9999", "unique_id": 9999, "task_id": 63})
    new.activities.append(extra)                                    # added
    by_id["37"].activity_id = "36"                                  # duplicate -> unmatched (rows 60, 58)
    result = compare.compare(detail, data, detail, new)
    changed = {c.activity_id: c.task_id for c in result.changed_activities}
    assert changed["275"] == 10
    # "37" was given the ID "36", so it is also gone from 'to'
    assert [(r.activity_id, r.task_id) for r in result.removed_activities] == [("290", 8), ("37", 60)]
    assert [(r.activity_id, r.task_id) for r in result.added_activities] == [("9999", 63)]
    unmatched = sorted((u.side, u.activity_id, u.task_id) for u in result.unmatched_activities)
    # 'from' row 58 too: its ID is duplicated in the other import
    assert unmatched == [("from", "36", 58), ("to", "36", 58), ("to", "36", 60)]


def test_task_id_in_variance(client):
    imp = upload(client, CB_MPP)
    v = client.get(f"/api/imports/{imp['id']}/variance").json()
    assert [(c["activity_id"], c["task_id"]) for c in v["changed_activities"]] == [("43", 43)]


def test_task_id_null_for_p6(client, import_id, xer_v2_import):
    c = client.get("/api/compare", params={"from": import_id, "to": xer_v2_import["id"]}).json()
    assert {x["task_id"] for x in c["changed_activities"]} == {None}


def test_task_id_null_for_p6_refs(p6):
    detail, data = p6
    new = data.model_copy(deep=True)
    new.activities.pop(0)
    result = compare.compare(detail, data, detail, new)
    assert result.removed_activities[0].task_id is None


# ---------------------------------------------------------------- 4. identical file

IDENTICAL = "This file is identical to version {n}. Check that it is the update you meant to add."


def test_identical_file_warning_same_file_twice(client):
    first = upload(client, CB_MPP)
    again = upload(client, CB_MPP, name="construction-build (copy).mpp")  # same bytes, other name
    assert first["id"] != again["id"]
    project = client.post("/api/projects", json={"import_id": first["id"]}).json()
    s = client.get(f"/api/imports/{again['id']}/project-suggestions").json()["suggestions"]
    mine = next(x for x in s if x["project_id"] == project["id"])
    assert mine["identical_to_latest"] is True
    r = client.post(f"/api/projects/{project['id']}/versions", json={"import_id": again["id"]})
    assert r.status_code == 201  # a warning, not an error
    assert IDENTICAL.format(n=1) in r.json()["warnings"]
    assert r.json()["version"]["number"] == 2


def test_no_identical_warning_for_different_files(client):
    mpp, xml = upload(client, CB_MPP), upload(client, CB_XML)
    project = client.post("/api/projects", json={"import_id": mpp["id"]}).json()
    s = client.get(f"/api/imports/{xml['id']}/project-suggestions").json()["suggestions"]
    mine = next(x for x in s if x["project_id"] == project["id"])
    assert mine["identical_to_latest"] is False
    assert mine["shared_activity_ids_percent"] == 100.0  # same programme, different bytes
    r = client.post(f"/api/projects/{project['id']}/versions", json={"import_id": xml["id"]})
    assert r.status_code == 201
    assert not any("identical" in w for w in r.json()["warnings"])


def test_identical_checks_the_latest_version_only(client):
    """Version 1 = A, version 2 = B, then A again: A differs from the latest (B), so no warning."""
    a1, b, a2 = upload(client, B07), upload(client, B2K), upload(client, B07)
    project = client.post("/api/projects", json={"import_id": a1["id"]}).json()
    client.post(f"/api/projects/{project['id']}/versions", json={"import_id": b["id"]})
    r = client.post(f"/api/projects/{project['id']}/versions", json={"import_id": a2["id"]})
    assert not any("identical" in w for w in r.json()["warnings"])


def test_identical_unknown_when_source_missing(client, monkeypatch):
    first, again = upload(client, B07), upload(client, B07)
    project = client.post("/api/projects", json={"import_id": first["id"]}).json()
    monkeypatch.setattr(storage, "source_sha256", lambda import_id: None)
    s = client.get(f"/api/imports/{again['id']}/project-suggestions").json()["suggestions"]
    assert next(x for x in s if x["project_id"] == project["id"])["identical_to_latest"] is None
    r = client.post(f"/api/projects/{project['id']}/versions", json={"import_id": again["id"]})
    assert not any("identical" in w for w in r.json()["warnings"])


def test_source_sha256(client):
    a, b, c = upload(client, B07), upload(client, B07), upload(client, B2K)
    assert storage.source_sha256(a["id"]) == storage.source_sha256(b["id"]) != storage.source_sha256(c["id"])
    assert len(storage.source_sha256(a["id"])) == 64
    assert projects._identical(a["id"], b["id"]) is True
