"""Dashboard endpoints: GET /api/projects/{id}/dashboard and GET /api/dashboard.

Expected values come from the compare / variance / activities endpoints, from raw MPXJ values
(msp_raw) or from hand calculation, not from the dashboard code."""
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import config, dashboard
from app.main import app
from app.schemas import (
    Activity,
    ActivityChange,
    DashboardComparison,
    DashboardReference,
    DashboardThresholds,
    DateChange,
)

from .conftest import SAMPLE, V2_XER, V2_XML, upload
from .msp_raw import read_raw
from .xer_edit import XerFile

FILES = Path(__file__).resolve().parent.parent / "sample-files"
CB_MPP, CB_XML = FILES / "construction-build.mpp", FILES / "construction-build.xml"
TODAY = date(2026, 12, 13)
MISSING = "0123456789abcdef0123456789abcdef"


@pytest.fixture(scope="module", autouse=True)
def fixed_today():
    app.dependency_overrides[dashboard.get_today] = lambda: TODAY
    yield
    app.dependency_overrides.pop(dashboard.get_today, None)


@pytest.fixture(autouse=True)
def default_thresholds(monkeypatch):
    monkeypatch.delenv("SCHEDULE_DELAYED_AFTER_DAYS", raising=False)
    monkeypatch.delenv("SCHEDULE_CRITICAL_AFTER_DAYS", raising=False)


def _project(client, *paths) -> str:
    ids = [upload(client, p)["id"] for p in paths]
    r = client.post("/api/projects", json={"import_id": ids[0]})
    assert r.status_code == 201, r.text
    project_id = r.json()["id"]
    for i in ids[1:]:
        r = client.post(f"/api/projects/{project_id}/versions", json={"import_id": i})
        assert r.status_code == 201, r.text
    return project_id


def _dash(client, project_id, version=None) -> dict:
    r = client.get(f"/api/projects/{project_id}/dashboard", params={"version": version} if version else {})
    assert r.status_code == 200, r.text
    return r.json()


def _compare(client, project_id, number) -> dict:
    r = client.get(f"/api/projects/{project_id}/versions/{number}/compare")
    assert r.status_code == 200, r.text
    return r.json()


def _activities(client, import_id) -> dict:
    return {a["activity_id"]: a for a in client.get(f"/api/imports/{import_id}/activities").json()}


def _dt(text: str) -> datetime:
    return datetime.fromisoformat(text)


@pytest.fixture(scope="module")
def cleopatra(client):
    """v1 XER -> v2 XER: finish +14 calendar days, A1050 edited."""
    return _project(client, SAMPLE, V2_XER)


@pytest.fixture(scope="module")
def cb(client):
    """construction-build .mpp (version 1) -> .xml (version 2); both have baseline 0."""
    return _project(client, CB_MPP, CB_XML)


@pytest.fixture(scope="module")
def three(client, tmp_path_factory):
    """v1 XER, v2 XER, and v3 = v2 with: milestone A1010 moved from 2010-06-28 to 2010-07-05,
    milestone A1000 complete, data date 2010-07-01."""
    x = XerFile(V2_XER)
    x.task("A1010").update({f"{k}_date": "2010-07-05 16:00" for k in (
        "early_start", "early_end", "restart", "reend", "target_start", "target_end")})
    x.task("A1000").update(status_code="TK_Complete", act_start_date="2010-06-20 08:00",
                           act_end_date="2010-06-20 08:00", complete_pct_type="CP_Phys", phys_complete_pct="100")
    x.rows("PROJECT")[0]["last_recalc_date"] = "2010-07-01 00:00"
    v3 = x.write(tmp_path_factory.mktemp("dash") / "cleopatra v3.xer")
    return _project(client, SAMPLE, V2_XER, v3)


# ---------------------------------------------------------------- status rule

def _t(delayed, critical):
    return DashboardThresholds(delayed_after_days=delayed, critical_after_days=critical)


@pytest.mark.parametrize("slip, expected", [
    (-10, "on_track"), (0, "on_track"), (4, "on_track"), (5, "on_track"),   # at / below delayed
    (6, "delayed"), (29, "delayed"), (30, "delayed"),                       # one above delayed .. critical
    (31, "critical"), (400, "critical"),                                     # one above critical
    (None, "not_assessed"),
])
def test_status_boundaries(slip, expected):
    assert dashboard._status(slip, _t(5, 30)) == expected


