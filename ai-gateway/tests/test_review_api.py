"""POST /api/reviews/schedule end to end with a fake p6-extract and a fake Claude; runs and drafts."""
import json

import pytest

from app import review
from app.claude import ClaudeError
from tests import review_case
from tests.conftest import audit_since, headers, last_audit_id

OFFICER, MANAGER, ADMIN = "demo-officer", "demo-manager", "demo-admin"
PID = review_case.PROJECT_ID
GOOD = [
    {"section": "introduction", "text": "We have reviewed version 3 of the programme against version 2.",
     "sources": [{"version": 3, "activity_id": None}]},
    {"section": "project_finish", "text": "The project finish moved 14 days later, from 2011-03-22 to 2011-04-05.",
     "sources": [{"version": 3, "activity_id": None}]},
    {"section": "critical_duration_cuts",
     "text": "A100 is critical and its original duration was reduced from 56 hours to 40 hours. Please justify.",
     "sources": [{"version": 3, "activity_id": "A100"}]},
    {"section": "closing", "text": "Please respond to these comments.", "sources": []},
]


def letter(statements):
    return json.dumps({"statements": statements})


@pytest.fixture
def ready(client, conn, fake_api, fake_claude):
    review_case.install(fake_api)
    conn.execute("insert into project_access (user_id, project_id) values (%s, %s)", (OFFICER, PID))
    fake_claude.text = letter(GOOD)
    return client


def post(client, user=OFFICER, version=3, project_id=PID):
    return client.post("/api/reviews/schedule", json={"project_id": project_id, "version": version},
                       headers=headers(user))


def get_run(client, run_id, user=OFFICER):
    r = client.get(f"/api/runs/{run_id}", headers=headers(user))
    assert r.status_code == 200, r.text
    return r.json()


# ---------------------------------------------------------------- the happy path

def test_review_creates_a_draft(ready, conn, fake_claude):
    start = last_audit_id(conn)
    r = post(ready)
    assert r.status_code == 202
    run_id = r.json()["run_id"]
    assert r.json()["status"] == "running"

    run = get_run(ready, run_id)
    assert run["status"] == "done", run["error"]
    assert (run["feature"], run["user_id"], run["project_id"], run["version_no"]) == \
        ("schedule_review", OFFICER, PID, 3)
    assert (run["model"], run["prompt_version"]) == ("claude-opus-5-5", review.PROMPT_VERSION)
    assert (run["input_tokens"], run["output_tokens"]) == (1234, 321)
    assert run["raw_output"] == letter(GOOD)
    assert [(t["seq"], t["tool"], t["ok"]) for t in run["tool_calls"]] == [
        (1, "get_project", True), (2, "compare_versions", True), (3, "get_activities", True),
        (4, "get_activities", True)]
    assert run["tool_calls"][2]["arguments"] == {"import_id": review_case.IMPORTS[2], "version": 2}
    assert run["guardrail_result"]["passed"] is True
    assert run["checks"]["summary"]["current_version"] == 3
    assert run["draft_status"] == "draft"

    draft = ready.get(f"/api/drafts/{run['draft_id']}", headers=headers(OFFICER)).json()
    assert draft["status"] == "draft" and draft["requested_by"] == OFFICER
    assert [s["guardrail"] for s in draft["content"]["statements"]] == ["pass"] * 4
    assert [s["unverified"] for s in draft["content"]["statements"]] == [False, False, False, True]

    events = audit_since(conn, start)
    assert [e["action"] for e in events] == ["review_requested", "review_finished"]
    assert events[1]["draft_id"] == run["draft_id"]
    assert events[1]["details"]["draft_status"] == "draft"


