"""The revised Cleopatra programme as P6 XML (with the original as its baseline) and as XER
(which can't hold a baseline). Values are checked against the raw files."""
import xml.etree.ElementTree as ET
from datetime import datetime

from .conftest import V2_XER, V2_XML
from .xer_raw import read_tables, xer_date, xer_float

NS = {"p": "http://xmlns.oracle.com/Primavera/P6Professional/V25.12/API/BusinessObjects"}


def _activities(client, import_id):
    return {a["activity_id"]: a for a in client.get(f"/api/imports/{import_id}/activities").json()}


def _raw_xml_activities(tag):
    """Activities of <Project> or <BaselineProject> in the raw XML, by Activity ID."""
    project = ET.parse(V2_XML).getroot().find(f"p:{tag}", NS)
    result = {}
    for a in project.findall("p:Activity", NS):
        get = lambda k: a.findtext(f"p:{k}", namespaces=NS)  # noqa: E731
        result[get("Id")] = {
            "start": datetime.fromisoformat(get("StartDate")),
            "finish": datetime.fromisoformat(get("FinishDate")),
            "duration": float(get("PlannedDuration")),  # hours in P6 XML
        }
    return result


# ---------------------------------------------------------------- P6 XML with baseline

def test_xml_has_baseline(xml_import):
    assert xml_import["project"]["file_type"] == "PMXML"
    assert xml_import["project"]["unique_id"] == 4507
    assert xml_import["project"]["baseline_project_id"] == 4510  # CurrentBaselineProjectObjectId
    assert xml_import["project"]["finish"] == "2011-04-05T16:00:00"  # ScheduledFinishDate
    assert xml_import["summary"]["has_baseline"] is True
    assert xml_import["summary"]["activities"] == 92
    assert xml_import["summary"]["relationships"] == 107
    assert not any("no baseline project" in w for w in xml_import["warnings"])
    assert not any("links to baseline project" in w for w in xml_import["warnings"])


def test_xml_a1050_against_baseline(client, xml_import):
    a = _activities(client, xml_import["id"])["A1050"]
    assert a["start"] == "2010-06-27T08:00:00"
    assert a["finish"] == "2010-07-19T16:00:00"
    assert a["original_duration_hours"] == 160.0
    assert a["baseline_start"] == "2010-06-27T08:00:00"
    assert a["baseline_finish"] == "2010-07-03T16:00:00"
    assert a["baseline_duration_hours"] == 48.0
    assert a["original_duration_hours"] - a["baseline_duration_hours"] == 112.0  # +14 days of 8 h


def test_xml_values_match_raw_file(client, xml_import):
    acts = _activities(client, xml_import["id"])
    current, baseline = _raw_xml_activities("Project"), _raw_xml_activities("BaselineProject")
    assert set(acts) == set(current) == set(baseline)
    for aid, a in acts.items():
        assert datetime.fromisoformat(a["start"]) == current[aid]["start"]
        assert datetime.fromisoformat(a["finish"]) == current[aid]["finish"]
        assert a["original_duration_hours"] == current[aid]["duration"]
        assert datetime.fromisoformat(a["baseline_start"]) == baseline[aid]["start"]
        assert datetime.fromisoformat(a["baseline_finish"]) == baseline[aid]["finish"]
        assert a["baseline_duration_hours"] == baseline[aid]["duration"]


def test_xml_matches_xer_of_same_programme(client, xml_import, xer_v2_import):
    """P6 XML stores no float or critical flag, so MPXJ calculates them. They must equal
    the values P6 wrote into the XER export of the same programme."""
    xml_acts = _activities(client, xml_import["id"])
    xer_acts = _activities(client, xer_v2_import["id"])
    assert set(xml_acts) == set(xer_acts)
    fields = ["start", "finish", "early_start", "early_finish", "late_start", "late_finish",
              "original_duration_hours", "remaining_duration_hours",
              "total_float_hours", "free_float_hours", "critical", "status"]
    for aid in xer_acts:
        for field in fields:
            assert xml_acts[aid][field] == xer_acts[aid][field], (aid, field)


# ---------------------------------------------------------------- P6 XER of the revised programme

def test_xer_v2_has_no_baseline(client, xer_v2_import):
    """The XER links to baseline project 4510 but can't contain it."""
    assert xer_v2_import["project"]["baseline_project_id"] == 4510
    assert xer_v2_import["summary"]["has_baseline"] is False
    assert any("links to baseline project 4510" in w and "not included" in w
               for w in xer_v2_import["warnings"])
    for a in _activities(client, xer_v2_import["id"]).values():
        assert a["baseline_start"] is None
        assert a["baseline_finish"] is None
        assert a["baseline_duration_hours"] is None


def test_xer_without_baseline_link_has_no_link_warning(imported):
    """v1 doesn't link to a baseline project: only the existing 'no baseline project' warning."""
    assert imported["project"]["baseline_project_id"] is None
    assert not any("links to baseline project" in w for w in imported["warnings"])


def test_xer_v2_a1050_matches_raw_file(client, xer_v2_import):
    raw = read_tables(str(V2_XER))
    row = next(r for r in raw["TASK"] if r["task_code"] == "A1050")
    a = _activities(client, xer_v2_import["id"])["A1050"]
    assert a["original_duration_hours"] == xer_float(row["target_drtn_hr_cnt"]) == 160.0
    assert datetime.fromisoformat(a["start"]) == xer_date(row["early_start_date"])
    assert datetime.fromisoformat(a["finish"]) == xer_date(row["early_end_date"])
    assert a["total_float_hours"] == xer_float(row["total_float_hr_cnt"]) == 0.0
    assert a["critical"] is True
    assert datetime.fromisoformat(xer_v2_import["project"]["finish"]) == xer_date(raw["PROJECT"][0]["scd_end_date"])
