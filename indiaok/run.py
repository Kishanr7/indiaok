"""Refresh the SQLite index and generate the public feeds."""

import json
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .schedule import due_boards, maintain
from .sources import companies, feeds
from .sources.aggregators import HOURS
from .store import export, ingest, initialize
from .titles import Titles


def run(
    database: Path = Path("indiaok.sqlite3"), output: Path = Path("site/data")
) -> dict[str, Any]:
    boards, titles = companies(), Titles()
    now = datetime.now(UTC)
    failures = []
    with closing(sqlite3.connect(database)) as db:
        initialize(db)
        activity: dict[str, Counter[str]] = defaultdict(Counter)
        for board in boards:
            activity[board.ats]["checked"] = 0
        boards = due_boards(db, boards, now, database.with_name("discovery.sqlite3"))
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
                    error = f"{type(exc).__name__}: {exc}"
            if error:
                activity[board.ats]["failures"] += 1
                with db:
                    db.execute(
                        "UPDATE board_state SET active=0 WHERE source=? AND slug=?",
                        (board.ats, board.slug),
                    )
                failures.append({"company": board.name, "error": error})
            print(f"{board.name}: {error or len(jobs)}", flush=True)
        maintain(db, now)
        return export(db, output, now, len(boards), failures, activity)


if __name__ == "__main__":
    stats = run()
    print(json.dumps(stats, indent=2))
    if not stats["companies_verified"]:
        raise SystemExit("No feeds available")