@pytest.mark.parametrize("delayed, critical, expected", [
    ("15", "30", "on_track"),   # slip 14 below the delayed threshold
    ("14", "30", "on_track"),   # exactly at it
    ("13", "30", "delayed"),    # one above it
    ("0", "14", "delayed"),     # exactly at the critical threshold
    ("0", "13", "critical"),    # one above it
    ("14", "14", "on_track"),
])
def test_status_boundaries_through_api(client, cleopatra, monkeypatch, delayed, critical, expected):
    monkeypatch.setenv("SCHEDULE_DELAYED_AFTER_DAYS", delayed)
    monkeypatch.setenv("SCHEDULE_CRITICAL_AFTER_DAYS", critical)
    d = _dash(client, cleopatra)
    assert d["slip_days"] == 14
    assert d["schedule_status"] == expected
    assert d["thresholds"] == {"delayed_after_days": int(delayed), "critical_after_days": int(critical)}
    assert d["status_reason"].startswith({"on_track": "On track", "delayed": "Delayed", "critical": "Critical"}[expected])


def test_earlier_finish_is_on_track(client):
    """v2 first, then v1: the finish moves 14 days earlier."""
    pid = _project(client, V2_XER, SAMPLE)
    d = _dash(client, pid)
    c = _compare(client, pid, 2)["summary"]
    assert d["slip_days"] == -14 and d["schedule_status"] == "on_track"
    assert d["status_reason"] == "On track: the finish is 14 days earlier than version 1."
    a, b = c["activities_delayed"], c["activities_input_changed"]
    assert d["headline"] == (
        f"The finish date has moved 14 days earlier than version 1: 2011-04-05 to 2011-03-22. "
        f"{a} {'activity' if a == 1 else 'activities'} now {'finishes' if a == 1 else 'finish'} later than before "
        f"and {b} {'was' if b == 1 else 'were'} edited by the planner.")


def test_default_thresholds():
    assert config.status_thresholds() == (0, 30)
    assert (config.DEFAULT_DELAYED_AFTER_DAYS, config.DEFAULT_CRITICAL_AFTER_DAYS) == (0, 30)


def test_thresholds_from_environment(monkeypatch):
    monkeypatch.setenv("SCHEDULE_DELAYED_AFTER_DAYS", " 7 ")
    monkeypatch.setenv("SCHEDULE_CRITICAL_AFTER_DAYS", "45")
    assert config.status_thresholds() == (7, 45)


@pytest.mark.parametrize("delayed, critical, message", [
    ("abc", None, "SCHEDULE_DELAYED_AFTER_DAYS='abc' is not valid"),
    ("1.5", None, "SCHEDULE_DELAYED_AFTER_DAYS='1.5' is not valid"),
    ("-1", None, "SCHEDULE_DELAYED_AFTER_DAYS='-1' is not valid"),
    ("", None, "SCHEDULE_DELAYED_AFTER_DAYS='' is not valid"),
    (None, "thirty", "SCHEDULE_CRITICAL_AFTER_DAYS='thirty' is not valid"),
    ("10", "5", "SCHEDULE_CRITICAL_AFTER_DAYS (5) must be greater than or equal to SCHEDULE_DELAYED_AFTER_DAYS (10)"),
    (None, "-3", "SCHEDULE_CRITICAL_AFTER_DAYS='-3' is not valid"),
])
def test_invalid_thresholds_rejected(monkeypatch, delayed, critical, message):
    if delayed is not None:
        monkeypatch.setenv("SCHEDULE_DELAYED_AFTER_DAYS", delayed)
    if critical is not None:
        monkeypatch.setenv("SCHEDULE_CRITICAL_AFTER_DAYS", critical)
    with pytest.raises(config.ConfigError, match=message.replace("(", r"\(").replace(")", r"\)")):
        config.status_thresholds()


def test_invalid_thresholds_stop_startup(monkeypatch):
    monkeypatch.setenv("SCHEDULE_CRITICAL_AFTER_DAYS", "1.5")
    with pytest.raises(config.ConfigError, match="SCHEDULE_CRITICAL_AFTER_DAYS='1.5' is not valid"):
        with TestClient(app):
            pass


