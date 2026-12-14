"""The audit log (audit_events). Rows can only be added; the database refuses changes and deletes."""
import psycopg
from psycopg.types.json import Jsonb

# Actions written so far.
ACCESS_DENIED = "access_denied"
FEATURE_SET = "feature_set"
ACCESS_GRANTED = "access_granted"


def record(conn: psycopg.Connection, action: str, *, user_id: str | None = None, run_id: int | None = None,
           draft_id: int | None = None, details: dict | None = None) -> int:
    """Add an audit event and return its id."""
    row = conn.execute(
        "insert into audit_events (user_id, action, run_id, draft_id, details) "
        "values (%s, %s, %s, %s, %s) returning id",
        (user_id, action, run_id, draft_id, Jsonb(details or {})),
    ).fetchone()
    return row["id"]
