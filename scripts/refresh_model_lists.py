#!/usr/bin/env python3
"""Show, and only with --apply make, the change from dead models to working ones.

    python scripts/refresh_model_lists.py --env dev             show the proposal
    python scripts/refresh_model_lists.py --env live --apply    back up, then apply

Without --apply the database is opened read-only. Run it with the project's venv.
"""

# ruff: noqa: T201 - a command-line script prints
from __future__ import annotations

import argparse
import contextlib
import json
import sqlite3
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.exc import OperationalError  # noqa: E402

from aos.adapters.persistence.sqlite.ai_repository import SqliteAiRepository  # noqa: E402
from aos.adapters.persistence.sqlite.engine import (  # noqa: E402
    create_sqlite_engine,
    session_factory,
)
from aos.app.ai.refresh import apply, describe, propose  # noqa: E402
from aos.common import paths  # noqa: E402


def retired_refs(environment: str) -> list[str]:
    """Models the running system has marked as retired."""
    try:
        state = paths.state_dir(environment) / "retired_models.json"
        return list(json.loads(state.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return []


def backup(database: Path, environment: str, now: datetime) -> Path:
    """A copy of its own name, so the daily backups neither replace nor prune it."""
    folder = paths.backup_dir(environment)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"before-model-refresh-{now:%Y-%m-%d-%H%M%S}.db"
    with (
        contextlib.closing(sqlite3.connect(database)) as source,
        contextlib.closing(sqlite3.connect(target)) as copy,
    ):
        source.backup(copy)
    return target


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env", required=True, choices=("dev", "live"))
    parser.add_argument("--apply", action="store_true", help="back up, then write the change")
    args = parser.parse_args(argv)
    database = paths.database_file(args.env)
    if not database.is_file():
        print(f"No database at {database}.")
        return 1
    if args.apply:
        engine = create_sqlite_engine(database)
    else:
        uri = f"{database.as_uri()}?mode=ro"
        engine = create_engine("sqlite://", creator=lambda: sqlite3.connect(uri, uri=True))
    try:
        repo = SqliteAiRepository(session_factory(engine))
        proposal = propose(repo, retired_refs(args.env))
        print(f"{args.env}: {database}")
        print(describe(proposal))
        if not proposal.lists:
            return 0
        if not args.apply:
            print("Nothing was changed. Run again with --apply to make this change.")
            return 0
        now = datetime.now(UTC)
        print(f"Backed up to {backup(database, args.env, now)}")
        apply(repo, proposal, now)
        print("Done. The next turn uses the new lists.")
        return 0
    except OperationalError as failure:
        print(f"Could not read the AI tables ({failure.orig}).")
        print("If the database is older than this code, start the app once to update it.")
        return 1
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
