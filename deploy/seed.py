"""Demo data for an empty server. Run from deploy/:

    docker compose --profile seed run --rm seed

Loads three projects into p6-extract and gives the three demo users access to them in the gateway:

    Cleopatra              v1 cleopatra elmohandesen.xer, v2 cleopatra v2.xer
    construction-build     v1 construction-build.mpp,     v2 construction-build.xml
    Cleopatra review demo  v1 and v2 as Cleopatra,        v3 cleopatra v3 DEMO-modified.xer

Safe to run again: a project whose name already exists is not loaded twice (its grants are still
checked). Runs in the gateway image, so it uses the gateway's own grant code and audit events.
"""
import sys
from pathlib import Path

import httpx

from app import config, db, grants
from app.schedule_api import ScheduleApi

SAMPLES = Path("/seed/sample-files")
DEMO = Path("/seed/demo-files")
PROJECTS = [
    ("Cleopatra", [SAMPLES / "cleopatra elmohandesen.xer", SAMPLES / "cleopatra v2.xer"]),
    ("construction-build", [SAMPLES / "construction-build.mpp", SAMPLES / "construction-build.xml"]),
    ("Cleopatra review demo", [SAMPLES / "cleopatra elmohandesen.xer", SAMPLES / "cleopatra v2.xer",
                               DEMO / "cleopatra v3 DEMO-modified.xer"]),
]
USERS = ["demo-officer", "demo-manager", "demo-contractor"]


def check(response: httpx.Response, what: str) -> dict:
    if response.status_code >= 400:
        raise SystemExit(f"Error: {what} failed: HTTP {response.status_code} {response.text[:300]}")
    return response.json()


def upload(api: httpx.Client, path: Path) -> str:
    with path.open("rb") as fh:
        body = check(api.post("/api/import", files={"file": (path.name, fh)}), f"uploading {path.name}")
    return body["id"]


def main() -> int:
    missing = [str(f) for _, files in PROJECTS for f in files if not f.is_file()]
    if missing:
        print("Error: files not found: " + ", ".join(missing), file=sys.stderr)
        return 1

    base = config.schedule_api_url()
    project_ids = []
    with httpx.Client(base_url=base, timeout=300) as api:
        existing = {p.get("name"): p["id"] for p in check(api.get("/api/projects"), "listing projects")}
        for name, files in PROJECTS:
            if name in existing:
                print(f"{name}: already there ({existing[name]}); not loaded again.")
                project_ids.append(existing[name])
                continue
            ids = [upload(api, f) for f in files]
            project = check(api.post("/api/projects", json={"import_id": ids[0], "name": name}),
                            f"creating project {name}")
            for import_id in ids[1:]:
                check(api.post(f"/api/projects/{project['id']}/versions", json={"import_id": import_id}),
                      f"adding a version to {name}")
            print(f"{name}: loaded {len(files)} versions ({project['id']}).")
            project_ids.append(project["id"])

    schedule = ScheduleApi(base)
    try:
        with db.connect() as conn:
            for user in USERS:
                for project_id in project_ids:
                    for r in grants.grant(conn, schedule, user, project_id):
                        state = "granted" if r.granted else "already had access"
                        print(f"{user}: {r.project_name} {state}")
    finally:
        schedule.close()
    print("Seed done.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