def test_critical_equal_to_delayed_is_allowed(monkeypatch):
    monkeypatch.setenv("SCHEDULE_DELAYED_AFTER_DAYS", "10")
    monkeypatch.setenv("SCHEDULE_CRITICAL_AFTER_DAYS", "10")
    assert config.status_thresholds() == (10, 10)


# ---------------------------------------------------------------- no reference / version 1

def test_first_version_without_baseline_is_not_assessed(client):
    pid = _project(client, SAMPLE)
    d = _dash(client, pid)
    assert d["schedule_status"] == "not_assessed" and d["slip_days"] is None
    assert d["reference"] == {"type": None, "version": None, "finish": None}
    assert d["vs_previous"] is None and d["vs_baseline"] is None
    assert d["headline"] == ("This is the first version of Cleopatra elmohandeseen. There is nothing to compare it "
                             "with yet. Add the contractor's next update to see what changed.")
    assert d["status_reason"] == ("Not assessed: this version's file has no baseline and there is no earlier "
                                  "version to compare it with.")
    k = d["kpis"]
    assert (k["activity_count"], k["milestone_count"], k["critical_count"]) == (92, 3, 87)
    assert [k[f] for f in ("delayed_count", "edited_count", "became_critical_count", "no_longer_critical_count")] \
        == [None, None, None, None]
    assert d["needs_attention"] == []
    assert d["upcoming_milestones"] and all(m["finish_change_days"] is None for m in d["upcoming_milestones"])
    assert len(d["versions"]) == 1
    v = d["versions"][0]
    assert (v["finish_change_days"], v["changed_count"], v["edited_count"]) == (None, None, None)


def test_version_one_of_a_longer_project(client, three):
    d = _dash(client, three, 1)
    assert d["version"]["number"] == 1 and d["schedule_status"] == "not_assessed"
    # The project already has later versions: no "add the next update".
    assert d["headline"] == ("This is the first version of Cleopatra elmohandeseen. There is nothing to compare "
                             "it with yet.")
    assert [v["number"] for v in d["versions"]] == [1, 2, 3]


# ---------------------------------------------------------------- reference: baseline first

def test_baseline_takes_priority_over_previous_version(client):
    """v2 XER, then the same programme as P6 XML with the original as its baseline: against the
    previous version nothing moved; against the baseline the finish is 14 days later."""
    pid = _project(client, V2_XER, V2_XML)
    d = _dash(client, pid)
    assert d["vs_previous"]["slip_days"] == 0
    assert d["vs_baseline"]["slip_days"] == 14
    assert d["reference"]["type"] == "baseline" and d["reference"]["version"] is None
    assert d["slip_days"] == 14 and d["schedule_status"] == "delayed"
    variance = client.get(f"/api/imports/{d['version']['import_id']}/variance").json()["summary"]
    assert d["reference"]["finish"] == variance["project_finish"]["from"]
    assert d["kpis"]["delayed_count"] == variance["activities_delayed"]
    assert d["kpis"]["edited_count"] == variance["activities_input_changed"]
    assert d["kpis"]["became_critical_count"] is None and d["kpis"]["no_longer_critical_count"] is None
    assert d["headline"].startswith("The finish date has moved 14 days later than the baseline: "
                                    "2011-03-22 to 2011-04-05. ")
    assert all(a["became_critical"] is None for a in d["needs_attention"])


def test_baseline_used_for_version_one(client, cb):
    d = _dash(client, cb, 1)
    assert d["vs_previous"] is None and d["reference"]["type"] == "baseline"
    assert d["schedule_status"] == "on_track" and d["slip_days"] == 0


# ---------------------------------------------------------------- wording

def _cmp(slip, a, b, old="2027-01-04", new="2027-01-05"):
    return DashboardComparison(version=3, reference_finish=_dt(old + "T17:00:00"),
                               current_finish=_dt(new + "T08:00:00"), slip_days=slip, changed_count=a + b,
                               delayed_count=a, edited_count=b)


