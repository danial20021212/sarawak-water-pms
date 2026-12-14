"""Projects and versions: create, append, list, compare with the previous version, suggestions.

Each test module shares one storage folder, so these tests upload their own copies of the
Cleopatra files (every upload is a new import) and look only at the projects they create."""
import json

import pytest

from app import projects

from .conftest import SAMPLE, V2_XER, V2_XML, upload
from .xer_edit import XerFile

MISSING = "0123456789abcdef0123456789abcdef"


def _create(client, import_id, **extra):
    r = client.post("/api/projects", json={"import_id": import_id, **extra})
    assert r.status_code == 201, r.text
    return r.json()


def _add(client, project_id, import_id, **extra):
    return client.post(f"/api/projects/{project_id}/versions", json={"import_id": import_id, **extra})


@pytest.fixture(scope="module")
def history(client):
    """A project with v1 XER (version 1), v2 XER (version 2) and v2 XML (version 3)."""
    v1, v2, xml = upload(client, SAMPLE), upload(client, V2_XER), upload(client, V2_XML)
    created = _create(client, v1["id"], label="Original programme")
    suggestions = client.get(f"/api/imports/{v2['id']}/project-suggestions").json()
    added = _add(client, created["id"], v2["id"], label="Revision 1")
    assert added.status_code == 201, added.text
    added_xml = _add(client, created["id"], xml["id"])
    assert added_xml.status_code == 201, added_xml.text
    return {"v1": v1, "v2": v2, "xml": xml, "created": created, "suggestions": suggestions,
            "added": added.json(), "added_xml": added_xml.json(), "project_id": created["id"]}


# ---------------------------------------------------------------- create / add / list / get

def test_create_project(history):
    p = history["created"]
    assert p["name"] == "Cleopatra elmohandeseen"
    assert p["p6_project_id"] == "Mohndsen required pl"
    assert len(p["versions"]) == 1
    v = p["versions"][0]
    assert v["number"] == 1 and v["import_id"] == history["v1"]["id"]
    assert v["filename"] == "cleopatra elmohandesen.xer"
    assert v["label"] == "Original programme"
    assert v["data_date"] == "2010-06-20T00:00:00"


def test_create_project_with_name(client):
    p = _create(client, upload(client, SAMPLE)["id"], name="Cleopatra tower")
    assert p["name"] == "Cleopatra tower"


def test_add_version(history):
    body = history["added"]
    assert body["version"]["number"] == 2
    assert body["version"]["import_id"] == history["v2"]["id"]
    assert body["version"]["label"] == "Revision 1"
    assert body["warnings"] == []
    assert [v["number"] for v in body["project"]["versions"]] == [1, 2]
    assert history["added_xml"]["version"]["number"] == 3


def test_get_and_list_projects(client, history):
    p = client.get(f"/api/projects/{history['project_id']}").json()
    assert [v["import_id"] for v in p["versions"]] == [history[k]["id"] for k in ("v1", "v2", "xml")]
    listed = {x["id"]: x for x in client.get("/api/projects").json()}
    assert listed[history["project_id"]] == p


def test_project_stored_as_json(history):
    path = projects.projects_dir() / f"{history['project_id']}.json"
    stored = json.loads(path.read_text(encoding="utf-8"))
    assert [v["number"] for v in stored["versions"]] == [1, 2, 3]
    assert not list(projects.projects_dir().glob("*.tmp"))


def test_earlier_imports_are_kept(client, history):
    for key in ("v1", "v2", "xml"):
        assert client.get(f"/api/imports/{history[key]['id']}").status_code == 200
        assert len(client.get(f"/api/imports/{history[key]['id']}/activities").json()) == 92


# ---------------------------------------------------------------- never register twice

def test_same_import_twice_in_project_is_409(client, history):
    r = _add(client, history["project_id"], history["v2"]["id"])
    assert r.status_code == 409
    assert "already version 2 of this project" in r.json()["detail"]
    assert len(client.get(f"/api/projects/{history['project_id']}").json()["versions"]) == 3


def test_import_in_another_project_is_409(client, history):
    other = _create(client, upload(client, SAMPLE)["id"])
    r = _add(client, other["id"], history["v2"]["id"])
    assert r.status_code == 409
    assert "one project only" in r.json()["detail"]
    r = client.post("/api/projects", json={"import_id": history["v1"]["id"]})
    assert r.status_code == 409


# ---------------------------------------------------------------- compare with previous version

def test_compare_version_with_previous(client, history):
    by_version = client.get(f"/api/projects/{history['project_id']}/versions/2/compare").json()
    direct = client.get(f"/api/compare?from={history['v1']['id']}&to={history['v2']['id']}").json()
    assert by_version == direct
    assert by_version["summary"]["input_changed_activity_ids"] == ["A1050"]
    assert by_version["summary"]["project_finish"]["difference_calendar_days"] == 14


def test_compare_same_programme_in_other_format(client, history):
    """Version 3 is the XML export of the same programme as version 2: nothing changed."""
    r = client.get(f"/api/projects/{history['project_id']}/versions/3/compare").json()
    s = r["summary"]
    assert s["activities_changed"] == s["activities_added"] == s["activities_removed"] == 0
    assert r["calendars"]["changed"] == [] and r["wbs"] == {"added": [], "removed": [], "renamed": []}
    assert r["from_import"]["id"] == history["v2"]["id"] and r["to_import"]["id"] == history["xml"]["id"]


