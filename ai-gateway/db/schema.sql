-- AI gateway schema. Safe to run more than once: tables are created only if missing,
-- functions and triggers are replaced. Needs PostgreSQL 14+ (CREATE OR REPLACE TRIGGER).
-- Apply with:  python -m app.cli init-db

create table if not exists users (
    id   text primary key check (id ~ '^[a-z0-9][a-z0-9-]{0,63}$'),
    name text not null,
    role text not null check (role in ('officer', 'manager', 'admin', 'contractor'))
);

-- Which p6-extract projects an officer or manager may see. Admins see all projects without rows here.
create table if not exists project_access (
    user_id    text not null references users (id),
    project_id text not null,              -- the p6-extract project id
    primary key (user_id, project_id)
);
create index if not exists project_access_project on project_access (project_id);

-- On/off switch per AI feature. Only admins change them (checked in code).
create table if not exists features (
    key     text primary key,
    enabled boolean not null default false
);

-- One AI request: who asked, for which project version, what the model returned and what the guardrail said.
create table if not exists ai_runs (
    id               bigint generated always as identity primary key,
    feature          text not null references features (key),
    user_id          text not null references users (id),      -- the requester
    project_id       text,
    version_no       integer check (version_no >= 1),
    status           text not null default 'running' check (status in ('running', 'done', 'failed')),
    model            text,
    prompt_version   text,
    raw_output       text,
    guardrail_result jsonb,
    input_tokens     integer check (input_tokens >= 0),
    output_tokens    integer check (output_tokens >= 0),
    error            text,
    created_at       timestamptz not null default now(),
    finished_at      timestamptz
);
create index if not exists ai_runs_project on ai_runs (project_id);

-- Every tool call the AI made during a run, in order. Append-only.
create table if not exists tool_calls (
    id        bigint generated always as identity primary key,
    run_id    bigint not null references ai_runs (id),
    seq       integer not null check (seq >= 1),
    tool      text not null,
    arguments jsonb not null default '{}'::jsonb,
    result    jsonb,
    called_at timestamptz not null default now(),
    unique (run_id, seq)
);

-- What the AI produced. 'blocked' = stopped by the guardrail; it can never be approved.
create table if not exists drafts (
    id         bigint generated always as identity primary key,
    run_id     bigint not null references ai_runs (id),
    status     text not null default 'draft' check (status in ('blocked', 'draft', 'approved', 'rejected')),
    content    jsonb not null,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);
create index if not exists drafts_status on drafts (status);

-- What a named person did with a draft. Append-only. self_approved is set by a trigger, never by the caller.
create table if not exists reviews (
    id            bigint generated always as identity primary key,
    draft_id      bigint not null references drafts (id),
    user_id       text not null references users (id),
    action        text not null check (action in ('edit', 'approve', 'reject')),
    content       jsonb,
    comment       text,
    self_approved boolean not null default false,
    created_at    timestamptz not null default now()
);

-- Who did what, when. Append-only. user_id is null for actions made outside the API (command line).
create table if not exists audit_events (
    id       bigint generated always as identity primary key,
    at       timestamptz not null default now(),
    user_id  text references users (id),
    action   text not null,
    run_id   bigint references ai_runs (id),
    draft_id bigint references drafts (id),
    details  jsonb not null default '{}'::jsonb
);

-- ---------------------------------------------------------------- append-only tables

create or replace function forbid_change() returns trigger
language plpgsql as $$
begin
    raise exception '% is append-only: % is not allowed', tg_table_name, tg_op;
end;
$$;

create or replace trigger audit_events_append_only before update or delete on audit_events
    for each row execute function forbid_change();
create or replace trigger audit_events_no_truncate before truncate on audit_events
    for each statement execute function forbid_change();

create or replace trigger tool_calls_append_only before update or delete on tool_calls
    for each row execute function forbid_change();
create or replace trigger tool_calls_no_truncate before truncate on tool_calls
    for each statement execute function forbid_change();

create or replace trigger reviews_append_only before update or delete on reviews
    for each row execute function forbid_change();
