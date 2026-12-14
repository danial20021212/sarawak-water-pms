"""File storage: one folder per import under STORAGE_DIR/imports/<id>/.

    source.<ext>   the uploaded file
    meta.json      ImportDetail (id, filename, project info, summary, warnings)
    data.json      ParsedSchedule (everything extracted)
"""
import hashlib
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path

from . import config
from .schemas import ImportDetail, ParsedSchedule

_ID_PATTERN = re.compile(r"^[0-9a-f]{32}$")


def imports_dir() -> Path:
    path = Path(config.STORAGE_DIR) / "imports"
    path.mkdir(parents=True, exist_ok=True)
    return path


def is_valid_id(import_id: str) -> bool:
    return bool(_ID_PATTERN.match(import_id))


def import_dir(import_id: str) -> Path:
    if not is_valid_id(import_id):
        raise ValueError("invalid import id")
    return imports_dir() / import_id


def create(import_id: str) -> Path:
    folder = import_dir(import_id)
    folder.mkdir(parents=True, exist_ok=False)
    return folder


def delete(import_id: str) -> None:
    shutil.rmtree(import_dir(import_id), ignore_errors=True)


def source_sha256(import_id: str) -> str | None:
    """SHA-256 of the stored upload (source.<ext>), or None if it is missing."""
    sources = sorted(import_dir(import_id).glob("source.*"))
    if len(sources) != 1:
        return None
    digest = hashlib.sha256()
    with sources[0].open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def save(import_id: str, filename: str, size: int, parsed: ParsedSchedule) -> ImportDetail:
    folder = import_dir(import_id)
    detail = ImportDetail(
        id=import_id,
        filename=filename,
        uploaded_at=datetime.now(timezone.utc),
        file_size_bytes=size,
        project=parsed.project,
        summary=parsed.summary,
        warnings=parsed.warnings,
    )
    (folder / "data.json").write_text(parsed.model_dump_json(indent=1), encoding="utf-8")
    # meta.json is written last: an import without it is incomplete and is not listed.
    (folder / "meta.json").write_text(detail.model_dump_json(indent=1), encoding="utf-8")
    return detail


def load_detail(import_id: str) -> ImportDetail | None:
    if not is_valid_id(import_id):
        return None
    path = import_dir(import_id) / "meta.json"
    if not path.is_file():
        return None
    return ImportDetail.model_validate_json(path.read_text(encoding="utf-8"))


def load_data(import_id: str) -> ParsedSchedule | None:
    if load_detail(import_id) is None:
        return None
    path = import_dir(import_id) / "data.json"
    return ParsedSchedule.model_validate_json(path.read_text(encoding="utf-8"))


def list_imports() -> list[ImportDetail]:
    items = []
    for folder in imports_dir().iterdir():
        if folder.is_dir() and is_valid_id(folder.name):
            detail = load_detail(folder.name)
            if detail is not None:
                items.append(detail)
    return sorted(items, key=lambda d: d.uploaded_at, reverse=True)