def test_compare_first_version_is_400(client, history):
    r = client.get(f"/api/projects/{history['project_id']}/versions/1/compare")
    assert r.status_code == 400
    assert "first version" in r.json()["detail"]


def test_compare_unknown_version_404(client, history):
    assert client.get(f"/api/projects/{history['project_id']}/versions/9/compare").status_code == 404


@pytest.mark.parametrize("path", ["", "/versions/2/compare"])
@pytest.mark.parametrize("project_id", [MISSING, "not-an-id"])
def test_unknown_project_404(client, project_id, path):
    r = client.get(f"/api/projects/{project_id}{path}")
    assert r.status_code == 404


def test_unknown_project_or_import_on_post_404(client, history):
    assert _add(client, MISSING, history["v1"]["id"]).status_code == 404
    assert _add(client, history["project_id"], MISSING).status_code == 404
    assert client.post("/api/projects", json={"import_id": MISSING}).status_code == 404


# ---------------------------------------------------------------- never invent a baseline

def test_versions_do_not_create_a_baseline(client, history):
    """v2.xer has a previous version in the project, but its variance still says it has no baseline."""
    assert client.get(f"/api/imports/{history['v2']['id']}/variance").status_code == 409
    for a in client.get(f"/api/imports/{history['v2']['id']}/activities").json():
        assert a["baseline_start"] is None and a["baseline_duration_hours"] is None


# ---------------------------------------------------------------- warnings

def test_add_version_warnings(client, history, tmp_path):
    """Different P6 project ID and an earlier data date: added, with warnings."""
    x = XerFile(SAMPLE)
    x.rows("PROJECT")[0].update(proj_short_name="Other project", last_recalc_date="2010-06-01 00:00")
    project = _create(client, upload(client, SAMPLE)["id"])
    r = _add(client, project["id"], upload(client, x.write(tmp_path / "other.xer"))["id"])
    assert r.status_code == 201
    text = " ".join(r.json()["warnings"])
    assert "'Other project' differs from the project's 'Mohndsen required pl'" in text
    assert "earlier than version 1" in text


# ---------------------------------------------------------------- suggestions

def test_suggestion_for_next_version(history):
    s = history["suggestions"]
    assert s["import_id"] == history["v2"]["id"]
    assert s["p6_project_id"] == "Mohndsen required pl"
    assert s["already_in_project"] is None
    assert "Nothing is added" in s["note"]
    match = next(x for x in s["suggestions"] if x["project_id"] == history["project_id"])
    assert match["project_id_match"] is True
    assert match["shared_activity_ids_percent"] == 100.0
    assert (match["shared_activity_ids"], match["only_in_import"], match["only_in_project"]) == (92, 0, 0)
    assert match["latest_version"] == 1 and match["latest_import_id"] == history["v1"]["id"]


def test_suggestions_exclude_own_project(client, history):
    s = client.get(f"/api/imports/{history['v2']['id']}/project-suggestions").json()
    assert s["already_in_project"] == history["project_id"]
    assert history["project_id"] not in {x["project_id"] for x in s["suggestions"]}


def test_suggestion_partial_overlap_and_ranking(client, history, tmp_path):
    """Other project ID and 46 of 92 activity IDs renamed: 46 shared of 138 = 33.3%,
    listed after projects whose ID matches."""
    x = XerFile(SAMPLE)
    x.rows("PROJECT")[0]["proj_short_name"] = "Other project"
    for row in x.rows("TASK")[:46]:
        row["task_code"] = "X" + row["task_code"]
    new = upload(client, x.write(tmp_path / "partial.xer"))
    s = client.get(f"/api/imports/{new['id']}/project-suggestions").json()["suggestions"]
    mine = next(x for x in s if x["project_id"] == history["project_id"])
    assert mine["project_id_match"] is False
    assert mine["shared_activity_ids_percent"] == 33.3
    assert (mine["shared_activity_ids"], mine["only_in_import"], mine["only_in_project"]) == (46, 46, 46)
    matches = [x["project_id_match"] for x in s]
    assert matches == sorted(matches, reverse=True)  # ID matches first
    assert client.get(f"/api/projects/{history['project_id']}").json()["versions"][-1]["number"] == 3  # not added


def test_unrelated_file_gets_no_suggestion(client, history, tmp_path):
    x = XerFile(SAMPLE)
    x.rows("PROJECT")[0]["proj_short_name"] = "Unrelated"
    for row in x.rows("TASK"):
        row["task_code"] = "Z" + row["task_code"]
    new = upload(client, x.write(tmp_path / "unrelated.xer"))
    s = client.get(f"/api/imports/{new['id']}/project-suggestions").json()
    assert history["project_id"] not in {x["project_id"] for x in s["suggestions"]}


def test_suggestions_unknown_import_404(client):
    assert client.get(f"/api/imports/{MISSING}/project-suggestions").status_code == 404
