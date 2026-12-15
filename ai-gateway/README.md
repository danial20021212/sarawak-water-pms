# AI Gateway

The one door every AI request will pass through. It holds users, project access, feature switches,
AI runs, drafts, reviews and an append-only audit log in PostgreSQL. It reads schedule data only
through the p6-extract HTTP API (never from its storage folder).

**Step 1:** database, users, access checks and the audit log.
**Step 2:** schedule review: plain-code checks, a Claude draft comment letter, and a number guardrail.
**Step 3:** a `planner_edits` check; officer edits, approvals and rejections of drafts.
**Step 4 (this version):** the contractor role; approval of project versions; the schedule assistant.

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
| `ANTHROPIC_API_KEY` | (required for reviews and the assistant) | Claude API key; never logged |
| `GATEWAY_MODEL` | `claude-opus-5-5` | model for schedule reviews and the assistant |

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
- `init-db` never resets data: re-running it keeps users, grants and switch changes. One-time data
  changes (step 4: the new display names, the `assistant` switch on) run once per database and are
  recorded in `applied_changes`, so a later change by an admin is kept.

## Demo users

| id | display name | role |
|---|---|---|
| `demo-officer` | Project Manager | officer |
| `demo-manager` | Management | manager |
| `demo-admin` | Demo Admin | admin |
| `demo-contractor` | Contractor | contractor |

## Access rules (`app/access.py`)

- Missing `X-User-Id`, or a user that doesn't exist: **401** (not audited).
- Officers, managers and contractors see only projects granted in `project_access`; admins see all.
- Contractors may not approve, reject or edit drafts, may not approve or reject project versions, and
  may not use the assistant.
- Only admins change feature switches and read the audit log.
- Every **403** writes an `access_denied` audit event (method, path, role, reason).
- `approval_decision(role, has_project_access, draft_status, action)` decides edit, approve and reject
  alike: a blocked draft never; admins never; officers and managers may, for a project they have
  access to, and only a draft in status `draft`. A refusal for the user is **403** (`access_denied`);
  a refusal for the draft's status is **409** (`draft_action_refused`). Approving your own request is
  allowed and is marked by the database (`reviews.self_approved`).
- `version_decision(role, has_project_access, status)`: only officers (Project Manager) and managers
  (Management) with access decide on a project version, and only one in status `submitted`;
  otherwise 403, or 409 when the version is already decided.

## API (port 8100)

| Method | Path | Who | Returns |
|---|---|---|---|
| GET | `/api/health` | anyone, no header | `status` (`ok` / `degraded`), and `gateway`, `database`, `schedule_api` each with `status` and `detail`. Always HTTP 200. |
| GET | `/api/users` | any user | `[{id, name, role}]` |
| GET | `/api/projects` | any user | p6-extract's `GET /api/projects` (same shape: `id, name, p6_project_id, created_at, versions[]`), filtered to the projects the user may see |
| GET | `/api/features` | any user | `[{key, enabled}]` |
| PUT | `/api/features/{key}` | admin | body `{"enabled": true\|false}` → `{key, enabled}`; audit `feature_set` with `from`, `to` |
| GET | `/api/audit?limit=&action=&user_id=` | admin | newest first: `[{id, at, user_id, action, run_id, draft_id, details}]`; limit 1–1000, default 100 |
| POST | `/api/reviews/schedule` | user with project access, switch `schedule_review` on | body `{project_id, version}` → **202** `{run_id, status: "running"}`; version 1 → 400 (nothing to compare); unknown project/version → 404 |
| GET | `/api/runs/{id}` | user with access to the run's project | run with status, model, prompt_version, tokens, error, `checks`, `guardrail_result`, `tool_calls`, draft id/status |
| GET | `/api/drafts?status=&project_id=&limit=` | any user | drafts of projects the user may see |
| GET | `/api/drafts/{id}` | user with access | the draft: `content` (statements, sources, per-statement guardrail), `guardrail_result` (on Claude's text), and `reviews` `[{user_id, user_name, role, action, comment, self_approved, created_at}]` |
| PUT | `/api/drafts/{id}` | officer/manager with access; status `draft` | body `{statements: [{section, text, sources}], comment?}` → the draft. Re-runs the guardrail against the run's recorded data; nothing blocks: unsupported values go in each statement's `officer_flags`, totals in `content.officer_check` |
| POST | `/api/drafts/{id}/approve` | same | body `{comment?}` (or none) → the draft, status `approved` |
| POST | `/api/drafts/{id}/reject` | same | body `{comment}` (required, not blank) → the draft, status `rejected` |
| GET | `/api/projects/{id}/approvals` | user with project access (contractors too) | `[{version, status, reason, decided_by_name, decided_role, decided_at, can_decide}]`; status `submitted` (no decision), `approved` or `rejected` |
| POST | `/api/projects/{id}/versions/{n}/approve` | officer/manager with access | body `{comment?}` (or none) → that version's entry; audit `version_approved` |
| POST | `/api/projects/{id}/versions/{n}/reject` | same | body `{reason}` (required, not blank) → that version's entry; audit `version_rejected`. Already decided → 409 (`version_decision_refused`) |
| POST | `/api/assistant/chat` | officer, manager or admin with project access; switch `assistant` on | body `{project_id, version, message, history: [{role, text}], mode: "ask" \| "write_reason"}` → `{answer, sources: [{version, activity_id}], blocked, notice, run_id}`; Claude failure → 502 |

Errors are `{"detail": "..."}`: 401, 403, 404 (unknown feature), 422 (bad body or query),
502 (p6-extract unreachable or an error from it), 503 (database unreachable).

CORS allows `GET, PUT, POST, OPTIONS` and the headers `X-User-Id` and `Content-Type` from
`GATEWAY_CORS_ORIGINS`.

## Database (`db/schema.sql`, `db/seed.sql`)

Tables: `users`, `project_access`, `features`, `ai_runs`, `tool_calls`, `drafts`, `reviews`,
`version_decisions`, `applied_changes`, `audit_events`. Allowed values (roles, statuses, actions) are enforced with CHECK constraints.

- `audit_events`, `tool_calls`, `reviews` and `version_decisions` are append-only: triggers refuse UPDATE, DELETE and
  TRUNCATE (also `TRUNCATE ... CASCADE` from a parent table).
- `reviews.self_approved` is set by a trigger on insert: true only when the action is `approve`
  and the reviewer requested the draft's run. A value sent by the caller is overwritten.
- `drafts.updated_at` is set by a trigger on update.
- `version_decisions`: one row per decided version (unique project + version, so a decision is final),
  with user, role (officer or manager only), reason (required for a rejection) and time.
- Seed: the four demo users; switches `schedule_review` and `assistant` on, `report_draft`,
  `claim_check`, `digest` off.

Edit, approve and reject lock the draft row (`select ... for update`), write a `reviews` row with a
snapshot of the content and the user's role at that moment, and an audit event (`draft_edited`,
`draft_approved`, `draft_rejected`).

