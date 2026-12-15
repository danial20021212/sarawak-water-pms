"""AI gateway: users, access checks, feature switches, the audit log (step 1); schedule review runs and
drafts (step 2); officer edits, approvals and rejections (step 3); project version approval and the
schedule assistant (step 4).

Run from ai-gateway/:  ./.venv/Scripts/python.exe -m uvicorn app.main:app --port 8100
"""
from datetime import datetime
from typing import Annotated

import psycopg
from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Path, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints

from . import access, approvals, assistant, audit, config, db, review
from .access import User
from .claude import ClaudeClient, ClaudeError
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


class ReviewOut(BaseModel):
    user_id: str
    user_name: str
    role: str
    action: str
    comment: str | None
    self_approved: bool
    created_at: datetime


class DraftOut(DraftSummary):
    model: str | None
    content: dict
    guardrail_result: dict | None = Field(description="The guardrail result on Claude's draft (from the run). "
                                          "An officer's edit is checked again: see content.officer_check and "
                                          "each statement's officer_flags.")
    reviews: list[ReviewOut] = Field(description="Edits, approvals and rejections, oldest first.")


Comment = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]
RequiredComment = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class DraftEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    statements: list[review.Statement] = Field(min_length=1, max_length=100)
    comment: Comment | None = None


class ApproveBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    comment: Comment | None = None


class RejectBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    comment: RequiredComment = Field(description="Required: why the draft is rejected.")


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


def _draft_out(conn, draft_id: int) -> dict:
    draft = conn.execute(
        f"select {_DRAFT_COLUMNS}, d.content, r.model, r.guardrail_result from drafts d "
        "join ai_runs r on r.id = d.run_id where d.id = %s", (draft_id,)).fetchone()
    reviews = conn.execute(
        "select v.user_id, u.name as user_name, coalesce(v.role, u.role) as role, v.action, v.comment, "
        "v.self_approved, v.created_at from reviews v join users u on u.id = v.user_id "
        "where v.draft_id = %s order by v.id", (draft_id,)).fetchall()
    return {**draft, "reviews": reviews}


def _draft_head(conn, draft_id: int, user: User, request: Request) -> dict:
    """The draft's run and project, after the 404 and project-access (403) checks."""
    head = conn.execute("select d.id, d.run_id, r.project_id from drafts d join ai_runs r on r.id = d.run_id "
                        "where d.id = %s", (draft_id,)).fetchone()
    if head is None:
        raise HTTPException(404, f"Draft {draft_id} not found.")
    _visible_or_403(conn, user, request, head["project_id"], "draft")
    return head


@app.get("/api/drafts/{draft_id}", response_model=DraftOut, tags=["reviews"])
def get_draft(draft_id: int, request: Request, user: CurrentUser, conn: Conn):
    _draft_head(conn, draft_id, user, request)
    return _draft_out(conn, draft_id)


def _flag_count(content: dict) -> int:
    return sum(len(st.get("officer_flags", [])) for st in content.get("statements", []))


def _act_on_draft(conn, user: User, request: Request, draft_id: int, action: str, apply) -> dict:
    """Lock the draft row, decide with access.approval_decision, and call apply(locked_row) in the same
    transaction. A refusal for the user (role, access) is 403 and audited as access_denied; a refusal for the
    draft's status is 409 and audited as draft_action_refused."""
    head = _draft_head(conn, draft_id, user, request)
    has_access = access.can_see_project(conn, user, head["project_id"])
    with conn.transaction():
        locked = conn.execute("select id, run_id, status, content from drafts where id = %s for update",
                              (draft_id,)).fetchone()
        decision = access.approval_decision(user.role, has_access, locked["status"], action)
        if decision.allowed:
            apply(locked)
    if not decision.allowed:
        if decision.conflict:
            audit.record(conn, "draft_action_refused", user_id=user.id, run_id=head["run_id"], draft_id=draft_id,
                         details={"action": action, "status": locked["status"], "reason": decision.reason})
            raise HTTPException(409, decision.reason)
        raise access.deny(conn, user, request, decision.reason)
    return _draft_out(conn, draft_id)


def _add_review(conn, draft: dict, user: User, action: str, content: dict, comment: str | None) -> bool:
    """Insert the reviews row (with a snapshot of the content); returns self_approved (set by a trigger)."""
    return conn.execute(
        "insert into reviews (draft_id, user_id, role, action, content, comment) values (%s, %s, %s, %s, %s, %s) "
        "returning self_approved",
        (draft["id"], user.id, user.role, action, Jsonb(content), comment)).fetchone()["self_approved"]


