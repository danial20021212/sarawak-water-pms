"""PostgreSQL access with plain SQL (psycopg 3). One connection per request; no pool, no ORM."""
from collections.abc import Iterator
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from . import config

DB_DIR = config.BASE_DIR / "db"
SCHEMA_FILE = DB_DIR / "schema.sql"
SEED_FILE = DB_DIR / "seed.sql"


def connect(url: str | None = None) -> psycopg.Connection:
    """Autocommit connection returning rows as dicts. Use `with conn.transaction():` to group writes."""
    return psycopg.connect(url or config.database_url(), autocommit=True, row_factory=dict_row,
                           connect_timeout=5)


def get_conn() -> Iterator[psycopg.Connection]:
    """FastAPI dependency."""
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()


def run_sql_file(conn: psycopg.Connection, path: Path) -> None:
    """Run a .sql file (several statements, no parameters) in one transaction."""
    with conn.transaction():
        conn.execute(path.read_text(encoding="utf-8"))


def init_db(conn: psycopg.Connection) -> None:
    """Create the schema and the demo data. Safe to run more than once."""
    run_sql_file(conn, SCHEMA_FILE)
    run_sql_file(conn, SEED_FILE)