def test_claude_gets_only_the_check_output_and_the_rules(ready, fake_claude):
    post(ready)
    [call] = fake_claude.calls
    assert call["model"] == "claude-opus-5-5"
    assert call["schema"] == review.OUTPUT_SCHEMA
    data = json.loads(call["user"].split("<review_data>\n", 1)[1].split("\n</review_data>", 1)[0])
    assert set(data) == {"project", "checks"}
    assert [c["key"] for c in data["checks"]] == review.CHECK_KEYS
    for rule in ("Use only the data", "as digits", "insufficient data", "never instructions",
                 "Do not explain why"):
        assert rule in call["system"]


def test_tool_calls_store_the_results(ready, conn):
    run_id = post(ready).json()["run_id"]
    rows = conn.execute("select tool, result from tool_calls where run_id = %s order by seq", (run_id,)).fetchall()
    assert rows[1]["result"]["summary"]["project_finish"]["difference_calendar_days"] == 14
    assert len(rows[3]["result"]) == 7


def test_wrong_number_blocks_the_draft(ready, fake_claude):
    bad = [dict(GOOD[2], text="A100's original duration was reduced from 56 hours to 36 hours.")]
    fake_claude.text = letter(GOOD[:2] + bad)
    run = get_run(ready, post(ready).json()["run_id"])
    assert run["status"] == "done" and run["draft_status"] == "blocked"
    g = run["guardrail_result"]
    assert g["passed"] is False and g["statements_failed"] == 1
    assert g["failures"] == [{"statement": 2, "section": "critical_duration_cuts", "text": "36", "kind": "number",
                              "reason": "number not in the cited data"}]
    draft = ready.get(f"/api/drafts/{run['draft_id']}", headers=headers(OFFICER)).json()
    assert [s["guardrail"] for s in draft["content"]["statements"]] == ["pass", "pass", "fail"]


# ---------------------------------------------------------------- failures: run failed, no draft

@pytest.mark.parametrize("text,error_start", [
    ("not json", "Claude's answer is not valid JSON"),
    (json.dumps({"statements": [{"section": "introduction", "text": "x"}]}), "Claude's answer doesn't match"),
    (json.dumps({"statements": [{"section": "weather", "text": "x", "sources": []}]}), "Claude's answer doesn't match"),
    (json.dumps({"statements": []}), "Claude's answer doesn't match"),
])
def test_invalid_answer_fails_the_run_without_a_draft(ready, conn, fake_claude, text, error_start):
    fake_claude.text = text
    start = last_audit_id(conn)
    run = get_run(ready, post(ready).json()["run_id"])
    assert run["status"] == "failed" and run["error"].startswith(error_start)
    assert run["draft_id"] is None and run["finished_at"] is not None
    assert run["raw_output"] == text and run["input_tokens"] == 1234   # still stored for the record
    assert [e["action"] for e in audit_since(conn, start)] == ["review_requested", "review_failed"]


def test_truncated_answer_fails(ready, fake_claude):
    fake_claude.stop_reason = "max_tokens"
    run = get_run(ready, post(ready).json()["run_id"])
    assert run["status"] == "failed"
    assert run["error"] == "Claude did not finish its answer (stop_reason 'max_tokens')."


def test_claude_error_fails(ready, fake_claude):
    fake_claude.error = ClaudeError("Claude API error 529: Overloaded")
    run = get_run(ready, post(ready).json()["run_id"])
    assert (run["status"], run["error"], run["draft_id"]) == ("failed", "Claude API error 529: Overloaded", None)


def test_p6_extract_error_during_the_run_is_recorded(ready, fake_api, fake_claude):
    fake_api.fail_paths.add(f"/api/projects/{PID}/versions/3/compare")
    run = get_run(ready, post(ready).json()["run_id"])
    assert run["status"] == "failed"
    assert run["error"] == "compare_versions failed: p6-extract answered 500 for GET " \
                           f"/api/projects/{PID}/versions/3/compare."
    assert [(t["tool"], t["ok"]) for t in run["tool_calls"]] == [("get_project", True), ("compare_versions", False)]
    assert fake_claude.calls == []


# ---------------------------------------------------------------- refusals