@app.put("/api/drafts/{draft_id}", response_model=DraftOut, tags=["reviews"])
def edit_draft(draft_id: int, body: DraftEdit, request: Request, user: CurrentUser, conn: Conn):
    """Replace the draft's statements. Only a draft in status 'draft'; officer or manager with project access.
    The guardrail runs again on the new text, against the data the run used, but does not block: values the
    cited data doesn't support are listed in each statement's officer_flags."""
    head = _draft_head(conn, draft_id, user, request)
    try:
        summary, checks, activities = review.run_data(conn, head["run_id"])
    except review.ReviewError as exc:
        raise HTTPException(409, str(exc)) from exc
    statements, officer_check = review.officer_check([s.model_dump() for s in body.statements], summary, checks,
                                                     activities)
    comment = body.comment or None

    def apply(draft):
        content = {**draft["content"], "statements": statements, "edited": True, "officer_check": officer_check}
        conn.execute("update drafts set content = %s where id = %s", (Jsonb(content), draft["id"]))
        _add_review(conn, draft, user, "edit", content, comment)
        audit.record(conn, "draft_edited", user_id=user.id, run_id=draft["run_id"], draft_id=draft["id"],
                     details={**officer_check, "officer_flags": _flag_count(content), "comment": comment})

    return _act_on_draft(conn, user, request, draft_id, "edit", apply)


@app.post("/api/drafts/{draft_id}/approve", response_model=DraftOut, tags=["reviews"])
def approve_draft(draft_id: int, request: Request, user: CurrentUser, conn: Conn, body: ApproveBody | None = None):
    """Approve a draft waiting for review (access.approval_decision). Final: an approved draft never changes."""
    comment = (body.comment if body else None) or None

    def apply(draft):
        conn.execute("update drafts set status = 'approved' where id = %s", (draft["id"],))
        self_approved = _add_review(conn, draft, user, "approve", draft["content"], comment)
        audit.record(conn, "draft_approved", user_id=user.id, run_id=draft["run_id"], draft_id=draft["id"],
                     details={"self_approved": self_approved, "officer_flags": _flag_count(draft["content"]),
                              "comment": comment})

    return _act_on_draft(conn, user, request, draft_id, "approve", apply)


@app.post("/api/drafts/{draft_id}/reject", response_model=DraftOut, tags=["reviews"])
def reject_draft(draft_id: int, body: RejectBody, request: Request, user: CurrentUser, conn: Conn):
    """Reject a draft waiting for review; a comment is required. Same role rules as approving. Final."""
    def apply(draft):
        conn.execute("update drafts set status = 'rejected' where id = %s", (draft["id"],))
        _add_review(conn, draft, user, "reject", draft["content"], body.comment)
        audit.record(conn, "draft_rejected", user_id=user.id, run_id=draft["run_id"], draft_id=draft["id"],
                     details={"comment": body.comment})

    return _act_on_draft(conn, user, request, draft_id, "reject", apply)


# ---------------------------------------------------------------- project version approval (step 4)

ProjectId = Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,64}$", description="The p6-extract project id.")]


class VersionApproval(BaseModel):
    version: int
    status: str = Field(description="submitted (no decision yet), approved or rejected.")
    reason: str | None = Field(description="The rejection reason, or the comment given with an approval.")
    decided_by_name: str | None
    decided_role: str | None
    decided_at: datetime | None
    can_decide: bool = Field(description="Whether the current user may approve or reject this version now.")


class VersionApproveBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    comment: Comment | None = None


class VersionRejectBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: RequiredComment = Field(description="Required: why the version is rejected.")


def _project_or_404(conn, user: User, api: ScheduleApi, project_id: str, details: dict) -> dict:
    project = api.project(project_id)
    if project is None:
        audit.record(conn, "version_decision_refused", user_id=user.id, details={**details, "status": 404})
        raise HTTPException(404, f"Project '{project_id}' not found in p6-extract.")
    return project


@app.get("/api/projects/{project_id}/approvals", response_model=list[VersionApproval], tags=["approvals"])
def list_approvals(project_id: ProjectId, request: Request, user: CurrentUser, conn: Conn, api: Schedule):
    """Each version's status (submitted, approved, rejected), who decided and when, and whether the current
    user may decide now. Anyone with access to the project, contractors included."""
    if not access.can_see_project(conn, user, project_id):
        raise access.deny(conn, user, request, "You don't have access to this project.")
    project = api.project(project_id)
    if project is None:
        raise HTTPException(404, f"Project '{project_id}' not found in p6-extract.")
    return approvals.approvals(conn, user, project)


