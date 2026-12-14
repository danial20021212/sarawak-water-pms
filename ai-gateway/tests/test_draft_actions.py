"""Step 3: PUT /api/drafts/{id} (officer edit), POST .../approve and .../reject, and the reviews list."""
import threading
import time

import pytest

from app import db, review
from tests.conftest import audit_since, headers, last_audit_id
from tests.test_review_api import ADMIN, GOOD, MANAGER, OFFICER, PID, get_run, letter, post, ready  # noqa: F401

EDITED = [
    {"section": "introduction", "text": "We have reviewed version 3 of the programme against version 2.",
     "sources": [{"version": 3, "activity_id": None}]},
    {"section": "critical_duration_cuts",
     "text": "The original duration of critical activity A100 was cut from 56 hours to 40 hours. Please justify "
             "this cut.", "sources": [{"version": 3, "activity_id": "A100"}]},
    {"section": "closing", "text": "Please reply within 30 days.", "sources": []},
]


def new_draft(client, fake_claude=None, statements=None) -> int:
    if fake_claude is not None and statements is not None:
        fake_claude.text = letter(statements)
    run = get_run(client, post(client).json()["run_id"])
    assert run["status"] == "done", run["error"]
    return run["draft_id"]


def edit(client, draft_id, statements=EDITED, user=OFFICER, **extra):
    return client.put(f"/api/drafts/{draft_id}", json={"statements": statements, **extra}, headers=headers(user))


def approve(client, draft_id, user=OFFICER, body=None):
    return client.post(f"/api/drafts/{draft_id}/approve", json=body, headers=headers(user))


def reject(client, draft_id, user=OFFICER, comment="Wrong section order."):
    body = {} if comment is None else {"comment": comment}
    return client.post(f"/api/drafts/{draft_id}/reject", json=body, headers=headers(user))


def status_of(conn, draft_id) -> str:
    return conn.execute("select status from drafts where id = %s", (draft_id,)).fetchone()["status"]


def reviews_of(conn, draft_id) -> list[dict]:
    return conn.execute("select * from reviews where draft_id = %s order by id", (draft_id,)).fetchall()


@pytest.fixture
def blocked(ready, fake_claude):
    bad = [dict(GOOD[2], text="A100's original duration was reduced from 56 hours to 36 hours.")]
    draft_id = new_draft(ready, fake_claude, GOOD[:2] + bad)
    fake_claude.text = letter(GOOD)
    return draft_id


def grant(conn, user, project=PID):
    conn.execute("insert into project_access (user_id, project_id) values (%s, %s)", (user, project))


# ---------------------------------------------------------------- edit

def test_edit_replaces_statements_rechecks_and_records(ready, conn):
    draft_id = new_draft(ready)
    start = last_audit_id(conn)
    r = edit(ready, draft_id, comment="  Shortened the letter.  ")
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["status"] == "draft" and d["id"] == draft_id
    sts = d["content"]["statements"]
    assert [s["text"] for s in sts] == [s["text"] for s in EDITED]
    assert [(s["guardrail"], s["unverified"], s["officer_flags"]) for s in sts] == [
        ("pass", False, []), ("pass", False, []), ("flagged", True, [
            {"text": "30", "kind": "number", "reason": "number not in the cited data"}])]
    assert d["content"]["edited"] is True
    assert d["content"]["officer_check"] == {"statements_checked": 3, "statements_flagged": 1,
                                             "statements_unverified": 1}
    assert d["content"]["project_id"] == PID and d["content"]["current_version"] == 3   # kept
    assert d["guardrail_result"]["passed"] is True                                    # Claude's, unchanged
    [rv] = d["reviews"]
    assert (rv["user_id"], rv["user_name"], rv["role"], rv["action"], rv["comment"], rv["self_approved"]) == \
        (OFFICER, rv["user_name"], "officer", "edit", "Shortened the letter.", False)
    assert rv["user_name"]

    [row] = reviews_of(conn, draft_id)
    assert row["content"] == d["content"] and row["role"] == "officer"   # snapshot of the edited content
    [e] = audit_since(conn, start)
    assert (e["action"], e["user_id"], e["draft_id"]) == ("draft_edited", OFFICER, draft_id)
    assert e["details"]["statements_flagged"] == 1 and e["details"]["officer_flags"] == 1


