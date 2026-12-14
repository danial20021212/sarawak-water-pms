"""The approval rule (one function, used by later steps) and the project grant command."""
import pytest

from app import access, cli, grants
from app.access import approval_decision
from app.schedule_api import ScheduleApiError
from tests.conftest import FAKE_PROJECTS, P1, P2, audit_since, last_audit_id

# ---------------------------------------------------------------- approval_decision

STATUSES = ["blocked", "draft", "approved", "rejected"]


@pytest.mark.parametrize("role", ["officer", "manager", "admin"])
@pytest.mark.parametrize("has_access", [True, False])
def test_blocked_drafts_can_never_be_approved(role, has_access):
    d = approval_decision(role, has_access, "blocked")
    assert d.allowed is False
    assert "blocked" in d.reason


@pytest.mark.parametrize("status", STATUSES)
@pytest.mark.parametrize("has_access", [True, False])
def test_admin_may_never_approve(status, has_access):
    assert approval_decision("admin", has_access, status).allowed is False


@pytest.mark.parametrize("role", ["officer", "manager"])
def test_officer_and_manager_may_approve_a_draft_of_their_project(role):
    assert approval_decision(role, True, "draft") == access.Decision(True, "Allowed.")


@pytest.mark.parametrize("role", ["officer", "manager"])
def test_no_project_access_means_no_approval(role):
    assert approval_decision(role, False, "draft").allowed is False


@pytest.mark.parametrize("role", ["officer", "manager"])
@pytest.mark.parametrize("status", ["approved", "rejected"])
def test_finished_drafts_cannot_be_approved_again(role, status):
    d = approval_decision(role, True, status)
    assert d.allowed is False and status in d.reason


def test_unknown_role_may_not_approve():
    assert approval_decision("guest", True, "draft").allowed is False


def test_full_matrix_only_two_cases_allowed():
    allowed = [(r, a, s) for r in ("officer", "manager", "admin", "guest") for a in (True, False)
               for s in STATUSES if approval_decision(r, a, s).allowed]
    assert allowed == [("officer", True, "draft"), ("manager", True, "draft")]


# ---------------------------------------------------------------- grant command

def test_grant_one_project_writes_access_and_an_audit_event(conn, fake_api):
    start = last_audit_id(conn)
    results = grants.grant(conn, fake_api.client(), "demo-officer", P2)
    assert results == [grants.GrantResult(project_id=P2, project_name="Construction build", granted=True)]
    rows = conn.execute("select user_id, project_id from project_access").fetchall()
    assert rows == [{"user_id": "demo-officer", "project_id": P2}]
    [e] = audit_since(conn, start)
    assert (e["user_id"], e["action"]) == (None, "access_granted")
    assert e["details"] == {"granted_to": "demo-officer", "role": "officer", "project_id": P2,
                            "project_name": "Construction build", "scope": "one", "via": "command line"}


def test_grant_all_writes_one_audit_event_per_new_grant(conn, fake_api):
    grants.grant(conn, fake_api.client(), "demo-manager", P1)  # already has one
    start = last_audit_id(conn)
    results = grants.grant(conn, fake_api.client(), "demo-manager", None)
    assert [(r.project_id, r.granted) for r in results] == [(p["id"], p["id"] != P1) for p in FAKE_PROJECTS]
    events = audit_since(conn, start)
    assert [e["details"]["project_id"] for e in events] == [p["id"] for p in FAKE_PROJECTS if p["id"] != P1]
    assert all(e["details"]["scope"] == "all" for e in events)
    n = conn.execute("select count(*) as n from project_access where user_id = 'demo-manager'").fetchone()["n"]
    assert n == len(FAKE_PROJECTS)


def test_repeated_grant_writes_nothing(conn, fake_api):
    grants.grant(conn, fake_api.client(), "demo-officer", P1)
    start = last_audit_id(conn)
    assert grants.grant(conn, fake_api.client(), "demo-officer", P1)[0].granted is False
    assert audit_since(conn, start) == []


@pytest.mark.parametrize("user_id,project_id,message", [
    ("nobody", P1, "Unknown user 'nobody'."),
    ("demo-officer", "d" * 32, f"p6-extract has no project '{'d' * 32}'."),
    ("demo-officer", "../health", "'../health' is not a valid project id."),
])
def test_grant_errors_write_nothing(conn, fake_api, user_id, project_id, message):
    start = last_audit_id(conn)
    with pytest.raises(grants.GrantError) as exc:
        grants.grant(conn, fake_api.client(), user_id, project_id)
    assert str(exc.value) == message
    assert audit_since(conn, start) == []
    assert conn.execute("select count(*) as n from project_access").fetchone()["n"] == 0


def test_grant_when_p6_extract_is_down_writes_nothing(conn, fake_api):
    fake_api.down = True
    with pytest.raises(ScheduleApiError):
        grants.grant(conn, fake_api.client(), "demo-officer", None)
    assert conn.execute("select count(*) as n from project_access").fetchone()["n"] == 0


def test_cli_grant_prints_results(conn, fake_api, monkeypatch, capsys):
    monkeypatch.setattr(cli, "ScheduleApi", lambda _url: fake_api.client())
    assert cli.main(["grant", "demo-officer", P1]) == 0
    assert capsys.readouterr().out == f"demo-officer: {P1} (Cleopatra) granted\n"
    assert cli.main(["grant", "demo-officer", "--all"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == f"demo-officer: {P1} (Cleopatra) already had access"
    assert len(out) == len(FAKE_PROJECTS)


def test_cli_grant_error_exit_code(conn, fake_api, monkeypatch, capsys):
    monkeypatch.setattr(cli, "ScheduleApi", lambda _url: fake_api.client())
    assert cli.main(["grant", "nobody", P1]) == 1
    assert capsys.readouterr().err == "Error: Unknown user 'nobody'. Nothing was granted.\n"