Drafts (triggers): `run_id` never changes; a `blocked` draft never changes status; an `approved` or
`rejected` draft never changes status or content; drafts cannot be deleted or truncated.

## Schedule review (step 2)

A run (background task) does this:

1. Fetches from p6-extract, recording each call in `tool_calls`: the project, the compare of version
   N against N-1, and the activities of both versions.
2. Runs the checks in `app/checks.py` (plain code, no AI): project finish, planner edits (every
   activity with change_source `input`, each changed input field with from/to/difference), critical duration cuts,
   remaining cuts on not-started critical activities, activities added/removed, changed actual
   dates, negative float, logic links, became critical, no longer critical. Each check has
   `status` (`done` / `insufficient_data`), `count` (null when insufficient), `counts`, `items`.
   Stored in `ai_runs.checks`.
3. Sends Claude only the project summary and the check output (at most 10 items per check, with
   `items_total`). Structured JSON output, validated with pydantic. Prompt version in
   `review.PROMPT_VERSION`. One retry; refusal fallback (`fallbacks: "default"`) is enabled.
4. Runs the guardrail (`app/guardrail.py`) and stores the draft as `draft` or `blocked`.
   A failed call or invalid output fails the run, with the error, and makes no draft.

The guardrail checks every number, date, time and activity ID in a statement against the project
summary plus the data of the activities the statement cites (not the whole dataset). It reads ISO
dates, "5 April 2011", "April 5, 2011", number words two to twenty, signed values, and direction
phrases such as "2 days earlier" or "reduced by 16 hours" (these must match a signed difference).
A statement with no sources is marked `unverified` and does not block.
**Limit:** it checks values, not meaning: a true value from a cited activity used in a wrong
sentence still passes.

`demo-files/` holds an invented v3 of the Cleopatra sample (see its README); `scripts/make_demo_v3.py`
rebuilds it.

## Schedule assistant (step 4, `app/assistant.py`)

One chat turn = one `ai_runs` row (feature `assistant`; the request's mode, message and history in
`ai_runs.request`), every tool call in `tool_calls`, and an audit event (`assistant_answered`,
`assistant_blocked` or `assistant_failed`). The answer is synchronous (a turn took 6–25 s live).

- **Tools** (strict schemas): `get_project` (versions with approval status), `get_version_summary`
  (p6-extract's per-version dashboard), `get_changes` (compare with the previous version, run through
  `app/checks.py`, at most 15 items per check), `get_activities` (by ids, filter or name; at most 50).
  Every call must name the chat's `project_id`, and the user's access is checked again on every call;
  anything else returns an error to Claude and writes `assistant_tool_refused`. The prompt names the
  project but enforces nothing.
- **"This project"** is `project_id`; `version` is the default, and the user may ask about another.
- **Summaries** ("summarize v2", "ringkaskan"): Claude reads `get_version_summary` and `get_changes`
  in one step and answers in under 80 words, in 4 lines: Status (schedule status, finish change with
  both dates, approval status), Changes (each planner-edited activity with from and to values; past 3,
  the count and the 1–2 that matter most), Effect (delayed count, newly critical activities), Question
  (one question for the contractor). Milestones, data warnings, progress, size and thresholds only when
  asked. The word limit is in the prompt only; the gateway does not count words.
- **write_reason**: the officer's rough words plus the version's findings become a short, polite
  rejection reason, using only the reasons the officer gave.
- **Language:** English or Bahasa Malaysia, as the user writes; plain text; dates YYYY-MM-DD.
- **Guardrail:** every number, date and activity ID in the answer, and every cited source, must be in
  the data the tools returned in this turn (in write_reason also what the officer typed). A failing
  answer goes back to Claude once with the failing values; if the second answer fails too, the reply
  is `blocked: true`, `answer: ""`, with a notice in the answer's language.
- History and schedule text are data: history is sent as JSON inside `<history>` (tags escaped).
- Each attempt may make at most 6 Claude requests (tool rounds plus the answer); at most 2 attempts.
  `input_tokens` includes cached input; the cache split is in `guardrail_result.usage`.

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
- Assistant guardrail: values, not meaning (as for drafts). Malay number words and Malay direction
  phrases ("lewat 14 hari") are not read as changes; a plain number then only has to exist in the data.
- Contractors can still request schedule reviews and read AI drafts of their granted projects (not
  restricted by step 4).
