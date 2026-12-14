import os
import shutil
import tempfile
from pathlib import Path

import pytest

# Use a throwaway storage folder; must be set before the app is imported.
os.environ["SCHEDULE_STORAGE_DIR"] = tempfile.mkdtemp(prefix="schedule-tests-")

from fastapi.testclient import TestClient  # noqa: E402

from app import jvm  # noqa: E402
from app.main import app  # noqa: E402

# Start the JVM on the main thread. TestClient runs the app's lifespan in a background
# thread, and a JVM started there makes the process hang on exit.
jvm.ensure_started()

SAMPLE = Path(__file__).resolve().parent.parent / "sample-files" / "cleopatra elmohandesen.xer"


def pytest_sessionfinish(session, exitstatus):
    shutil.rmtree(os.environ["SCHEDULE_STORAGE_DIR"], ignore_errors=True)


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="session")
def imported(client):
    """Upload the cleopatra file once and return the import response."""
    with SAMPLE.open("rb") as f:
        response = client.post("/api/import", files={"file": (SAMPLE.name, f, "application/octet-stream")})
    assert response.status_code == 201, response.text
    return response.json()


@pytest.fixture(scope="session")
def import_id(imported):
    return imported["id"]


V2_XER = SAMPLE.parent / "cleopatra v2.xer"
V2_XML = SAMPLE.parent / "cleopatra v2 baseline.xml"


def upload(client, path: Path, name: str | None = None) -> dict:
    with path.open("rb") as f:
        r = client.post("/api/import", files={"file": (name or path.name, f, "application/octet-stream")})
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture(scope="session")
def xer_v2_import(client):
    """cleopatra v2.xer: the revised programme (A1050 48 h -> 160 h), no baseline."""
    return upload(client, V2_XER)


@pytest.fixture(scope="session")
def xml_import(client):
    """cleopatra v2 baseline.xml: the revised programme with the original as its baseline."""
    return upload(client, V2_XML)
