"""Refresh the SQLite index and generate the public feeds."""

import json
import os
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.error import HTTPError

from . import ci
from .schedule import due_boards, maintain
from .sources import companies, feeds, missing_board
from .sources.aggregators import HOURS
from .store import export, ingest, initialize
from .titles import Titles


def run(
    database: Path = Path("indiaok.sqlite3"),
    output: Path = Path("site/data"),
    *,
    permitted_feeds: set[str] | None = None,
) -> dict[str, Any]:
    boards, titles = companies(), Titles()
    now = datetime.now(UTC)
    failures = []
    with closing(sqlite3.connect(database)) as db:
        initialize(db)
        if permitted_feeds is not None:
            ci.enable(db)
        activity: dict[str, Counter[str]] = defaultdict(Counter)
        for board in boards:
            activity[board.ats]["checked"] = 0
        configured = {b.ats for b in boards if b.ats in HOURS}
        boards = due_boards(
            db, boards, now, database.with_name("discovery.sqlite3"), permitted_feeds
        )
        for board, jobs, error in feeds(boards):
            activity[board.ats]["checked"] += 1
            if board.ats in HOURS:
                with db:
                    db.execute(
                        "UPDATE board_state SET attempted=? WHERE source=? AND slug=?",
                        (datetime.now(UTC).isoformat(), board.ats, board.slug),
                    )
            if not error:
                try:
                    ingest(db, board, jobs, now, titles)
                except Exception as exc:
                    error = exc
            if error:
                # Provider errors can contain excerpts, job URLs or other response data.
                if isinstance(error, HTTPError):
                    message = f"HTTP {error.code}"
                elif board.ats in HOURS:
                    message = f"Portal refresh failed ({type(error).__name__})"
                else:
                    message = f"{type(error).__name__}: {error}"
                activity[board.ats]["failures"] += 1
                with db:
                    db.execute(
                        """UPDATE board_state SET active=0, attempted=coalesce(?,attempted)
                        WHERE source=? AND slug=?""",
                        (
                            now.isoformat() if missing_board(board, error) else None,
                            board.ats,
                            board.slug,
                        ),
                    )
                failures.append({"company": board.name, "error": message})
            print(f"{board.name}: {message if error else len(jobs)}", flush=True)
        restored = None
        identities = None
        recovery_failed = False
        if permitted_feeds is not None:
            ci.remember(db)
            try:
                restored, identities = ci.restore_skipped(
                    db, configured - {b.ats for b in boards}, set(titles.groups)
                )
            except ci.RecoveryError as exc:
                # Still project successful checks and confirmed closures into the sanitized cache.
                print(f"Publication blocked: {exc}", flush=True)
                recovery_failed = True
        maintain(db, now)
        return export(
            db,
            output,
            now,
            len(boards),
            failures,
            activity,
            restored,
            identities,
            recovery_failed=recovery_failed,
        )


if __name__ == "__main__":
    if "INDIAOK_PERMITTED_FEEDS" in os.environ:
        allowed = set(os.environ["INDIAOK_PERMITTED_FEEDS"].split(",")) - {""}
        stats = run(Path("working.sqlite3"), permitted_feeds=allowed)
    else:
        stats = run()
    print(json.dumps(stats, indent=2))
    if not stats["companies_verified"]:
        raise SystemExit("No feeds available")
