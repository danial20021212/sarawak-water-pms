"""AI gateway, step 1: users, access checks, feature switches and the audit log. No Claude calls yet.

Run from ai-gateway/:  ./.venv/Scripts/python.exe -m uvicorn app.main:app --port 8100
"""
from datetime import datetime
from typing import Annotated

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, StrictBool

from . import access, audit, config, db
from .access import User
from .schedule_api import ScheduleApi, ScheduleApiError, get_schedule_api

VERSION = "0.1.0"

app = FastAPI(
    title="AI Gateway",
    version=VERSION,
    description="One door for AI requests: users, project access, feature switches and the audit log. "
    "DEMO ONLY: the user is taken from the X-User-Id header without any login.",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.cors_origins(),
    allow_methods=["GET", "PUT", "POST", "OPTIONS"],
    allow_headers=["X-User-Id", "Content-Type"],
)

Conn = Annotated[psycopg.Connection, Depends(db.get_conn)]
CurrentUser = Annotated[User, Depends(access.current_user)]
Schedule = Annotated[ScheduleApi, Depends(get_schedule_api)]


@app.exception_handler(psycopg.OperationalError)
def _database_unreachable(_request: Request, _exc: psycopg.OperationalError):
    return JSONResponse(status_code=503, content={"detail": "The gateway database is not reachable."})


@app.exception_handler(ScheduleApiError)
def _schedule_api_error(_request: Request, exc: ScheduleApiError):
    return JSONResponse(status_code=502, content={"detail": str(exc)})


# ---------------------------------------------------------------- models

class UserOut(BaseModel):
    id: str
    name: str
    role: str


class Feature(BaseModel):
    key: str
    enabled: bool


class FeatureUpdate(BaseModel):
    enabled: StrictBool


class AuditEvent(BaseModel):
    id: int
    at: datetime
    user_id: str | None
    action: str
    run_id: int | None
    draft_id: int | None
    details: dict


class ComponentHealth(BaseModel):
    status: str  # "ok" or "error"
    detail: str | None = None


class Health(BaseModel):
    status: str  # "ok" when every part is ok, otherwise "degraded"
    gateway: ComponentHealth
    database: ComponentHealth
    schedule_api: ComponentHealth


# ---------------------------------------------------------------- health (no user needed)

def _database_health() -> ComponentHealth:
    try:
        with db.connect() as conn:
            ready = conn.execute("select to_regclass('public.audit_events') is not null as ready").fetchone()
    except config.ConfigError as exc:
        return ComponentHealth(status="error", detail=str(exc))
    except psycopg.Error as exc:
        return ComponentHealth(status="error", detail=f"Not reachable ({type(exc).__name__}).")
    if not ready["ready"]:
        return ComponentHealth(status="error", detail="Reachable, but the schema is missing: run "
                                                      "python -m app.cli init-db.")
    return ComponentHealth(status="ok", detail="Reachable, schema present.")


def _schedule_health(api: ScheduleApi) -> ComponentHealth:
    try:
        body = api.health()
    except ScheduleApiError as exc:
        return ComponentHealth(status="error", detail=str(exc))
    if body.get("status") != "ok":
        return ComponentHealth(status="error", detail=f"{api.base_url} reports status {body.get('status')!r}.")
    return ComponentHealth(status="ok", detail=f"{api.base_url}, MPXJ {body.get('mpxj_version')}.")


@app.get("/api/health", response_model=Health, tags=["system"])
def health(api: Schedule):
    """The gateway, its database and p6-extract, each reported on its own. Always HTTP 200."""
    parts = dict(gateway=ComponentHealth(status="ok", detail=f"version {VERSION}"),
                 database=_database_health(), schedule_api=_schedule_health(api))
    overall = "ok" if all(p.status == "ok" for p in parts.values()) else "degraded"
    return Health(status=overall, **parts)


# ---------------------------------------------------------------- users and projects

@app.get("/api/users", response_model=list[UserOut], tags=["users"])
def list_users(user: CurrentUser, conn: Conn):
    return conn.execute("select id, name, role from users order by id").fetchall()


@app.get("/api/projects", tags=["projects"])
def list_projects(user: CurrentUser, conn: Conn, api: Schedule) -> list[dict]:
    """p6-extract's GET /api/projects (same shape), only the projects this user may see.
    Officers and managers: projects granted in project_access. Admins: all."""
    return access.visible_projects(conn, user, api.projects())


# ---------------------------------------------------------------- feature switches

@app.get("/api/features", response_model=list[Feature], tags=["features"])
def list_features(user: CurrentUser, conn: Conn):
    return conn.execute("select key, enabled from features order by key").fetchall()


@app.put("/api/features/{key}", response_model=Feature, tags=["features"])
def set_feature(key: str, body: FeatureUpdate, request: Request, user: CurrentUser, conn: Conn):
    """Turn a feature on or off. Admin only; every change is written to the audit log."""
    access.require_admin(conn, user, request, "change feature switches")
    with conn.transaction():
        before = conn.execute("select enabled from features where key = %s for update", (key,)).fetchone()
        if before is None:
            raise HTTPException(404, f"Unknown feature '{key}'.")
        row = conn.execute("update features set enabled = %s where key = %s returning key, enabled",
                           (body.enabled, key)).fetchone()
        audit.record(conn, audit.FEATURE_SET, user_id=user.id,
                     details={"key": key, "from": before["enabled"], "to": body.enabled})
    return row


# ---------------------------------------------------------------- audit log

@app.get("/api/audit", response_model=list[AuditEvent], tags=["audit"])
def list_audit(
    request: Request, user: CurrentUser, conn: Conn,
    limit: int = Query(100, ge=1, le=1000),
    action: str | None = Query(None, description="Only this action, e.g. access_denied."),
    user_id: str | None = Query(None, description="Only events by this user."),
):
    """Newest first. Admin only."""
    access.require_admin(conn, user, request, "read the audit log")
    return conn.execute(
        "select id, at, user_id, action, run_id, draft_id, details from audit_events "
        "where (%(action)s::text is null or action = %(action)s) "
        "and (%(user_id)s::text is null or user_id = %(user_id)s) "
        "order by id desc limit %(limit)s",
        {"action": action, "user_id": user_id, "limit": limit},
    ).fetchall()
