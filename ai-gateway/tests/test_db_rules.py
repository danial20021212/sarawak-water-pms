"""Database rules: schema re-runs, seed, append-only triggers, reviews.self_approved."""
import psycopg
import pytest
from psycopg.types.json import Jsonb

from app import db

APPEND_ONLY = ["audit_events", "tool_calls", "reviews"]


def _run(conn, requester="demo-officer", feature="schedule_review") -> int:
    return conn.execute("insert into ai_runs (feature, user_id, project_id, version_no) "
                        "values (%s, %s, 'p1', 2) returning id", (feature, requester)).fetchone()["id"]


def _draft(conn, run_id, status="draft") -> int:
    return conn.execute("insert into drafts (run_id, status, content) values (%s, %s, %s) returning id",
                        (run_id, status, Jsonb({"text": "x"}))).fetchone()["id"]


def _review(conn, draft_id, user_id, action, self_approved=None) -> dict:
    if self_approved is None:
        q, args = ("insert into reviews (draft_id, user_id, action) values (%s, %s, %s) returning *",
                   (draft_id, user_id, action))
    else:  # a caller trying to set the flag itself
        q, args = ("insert into reviews (draft_id, user_id, action, self_approved) "
                   "values (%s, %s, %s, %s) returning *", (draft_id, user_id, action, self_approved))
    return conn.execute(q, args).fetchone()


def _one_row_each(conn) -> dict[str, int]:
    run = _run(conn)
    draft = _draft(conn, run)
    return {
        "audit_events": conn.execute("insert into audit_events (action) values ('test') returning id").fetchone()["id"],
        "tool_calls": conn.execute("insert into tool_calls (run_id, seq, tool) values (%s, 1, 'get_project') "
                                   "returning id", (run,)).fetchone()["id"],
        "reviews": _review(conn, draft, "demo-manager", "edit")["id"],
    }


# ---------------------------------------------------------------- schema and seed

def test_schema_and_seed_can_run_twice(conn):
    before = {t: conn.execute(f"select count(*) as n from {t}").fetchone()["n"] for t in ("users", "features")}
    db.init_db(conn)
    db.init_db(conn)
    after = {t: conn.execute(f"select count(*) as n from {t}").fetchone()["n"] for t in ("users", "features")}
    assert before == after == {"users": 4, "features": 5}


def test_seed_does_not_reset_a_changed_switch(conn):
    conn.execute("update features set enabled = true where key = 'digest'")
    db.init_db(conn)
    assert conn.execute("select enabled from features where key = 'digest'").fetchone()["enabled"] is True


def test_seed_users_and_switches(conn):
    users = conn.execute("select id, role from users order by id").fetchall()
    assert users == [{"id": "demo-admin", "role": "admin"}, {"id": "demo-contractor", "role": "contractor"},
                     {"id": "demo-manager", "role": "manager"}, {"id": "demo-officer", "role": "officer"}]
    features = dict((r["key"], r["enabled"]) for r in conn.execute("select key, enabled from features").fetchall())
    assert features == {"schedule_review": True, "assistant": True, "report_draft": False,
                        "claim_check": False, "digest": False}


@pytest.mark.parametrize("statement", [
    "insert into users (id, name, role) values ('x-1', 'X', 'superuser')",
    "insert into ai_runs (feature, user_id, status) values ('assistant', 'demo-officer', 'paused')",
    "insert into drafts (run_id, status, content) values (1, 'published', '{}')",
])
def test_check_constraints_reject_unknown_values(conn, statement):
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute(statement)


# ---------------------------------------------------------------- append-only

@pytest.mark.parametrize("table", APPEND_ONLY)
def test_update_is_refused(conn, table):
    ids = _one_row_each(conn)
    column = {"audit_events": "action", "tool_calls": "tool", "reviews": "comment"}[table]
    with pytest.raises(psycopg.errors.RaiseException, match=f"{table} is append-only: UPDATE"):
        conn.execute(f"update {table} set {column} = 'changed' where id = %s", (ids[table],))


@pytest.mark.parametrize("table", APPEND_ONLY)
def test_delete_is_refused(conn, table):
    ids = _one_row_each(conn)
    with pytest.raises(psycopg.errors.RaiseException, match=f"{table} is append-only: DELETE"):
        conn.execute(f"delete from {table} where id = %s", (ids[table],))
    assert conn.execute(f"select count(*) as n from {table} where id = %s", (ids[table],)).fetchone()["n"] == 1