def test_edit_flags_unsupported_values_but_never_blocks(ready, conn):
    draft_id = new_draft(ready)
    wrong = [{"section": "critical_duration_cuts", "sources": [{"version": 3, "activity_id": "A100"}],
              "text": "A100 was cut from 56 hours to 36 hours; A110 and A999 are affected."}]
    d = edit(ready, draft_id, wrong).json()
    assert d["status"] == "draft"
    assert [(f["text"], f["reason"]) for f in d["content"]["statements"][0]["officer_flags"]] == [
        ("A110", "activity ID mentioned but not cited"), ("A999", "unknown activity ID (in neither version)"),
        ("36", "number not in the cited data")]
    assert status_of(conn, draft_id) == "draft"


def test_edit_uses_the_runs_recorded_data_not_p6_extract(ready, fake_api):
    draft_id = new_draft(ready)
    fake_api.down = True
    assert edit(ready, draft_id).status_code == 200


def test_edit_twice_keeps_both_snapshots(ready, conn):
    draft_id = new_draft(ready)
    edit(ready, draft_id)
    second = [dict(EDITED[0], text="We have reviewed version 3.")]
    d = edit(ready, draft_id, second).json()
    assert [r["action"] for r in d["reviews"]] == ["edit", "edit"]
    rows = reviews_of(conn, draft_id)
    assert len(rows[0]["content"]["statements"]) == 3 and len(rows[1]["content"]["statements"]) == 1


@pytest.mark.parametrize("body", [
    {"statements": []},
    {"statements": [{"section": "weather", "text": "x", "sources": []}]},
    {"statements": [{"section": "closing", "text": "", "sources": []}]},
    {"statements": [{"section": "closing", "text": "x"}]},
    {"statements": [{"section": "closing", "text": "x", "sources": [], "guardrail": "pass"}]},
    {"statements": EDITED, "status": "approved"},
    {},
])
def test_edit_bad_body_is_422(ready, body):
    draft_id = new_draft(ready)
    assert ready.put(f"/api/drafts/{draft_id}", json=body, headers=headers(OFFICER)).status_code == 422


def test_manager_with_access_may_edit(ready, conn):
    draft_id = new_draft(ready)
    grant(conn, MANAGER)
    r = edit(ready, draft_id, user=MANAGER)
    assert r.status_code == 200 and r.json()["reviews"][0]["role"] == "manager"


# ---------------------------------------------------------------- approve

def test_officer_approves_own_draft(ready, conn):
    draft_id = new_draft(ready)
    edit(ready, draft_id)
    start = last_audit_id(conn)
    r = approve(ready, draft_id, body={"comment": "OK to send."})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["status"] == "approved"
    assert [(v["action"], v["self_approved"], v["comment"]) for v in d["reviews"]] == \
        [("edit", False, None), ("approve", True, "OK to send.")]
    rows = reviews_of(conn, draft_id)
    assert rows[1]["content"] == d["content"]   # what was approved
    [e] = audit_since(conn, start)
    assert (e["action"], e["draft_id"]) == ("draft_approved", draft_id)
    assert e["details"] == {"self_approved": True, "officer_flags": 1, "comment": "OK to send."}


def test_manager_approval_is_not_self_approval(ready, conn):
    draft_id = new_draft(ready)
    grant(conn, MANAGER)
    r = approve(ready, draft_id, user=MANAGER)   # no body at all: the comment is optional
    assert r.status_code == 200
    [v] = r.json()["reviews"]
    assert (v["user_id"], v["role"], v["action"], v["self_approved"], v["comment"]) == \
        (MANAGER, "manager", "approve", False, None)


def test_approved_draft_is_final(ready, conn):
    draft_id = new_draft(ready)
    approve(ready, draft_id)
    start = last_audit_id(conn)
    r1, r2, r3 = approve(ready, draft_id), reject(ready, draft_id), edit(ready, draft_id)
    assert [r.status_code for r in (r1, r2, r3)] == [409, 409, 409]
    assert r1.json()["detail"] == ("This draft is already approved; only a draft waiting for review can be "
                                   "approved.")
    assert r3.json()["detail"].endswith("can be edited.")
    events = audit_since(conn, start)
    assert [(e["action"], e["details"]["action"]) for e in events] == [
        ("draft_action_refused", "approve"), ("draft_action_refused", "reject"), ("draft_action_refused", "edit")]
    assert status_of(conn, draft_id) == "approved" and len(reviews_of(conn, draft_id)) == 1


def test_blocked_draft_cannot_be_approved_rejected_or_edited(ready, conn, blocked):
    responses = [approve(ready, blocked), reject(ready, blocked), edit(ready, blocked)]
    assert [r.status_code for r in responses] == [409, 409, 409]
    assert responses[0].json()["detail"] == "This draft was blocked by the guardrail and can never be approved."
    assert status_of(conn, blocked) == "blocked" and reviews_of(conn, blocked) == []