def test_headline_singular_and_plural():
    ref = DashboardReference(type="previous_version", version=3)
    assert dashboard._headline("X", ref, _cmp(1, 1, 1), 1, False) == (
        "The finish date has moved 1 day later than version 3: 2027-01-04 to 2027-01-05. "
        "1 activity now finishes later than before and 1 was edited by the planner.")
    assert dashboard._headline("X", ref, _cmp(2, 0, 2), 2, False) == (
        "The finish date has moved 2 days later than version 3: 2027-01-04 to 2027-01-05. "
        "0 activities now finish later than before and 2 were edited by the planner.")
    assert dashboard._headline("X", ref, _cmp(-1, 3, 0), -1, False) == (
        "The finish date has moved 1 day earlier than version 3: 2027-01-04 to 2027-01-05. "
        "3 activities now finish later than before and 0 were edited by the planner.")
    base = DashboardReference(type="baseline")
    assert dashboard._headline("X", base, _cmp(0, 0, 0, new="2027-01-04"), 0, False) == (
        "The finish date is unchanged at 2027-01-04 compared with the baseline.")


@pytest.mark.parametrize("a, b, second", [
    (2, 2, "2 activities now finish later than before and 2 were edited by the planner."),
    (1, 0, "1 activity now finishes later than before and 0 were edited by the planner."),
    (0, 1, "0 activities now finish later than before and 1 was edited by the planner."),
])
def test_unchanged_headline_with_activity_changes(a, b, second):
    """Finish unchanged, but activities moved or were edited: the second sentence is added."""
    for ref, label in ((DashboardReference(type="baseline"), "the baseline"),
                       (DashboardReference(type="previous_version", version=3), "version 3")):
        assert dashboard._headline("X", ref, _cmp(0, a, b, new="2027-01-04"), 0, False) == (
            f"The finish date is unchanged at 2027-01-04 compared with {label}. {second}")


def test_status_reason_wording():
    ref = DashboardReference(type="previous_version", version=2)
    t = _t(5, 30)
    assert dashboard._status_reason("on_track", 3, ref, None, t) == (
        "On track: the finish is 3 days later than version 2, within the 5-day tolerance.")
    assert dashboard._status_reason("delayed", 6, ref, None, t) == (
        "Delayed: the finish is 6 days later than version 2, more than the 5-day tolerance and not more than the "
        "30-day limit for critical.")
    assert dashboard._status_reason("critical", 31, ref, None, t) == (
        "Critical: the finish is 31 days later than version 2, more than the 30-day limit for critical.")
    assert dashboard._status_reason("on_track", 0, ref, None, t) == "On track: the finish is the same as version 2."


def test_reference_without_finish_is_not_assessed():
    ref = DashboardReference(type="previous_version", version=1)
    current = DashboardComparison(version=1, reference_finish=None, current_finish=_dt("2027-01-05T08:00:00"),
                                  slip_days=None, changed_count=0, delayed_count=0, edited_count=0)
    assert dashboard._status_reason("not_assessed", None, ref, current, _t(0, 30)) == (
        "Not assessed: version 1 has no project finish date, so the slip can't be worked out.")
    assert dashboard._headline("X", ref, current, None, False) == (
        "The finish date can't be compared with version 1 because version 1 has no project finish date.")


# ---------------------------------------------------------------- progress (hand-made fixture)

def _act(milestone=False, pct=None, hours=None, **extra):
    return Activity(is_milestone=milestone, critical=False, percent_complete=pct, original_duration_hours=hours,
                    **extra)


def test_progress_buckets_and_weighted_percent():
    data = SimpleNamespace(activities=[
        _act(pct=100, hours=10),     # complete
        _act(pct=50, hours=30),      # in progress
        _act(pct=0, hours=60),       # not started
        _act(pct=None, hours=40),    # unknown: not in the weighting
        _act(pct=20, hours=None),    # in progress, no duration: not in the weighting
        _act(milestone=True, pct=0, hours=0),       # milestones are not counted
        _act(milestone=True, pct=100, hours=0),
    ])
    p = dashboard._progress(data)
    assert p.buckets.model_dump() == {"complete": 1, "in_progress": 2, "not_started": 1, "unknown": 1}
    # (100 x 10 + 50 x 30 + 0 x 60) / (10 + 30 + 60) = 2500 / 100 = 25.0
    assert p.overall_percent == 25.0
    assert "over the 3 of 5 non-milestone activities that have both values (total 100 h)" in p.method


