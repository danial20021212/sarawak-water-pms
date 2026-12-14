"""Projects and their versions: one JSON file per project under STORAGE_DIR/projects/<id>.json.

A project is an ordered list of versions; each version points to an import. The user decides
which imports belong together: nothing is merged or added automatically.

Rules:
- An import belongs to at most one project, and appears in it once.
- Imports are never deleted or replaced: adding a version only appends.
- Nothing is derived as a baseline: version comparison and baseline variance stay separate.
"""
import os
import re
import threading
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from . import config, storage
from .schemas import Project, ProjectSuggestion, ProjectSuggestions, ProjectVersion, VersionAdded

_ID_PATTERN = re.compile(r"^[0-9a-f]{32}$")
_lock = threading.Lock()  # one writer at a time (single process)


class ProjectError(Exception):
    """Message is safe to show to users; status is the HTTP status to return."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def projects_dir() -> Path:
    path = Path(config.STORAGE_DIR) / "projects"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _path(project_id: str) -> Path:
    return projects_dir() / f"{project_id}.json"


def _write(project: Project) -> None:
    """Write to a temporary file and rename, so a crash never leaves half a file."""
    target = _path(project.id)
    tmp = target.with_suffix(".json.tmp")
    tmp.write_text(project.model_dump_json(indent=1), encoding="utf-8")
    os.replace(tmp, target)


def get(project_id: str) -> Project | None:
    if not _ID_PATTERN.match(project_id):
        return None
    path = _path(project_id)
    if not path.is_file():
        return None
    return Project.model_validate_json(path.read_text(encoding="utf-8"))


def list_projects() -> list[Project]:
    items = [get(p.stem) for p in projects_dir().glob("*.json")]
    return sorted((p for p in items if p is not None), key=lambda p: p.created_at)


def _project_containing(import_id: str) -> tuple[Project, ProjectVersion] | None:
    for project in list_projects():
        for v in project.versions:
            if v.import_id == import_id:
                return project, v
    return None


def _import_or_error(import_id: str):
    detail = storage.load_detail(import_id)
    if detail is None:
        raise ProjectError(404, f"Import '{import_id}' not found.")
    return detail


def _check_not_registered(import_id: str, project_id: str | None = None) -> None:
    found = _project_containing(import_id)
    if found is None:
        return
    project, version = found
    if project.id == project_id:
        raise ProjectError(409, f"Import '{import_id}' is already version {version.number} of this project.")
    raise ProjectError(409, f"Import '{import_id}' is already version {version.number} of project "
                            f"'{project.name}' ({project.id}). An import can belong to one project only.")


def _version(number: int, detail, label: str | None) -> ProjectVersion:
    return ProjectVersion(number=number, import_id=detail.id, filename=detail.filename,
                          p6_project_id=detail.project.project_id, data_date=detail.project.data_date,
                          label=label, added_at=datetime.now(timezone.utc))


def create(import_id: str, name: str | None = None, label: str | None = None) -> Project:
    with _lock:
        detail = _import_or_error(import_id)
        _check_not_registered(import_id)
        project = Project(
            id=uuid4().hex,
            name=name or detail.project.name or detail.project.project_id,
            p6_project_id=detail.project.project_id,
            created_at=datetime.now(timezone.utc),
            versions=[_version(1, detail, label)],
        )
        _write(project)
        return project


def add_version(project_id: str, import_id: str, label: str | None = None) -> VersionAdded:
    with _lock:
        project = get(project_id)
        if project is None:
            raise ProjectError(404, f"Project '{project_id}' not found.")
        detail = _import_or_error(import_id)
        _check_not_registered(import_id, project_id)

        previous = project.versions[-1]
        version = _version(previous.number + 1, detail, label)
        warnings = version_warnings(project, previous, version)
        project.versions.append(version)
        _write(project)
        return VersionAdded(project=project, version=version, warnings=warnings)


def version_warnings(project: Project, previous: ProjectVersion, version: ProjectVersion) -> list[str]:
    """Things to check about `version` against the version before it (shown when it is added,
    and again on the dashboard)."""
    warnings = []
    if project.p6_project_id is not None and version.p6_project_id != project.p6_project_id:
        warnings.append(f"The file's project ID '{version.p6_project_id}' differs from the project's "
                        f"'{project.p6_project_id}'. Check that this is the same programme.")
    if _identical(version.import_id, previous.import_id):
        warnings.append(f"This file is identical to version {previous.number}. "
                        "Check that it is the update you meant to add.")
    if previous.data_date and version.data_date and version.data_date < previous.data_date:
        warnings.append(f"The data date {version.data_date.isoformat()} is earlier than version "
                        f"{previous.number}'s ({previous.data_date.isoformat()}).")
    return warnings


def _identical(import_id: str, other_id: str) -> bool | None:
    """Are the two imports' stored source files byte-identical? None if either is missing."""
    a, b = storage.source_sha256(import_id), storage.source_sha256(other_id)
    return None if a is None or b is None else a == b