# ---------------------------------------------------------------- reject

def test_reject_needs_a_comment(ready, conn):
    draft_id = new_draft(ready)
    assert reject(ready, draft_id, comment=None).status_code == 422
    assert reject(ready, draft_id, comment="   ").status_code == 422
    assert status_of(conn, draft_id) == "draft"
    start = last_audit_id(conn)
    r = reject(ready, draft_id, comment="  Facts are right, tone is wrong. ")
    assert r.status_code == 200
    d = r.json()
    assert d["status"] == "rejected"
    [v] = d["reviews"]
    assert (v["action"], v["comment"], v["self_approved"]) == ("reject", "Facts are right, tone is wrong.", False)
    [e] = audit_since(conn, start)
    assert (e["action"], e["details"]) == ("draft_rejected", {"comment": "Facts are right, tone is wrong."})
    assert approve(ready, draft_id).status_code == 409


# ---------------------------------------------------------------- who may

@pytest.mark.parametrize("action", ["edit", "approve", "reject"])
def test_admin_may_not_and_it_is_audited(ready, conn, action):
    draft_id = new_draft(ready)
    start = last_audit_id(conn)
    r = {"edit": edit, "approve": approve, "reject": reject}[action](ready, draft_id, user=ADMIN)
    assert r.status_code == 403
    assert r.json()["detail"] == f"Admins may not {action} drafts; an officer or manager must {action}."
    [e] = audit_since(conn, start)
    assert (e["action"], e["details"]["role"]) == ("access_denied", "admin")
    assert status_of(conn, draft_id) == "draft" and reviews_of(conn, draft_id) == []


@pytest.mark.parametrize("action", ["edit", "approve", "reject"])
def test_no_project_access_is_403(ready, conn, action):
    draft_id = new_draft(ready)
    r = {"edit": edit, "approve": approve, "reject": reject}[action](ready, draft_id, user=MANAGER)
    assert r.status_code == 403 and r.json()["detail"] == "You don't have access to this draft's project."
    assert status_of(conn, draft_id) == "draft"


def test_unknown_draft_is_404(ready):
    assert edit(ready, 999999).status_code == 404
    assert approve(ready, 999999).status_code == 404
    assert reject(ready, 999999).status_code == 404


def test_get_draft_includes_reviews(ready):
    draft_id = new_draft(ready)
    assert ready.get(f"/api/drafts/{draft_id}", headers=headers(OFFICER)).json()["reviews"] == []
    edit(ready, draft_id)
    approve(ready, draft_id)
    d = ready.get(f"/api/drafts/{draft_id}", headers=headers(ADMIN)).json()   # admin may read
    assert [v["action"] for v in d["reviews"]] == ["edit", "approve"]
    assert set(d["reviews"][0]) == {"user_id", "user_name", "role", "action", "comment", "self_approved",
                                    "created_at"}


# ---------------------------------------------------------------- the row lock

def test_approve_waits_for_the_row_lock_and_sees_the_new_status(ready, conn):
    """Another transaction holds the draft row; approve waits, then reads the status that transaction set."""
    draft_id = new_draft(ready)
    result = {}
    with db.connect() as other:
        with other.transaction():
            other.execute("select id from drafts where id = %s for update", (draft_id,))
            worker = threading.Thread(target=lambda: result.update(r=approve(ready, draft_id)))
            worker.start()
            time.sleep(1.0)
            assert worker.is_alive(), "approve did not wait for the lock"
            other.execute("update drafts set status = 'rejected' where id = %s", (draft_id,))
        worker.join(timeout=10)
    assert result["r"].status_code == 409
    assert "already rejected" in result["r"].json()["detail"]
    assert status_of(conn, draft_id) == "rejected" and reviews_of(conn, draft_id) == []


# ---------------------------------------------------------------- prompt (step 3)

def test_prompt_version_and_planner_edit_rules(ready, fake_claude):
    run = get_run(ready, post(ready).json()["run_id"])
    assert run["prompt_version"] == review.PROMPT_VERSION == "schedule_review/2026-12-14.2"
    system, user = fake_claude.calls[0]["system"], fake_claude.calls[0]["user"]
    for rule in ("Name each edited activity", "Never ask the contractor to identify",
                 "Do not repeat a finding already covered by another section"):
        assert rule in system
    assert '"key": "planner_edits"' in user
    assert "planner_edits" in review.SECTIONS
