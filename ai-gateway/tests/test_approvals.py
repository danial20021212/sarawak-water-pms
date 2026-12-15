"""Step 4: project version approval, the contractor role, the one-time data changes and version_decisions rules."""
import uuid

import psycopg
import pytest

from app import access, approvals, db
from app.access import User, approval_decision, version_decision
from tests import review_case
from tests.conftest import P1, P2, audit_since, headers, last_audit_id

OFFICER, MANAGER, ADMIN, CONTRACTOR = "demo-officer", "demo-manager", "demo-admin", "demo-contractor"
PID = review_case.PROJECT_ID


def grant(conn, user, project=None):
    conn.execute("insert into project_access (user_id, project_id) values (%s, %s)", (user, project or PID))


@pytest.fixture
def ready(client, conn, fake_api):
    """The review case's project under a new id per test: decisions are append-only and outlive a test."""
    global PID
    PID = uuid.uuid4().hex
    review_case.install(fake_api)
    project = dict(fake_api.projects[-1], id=PID)
    fake_api.projects = fake_api.projects + [project]
    for user in (OFFICER, MANAGER, CONTRACTOR):
        grant(conn, user)
    yield client
    PID = review_case.PROJECT_ID


def listing(client, user=OFFICER, project=None):
    return client.get(f"/api/projects/{project or PID}/approvals", headers=headers(user))


def approve(client, version, user=OFFICER, body=None):
    return client.post(f"/api/projects/{PID}/versions/{version}/approve", json=body, headers=headers(user))


def reject(client, version, user=OFFICER, reason="Logic is open at A130."):
    body = {} if reason is None else {"reason": reason}
    return client.post(f"/api/projects/{PID}/versions/{version}/reject", json=body, headers=headers(user))


# ---------------------------------------------------------------- listing

def test_every_version_starts_submitted(ready):
    r = listing(ready)
    assert r.status_code == 200
    assert r.json() == [{"version": n, "status": "submitted", "reason": None, "decided_by_name": None,
                         "decided_role": None, "decided_at": None, "can_decide": True} for n in (1, 2, 3)]


@pytest.mark.parametrize("user", [CONTRACTOR, ADMIN])
def test_contractor_and_admin_see_but_cannot_decide(ready, user):
    r = listing(ready, user)
    assert r.status_code == 200 and [v["can_decide"] for v in r.json()] == [False, False, False]


def test_listing_needs_project_access(ready, conn):
    start = last_audit_id(conn)
    assert listing(ready, project=P2).status_code == 403
    assert [e["action"] for e in audit_since(conn, start)] == ["access_denied"]
    grant(conn, OFFICER, "f" * 32)
    assert listing(ready, project="f" * 32).status_code == 404


# ---------------------------------------------------------------- deciding

def test_officer_approves_with_a_comment(ready, conn):
    start = last_audit_id(conn)
    r = approve(ready, 2, body={"comment": "  Accepted as baseline update.  "})
    assert r.status_code == 200, r.text
    v = r.json()
    assert (v["version"], v["status"], v["reason"], v["decided_by_name"], v["decided_role"], v["can_decide"]) == \
        (2, "approved", "Accepted as baseline update.", "Project Manager", "officer", False)
    assert v["decided_at"]
    [e] = audit_since(conn, start)
    assert (e["action"], e["user_id"]) == ("version_approved", OFFICER)
    assert e["details"] == {"project_id": PID, "version": 2, "role": "officer", "reason": "Accepted as baseline update."}
    assert [x["status"] for x in listing(ready).json()] == ["submitted", "approved", "submitted"]


def test_approve_without_a_body(ready):
    r = approve(ready, 1, user=MANAGER)
    assert r.status_code == 200 and (r.json()["reason"], r.json()["decided_by_name"]) == (None, "Management")