@pytest.mark.parametrize("table", APPEND_ONLY)
def test_truncate_is_refused(conn, table):
    _one_row_each(conn)
    with pytest.raises(psycopg.errors.RaiseException, match=f"{table} is append-only: TRUNCATE"):
        conn.execute(f"truncate {table} cascade")


def test_truncating_a_parent_table_with_cascade_is_refused(conn):
    _one_row_each(conn)
    with pytest.raises(psycopg.errors.RaiseException, match="append-only: TRUNCATE"):
        conn.execute("truncate ai_runs cascade")


def test_drafts_can_change_status_and_updated_at_moves(conn):
    draft = _draft(conn, _run(conn))
    before = conn.execute("select updated_at from drafts where id = %s", (draft,)).fetchone()["updated_at"]
    row = conn.execute("update drafts set status = 'approved' where id = %s returning status, updated_at",
                       (draft,)).fetchone()
    assert row["status"] == "approved" and row["updated_at"] >= before


# ---------------------------------------------------------------- self_approved

def test_self_approved_true_when_requester_approves(conn):
    draft = _draft(conn, _run(conn, requester="demo-officer"))
    assert _review(conn, draft, "demo-officer", "approve")["self_approved"] is True


def test_self_approved_false_when_another_user_approves(conn):
    draft = _draft(conn, _run(conn, requester="demo-officer"))
    assert _review(conn, draft, "demo-manager", "approve")["self_approved"] is False


@pytest.mark.parametrize("action", ["edit", "reject"])
def test_self_approved_false_for_requesters_own_edit_or_reject(conn, action):
    draft = _draft(conn, _run(conn, requester="demo-officer"))
    assert _review(conn, draft, "demo-officer", action)["self_approved"] is False


def test_caller_cannot_set_self_approved(conn):
    draft = _draft(conn, _run(conn, requester="demo-officer"))
    assert _review(conn, draft, "demo-manager", "approve", self_approved=True)["self_approved"] is False
    assert _review(conn, draft, "demo-officer", "approve", self_approved=False)["self_approved"] is True


# ---------------------------------------------------------------- draft rules (step 2)

def test_drafts_cannot_be_deleted_or_truncated(conn):
    draft = _draft(conn, _run(conn))
    with pytest.raises(psycopg.errors.RaiseException, match="drafts can't be deleted"):
        conn.execute("delete from drafts where id = %s", (draft,))
    with pytest.raises(psycopg.errors.RaiseException, match="drafts can't be deleted"):
        conn.execute("truncate drafts cascade")


@pytest.mark.parametrize("to", ["draft", "approved", "rejected"])
def test_blocked_draft_can_never_change_status(conn, to):
    draft = _draft(conn, _run(conn), status="blocked")
    with pytest.raises(psycopg.errors.RaiseException, match="a blocked draft can never change status"):
        conn.execute("update drafts set status = %s where id = %s", (to, draft))


@pytest.mark.parametrize("final", ["approved", "rejected"])
@pytest.mark.parametrize("change", ["status = 'draft'", "status = 'blocked'", """content = '{"text": "y"}'"""])
def test_final_draft_can_never_change_status_or_content(conn, final, change):
    draft = _draft(conn, _run(conn), status=final)
    with pytest.raises(psycopg.errors.RaiseException, match=f"an {final} draft can never change"):
        conn.execute(f"update drafts set {change} where id = %s", (draft,))


def test_open_draft_content_can_be_edited_and_then_rejected(conn):
    draft = _draft(conn, _run(conn))
    conn.execute("""update drafts set content = '{"text": "edited"}' where id = %s""", (draft,))
    conn.execute("update drafts set status = 'rejected' where id = %s", (draft,))
    assert conn.execute("select status from drafts where id = %s", (draft,)).fetchone()["status"] == "rejected"


def test_draft_cannot_move_to_another_run(conn):
    draft, other = _draft(conn, _run(conn)), _run(conn)
    with pytest.raises(psycopg.errors.RaiseException, match="run_id can't change"):
        conn.execute("update drafts set run_id = %s where id = %s", (other, draft))
