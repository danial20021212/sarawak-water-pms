"""Test set-up.

- A throwaway database with a random name (gateway_test_<hex>) is created in the gateway's PostgreSQL
  container, using GATEWAY_DATABASE_URL from .env (or the environment) only to create and drop it.
  Its name is printed when it is created and again before it is dropped; only that database is dropped.
- p6-extract is faked with httpx.MockTransport; no real schedule service is called.
"""
import os
import uuid

import httpx
import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from app import config, db  # loads .env

ADMIN_URL = os.environ.get("GATEWAY_DATABASE_URL", "")
TEST_DB = f"gateway_test_{uuid.uuid4().hex[:12]}"

# Fake p6-extract data, in the shape of p6-extract's GET /api/projects (app/schemas.py Project).
P1 = "a" * 32
P2 = "b" * 32
P3 = "c" * 32
FAKE_PROJECTS = [
    {"id": pid, "name": name, "p6_project_id": code, "created_at": "2026-12-12T10:00:00Z",
     "versions": [{"number": 1, "import_id": "f" * 32, "filename": f"{code}.xer", "p6_project_id": code,
                   "data_date": "2010-06-20T00:00:00", "label": None, "added_at": "2026-12-12T10:00:00Z"}]}
    for pid, name, code in [(P1, "Cleopatra", "CLEO"), (P2, "Construction build", "CB"), (P3, "House", "B4U")]
]


class FakeScheduleApi:
    """Answers like p6-extract. `down = True` makes every call fail to connect."""

    def __init__(self):
        self.down = False
        self.projects = list(FAKE_PROJECTS)
        self.compares: dict[tuple[str, int], dict] = {}   # (project_id, version) -> compare result
        self.activities: dict[str, list[dict]] = {}       # import_id -> activities
        self.dashboards: dict[tuple[str, int], dict] = {} # (project_id, version) -> dashboard
        self.fail_paths: set[str] = set()                 # paths that answer 500
        self.calls: list[str] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request.url.path)
        if self.down:
            raise httpx.ConnectError("connection refused", request=request)
        path = request.url.path
        if path in self.fail_paths:
            return httpx.Response(500, json={"detail": "Internal Server Error"})
        if path == "/api/health":
            return httpx.Response(200, json={"status": "ok", "java_version": "21.0.8", "mpxj_version": "16.12.0"})
        if path == "/api/projects":
            return httpx.Response(200, json=self.projects)
        parts = path.strip("/").split("/")
        if len(parts) == 6 and parts[:2] == ["api", "projects"] and parts[3] == "versions" and parts[5] == "compare":
            found = self.compares.get((parts[2], int(parts[4])))
            return httpx.Response(200, json=found) if found else httpx.Response(404, json={"detail": "no"})
        if len(parts) == 4 and parts[:2] == ["api", "imports"] and parts[3] == "activities":
            found = self.activities.get(parts[2])
            return httpx.Response(200, json=found) if found is not None else httpx.Response(404, json={"detail": "no"})
        if len(parts) == 4 and parts[:2] == ["api", "projects"] and parts[3] == "dashboard":
            found = self.dashboards.get((parts[2], int(request.url.params.get("version", 0))))
            return httpx.Response(200, json=found) if found else httpx.Response(404, json={"detail": "no"})
        if path.startswith("/api/projects/"):
            pid = path.rsplit("/", 1)[1]
            found = next((p for p in self.projects if p["id"] == pid), None)
            if found is None:
                return httpx.Response(404, json={"detail": f"Project '{pid}' not found."})
            return httpx.Response(200, json=found)
        return httpx.Response(404, json={"detail": "Not Found"})

    def client(self):
        from app.schedule_api import ScheduleApi
        return ScheduleApi("http://p6-extract.test", transport=httpx.MockTransport(self.handler))


def _say(config_, text: str) -> None:
    reporter = config_.pluginmanager.get_plugin("terminalreporter")
    if reporter is not None:
        reporter.write_line(text)
    else:
        print(text)


@pytest.fixture(scope="session", autouse=True)
def test_database(request):
    if not ADMIN_URL:
        pytest.exit("GATEWAY_DATABASE_URL is not set (ai-gateway/.env). Start the database first.", 2)
    assert TEST_DB.startswith("gateway_test_")
    try:
        admin = psycopg.connect(ADMIN_URL, autocommit=True, connect_timeout=5)
    except psycopg.OperationalError as exc:
        pytest.exit(f"The gateway database is not reachable: {exc}", 2)
    with admin:
        admin.execute(sql.SQL("create database {}").format(sql.Identifier(TEST_DB)))
    _say(request.config, f"\ncreated test database {TEST_DB}")

    try:
        params = conninfo_to_dict(ADMIN_URL)
        params["dbname"] = TEST_DB
        os.environ["GATEWAY_DATABASE_URL"] = make_conninfo(**params)
        with db.connect() as conn:
            db.init_db(conn)
        yield TEST_DB
    finally:
        os.environ["GATEWAY_DATABASE_URL"] = ADMIN_URL
        _say(request.config, f"\ndropping test database {TEST_DB}")
        with psycopg.connect(ADMIN_URL, autocommit=True, connect_timeout=5) as admin:
            admin.execute(sql.SQL("drop database {} with (force)").format(sql.Identifier(TEST_DB)))