def test_manager_rejects_with_a_reason(ready, conn):
    start = last_audit_id(conn)
    r = reject(ready, 3, user=MANAGER)
    assert r.status_code == 200
    assert (r.json()["status"], r.json()["reason"], r.json()["decided_role"]) == \
        ("rejected", "Logic is open at A130.", "manager")
    [e] = audit_since(conn, start)
    assert e["action"] == "version_rejected" and e["details"]["reason"] == "Logic is open at A130."
    row = conn.execute("select * from version_decisions where project_id = %s and version_no = 3", (PID,)).fetchone()
    assert (row["decision"], row["user_id"], row["role"]) == ("rejected", MANAGER, "manager")


@pytest.mark.parametrize("reason", [None, "", "   "])
def test_reject_needs_a_reason(ready, reason):
    assert reject(ready, 3, reason=reason).status_code == 422


@pytest.mark.parametrize("first,second", [("approve", "reject"), ("reject", "approve"), ("approve", "approve")])
def test_a_decision_is_final(ready, conn, first, second):
    act = {"approve": approve, "reject": reject}
    assert act[first](ready, 2).status_code == 200
    start = last_audit_id(conn)
    r = act[second](ready, 2, user=MANAGER)
    assert r.status_code == 409
    status = "approved" if first == "approve" else "rejected"
    assert r.json()["detail"] == (f"Version already {status}; a decision is final. The contractor resubmits as "
                                  "a new version.")
    [e] = audit_since(conn, start)
    assert (e["action"], e["details"]["status"], e["details"]["current"]) == ("version_decision_refused", 409, status)


@pytest.mark.parametrize("user", [CONTRACTOR, ADMIN])
@pytest.mark.parametrize("action", ["approve", "reject"])
def test_only_project_manager_and_management_decide(ready, conn, user, action):
    start = last_audit_id(conn)
    r = {"approve": approve, "reject": reject}[action](ready, 2, user=user)
    assert r.status_code == 403
    assert r.json()["detail"] == "Only a Project Manager or Management may approve or reject a project version."
    [e] = audit_since(conn, start)
    assert (e["action"], e["details"]["role"]) == ("access_denied", user.removeprefix("demo-"))
    assert conn.execute("select count(*) as n from version_decisions where project_id = %s",
                        (PID,)).fetchone()["n"] == 0


def test_deciding_needs_project_access(ready, conn):
    conn.execute("delete from project_access where user_id = %s", (MANAGER,))
    r = approve(ready, 2, user=MANAGER)
    assert r.status_code == 403 and r.json()["detail"] == "You don't have access to this project."


def test_unknown_version_and_project(ready, conn):
    start = last_audit_id(conn)
    assert approve(ready, 9).status_code == 404
    assert approve(ready, 0).status_code == 422
    assert [e["action"] for e in audit_since(conn, start)] == ["version_decision_refused"]
    grant(conn, OFFICER, "f" * 32)
    r = ready.post(f"/api/projects/{'f' * 32}/versions/1/approve", headers=headers(OFFICER))
    assert r.status_code == 404


def test_decide_is_first_wins(ready, conn):
    officer, manager = User(OFFICER, "Project Manager", "officer"), User(MANAGER, "Management", "manager")
    assert approvals.decide(conn, officer, PID, 1, "approved", None) is True
    assert approvals.decide(conn, manager, PID, 1, "rejected", "Too late.") is False
    assert approvals.decisions(conn, PID)[1]["decision"] == "approved"


# ---------------------------------------------------------------- the contractor

def test_contractor_sees_only_granted_projects(client, conn):
    grant(conn, CONTRACTOR, P1)
    r = client.get("/api/projects", headers=headers(CONTRACTOR))
    assert [p["id"] for p in r.json()] == [P1]


def test_contractor_cannot_approve_reject_or_edit_drafts():
    for action in ("approve", "reject", "edit"):
        d = approval_decision("contractor", True, "draft", action)
        assert d.allowed is False and d.reason == f"Role 'contractor' may not {action} drafts."


def test_contractor_draft_approval_is_403(ready, conn, fake_claude):
    from tests.test_draft_actions import new_draft
    from tests.test_review_api import GOOD, letter
    fake_claude.text = letter(GOOD)
    for user in (OFFICER, CONTRACTOR):   # the draft is on the review case's project
        grant(conn, user, review_case.PROJECT_ID)
    draft_id = new_draft(ready)
    r = ready.post(f"/api/drafts/{draft_id}/approve", headers=headers(CONTRACTOR))
    assert r.status_code == 403


