# AI Gateway

The one door every AI request will pass through. It holds users, project access, feature switches,
AI runs, drafts, reviews and an append-only audit log in PostgreSQL. It reads schedule data only
through the p6-extract HTTP API (never from its storage folder).

**Step 1 (this version):** database, users, access checks and the audit log. **No Claude API calls
yet**; `ANTHROPIC_API_KEY` is not used.

> **Demo only: there is no login.** The user is whoever the `X-User-Id` header names, and nothing
> checks that the header is true. Anyone who can reach the gateway can act as any user, admin
> included. Replace `access.current_user()` with real authentication before this runs outside a demo.

## Requirements

- Python 3.11, Docker (for PostgreSQL)
- p6-extract running (default `http://localhost:8000`)

## Set up (from `ai-gateway/`)

```bash
py -3.11 -m venv .venv
./.venv/Scripts/python.exe -m pip install -r requirements.txt
cp .env.example .env        # then replace both "change-me" with one strong password
docker compose up -d        # PostgreSQL 16 on 127.0.0.1:5434, volume ai-gateway_gateway-db
./.venv/Scripts/python.exe -m app.cli init-db
```

`.env` is git-ignored; `.env.example` is the commit-safe template. Variables (a real environment
variable wins over `.env`):

| Variable | Default | Meaning |
|---|---|---|
| `GATEWAY_DB_PASSWORD` | (required by compose) | password of the PostgreSQL container |
| `GATEWAY_DATABASE_URL` | (required) | how the gateway reaches the database |
| `SCHEDULE_API_URL` | `http://localhost:8000` | p6-extract |
| `GATEWAY_CORS_ORIGINS` | `http://localhost:5173` | comma-separated browser origins |
| `ANTHROPIC_API_KEY` | | not used yet |

The database port is 5434 because 5433 was already taken on the development machine.

## Run

```bash
./.venv/Scripts/python.exe -m uvicorn app.main:app --port 8100
```

Swagger UI: http://localhost:8100/docs

## Commands

```bash
./.venv/Scripts/python.exe -m app.cli init-db                        # tables, triggers, demo data; safe to run twice
./.venv/Scripts/python.exe -m app.cli grant demo-officer <project_id> # one p6-extract project
./.venv/Scripts/python.exe -m app.cli grant demo-manager --all        # every project p6-extract has now
```

- `grant` checks the project with p6-extract first; an unknown user or project grants nothing (exit 1).
- Each new grant writes an `access_granted` audit event (`user_id` null, `details.granted_to`, `via:
  "command line"`). A grant the user already has writes nothing. `--all` covers the projects that
  exist now, not later ones.
- `init-db` never resets data: re-running it keeps users, grants and switch changes.

## Demo users

| id | role |
|---|---|
| `demo-officer` | officer |
| `demo-manager` | manager |
| `demo-admin` | admin |

## Access rules (`app/access.py`)

- Missing `X-User-Id`, or a user that doesn't exist: **401** (not audited).
- Officers and managers see only projects granted in `project_access`; admins see all.
- Only admins change feature switches and read the audit log.
- Every **403** writes an `access_denied` audit event (method, path, role, reason).
- `approval_decision(role, has_project_access, draft_status)` — not used by an endpoint yet:
  a blocked draft can never be approved; admins may not approve; officers and managers may, for a
  project they have access to, and only a draft in status `draft`. Approving your own request is
  allowed and is marked by the database (`reviews.self_approved`).

## API (port 8100)

| Method | Path | Who | Returns |
|---|---|---|---|
| GET | `/api/health` | anyone, no header | `status` (`ok` / `degraded`), and `gateway`, `database`, `schedule_api` each with `status` and `detail`. Always HTTP 200. |
| GET | `/api/users` | any user | `[{id, name, role}]` |
| GET | `/api/projects` | any user | p6-extract's `GET /api/projects` (same shape: `id, name, p6_project_id, created_at, versions[]`), filtered to the projects the user may see |
| GET | `/api/features` | any user | `[{key, enabled}]` |
| PUT | `/api/features/{key}` | admin | body `{"enabled": true\|false}` → `{key, enabled}`; audit `feature_set` with `from`, `to` |
| GET | `/api/audit?limit=&action=&user_id=` | admin | newest first: `[{id, at, user_id, action, run_id, draft_id, details}]`; limit 1–1000, default 100 |

Errors are `{"detail": "..."}`: 401, 403, 404 (unknown feature), 422 (bad body or query),
502 (p6-extract unreachable or an error from it), 503 (database unreachable).

CORS allows `GET, PUT, POST, OPTIONS` and the headers `X-User-Id` and `Content-Type` from
`GATEWAY_CORS_ORIGINS`.

## Database (`db/schema.sql`, `db/seed.sql`)

Tables: `users`, `project_access`, `features`, `ai_runs`, `tool_calls`, `drafts`, `reviews`,
`audit_events`. Allowed values (roles, statuses, actions) are enforced with CHECK constraints.

- `audit_events`, `tool_calls` and `reviews` are append-only: triggers refuse UPDATE, DELETE and
  TRUNCATE (also `TRUNCATE ... CASCADE` from a parent table).
- `reviews.self_approved` is set by a trigger on insert: true only when the action is `approve`
  and the reviewer requested the draft's run. A value sent by the caller is overwritten.
- `drafts.updated_at` is set by a trigger on update.
- Seed: the three demo users; switches `schedule_review` on, `assistant`, `report_draft`,
  `claim_check`, `digest` off.

## Tests

```bash
./.venv/Scripts/python.exe -m pytest -q
```

Needs the database container running. The tests create a database with a random name
(`gateway_test_<hex>`) in the same container, print its name, and drop only that database at the
end. p6-extract is faked with `httpx.MockTransport`.

## Known limits

- No authentication (see the top of this file).
- The append-only triggers stop the application and accidental changes. The gateway connects as the
  container's superuser, which could still disable triggers; a separate least-privilege role
  (INSERT/SELECT only on the append-only tables) is a later hardening step.
- One database connection per request, no pool. Fine for a prototype.
- Grants to a project that p6-extract no longer has stay in `project_access` and are ignored.
