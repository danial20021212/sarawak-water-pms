"""Endpoints: who may call what, project filtering, feature switches, audit log, health, CORS."""
import pytest

from app import db
from tests.conftest import FAKE_PROJECTS, P1, P2, P3, audit_since, headers, last_audit_id

OFFICER, MANAGER, ADMIN = "demo-officer", "demo-manager", "demo-admin"
PROTECTED = [("get", "/api/users"), ("get", "/api/projects"), ("get", "/api/features"),
             ("put", "/api/features/digest"), ("get", "/api/audit")]


def _grant(conn, user_id, *project_ids):
    for pid in project_ids:
        conn.execute("insert into project_access (user_id, project_id) values (%s, %s)", (user_id, pid))


def _call(client, method, path, user=None):
    kwargs = {"headers": headers(user)} if user else {}
    if method == "put":
        kwargs["json"] = {"enabled": True}
    return getattr(client, method)(path, **kwargs)


# ---------------------------------------------------------------- 401

@pytest.mark.parametrize("method,path", PROTECTED)
def test_missing_user_is_401(client, method, path):
    r = _call(client, method, path)
    assert r.status_code == 401
    assert r.json() == {"detail": "Missing X-User-Id header."}


@pytest.mark.parametrize("method,path", PROTECTED)
def test_unknown_user_is_401(client, conn, method, path):
    start = last_audit_id(conn)
    r = _call(client, method, path, user="nobody")
    assert r.status_code == 401
    assert r.json() == {"detail": "Unknown user 'nobody'."}
    assert audit_since(conn, start) == []  # 401s are not audit events; 403s are


def test_health_needs_no_user(client):
    assert client.get("/api/health").status_code == 200


# ---------------------------------------------------------------- users

def test_users(client):
    r = client.get("/api/users", headers=headers(OFFICER))
    assert r.status_code == 200
    assert r.json() == [{"id": "demo-admin", "name": "Demo Admin", "role": "admin"},
                        {"id": "demo-contractor", "name": "Contractor", "role": "contractor"},
                        {"id": "demo-manager", "name": "Management", "role": "manager"},
                        {"id": "demo-officer", "name": "Project Manager", "role": "officer"}]


# ---------------------------------------------------------------- projects

def test_officer_without_grants_sees_no_projects(client):
    r = client.get("/api/projects", headers=headers(OFFICER))
    assert r.status_code == 200 and r.json() == []


def test_officer_sees_only_granted_projects(client, conn):
    _grant(conn, OFFICER, P2)
    r = client.get("/api/projects", headers=headers(OFFICER))
    assert r.status_code == 200
    assert r.json() == [FAKE_PROJECTS[1]]  # p6-extract's own shape, unchanged


def test_manager_sees_only_granted_projects_in_p6_order(client, conn):
    _grant(conn, MANAGER, P3, P1)
    _grant(conn, OFFICER, P2)  # another user's grant doesn't leak
    assert [p["id"] for p in client.get("/api/projects", headers=headers(MANAGER)).json()] == [P1, P3]


def test_grant_for_a_project_p6_no_longer_has_is_ignored(client, conn):
    _grant(conn, OFFICER, "d" * 32, P1)
    assert [p["id"] for p in client.get("/api/projects", headers=headers(OFFICER)).json()] == [P1]


def test_admin_sees_all_projects_without_grants(client):
    assert client.get("/api/projects", headers=headers(ADMIN)).json() == FAKE_PROJECTS


def test_projects_when_p6_extract_is_down_is_502(client, fake_api):
    fake_api.down = True
    r = client.get("/api/projects", headers=headers(ADMIN))
    assert r.status_code == 502
    assert r.json()["detail"] == "p6-extract is not reachable at http://p6-extract.test (ConnectError)."


# ---------------------------------------------------------------- feature switches

@pytest.mark.parametrize("user", [OFFICER, MANAGER, ADMIN])
def test_everyone_can_read_features(client, user):
    r = client.get("/api/features", headers=headers(user))
    assert r.status_code == 200
    assert {f["key"]: f["enabled"] for f in r.json()} == {
        "assistant": True, "claim_check": False, "digest": False, "report_draft": False, "schedule_review": True}


@pytest.mark.parametrize("user", [OFFICER, MANAGER])
def test_non_admin_cannot_change_a_feature_and_it_is_audited(client, conn, user):
    start = last_audit_id(conn)
    r = client.put("/api/features/digest", json={"enabled": True}, headers=headers(user))
    assert r.status_code == 403
    assert r.json() == {"detail": "Only an admin may change feature switches."}
    assert conn.execute("select enabled from features where key = 'digest'").fetchone()["enabled"] is False
    events = audit_since(conn, start)
    assert len(events) == 1
    e = events[0]
    assert (e["user_id"], e["action"]) == (user, "access_denied")
    assert e["details"] == {"method": "PUT", "path": "/api/features/digest", "role": user.removeprefix("demo-"),
                            "reason": "Only an admin may change feature switches."}