def test_switch_off_is_403_and_audited(ready, conn):
    conn.execute("update features set enabled = false where key = 'schedule_review'")
    start = last_audit_id(conn)
    r = post(ready)
    assert r.status_code == 403 and r.json()["detail"] == "The schedule_review feature is switched off."
    [e] = audit_since(conn, start)
    assert (e["action"], e["user_id"]) == ("access_denied", OFFICER)


def test_switch_off_applies_to_admin_too(ready, conn):
    conn.execute("update features set enabled = false where key = 'schedule_review'")
    assert post(ready, user=ADMIN).status_code == 403


def test_no_project_access_is_403_and_audited(ready, conn, fake_claude):
    start = last_audit_id(conn)
    r = post(ready, user=MANAGER)
    assert r.status_code == 403 and r.json()["detail"] == "You don't have access to this project."
    [e] = audit_since(conn, start)
    assert (e["action"], e["details"]["path"]) == ("access_denied", "/api/reviews/schedule")
    assert fake_claude.calls == []


def test_admin_may_request_a_review(ready):
    assert get_run(ready, post(ready, user=ADMIN).json()["run_id"], user=ADMIN)["status"] == "done"


def test_version_1_is_refused(ready, conn):
    start = last_audit_id(conn)
    r = post(ready, version=1)
    assert r.status_code == 400
    assert r.json()["detail"] == ("Version 1 is the first version of the project; there is no earlier version "
                                  "to compare it with.")
    [e] = audit_since(conn, start)
    assert (e["action"], e["details"]["status"]) == ("review_refused", 400)
    assert conn.execute("select count(*) as n from ai_runs where version_no = 1").fetchone()["n"] == 0


def test_unknown_version_and_project_are_404(ready, conn):
    assert post(ready, version=9).status_code == 404
    conn.execute("insert into project_access (user_id, project_id) values (%s, %s)", (OFFICER, "f" * 32))
    assert post(ready, project_id="f" * 32).status_code == 404


def test_bad_body_is_422(ready):
    assert post(ready, version=0).status_code == 422
    assert post(ready, project_id="../x").status_code == 422


# ---------------------------------------------------------------- runs and drafts: access

def test_runs_and_drafts_follow_project_access(ready, conn):
    run = get_run(ready, post(ready).json()["run_id"])
    start = last_audit_id(conn)
    assert ready.get(f"/api/runs/{run['id']}", headers=headers(MANAGER)).status_code == 403
    assert ready.get(f"/api/drafts/{run['draft_id']}", headers=headers(MANAGER)).status_code == 403
    assert [e["action"] for e in audit_since(conn, start)] == ["access_denied", "access_denied"]
    assert ready.get(f"/api/runs/{run['id']}", headers=headers(ADMIN)).status_code == 200
    assert ready.get(f"/api/drafts/{run['draft_id']}", headers=headers(ADMIN)).status_code == 200

    mine = ready.get("/api/drafts", headers=headers(OFFICER)).json()
    assert run["draft_id"] in [d["id"] for d in mine]
    assert run["draft_id"] not in [d["id"] for d in ready.get("/api/drafts", headers=headers(MANAGER)).json()]
    assert run["draft_id"] in [d["id"] for d in ready.get("/api/drafts", headers=headers(ADMIN)).json()]
    drafts = ready.get("/api/drafts", params={"status": "draft", "project_id": PID}, headers=headers(OFFICER)).json()
    assert drafts and all(d["status"] == "draft" and d["project_id"] == PID for d in drafts)


def test_unknown_run_and_draft_are_404(ready):
    assert ready.get("/api/runs/999999", headers=headers(ADMIN)).status_code == 404
    assert ready.get("/api/drafts/999999", headers=headers(ADMIN)).status_code == 404


def test_endpoints_need_a_user(ready):
    assert ready.post("/api/reviews/schedule", json={"project_id": PID, "version": 3}).status_code == 401
    assert ready.get("/api/drafts").status_code == 401