def test_progress_rounds_half_up():
    # (94.3 x 50 + 0 x 50) / 100 = 47.15 -> 47.2 (round() on floats would give 47.1)
    data = SimpleNamespace(activities=[_act(pct=94.3, hours=50), _act(pct=0, hours=50)])
    assert dashboard._progress(data).overall_percent == 47.2


def test_progress_unknown_is_null_not_zero():
    data = SimpleNamespace(activities=[_act(pct=None, hours=8), _act(pct=40, hours=None), _act(milestone=True, pct=0)])
    p = dashboard._progress(data)
    assert p.overall_percent is None
    assert p.buckets.model_dump() == {"complete": 0, "in_progress": 1, "not_started": 0, "unknown": 1}
    assert p.method.endswith("Null: no activity has both values.")
    zero = dashboard._progress(SimpleNamespace(activities=[_act(pct=50, hours=0)]))
    assert zero.overall_percent is None and zero.method.endswith("(their durations add up to 0 h).")


# ---------------------------------------------------------------- needs_attention

def test_needs_attention_order_and_limit(client, cleopatra):
    d = _dash(client, cleopatra)
    result = _compare(client, cleopatra, 2)
    current = _activities(client, d["version"]["import_id"])
    later = [(c["activity_id"], c["change_source"], c["changes"]["finish"]["difference_calendar_days"])
             for c in result["changed_activities"]
             if "finish" in c["changes"] and _dt(c["changes"]["finish"]["to"]) > _dt(c["changes"]["finish"]["from"])]
    assert len(later) == result["summary"]["activities_delayed"] == 85
    assert [(aid, s) for aid, src, s in later if src == "input"] == [("A1050", 16)]  # the only planner edit
    items = d["needs_attention"]
    # A1050 (input, +16) first although 21-day knock-on slips exist; then the rest by slip, ties in schedule order
    assert [(i["activity_id"], i["change_source"], i["finish_slip_days"]) for i in items] == [
        ("A1050", "input", 16), ("A3020", "recalculated", 21), ("A3040", "recalculated", 21),
        ("A3050", "recalculated", 21), ("A3060", "recalculated", 21)]
    rest = [s for aid, src, s in later if src == "recalculated"]
    assert max(rest) == 21 and min(i["finish_slip_days"] for i in items[1:]) >= max(
        s for aid, src, s in later if aid not in {i["activity_id"] for i in items})
    assert [i["activity_id"] for i in items] == [
        aid for aid, _, _ in sorted(later, key=lambda x: (x[1] != "input", -x[2]))][:5]
    became = set(result["summary"]["became_critical"])
    by_id = {c["activity_id"]: c for c in result["changed_activities"]}
    for i in items:
        assert i["became_critical"] == (i["activity_id"] in became)
        assert i["change_source"] == by_id[i["activity_id"]]["change_source"]
        assert i["total_float_hours"] == current[i["activity_id"]]["total_float_hours"]
        assert i["task_id"] is None


def test_needs_attention_input_first_then_slip():
    """Hand-made: inputs first (by slip), then recalculated (by slip), ties in schedule order, max 5;
    an earlier finish is never listed."""
    def change(aid, source, old, new):
        return ActivityChange(activity_id=aid, change_source=source, changes={
            "finish": DateChange(from_=_dt(old + "T08:00:00"), to=_dt(new + "T08:00:00"),
                                 difference_calendar_days=(date.fromisoformat(new) - date.fromisoformat(old)).days)})
    changes = [
        change("R30", "recalculated", "2027-01-01", "2027-01-31"),
        change("I2", "input", "2027-01-01", "2027-01-03"),
        change("R10a", "recalculated", "2027-01-01", "2027-01-11"),
        change("EARLY", "input", "2027-01-10", "2027-01-01"),
        change("I9", "input", "2027-01-01", "2027-01-10"),
        change("R10b", "recalculated", "2027-01-01", "2027-01-11"),
        change("R1", "recalculated", "2027-01-01", "2027-01-02"),
    ]
    a = SimpleNamespace(reference_result=SimpleNamespace(changed_activities=changes),
                        data=SimpleNamespace(activities=[]))
    items = dashboard._needs_attention(a)
    assert [(i.activity_id, i.finish_slip_days) for i in items] == [
        ("I9", 9), ("I2", 2), ("R30", 30), ("R10a", 10), ("R10b", 10)]
    assert all(i.became_critical is None for i in items)  # not a compare result: can't tell