@pytest.mark.parametrize("role,access_,status,allowed,conflict", [
    ("officer", True, "submitted", True, False),
    ("manager", True, "submitted", True, False),
    ("admin", True, "submitted", False, False),
    ("contractor", True, "submitted", False, False),
    ("officer", False, "submitted", False, False),
    ("officer", True, "approved", False, True),
    ("manager", True, "rejected", False, True),
])
def test_version_decision_rules(role, access_, status, allowed, conflict):
    d = version_decision(role, access_, status)
    assert (d.allowed, d.conflict) == (allowed, conflict)


# ---------------------------------------------------------------- database

def test_version_decisions_are_append_only_and_final(conn):
    conn.execute("insert into version_decisions (project_id, version_no, decision, user_id, role) "
                 "values ('db-test', 1, 'approved', %s, 'officer')", (OFFICER,))
    for statement in ("update version_decisions set decision = 'rejected' where project_id = 'db-test'",
                      "delete from version_decisions where project_id = 'db-test'",
                      "truncate version_decisions"):
        with pytest.raises(psycopg.errors.RaiseException, match="append-only"):
            conn.execute(statement)
    with pytest.raises(psycopg.errors.UniqueViolation):
        conn.execute("insert into version_decisions (project_id, version_no, decision, user_id, role, reason) "
                     "values ('db-test', 1, 'rejected', %s, 'officer', 'Second decision.')", (OFFICER,))


@pytest.mark.parametrize("statement", [
    "insert into version_decisions (project_id, version_no, decision, user_id, role) "
    "values ('db-test-2', 1, 'rejected', 'demo-officer', 'officer')",                     # no reason
    "insert into version_decisions (project_id, version_no, decision, user_id, role, reason) "
    "values ('db-test-2', 1, 'rejected', 'demo-officer', 'officer', '  ')",               # blank reason
    "insert into version_decisions (project_id, version_no, decision, user_id, role) "
    "values ('db-test-2', 1, 'approved', 'demo-admin', 'admin')",                         # admin role
    "insert into version_decisions (project_id, version_no, decision, user_id, role) "
    "values ('db-test-2', 1, 'submitted', 'demo-officer', 'officer')",                    # not a decision
])
def test_version_decisions_checks(conn, statement):
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute(statement)


def test_one_time_changes_apply_once_to_an_older_database(conn):
    """A database from before step 4: old names, assistant off, no applied_changes rows."""
    try:
        conn.execute("delete from applied_changes")
        conn.execute("update users set name = 'Demo Officer' where id = 'demo-officer'")
        conn.execute("update users set name = 'Demo Manager' where id = 'demo-manager'")
        conn.execute("update features set enabled = false where key = 'assistant'")
        db.init_db(conn)
        names = dict((r["id"], r["name"]) for r in conn.execute("select id, name from users").fetchall())
        assert (names["demo-officer"], names["demo-manager"], names["demo-contractor"]) == \
            ("Project Manager", "Management", "Contractor")
        assert conn.execute("select enabled from features where key = 'assistant'").fetchone()["enabled"] is True

        # later changes by an admin are kept by the next init-db
        conn.execute("update users set name = 'PM Kuching' where id = 'demo-officer'")
        conn.execute("update features set enabled = false where key = 'assistant'")
        db.init_db(conn)
        assert conn.execute("select name from users where id = 'demo-officer'").fetchone()["name"] == "PM Kuching"
        assert conn.execute("select enabled from features where key = 'assistant'").fetchone()["enabled"] is False
    finally:
        conn.execute("update users set name = 'Project Manager' where id = 'demo-officer'")


def test_contractor_role_is_allowed_by_the_database(conn):
    assert conn.execute("select role from users where id = %s", (CONTRACTOR,)).fetchone()["role"] == "contractor"
    assert "contractor" in access.ROLES
