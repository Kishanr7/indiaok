"""Refresh the SQLite index and generate the two public files."""

import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .sources import companies, feeds
from .store import SCHEMA, export, ingest
from .titles import Titles


def run(
    database: Path = Path("indiaok.sqlite3"), output: Path = Path("site/data")
) -> dict[str, Any]:
    boards, titles = companies(), Titles()
    now = datetime.now(UTC)
    failures = []
    with closing(sqlite3.connect(database)) as db:
        db.execute(SCHEMA)
        for board, jobs, error in feeds(boards):
            if not error:
                try:
                    ingest(db, board, jobs, now, titles)
                except Exception as exc:
                    error = f"{type(exc).__name__}: {exc}"
            if error:
                failures.append({"company": board.name, "error": error})
            print(f"{board.name}: {error or len(jobs)}", flush=True)
        return export(db, output, now, len(boards), failures)


if __name__ == "__main__":
    stats = run()
    print(json.dumps(stats, indent=2))
    if not stats["companies_verified"]:
        raise SystemExit("No feeds available")
