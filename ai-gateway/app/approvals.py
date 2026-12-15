"""Project version approval. Each version of a p6-extract project is 'submitted' (no row), 'approved' or
'rejected'. A decision is final and stored append-only in version_decisions; the contractor resubmits
a rejected programme as a new version. Who may decide: access.version_decision()."""
import psycopg

from . import access, audit
from .access import User

SUBMITTED = "submitted"


def decisions(conn: psycopg.Connection, project_id: str) -> dict[int, dict]:
    rows = conn.execute(
        "select v.version_no, v.decision, v.reason, v.role as decided_role, v.decided_at, v.user_id, "
        "u.name as decided_by_name from version_decisions v join users u on u.id = v.user_id "
        "where v.project_id = %s", (project_id,)).fetchall()
    return {r["version_no"]: r for r in rows}


def entry(number: int, decision: dict | None, user: User, has_access: bool) -> dict:
    status = decision["decision"] if decision else SUBMITTED
    return {
        "version": number, "status": status,
        "reason": decision["reason"] if decision else None,
        "decided_by_name": decision["decided_by_name"] if decision else None,
        "decided_role": decision["decided_role"] if decision else None,
        "decided_at": decision["decided_at"] if decision else None,
        "can_decide": access.version_decision(user.role, has_access, status).allowed,
    }


def approvals(conn: psycopg.Connection, user: User, project: dict) -> list[dict]:
    """One entry per version p6-extract has for the project, oldest first."""
    has_access = access.can_see_project(conn, user, project["id"])
    found = decisions(conn, project["id"])
    return [entry(v["number"], found.get(v["number"]), user, has_access) for v in project.get("versions", [])]


def decide(conn: psycopg.Connection, user: User, project_id: str, version: int, decision: str,
           reason: str | None) -> bool:
    """Store the decision and its audit event. False if the version was already decided (a concurrent
    request won): the unique (project_id, version_no) makes the first decision the only one."""
    with conn.transaction():
        row = conn.execute(
            "insert into version_decisions (project_id, version_no, decision, user_id, role, reason) "
            "values (%s, %s, %s, %s, %s, %s) on conflict (project_id, version_no) do nothing returning id",
            (project_id, version, decision, user.id, user.role, reason)).fetchone()
        if row is not None:
            audit.record(conn, f"version_{decision}", user_id=user.id, details={
                "project_id": project_id, "version": version, "role": user.role, "reason": reason})
    return row is not None
