"""Client for the p6-extract schedule API. The gateway reads schedule data only through this API,
never from p6-extract's storage folder."""
from collections.abc import Iterator

import httpx

from . import config

TIMEOUT_SECONDS = 10.0


class ScheduleApiError(Exception):
    """p6-extract could not be reached or gave an unexpected answer. The message is safe to show."""


class ScheduleApi:
    def __init__(self, base_url: str, transport: httpx.BaseTransport | None = None,
                 timeout: float = TIMEOUT_SECONDS):
        self.base_url = base_url
        self._client = httpx.Client(base_url=base_url, transport=transport, timeout=timeout)

    def close(self) -> None:
        self._client.close()

    def _get(self, path: str) -> httpx.Response:
        try:
            return self._client.get(path)
        except httpx.HTTPError as exc:
            raise ScheduleApiError(f"p6-extract is not reachable at {self.base_url} "
                                   f"({type(exc).__name__}).") from exc

    def _json(self, response: httpx.Response, path: str):
        if response.status_code != 200:
            raise ScheduleApiError(f"p6-extract answered {response.status_code} for GET {path}.")
        try:
            return response.json()
        except ValueError as exc:
            raise ScheduleApiError(f"p6-extract returned something that is not JSON for GET {path}.") from exc

    def health(self) -> dict:
        return self._json(self._get("/api/health"), "/api/health")

    def projects(self) -> list[dict]:
        """GET /api/projects: every project with its versions, oldest first (p6-extract's own shape)."""
        data = self._json(self._get("/api/projects"), "/api/projects")
        if not isinstance(data, list):
            raise ScheduleApiError("p6-extract returned an unexpected shape for GET /api/projects.")
        return data

    def compare_versions(self, project_id: str, number: int) -> dict:
        """GET /api/projects/{id}/versions/{n}/compare: version n against the version before it."""
        path = f"/api/projects/{project_id}/versions/{number}/compare"
        return self._json(self._get(path), path)

    def activities(self, import_id: str) -> list[dict]:
        """GET /api/imports/{id}/activities."""
        path = f"/api/imports/{import_id}/activities"
        data = self._json(self._get(path), path)
        if not isinstance(data, list):
            raise ScheduleApiError(f"p6-extract returned an unexpected shape for GET {path}.")
        return data

    def dashboard(self, project_id: str, version: int) -> dict:
        """GET /api/projects/{id}/dashboard?version=n: p6-extract's plain summary of one version."""
        path = f"/api/projects/{project_id}/dashboard"
        try:
            response = self._client.get(path, params={"version": version})
        except httpx.HTTPError as exc:
            raise ScheduleApiError(f"p6-extract is not reachable at {self.base_url} "
                                   f"({type(exc).__name__}).") from exc
        return self._json(response, f"{path}?version={version}")

    def project(self, project_id: str) -> dict | None:
        """One project, or None if p6-extract doesn't know it (404)."""
        path = f"/api/projects/{project_id}"
        response = self._get(path)
        if response.status_code == 404:
            return None
        return self._json(response, path)


def get_schedule_api() -> Iterator[ScheduleApi]:
    """FastAPI dependency. Tests replace it with a client on httpx.MockTransport."""
    api = ScheduleApi(config.schedule_api_url())
    try:
        yield api
    finally:
        api.close()