def test_admin_changes_a_feature_and_it_is_audited(client, conn):
    start = last_audit_id(conn)
    r = client.put("/api/features/report_draft", json={"enabled": True}, headers=headers(ADMIN))
    assert r.status_code == 200 and r.json() == {"key": "report_draft", "enabled": True}
    assert conn.execute("select enabled from features where key = 'report_draft'").fetchone()["enabled"] is True
    [e] = audit_since(conn, start)
    assert (e["user_id"], e["action"], e["details"]) == (ADMIN, "feature_set",
                                                          {"key": "report_draft", "from": False, "to": True})


def test_unknown_feature_is_404_for_admin_and_403_for_others(client, conn):
    assert client.put("/api/features/nope", json={"enabled": True}, headers=headers(ADMIN)).status_code == 404
    assert client.put("/api/features/nope", json={"enabled": True}, headers=headers(OFFICER)).status_code == 403


def test_feature_value_must_be_a_real_boolean(client):
    r = client.put("/api/features/digest", json={"enabled": "yes"}, headers=headers(ADMIN))
    assert r.status_code == 422


# ---------------------------------------------------------------- audit log

@pytest.mark.parametrize("user", [OFFICER, MANAGER])
def test_non_admin_cannot_read_the_audit_log_and_it_is_audited(client, conn, user):
    start = last_audit_id(conn)
    r = client.get("/api/audit", headers=headers(user))
    assert r.status_code == 403
    assert r.json() == {"detail": "Only an admin may read the audit log."}
    [e] = audit_since(conn, start)
    assert (e["user_id"], e["action"], e["details"]["path"]) == (user, "access_denied", "/api/audit")


def test_admin_reads_the_audit_log_newest_first_with_filters(client, conn):
    client.get("/api/audit", headers=headers(OFFICER))                      # access_denied by officer
    client.put("/api/features/digest", json={"enabled": True}, headers=headers(ADMIN))  # feature_set
    r = client.get("/api/audit", params={"limit": 2}, headers=headers(ADMIN))
    assert r.status_code == 200
    events = r.json()
    assert [e["action"] for e in events] == ["feature_set", "access_denied"]
    assert events[0]["id"] > events[1]["id"]
    assert set(events[0]) == {"id", "at", "user_id", "action", "run_id", "draft_id", "details"}

    denied = client.get("/api/audit", params={"action": "access_denied", "user_id": OFFICER},
                        headers=headers(ADMIN)).json()
    assert denied and all(e["action"] == "access_denied" and e["user_id"] == OFFICER for e in denied)


def test_audit_limit_is_bounded(client):
    assert client.get("/api/audit", params={"limit": 0}, headers=headers(ADMIN)).status_code == 422
    assert client.get("/api/audit", params={"limit": 1001}, headers=headers(ADMIN)).status_code == 422


# ---------------------------------------------------------------- health

def test_health_reports_each_part(client):
    body = client.get("/api/health").json()
    assert body["status"] == "ok"
    assert body["gateway"]["status"] == "ok"
    assert body["database"] == {"status": "ok", "detail": "Reachable, schema present."}
    assert body["schedule_api"] == {"status": "ok", "detail": "http://p6-extract.test, MPXJ 16.12.0."}


def test_health_when_p6_extract_is_down(client, fake_api):
    fake_api.down = True
    body = client.get("/api/health").json()
    assert body["status"] == "degraded"
    assert body["database"]["status"] == "ok"
    assert body["schedule_api"]["status"] == "error"


def test_health_when_database_is_unreachable(client, monkeypatch):
    monkeypatch.setenv("GATEWAY_DATABASE_URL", "postgresql://nobody:x@127.0.0.1:1/none")
    body = client.get("/api/health").json()
    assert body["status"] == "degraded"
    assert body["database"] == {"status": "error", "detail": "Not reachable (OperationalError)."}
    assert body["schedule_api"]["status"] == "ok"


def test_protected_endpoint_when_database_is_unreachable_is_503(client, monkeypatch):
    monkeypatch.setenv("GATEWAY_DATABASE_URL", "postgresql://nobody:x@127.0.0.1:1/none")
    r = client.get("/api/users", headers=headers(ADMIN))
    assert r.status_code == 503
    assert r.json() == {"detail": "The gateway database is not reachable."}


# ---------------------------------------------------------------- CORS

def test_cors_preflight_allows_the_user_header(client):
    r = client.options("/api/projects", headers={
        "Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET",
        "Access-Control-Request-Headers": "x-user-id"})
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert "x-user-id" in r.headers["access-control-allow-headers"].lower()


def test_cors_preflight_refuses_other_origins(client):
    r = client.options("/api/projects", headers={
        "Origin": "http://evil.example", "Access-Control-Request-Method": "GET",
        "Access-Control-Request-Headers": "x-user-id"})
    assert r.status_code == 400
    assert "access-control-allow-origin" not in r.headers