def test_needs_attention_fewer_than_limit(client, cb):
    d = _dash(client, cb)
    assert d["needs_attention"] == [{
        "activity_id": "43", "task_id": 43, "name": "Lift manufacture and delivery", "finish_slip_days": 5,
        "became_critical": None, "change_source": "input",
        "total_float_hours": _activities(client, d["version"]["import_id"])["43"]["total_float_hours"],
    }]


# ---------------------------------------------------------------- upcoming milestones

def test_upcoming_milestones(client, three):
    d = _dash(client, three)
    assert d["version"]["data_date"] == "2010-07-01T00:00:00"
    assert (d["milestones_total"], d["milestones_complete"]) == (3, 1)
    got = {m["activity_id"]: m for m in d["upcoming_milestones"]}
    assert set(got) == {"A1020", "A1010"}                     # A1000 is complete: skipped
    assert [m["activity_id"] for m in d["upcoming_milestones"]] == ["A1020", "A1010"]  # by finish
    assert got["A1020"]["finish"] == "2010-06-20T08:00:00" and got["A1020"]["overdue"] is True
    assert got["A1010"]["finish"] == "2010-07-05T16:00:00" and got["A1010"]["overdue"] is False
    # against version 2: A1010 moved 2010-06-28 -> 2010-07-05
    assert got["A1010"]["finish_change_days"] == 7 and got["A1020"]["finish_change_days"] == 0
    previous = _activities(client, d["versions"][1]["import_id"])
    assert previous["A1010"]["finish"] == "2010-06-28T16:00:00"


def test_milestone_overdue_rules():
    data_date = _dt("2026-12-01T17:00:00")
    m = lambda finish, pct: SimpleNamespace(finish=_dt(finish) if finish else None, percent_complete=pct)
    assert dashboard._overdue(m("2026-12-01T08:00:00", 0), data_date) is True     # earlier the same day
    assert dashboard._overdue(m("2026-12-01T17:00:00", 0), data_date) is False    # not earlier
    assert dashboard._overdue(m("2026-11-01T08:00:00", None), data_date) is None  # can't tell if complete
    assert dashboard._overdue(m("2026-12-20T08:00:00", None), data_date) is False
    assert dashboard._overdue(m(None, 0), data_date) is None
    assert dashboard._overdue(m("2026-11-01T08:00:00", 0), None) is None


def test_upcoming_milestones_limit_and_order():
    acts = [_act(milestone=True, pct=0, activity_id=f"M{i}", finish=_dt(f"2027-01-{10 - i:02d}T08:00:00"))
            for i in range(7)] + [_act(milestone=True, pct=0, activity_id="NOFINISH"),
                                  _act(milestone=True, pct=100, activity_id="DONE", finish=_dt("2026-01-01T08:00:00"))]
    a = SimpleNamespace(data=SimpleNamespace(activities=acts), reference=DashboardReference(),
                        detail=SimpleNamespace(project=SimpleNamespace(data_date=None)))
    items, total, complete = dashboard._milestones(a, None)
    assert (total, complete) == (9, 1)
    assert [m.activity_id for m in items] == ["M6", "M5", "M4", "M3", "M2"]
    assert all(m.finish_change_days is None and m.overdue is None for m in items)


# ---------------------------------------------------------------- versions