@pytest.fixture
def conn(test_database):
    with db.connect() as c:
        yield c


@pytest.fixture
def fake_api():
    return FakeScheduleApi()


class FakeClaude:
    """Stands in for app.claude.ClaudeClient. Set `text` (the answer), or `error` (raised)."""

    def __init__(self):
        self.text: str | None = None
        self.error: Exception | None = None
        self.stop_reason = "end_turn"
        self.calls: list[dict] = []

    def complete(self, *, model, system, user, schema, effort="medium"):
        from app.claude import ClaudeReply
        self.calls.append({"model": model, "system": system, "user": user, "schema": schema})
        if self.error is not None:
            raise self.error
        assert self.text is not None, "FakeClaude.text not set"
        return ClaudeReply(text=self.text, model=model, stop_reason=self.stop_reason,
                           input_tokens=1234, output_tokens=321)


@pytest.fixture
def fake_claude():
    return FakeClaude()


class FakeAssistantClaude:
    """Stands in for ClaudeClient.create() in a tool loop. `script` is a list of turns, each a list of
    blocks ({"type": "tool_use", "name", "input"} or {"type": "text", "text"}); a turn with a tool_use
    stops with 'tool_use', any other with `stop_reason` (default end_turn). Records every request."""

    def __init__(self):
        self.script: list[list[dict]] = []
        self.error: Exception | None = None
        self.stop_reason = "end_turn"
        self.requests: list[dict] = []

    def create(self, *, model, system, messages, tools, schema, effort="medium"):
        from app.claude import ClaudeTurn
        import copy
        self.requests.append({"model": model, "system": system, "messages": copy.deepcopy(messages),
                              "tools": tools, "schema": schema})
        if self.error is not None:
            raise self.error
        assert self.script, "FakeAssistantClaude: no turn left in the script"
        blocks = [dict(b) for b in self.script.pop(0)]
        for i, b in enumerate(blocks):
            if b["type"] == "tool_use":
                b.setdefault("id", f"toolu_{len(self.requests)}_{i}")
        stop = "tool_use" if any(b["type"] == "tool_use" for b in blocks) else self.stop_reason
        return ClaudeTurn(content=blocks, blocks=blocks, model=model, stop_reason=stop,
                          input_tokens=1000, output_tokens=100)


@pytest.fixture
def fake_assistant():
    return FakeAssistantClaude()


@pytest.fixture
def client(test_database, fake_api, fake_claude, fake_assistant):
    from fastapi.testclient import TestClient

    from app import assistant, review
    from app.main import app, get_assistant_deps, get_review_deps
    from app.schedule_api import get_schedule_api

    def override():
        api = fake_api.client()
        try:
            yield api
        finally:
            api.close()

    app.dependency_overrides[get_schedule_api] = override
    app.dependency_overrides[get_review_deps] = lambda: review.ReviewDeps(
        schedule_api=fake_api.client, claude=lambda: fake_claude, model="claude-opus-5-5")
    app.dependency_overrides[get_assistant_deps] = lambda: assistant.AssistantDeps(
        schedule_api=fake_api.client, claude=lambda: fake_assistant, model="claude-opus-5-5")
    try:
        with TestClient(app) as c:
            yield c
    finally:
        app.dependency_overrides.pop(get_schedule_api, None)
        app.dependency_overrides.pop(get_review_deps, None)
        app.dependency_overrides.pop(get_assistant_deps, None)


@pytest.fixture(autouse=True)
def clean_state(test_database):
    """project_access and features are the only tables tests change that may be reset; the
    append-only tables keep growing, so tests look only at rows added after they start."""
    yield
    with db.connect() as c:
        c.execute("delete from project_access")
        c.execute("update features set enabled = (key in ('schedule_review', 'assistant'))")


def last_audit_id(conn) -> int:
    return conn.execute("select coalesce(max(id), 0) as n from audit_events").fetchone()["n"]


def audit_since(conn, after_id: int) -> list[dict]:
    return conn.execute("select * from audit_events where id > %s order by id", (after_id,)).fetchall()


def headers(user_id: str) -> dict:
    return {"X-User-Id": user_id}