def version_pair(project_id: str, number: int) -> tuple[ProjectVersion, ProjectVersion]:
    """(previous, this) for comparing version `number` with the one before it."""
    project = get(project_id)
    if project is None:
        raise ProjectError(404, f"Project '{project_id}' not found.")
    by_number = {v.number: v for v in project.versions}
    if number not in by_number:
        raise ProjectError(404, f"Project '{project_id}' has no version {number}.")
    previous = [v for v in project.versions if v.number < number]
    if not previous:
        raise ProjectError(400, f"Version {number} is the first version; there is no previous version to compare with.")
    return previous[-1], by_number[number]


def _activity_ids(import_id: str, with_names: bool = False) -> set:
    """activity_ids of an import; (activity_id, name) pairs when with_names is set."""
    data = storage.load_data(import_id)
    if data is None:
        return set()
    return {(a.activity_id, a.name) if with_names else a.activity_id
            for a in data.activities if a.activity_id is not None}


def suggest(import_id: str) -> ProjectSuggestions:
    """Projects this import might be the next version of. Only suggests; never adds."""
    detail = _import_or_error(import_id)
    found = _project_containing(import_id)
    suggestions = []
    for project in list_projects():
        if found is not None and project.id == found[0].id:
            continue
        latest = project.versions[-1]
        # Without a project ID on both sides (MS Project), IDs alone say little: Unique IDs start at 1
        # in every file. Then an activity only counts as shared if its name is the same too.
        with_names = detail.project.project_id is None or project.p6_project_id is None
        ids = _activity_ids(import_id, with_names)
        other = _activity_ids(latest.import_id, with_names)
        shared, union = len(ids & other), len(ids | other)
        percent = round(100 * shared / union, 1) if union else 0.0
        match = detail.project.project_id is not None and detail.project.project_id == project.p6_project_id
        if not match and shared == 0:
            continue
        suggestions.append(ProjectSuggestion(
            project_id=project.id, project_name=project.name, p6_project_id=project.p6_project_id,
            latest_version=latest.number, latest_import_id=latest.import_id,
            project_id_match=match, matched_on="activity_id_and_name" if with_names else "activity_id",
            shared_activity_ids_percent=percent, shared_activity_ids=shared,
            only_in_import=len(ids - other), only_in_project=len(other - ids),
            identical_to_latest=_identical(import_id, latest.import_id),
        ))
    suggestions.sort(key=lambda s: (not s.project_id_match, -s.shared_activity_ids_percent))
    return ProjectSuggestions(
        import_id=import_id,
        p6_project_id=detail.project.project_id,
        already_in_project=found[0].id if found else None,
        suggestions=suggestions,
        note="Suggestions only. Nothing is added until you call POST /api/projects/{id}/versions "
             "or create a new project with POST /api/projects.",
    )