def _decide_version(conn, user: User, request: Request, api: ScheduleApi, project_id: str, number: int,
                    decision: str, reason: str | None) -> dict:
    has_access = access.can_see_project(conn, user, project_id)
    who = access.version_decision(user.role, has_access, approvals.SUBMITTED)
    if not who.allowed:
        raise access.deny(conn, user, request, who.reason)
    details = {"project_id": project_id, "version": number, "decision": decision}
    project = _project_or_404(conn, user, api, project_id, details)
    if number not in {v.get("number") for v in project.get("versions", [])}:
        audit.record(conn, "version_decision_refused", user_id=user.id, details={**details, "status": 404})
        raise HTTPException(404, f"Project '{project_id}' has no version {number}.")
    current = approvals.decisions(conn, project_id).get(number)
    status = current["decision"] if current else approvals.SUBMITTED
    if status == approvals.SUBMITTED and approvals.decide(conn, user, project_id, number, decision, reason):
        return approvals.entry(number, approvals.decisions(conn, project_id)[number], user, has_access)
    if status == approvals.SUBMITTED:  # another request decided first
        status = approvals.decisions(conn, project_id)[number]["decision"]
    refusal = access.version_decision(user.role, has_access, status)
    audit.record(conn, "version_decision_refused", user_id=user.id,
                 details={**details, "status": 409, "current": status, "reason": refusal.reason})
    raise HTTPException(409, refusal.reason)


@app.post("/api/projects/{project_id}/versions/{number}/approve", response_model=VersionApproval,
          tags=["approvals"])
def approve_version(project_id: ProjectId, number: Annotated[int, Path(ge=1)], request: Request,
                    user: CurrentUser, conn: Conn, api: Schedule, body: VersionApproveBody | None = None):
    """Approve a submitted version. Project Manager (officer) or Management (manager) with access. Final."""
    comment = (body.comment if body else None) or None
    return _decide_version(conn, user, request, api, project_id, number, "approved", comment)


@app.post("/api/projects/{project_id}/versions/{number}/reject", response_model=VersionApproval,
          tags=["approvals"])
def reject_version(project_id: ProjectId, number: Annotated[int, Path(ge=1)], body: VersionRejectBody,
                   request: Request, user: CurrentUser, conn: Conn, api: Schedule):
    """Reject a submitted version; a reason is required. Same roles as approving. Final: the contractor
    resubmits as a new version."""
    return _decide_version(conn, user, request, api, project_id, number, "rejected", body.reason)


# ---------------------------------------------------------------- schedule assistant (step 4)

def get_assistant_deps() -> assistant.AssistantDeps:
    """What the assistant uses. Tests replace this with fakes."""
    return assistant.AssistantDeps(schedule_api=lambda: ScheduleApi(config.schedule_api_url()),
                                   claude=ClaudeClient, model=config.gateway_model())


AssistantDeps = Annotated[assistant.AssistantDeps, Depends(get_assistant_deps)]


@app.post("/api/assistant/chat", response_model=assistant.ChatResponse, tags=["assistant"])
def assistant_chat(body: assistant.ChatRequest, request: Request, user: CurrentUser, conn: Conn, api: Schedule,
                   deps: AssistantDeps):
    """Ask about one project (mode "ask"), or turn the officer's rough words into a rejection reason
    (mode "write_reason"). Claude reads the project only through tools that check access on every call.
    The answer passes the number guardrail, or is blocked with a notice. Contractors may not use it."""
    enabled = conn.execute("select enabled from features where key = %s", (assistant.FEATURE,)).fetchone()
    if not (enabled and enabled["enabled"]):
        raise access.deny(conn, user, request, "The assistant feature is switched off.")
    if user.role not in access.ASSISTANT_ROLES:
        raise access.deny(conn, user, request, f"The {user.role} role may not use the assistant.")
    if not access.can_see_project(conn, user, body.project_id):
        raise access.deny(conn, user, request, "You don't have access to this project.")
    project = api.project(body.project_id)  # validation only; the tools fetch (and record) their own data
    details = {"project_id": body.project_id, "version": body.version, "mode": body.mode}
    if project is None:
        raise _refuse_assistant(conn, user, 404, f"Project '{body.project_id}' not found in p6-extract.", details)
    if body.version not in {v.get("number") for v in project.get("versions", [])}:
        raise _refuse_assistant(conn, user, 404, f"Project '{body.project_id}' has no version {body.version}.",
                                details)
    try:
        return assistant.chat(conn, user, body, deps)
    except (assistant.AssistantError, ClaudeError) as exc:
        raise HTTPException(502, f"The assistant could not answer: {exc}") from exc


def _refuse_assistant(conn, user: User, status: int, reason: str, details: dict) -> HTTPException:
    audit.record(conn, "assistant_refused", user_id=user.id, details={**details, "status": status, "reason": reason})
    return HTTPException(status, reason)
