"""Command line for setting up the gateway. Run from ai-gateway/:

    python -m app.cli init-db                       create tables and demo data (safe to run twice)
    python -m app.cli grant <user_id> <project_id>  give a user access to one p6-extract project
    python -m app.cli grant <user_id> --all         ... to every project p6-extract has now

Uses GATEWAY_DATABASE_URL and SCHEDULE_API_URL (from .env unless set in the environment).
"""
import argparse
import sys

import psycopg

from . import config, db, grants
from .schedule_api import ScheduleApi, ScheduleApiError


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli", description="AI gateway set-up commands.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init-db", help="create the tables, triggers, demo users and feature switches")
    g = commands.add_parser("grant", help="give a user access to a project, or to all current projects")
    g.add_argument("user_id")
    target = g.add_mutually_exclusive_group(required=True)
    target.add_argument("project_id", nargs="?", help="the p6-extract project id")
    target.add_argument("--all", action="store_true", help="every project p6-extract has now")
    args = parser.parse_args(argv)

    try:
        conn = db.connect()
    except config.ConfigError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    except psycopg.OperationalError as exc:
        print(f"Error: the database is not reachable: {str(exc).strip().splitlines()[0]}", file=sys.stderr)
        return 2
    with conn:
        if args.command == "init-db":
            db.init_db(conn)
            users = conn.execute("select count(*) as n from users").fetchone()["n"]
            features = conn.execute("select count(*) as n from features").fetchone()["n"]
            print(f"Schema ready. {users} users, {features} feature switches.")
            return 0

        api = ScheduleApi(config.schedule_api_url())
        try:
            results = grants.grant(conn, api, args.user_id, None if args.all else args.project_id)
        except (grants.GrantError, ScheduleApiError) as exc:
            print(f"Error: {exc} Nothing was granted.", file=sys.stderr)
            return 1
        finally:
            api.close()
        if not results:
            print("p6-extract has no projects; nothing was granted.")
        for r in results:
            state = "granted" if r.granted else "already had access"
            print(f"{args.user_id}: {r.project_id} ({r.project_name}) {state}")
        return 0


if __name__ == "__main__":
    sys.exit(main())