def test_three_versions(client, three):
    d = _dash(client, three)
    assert d["version"]["number"] == 3
    assert d["reference"] == {"type": "previous_version", "version": 2, "finish": "2011-04-05T16:00:00"}
    hist = d["versions"]
    assert [v["number"] for v in hist] == [1, 2, 3]
    assert [v["source_file"] for v in hist] == ["cleopatra elmohandesen.xer", "cleopatra v2.xer", "cleopatra v3.xer"]
    assert hist[0]["finish_change_days"] is None and hist[0]["changed_count"] is None
    for n in (2, 3):
        s = _compare(client, three, n)["summary"]
        assert hist[n - 1]["finish_change_days"] == s["project_finish"]["difference_calendar_days"]
        assert hist[n - 1]["changed_count"] == s["activities_changed"]
        assert hist[n - 1]["edited_count"] == s["activities_input_changed"]
        assert hist[n - 1]["project_finish"] == s["project_finish"]["to"]
    assert hist[1]["finish_change_days"] == 14
    project = client.get(f"/api/projects/{three}").json()
    assert [v["added_at"] for v in hist] == [v["added_at"] for v in project["versions"]]
    # The middle version measured against version 1
    mid = _dash(client, three, 2)
    assert mid["reference"]["version"] == 1 and mid["slip_days"] == 14


def test_two_versions_and_data_age(client, cleopatra):
    d = _dash(client, cleopatra)
    assert d["as_of_date"] == "2026-12-13"
    assert d["version"]["data_age_days"] == (TODAY - date(2010, 6, 20)).days
    assert [v["number"] for v in d["versions"]] == [1, 2]
    assert d["version"] == _dash(client, cleopatra, 2)["version"]


def test_identical_file_warning_on_dashboard(client):
    pid = _project(client, SAMPLE, SAMPLE)
    d = _dash(client, pid)
    assert "This file is identical to version 1. Check that it is the update you meant to add." in d["warnings"]
    assert d["schedule_status"] == "on_track" and d["slip_days"] == 0
    assert d["headline"] == "The finish date is unchanged at 2011-03-22 compared with version 1."
    assert d["kpis"]["delayed_count"] == 0 and d["kpis"]["edited_count"] == 0


# ---------------------------------------------------------------- errors

def test_unknown_project_or_version(client, cleopatra):
    assert client.get(f"/api/projects/{MISSING}/dashboard").status_code == 404
    assert client.get("/api/projects/not-an-id/dashboard").status_code == 404
    r = client.get(f"/api/projects/{cleopatra}/dashboard", params={"version": 9})
    assert r.status_code == 404 and r.json()["detail"] == f"Project '{cleopatra}' has no version 9."
    assert client.get(f"/api/projects/{cleopatra}/dashboard", params={"version": 0}).status_code == 404
    assert client.get(f"/api/projects/{cleopatra}/dashboard", params={"version": "x"}).status_code == 422


# ---------------------------------------------------------------- portfolio

def test_portfolio_matches_project_dashboard(client, cleopatra, cb, three):
    items = client.get("/api/dashboard").json()
    projects = client.get("/api/projects").json()
    assert [i["project"]["id"] for i in items] == [p["id"] for p in projects]  # every project, no standalone imports
    standalone = upload(client, SAMPLE)["id"]
    assert all(standalone not in {v["import_id"] for v in p["versions"]} for p in projects)
    by_id = {i["project"]["id"]: i for i in client.get("/api/dashboard").json()}
    for pid in (cleopatra, cb, three):
        d, i = _dash(client, pid), by_id[pid]
        assert i == {
            "project": d["project"], "latest_version": d["version"]["number"],
            "source_type": d["version"]["source_type"], "data_date": d["version"]["data_date"],
            "data_age_days": d["version"]["data_age_days"], "planned_finish": d["version"]["planned_finish"],
            "schedule_status": d["schedule_status"], "slip_days": d["slip_days"], "headline": d["headline"],
            "critical_count": d["kpis"]["critical_count"], "delayed_count": d["kpis"]["delayed_count"],
        }


# ---------------------------------------------------------------- real files

