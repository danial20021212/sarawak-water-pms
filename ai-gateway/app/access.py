"""Who is calling, and what they may do. All access rules live here.

DEMO ONLY: the user is whoever the X-User-Id header names. There is no login and nothing proves the
header is true. Real authentication must replace current_user() before this runs outside a demo.

Rules:
- Missing or unknown user: 401.
- Officers, managers and contractors see only the projects granted to them in project_access; admins
  see all.
- Contractors may not approve or reject (drafts or project versions) and may not use the assistant.
- Only admins change feature switches and read the audit log.
- Every refusal (403) is written to the audit log.
- Approving, rejecting and editing drafts: see approval_decision().
- Approving and rejecting project versions: see version_decision().
"""
from dataclasses import dataclass

import psycopg
from fastapi import Depends, Header, HTTPException, Request

from . import audit, db

ROLES = ("officer", "manager", "admin", "contractor")
APPROVER_ROLES = ("officer", "manager")  # also the roles that decide on project versions
ASSISTANT_ROLES = ("officer", "manager", "admin")


@dataclass(frozen=True)
class User:
    id: str
    name: str
    role: str

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"


def load_user(conn: psycopg.Connection, user_id: str) -> User | None:
    row = conn.execute("select id, name, role from users where id = %s", (user_id,)).fetchone()
    return User(**row) if row else None


def current_user(
    x_user_id: str | None = Header(None, description="Demo only: the id of the user making the request."),
    conn: psycopg.Connection = Depends(db.get_conn),
) -> User:
    if x_user_id is None or not x_user_id.strip():
        raise HTTPException(401, "Missing X-User-Id header.")
    user = load_user(conn, x_user_id.strip())
    if user is None:
        raise HTTPException(401, f"Unknown user '{x_user_id.strip()[:64]}'.")
    return user


def deny(conn: psycopg.Connection, user: User, request: Request, reason: str) -> HTTPException:
    """Write the refusal to the audit log and return the 403 to raise."""
    audit.record(conn, audit.ACCESS_DENIED, user_id=user.id, details={
        "method": request.method, "path": request.url.path, "role": user.role, "reason": reason,
    })
    return HTTPException(403, reason)


def require_admin(conn: psycopg.Connection, user: User, request: Request, what: str) -> None:
    if not user.is_admin:
        raise deny(conn, user, request, f"Only an admin may {what}.")


# ---------------------------------------------------------------- projects

def granted_project_ids(conn: psycopg.Connection, user: User) -> set[str] | None:
    """Project ids the user may see; None means all projects (admin)."""
    if user.is_admin:
        return None
    rows = conn.execute("select project_id from project_access where user_id = %s", (user.id,)).fetchall()
    return {r["project_id"] for r in rows}


def can_see_project(conn: psycopg.Connection, user: User, project_id: str) -> bool:
    granted = granted_project_ids(conn, user)
    return granted is None or project_id in granted


def visible_projects(conn: psycopg.Connection, user: User, projects: list[dict]) -> list[dict]:
    """The p6-extract projects the user may see, in p6-extract's order."""
    granted = granted_project_ids(conn, user)
    return [p for p in projects if granted is None or p.get("id") in granted]


# ---------------------------------------------------------------- approvals, rejections and edits

DRAFT_ACTIONS = ("approve", "reject", "edit")


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason: str
    conflict: bool = False  # refused because of the draft's status (HTTP 409), not the user (HTTP 403)


def approval_decision(role: str, has_project_access: bool, draft_status: str, action: str = "approve") -> Decision:
    """May a user with this role approve (or reject, or edit) a draft in this status? Same rules for all three:

    - A blocked draft (stopped by the guardrail) can never be approved, rejected or edited, by anyone.
    - Admins may not; only officers and managers may.
    - The user must have access to the draft's project.
    - Only a draft waiting for review ('draft') qualifies; approved and rejected are final.
    Approving your own request is allowed; the database marks it in reviews.self_approved.
    """
    if action not in DRAFT_ACTIONS:
        raise ValueError(f"Unknown draft action '{action}'.")
    verb = {"approve": "approved", "reject": "rejected", "edit": "edited"}[action]
    if draft_status == "blocked":
        return Decision(False, f"This draft was blocked by the guardrail and can never be {verb}.", conflict=True)
    if role == "admin":
        return Decision(False, f"Admins may not {action} drafts; an officer or manager must {action}.")
    if role not in APPROVER_ROLES:
        return Decision(False, f"Role '{role}' may not {action} drafts.")
    if not has_project_access:
        return Decision(False, "You don't have access to this draft's project.")
    if draft_status != "draft":
        return Decision(False, f"This draft is already {draft_status}; only a draft waiting for review "
                               f"can be {verb}.", conflict=True)
    return Decision(True, "Allowed.")


def version_decision(role: str, has_project_access: bool, status: str) -> Decision:
    """May a user approve or reject a project version in this status ('submitted', 'approved', 'rejected')?

    - Only the Project Manager (officer) and Management (manager) roles; not admins or contractors.
    - The user must have access to the project.
    - Only a submitted version: a decision is final (the contractor resubmits as a new version).
    """
    if role not in APPROVER_ROLES:
        return Decision(False, "Only a Project Manager or Management may approve or reject a project version.")
    if not has_project_access:
        return Decision(False, "You don't have access to this project.")
    if status != "submitted":
        return Decision(False, f"Version already {status}; a decision is final. The contractor resubmits as a "
                               "new version.", conflict=True)
    return Decision(True, "Allowed.")
