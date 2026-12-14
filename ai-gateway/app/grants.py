"""Granting a user access to projects. Used by the command line (app/cli.py)."""
import re
from dataclasses import dataclass

import psycopg

from . import access, audit
from .schedule_api import ScheduleApi

_PROJECT_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


class GrantError(Exception):
    """The grant can't be made. Nothing was written."""


@dataclass(frozen=True)
class GrantResult:
    project_id: str
    project_name: str | None
    granted: bool  # False: the user already had access


def grant(conn: psycopg.Connection, api: ScheduleApi, user_id: str, project_id: str | None) -> list[GrantResult]:
    """Give `user_id` access to one p6-extract project, or to every current project when project_id
    is None. Projects are checked against p6-extract first. Each new grant writes an audit event
    in the same transaction; a grant the user already has writes nothing."""
    user = access.load_user(conn, user_id)
    if user is None:
        raise GrantError(f"Unknown user '{user_id}'.")
    if project_id is None:
        projects = api.projects()
        scope = "all"
    else:
        if not _PROJECT_ID.match(project_id):
            raise GrantError(f"'{project_id}' is not a valid project id.")
        project = api.project(project_id)
        if project is None:
            raise GrantError(f"p6-extract has no project '{project_id}'.")
        projects = [project]
        scope = "one"

    results = []
    for p in projects:
        with conn.transaction():
            row = conn.execute(
                "insert into project_access (user_id, project_id) values (%s, %s) "
                "on conflict do nothing returning project_id",
                (user.id, p["id"]),
            ).fetchone()
            if row is not None:
                audit.record(conn, audit.ACCESS_GRANTED, details={
                    "granted_to": user.id, "role": user.role, "project_id": p["id"],
                    "project_name": p.get("name"), "scope": scope, "via": "command line",
                })
        results.append(GrantResult(project_id=p["id"], project_name=p.get("name"), granted=row is not None))
    return results
