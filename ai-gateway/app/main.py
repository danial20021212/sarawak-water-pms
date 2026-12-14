"""AI gateway, step 1: users, access checks, feature switches and the audit log. No Claude calls yet.

Run from ai-gateway/:  ./.venv/Scripts/python.exe -m uvicorn app.main:app --port 8100
"""
from datetime import datetime
from typing import Annotated

import psycopg
from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, StrictBool

from . import access, audit, config, db, review
from .access import User
from .claude import ClaudeClient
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


# ---------------------------------------------------------------- schedule review (step 2)

def get_review_deps() -> review.ReviewDeps:
    """What the background review uses. It builds its own clients: request dependencies are closed by
    the time a background task runs. Tests replace this with fakes."""
    return review.ReviewDeps(schedule_api=lambda: ScheduleApi(config.schedule_api_url()),
                             claude=ClaudeClient, model=config.gateway_model())


ReviewDeps = Annotated[review.ReviewDeps, Depends(get_review_deps)]


class ReviewRequest(BaseModel):
    project_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$", description="The p6-extract project id.")
    version: int = Field(ge=1, description="The version to review against the version before it.")


class ReviewAccepted(BaseModel):
    run_id: int
    status: str


class ToolCallOut(BaseModel):
    seq: int
    tool: str
    arguments: dict
    ok: bool
    called_at: datetime


class RunOut(BaseModel):
    id: int
    feature: str
    user_id: str
    project_id: str | None
    version_no: int | None
    status: str
    model: str | None
    prompt_version: str | None
    input_tokens: int | None
    output_tokens: int | None
    error: str | None
    created_at: datetime
    finished_at: datetime | None
    raw_output: str | None
    guardrail_result: dict | None
    checks: dict | None
    draft_id: int | None
    draft_status: str | None
    tool_calls: list[ToolCallOut]


class DraftSummary(BaseModel):
    id: int
    run_id: int
    status: str
    feature: str
    project_id: str | None
    version_no: int | None
    requested_by: str
    created_at: datetime
    updated_at: datetime


class DraftOut(DraftSummary):
    model: str | None
    content: dict
    guardrail_result: dict | None


def _refuse(conn, user: User, status: int, reason: str, details: dict) -> HTTPException:
    audit.record(conn, "review_refused", user_id=user.id, details={**details, "status": status, "reason": reason})
    return HTTPException(status, reason)


@app.post("/api/reviews/schedule", response_model=ReviewAccepted, status_code=202, tags=["reviews"])
def request_schedule_review(body: ReviewRequest, request: Request, background: BackgroundTasks,
                            user: CurrentUser, conn: Conn, api: Schedule, deps: ReviewDeps):
    """Review version N against N-1: code checks, then a Claude draft letter and the number guardrail.
    Returns 202 with run_id at once; poll GET /api/runs/{run_id}."""
    enabled = conn.execute("select enabled from features where key = %s", (review.FEATURE,)).fetchone()
    if not (enabled and enabled["enabled"]):
        raise access.deny(conn, user, request, "The schedule_review feature is switched off.")
    if not access.can_see_project(conn, user, body.project_id):
        raise access.deny(conn, user, request, "You don't have access to this project.")
    details = {"project_id": body.project_id, "version": body.version}
    if body.version == 1:
        raise _refuse(conn, user, 400, "Version 1 is the first version of the project; there is no earlier "
                                       "version to compare it with.", details)
    project = api.project(body.project_id)  # validation only; the run fetches (and records) its own data
    if project is None:
        raise _refuse(conn, user, 404, f"Project '{body.project_id}' not found in p6-extract.", details)
    if body.version not in {v.get("number") for v in project.get("versions", [])}:
        raise _refuse(conn, user, 404, f"Project '{body.project_id}' has no version {body.version}.", details)
    run_id = review.create_run(conn, user.id, body.project_id, body.version, deps.model)
    background.add_task(review.run_review, run_id, user.id, body.project_id, body.version, deps)
    return ReviewAccepted(run_id=run_id, status="running")


def _visible_or_403(conn, user: User, request: Request, project_id: str | None, what: str) -> None:
    if project_id is None or not access.can_see_project(conn, user, project_id):
        if not user.is_admin:
            raise access.deny(conn, user, request, f"You don't have access to this {what}'s project.")


@app.get("/api/runs/{run_id}", response_model=RunOut, tags=["reviews"])
def get_run(run_id: int, request: Request, user: CurrentUser, conn: Conn):
    run = conn.execute(
        "select r.*, d.id as draft_id, d.status as draft_status from ai_runs r "
        "left join drafts d on d.run_id = r.id where r.id = %s order by d.id limit 1", (run_id,)).fetchone()
    if run is None:
        raise HTTPException(404, f"Run {run_id} not found.")
    _visible_or_403(conn, user, request, run["project_id"], "run")
    calls = conn.execute(
        "select seq, tool, arguments, not (result ? 'error') as ok, called_at from tool_calls "
        "where run_id = %s order by seq", (run_id,)).fetchall()
    return {**run, "tool_calls": calls}


_DRAFT_COLUMNS = ("d.id, d.run_id, d.status, r.feature, r.project_id, r.version_no, r.user_id as requested_by, "
                  "d.created_at, d.updated_at")


@app.get("/api/drafts", response_model=list[DraftSummary], tags=["reviews"])
def list_drafts(user: CurrentUser, conn: Conn,
                status: str | None = Query(None, description="blocked, draft, approved or rejected."),
                project_id: str | None = Query(None),
                limit: int = Query(100, ge=1, le=1000)):
    """Drafts of the projects this user may see, newest first."""
    granted = access.granted_project_ids(conn, user)
    return conn.execute(
        f"select {_DRAFT_COLUMNS} from drafts d join ai_runs r on r.id = d.run_id "
        "where (%(all)s or r.project_id = any(%(granted)s)) "
        "and (%(status)s::text is null or d.status = %(status)s) "
        "and (%(project)s::text is null or r.project_id = %(project)s) "
        "order by d.id desc limit %(limit)s",
        {"all": granted is None, "granted": sorted(granted or []), "status": status, "project": project_id,
         "limit": limit}).fetchall()


@app.get("/api/drafts/{draft_id}", response_model=DraftOut, tags=["reviews"])
def get_draft(draft_id: int, request: Request, user: CurrentUser, conn: Conn):
    draft = conn.execute(
        f"select {_DRAFT_COLUMNS}, d.content, r.model, r.guardrail_result from drafts d "
        "join ai_runs r on r.id = d.run_id where d.id = %s", (draft_id,)).fetchone()
    if draft is None:
        raise HTTPException(404, f"Draft {draft_id} not found.")
    _visible_or_403(conn, user, request, draft["project_id"], "draft")
    return draft
