"""Schedule import API. Run with: uvicorn app.main:app --reload"""
from contextlib import asynccontextmanager
from datetime import date
from importlib.metadata import version
from pathlib import Path
from uuid import uuid4

from fastapi import Depends, FastAPI, File, HTTPException, Query, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware

from . import compare, config, dashboard, jvm, projects, storage
from .extractor import ScheduleReadError, read_schedule
from .schemas import (
    Activity,
    AddVersionRequest,
    Calendar,
    CompareResult,
    CreateProjectRequest,
    ImportDetail,
    ParsedSchedule,
    PortfolioItem,
    Project,
    ProjectDashboard,
    ProjectSuggestions,
    Relationship,
    VarianceResult,
    VersionAdded,
    WbsNode,
)

CHUNK_SIZE = 1024 * 1024


@asynccontextmanager
async def lifespan(_app: FastAPI):
    config.status_thresholds()  # stops start-up with a clear message if the thresholds are invalid
    jvm.ensure_started()
    yield


app = FastAPI(
    title="Schedule Import API",
    version="0.1.0",
    description="Imports Primavera P6 (.xer, .xml) and Microsoft Project (.mpp, .xml) "
    "schedules with MPXJ and returns activities, WBS, relationships and calendars.",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health", tags=["system"])
def health() -> dict:
    return {"status": "ok", "java_version": jvm.java_version(), "mpxj_version": version("mpxj")}


@app.post("/api/import", response_model=ImportDetail, status_code=201, tags=["imports"])
async def import_schedule(file: UploadFile = File(..., description=".xer, .xml or .mpp file")):
    filename = Path(file.filename or "").name
    extension = Path(filename).suffix.lower()
    if extension not in config.ALLOWED_EXTENSIONS:
        allowed = ", ".join(sorted(config.ALLOWED_EXTENSIONS))
        raise HTTPException(415, f"Unsupported file type '{extension or filename}'. Allowed: {allowed}.")

    import_id = uuid4().hex
    folder = storage.create(import_id)
    source = folder / f"source{extension}"
    limit = config.max_upload_bytes()
    size = 0
    try:
        with source.open("wb") as out:
            while chunk := await file.read(CHUNK_SIZE):
                size += len(chunk)
                if size > limit:
                    raise HTTPException(413, f"File is larger than the {config.MAX_UPLOAD_MB:g} MB limit.")
                out.write(chunk)
        if size == 0:
            raise HTTPException(400, "The uploaded file is empty.")
        parsed = await run_in_threadpool(read_schedule, str(source))
        return storage.save(import_id, filename, size, parsed)
    except ScheduleReadError as exc:
        storage.delete(import_id)
        raise HTTPException(422, str(exc)) from exc
    except BaseException:
        storage.delete(import_id)
        raise


@app.get("/api/imports", response_model=list[ImportDetail], tags=["imports"])
def list_imports():
    return storage.list_imports()


def _detail_or_404(import_id: str) -> ImportDetail:
    detail = storage.load_detail(import_id)
    if detail is None:
        raise HTTPException(404, f"Import '{import_id}' not found.")
    return detail


def _data_or_404(import_id: str) -> ParsedSchedule:
    data = storage.load_data(import_id)
    if data is None:
        raise HTTPException(404, f"Import '{import_id}' not found.")
    return data


@app.get("/api/imports/{import_id}", response_model=ImportDetail, tags=["imports"])
def get_import(import_id: str):
    return _detail_or_404(import_id)


@app.get("/api/imports/{import_id}/activities", response_model=list[Activity], tags=["schedule"])
def get_activities(import_id: str):
    return _data_or_404(import_id).activities


@app.get("/api/imports/{import_id}/wbs", response_model=list[WbsNode], tags=["schedule"])
def get_wbs(import_id: str):
    return _data_or_404(import_id).wbs


@app.get("/api/imports/{import_id}/relationships", response_model=list[Relationship], tags=["schedule"])
def get_relationships(import_id: str):
    return _data_or_404(import_id).relationships


@app.get("/api/imports/{import_id}/calendars", response_model=list[Calendar], tags=["schedule"])
def get_calendars(import_id: str):
    return _data_or_404(import_id).calendars


# ---------------------------------------------------------------- comparison

@app.get("/api/compare", response_model=CompareResult, tags=["comparison"])
def compare_imports(
    from_id: str = Query(..., alias="from", description="Import id of the earlier version."),
    to_id: str = Query(..., alias="to", description="Import id of the later version."),
):
    """Compare two imports. Activities are matched by activity_id; only changes are returned."""
    return compare.compare(_detail_or_404(from_id), _data_or_404(from_id),
                           _detail_or_404(to_id), _data_or_404(to_id))


@app.get("/api/imports/{import_id}/variance", response_model=VarianceResult, tags=["comparison"])
def get_variance(import_id: str):
    """Current values against the baseline stored in the same file. 409 if the file has none."""
    detail = _detail_or_404(import_id)
    if not detail.summary.has_baseline:
        message = f"Import '{import_id}' ({detail.filename}) has no baseline, so there is nothing to compare against."
        linked = detail.project.baseline_project_id
        if linked is not None:
            message += (f" The file links to baseline project {linked}, but that baseline is not included "
                        "in the file. Use compare between two imports instead, or import a file that "
                        "contains the baseline (for example P6 XML exported with its baseline).")
        else:
            message += " Use compare between two imports instead."
        raise HTTPException(409, message)
    return compare.variance(detail, _data_or_404(import_id))


# ---------------------------------------------------------------- projects and versions

def _project_call(func, *args):
    try:
        return func(*args)
    except projects.ProjectError as exc:
        raise HTTPException(exc.status, str(exc)) from exc


@app.get("/api/imports/{import_id}/project-suggestions", response_model=ProjectSuggestions, tags=["projects"])
def get_project_suggestions(import_id: str):
    """Projects this import could be the next version of: same P6 project ID, and the percentage of
    activity IDs shared with each project's latest version. Nothing is added automatically."""
    return _project_call(projects.suggest, import_id)


@app.post("/api/projects", response_model=Project, status_code=201, tags=["projects"])
def create_project(body: CreateProjectRequest):
    """Create a project with the import as version 1. 409 if the import is already in a project."""
    return _project_call(projects.create, body.import_id, body.name, body.label)


@app.get("/api/projects", response_model=list[Project], tags=["projects"])
def list_projects():
    return projects.list_projects()


@app.get("/api/projects/{project_id}", response_model=Project, tags=["projects"])
def get_project(project_id: str):
    project = projects.get(project_id)
    if project is None:
        raise HTTPException(404, f"Project '{project_id}' not found.")
    return project


@app.post("/api/projects/{project_id}/versions", response_model=VersionAdded, status_code=201, tags=["projects"])
def add_project_version(project_id: str, body: AddVersionRequest):
    """Append the import as the next version. 409 if the import is already in a project."""
    return _project_call(projects.add_version, project_id, body.import_id, body.label)


@app.get("/api/projects/{project_id}/versions/{number}/compare", response_model=CompareResult, tags=["projects"])
def compare_with_previous_version(project_id: str, number: int):
    """Compare version `number` with the version before it (same result as /api/compare)."""
    previous, current = _project_call(projects.version_pair, project_id, number)
    return compare_imports(from_id=previous.import_id, to_id=current.import_id)


# ---------------------------------------------------------------- dashboard (read-only)

@app.get("/api/projects/{project_id}/dashboard", response_model=ProjectDashboard, tags=["dashboard"])
def get_project_dashboard(
    project_id: str,
    version: int | None = Query(None, description="Version number; default the latest."),
    today: date = Depends(dashboard.get_today),
):
    """Plain summary of one project version for a project manager: status, headline, KPIs,
    progress, activities that need attention, milestones, version history."""
    return _project_call(dashboard.project_dashboard, project_id, version, today)


@app.get("/api/dashboard", response_model=list[PortfolioItem], tags=["dashboard"])
def get_portfolio(today: date = Depends(dashboard.get_today)):
    """One short summary per project (its latest version). Imports in no project are not included."""
    return _project_call(dashboard.portfolio, today)