def test_cleopatra_v1_to_v2(client, cleopatra):
    d = _dash(client, cleopatra)
    c = _compare(client, cleopatra, 2)["summary"]
    assert d["project"]["name"] == "Cleopatra elmohandeseen"
    assert d["version"] | {"import_id": None} == {
        "number": 2, "import_id": None, "source_file": "cleopatra v2.xer", "source_type": "XER",
        "data_date": "2010-06-20T00:00:00", "planned_start": "2010-06-20T00:00:00",
        "planned_finish": "2011-04-05T16:00:00", "data_age_days": 6020}
    assert d["schedule_status"] == "delayed" and d["slip_days"] == 14
    assert d["reference"] == {"type": "previous_version", "version": 1, "finish": "2011-03-22T16:00:00"}
    assert d["status_reason"] == ("Delayed: the finish is 14 days later than version 1, more than the 0-day "
                                  "tolerance and not more than the 30-day limit for critical.")
    assert d["headline"] == ("The finish date has moved 14 days later than version 1: 2011-03-22 to 2011-04-05. "
                             "85 activities now finish later than before and 1 was edited by the planner.")
    assert d["kpis"] == {"activity_count": 92, "milestone_count": 3, "critical_count": 87, "delayed_count": 85,
                         "edited_count": 1, "became_critical_count": 2, "no_longer_critical_count": 2}
    assert (c["activities_delayed"], c["activities_input_changed"], len(c["became_critical"]),
            len(c["no_longer_critical"])) == (85, 1, 2, 2)
    assert d["vs_baseline"] is None and d["vs_previous"]["changed_count"] == 89
    acts = [a for a in _activities(client, d["version"]["import_id"]).values() if not a["is_milestone"]]
    assert all(a["percent_complete"] == 0 for a in acts) and len(acts) == 89
    assert d["progress"]["buckets"] == {"complete": 0, "in_progress": 0, "not_started": 89, "unknown": 0}
    assert d["progress"]["overall_percent"] == 0.0
    assert "The file links to baseline project 4510" in d["warnings"][0]


def test_construction_build_mpp_to_xml(client, cb):
    d = _dash(client, cb)
    raw = read_raw(CB_XML)
    assert d["project"]["name"] == "Office building construction"
    assert d["version"]["source_type"] == "MSPDI" and d["version"]["data_age_days"] == 12
    assert d["reference"] == {"type": "baseline", "version": None, "finish": "2027-02-25T17:00:00"}
    assert d["schedule_status"] == "on_track" and d["slip_days"] == 0
    assert d["headline"] == ("The finish date is unchanged at 2027-02-25 compared with the baseline. "
                             "1 activity now finishes later than before and 1 was edited by the planner.")
    assert d["vs_previous"] == {"version": 1, "reference_finish": "2027-02-25T17:00:00",
                                "current_finish": "2027-02-25T17:00:00", "slip_days": 0, "changed_count": 4,
                                "delayed_count": 0, "edited_count": 0, "became_critical_count": 0,
                                "no_longer_critical_count": 0}
    assert d["kpis"] | {"critical_count": None} == {
        "activity_count": 36, "milestone_count": 4, "critical_count": None, "delayed_count": 1, "edited_count": 1,
        "became_critical_count": None, "no_longer_critical_count": None}
    # progress against the raw MPXJ values
    tasks = [t for t in raw["tasks"].values() if not t["summary"] and not t["milestone"]]
    assert len(tasks) == 32
    expected = {"complete": sum(t["percent"] == 100 for t in tasks), "not_started": sum(t["percent"] == 0 for t in tasks)}
    expected["in_progress"] = len(tasks) - expected["complete"] - expected["not_started"]
    assert d["progress"]["buckets"] == expected | {"unknown": 0} == {"complete": 11, "in_progress": 2,
                                                                      "not_started": 19, "unknown": 0}
    assert sum(t["percent"] * t["duration"] for t in tasks) / sum(t["duration"] for t in tasks) == 47.15
    assert d["progress"]["overall_percent"] == 47.2
    # milestones against raw: open ones by finish; change against the baseline finish
    ms = [(uid, t) for uid, t in raw["tasks"].items() if t["milestone"] and not t["summary"]]
    open_ms = sorted(((uid, t) for uid, t in ms if t["percent"] != 100), key=lambda x: x[1]["finish"])
    assert (d["milestones_total"], d["milestones_complete"]) == (len(ms), len(ms) - len(open_ms)) == (4, 2)
    assert [m["task_id"] for m in d["upcoming_milestones"]] == [t["id"] for _, t in open_ms] == [26, 53]
    for m, (uid, t) in zip(d["upcoming_milestones"], open_ms):
        assert m["activity_id"] == str(uid) and m["name"] == t["name"] and m["finish"] == t["finish"]
        assert m["finish_change_days"] == (_dt(t["finish"]).date() - _dt(t["baseline_finish"]).date()).days
        assert m["overdue"] is False
    assert d["warnings"] == []