create or replace trigger reviews_no_truncate before truncate on reviews
    for each statement execute function forbid_change();

-- ---------------------------------------------------------------- reviews.self_approved

-- True only when the review approves a draft of a run that the same user requested.
-- Whatever the caller sends for self_approved is overwritten.
create or replace function set_self_approved() returns trigger
language plpgsql as $$
declare
    requester text;
begin
    select r.user_id into requester
      from drafts d join ai_runs r on r.id = d.run_id
     where d.id = new.draft_id;
    new.self_approved := coalesce(new.action = 'approve' and new.user_id = requester, false);
    return new;
end;
$$;

create or replace trigger reviews_set_self_approved before insert on reviews
    for each row execute function set_self_approved();

-- ---------------------------------------------------------------- drafts.updated_at

create or replace function touch_updated_at() returns trigger
language plpgsql as $$
begin
    new.updated_at := now();
    return new;
end;
$$;

create or replace trigger drafts_touch_updated_at before update on drafts
    for each row execute function touch_updated_at();

-- ---------------------------------------------------------------- step 2: review runs and draft rules

-- What the code-only checks found (project summary + check output), stored with the run.
alter table ai_runs add column if not exists checks jsonb;

-- Drafts are never deleted. A blocked draft can never change status. An approved or rejected draft
-- can never change status or content. A draft never moves to another run.
create or replace function guard_draft_update() returns trigger
language plpgsql as $$
begin
    if new.run_id <> old.run_id then
        raise exception 'drafts: run_id can''t change';
    end if;
    if old.status = 'blocked' and new.status <> old.status then
        raise exception 'drafts: a blocked draft can never change status';
    end if;
    if old.status in ('approved', 'rejected')
       and (new.status <> old.status or new.content is distinct from old.content) then
        raise exception 'drafts: an % draft can never change status or content', old.status;
    end if;
    return new;
end;
$$;

create or replace function forbid_draft_delete() returns trigger
language plpgsql as $$
begin
    raise exception 'drafts can''t be deleted (%)', tg_op;
end;
$$;

create or replace trigger drafts_guard_update before update on drafts
    for each row execute function guard_draft_update();
create or replace trigger drafts_no_delete before delete on drafts
    for each row execute function forbid_draft_delete();
create or replace trigger drafts_no_truncate before truncate on drafts
    for each statement execute function forbid_draft_delete();

-- ---------------------------------------------------------------- step 3: edits, approvals, rejections

-- The reviewer's role when they acted (roles can change later).
alter table reviews add column if not exists role text check (role in ('officer', 'manager', 'admin'));

-- ---------------------------------------------------------------- step 4: contractors, version approval, assistant

-- Role 'contractor' (databases created before step 4 have the old three-role check).
alter table users drop constraint if exists users_role_check;
alter table users add constraint users_role_check check (role in ('officer', 'manager', 'admin', 'contractor'));

-- One-time data changes (see seed.sql): each key runs once, so later edits by an admin are kept.
create table if not exists applied_changes (
    key        text primary key,
    applied_at timestamptz not null default now()
);

-- The decision on a project version: approved or rejected. No row = submitted. Final: one decision per
-- version (a rejected programme comes back as a new version). Append-only.
create table if not exists version_decisions (
    id         bigint generated always as identity primary key,
    project_id text not null,                       -- the p6-extract project id
    version_no integer not null check (version_no >= 1),
    decision   text not null check (decision in ('approved', 'rejected')),
    user_id    text not null references users (id),
    role       text not null check (role in ('officer', 'manager')),
    reason     text,                                -- required for a rejection; the optional comment on an approval
    decided_at timestamptz not null default now(),
    unique (project_id, version_no),
    check (decision = 'approved' or (reason is not null and length(btrim(reason)) > 0))
);

create or replace trigger version_decisions_append_only before update or delete on version_decisions
    for each row execute function forbid_change();
create or replace trigger version_decisions_no_truncate before truncate on version_decisions
    for each statement execute function forbid_change();

-- What the user sent to the assistant (mode, message, history), kept with the run.
alter table ai_runs add column if not exists request jsonb;
