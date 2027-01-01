"""Persist board-specific freshness and throttles across runs, including cache restores."""

import hashlib
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

from .discovery import SAVE, candidates
from .models import Company
from .sources.aggregators import HOURS

# Keep the existing column name. A data_hit now records a recent eligible job in any field.
STATE = """CREATE TABLE IF NOT EXISTS board_state (
    source TEXT, slug TEXT, attempted TEXT, success TEXT, data_hit TEXT, active INTEGER DEFAULT 1,
    PRIMARY KEY(source,slug))"""


def bucket(board: Company) -> int:
    digest = hashlib.sha256(f"{board.ats}/{board.slug}".encode()).digest()
    return digest[0] % 8


def due_boards(
    db: sqlite3.Connection,
    curated: list[Company],
    now: datetime,
    inbox: Path | None = None,
    permitted_feeds: set[str] | None = None,
) -> list[Company]:
    db.execute(STATE)
    today = now.date()
    if inbox and inbox.is_file():
        # Discovery can take hours. Merge only the dated hits, never overwrite newer job history.
        with closing(sqlite3.connect(inbox)) as scan, db:
            candidates(db, today)
            db.executemany(SAVE, scan.execute("SELECT source,slug,name,last_hit FROM discovered"))
    extra = candidates(db, today)
    states = {
        (s, k): (a, ok, hit, active)
        for s, k, a, ok, hit, active in db.execute(
            "SELECT source,slug,attempted,success,data_hit,active FROM board_state"
        )
    }
    known = {(b.ats, b.slug.lower()) for b in curated}
    selected = []
    stamp = now.isoformat()
    with db:
        db.execute("UPDATE board_state SET active=0")
        for b in curated + [b for b in extra if (b.ats, b.slug.lower()) not in known]:
            key = b.ats, b.slug
            is_curated = (b.ats, b.slug.lower()) in known
            attempt, success, hit, active = states.get(key, (None, None, None, 0))
            # A skipped board retains its prior status, including failures.
            db.execute(
                """INSERT INTO board_state(source,slug,active) VALUES(?,?,?)
              ON CONFLICT(source,slug) DO UPDATE SET active=excluded.active""",
                (*key, active),
            )
            if b.ats in HOURS:
                if permitted_feeds is not None and b.ats not in permitted_feeds:
                    continue
                if attempt and now - datetime.fromisoformat(attempt) < timedelta(
                    hours=HOURS[b.ats]
                ):
                    continue
                # Reserve before HTTP so failed and interrupted syncs also respect the interval.
                db.execute(
                    "UPDATE board_state SET attempted=? WHERE source=? AND slug=?", (stamp, *key)
                )
            elif (
                not active and attempt and now - datetime.fromisoformat(attempt) < timedelta(days=1)
            ):
                # For employers, only a 404/410 from the board endpoint sets attempted.
                continue
            elif not is_curated and not (hit and hit >= (now - timedelta(days=30)).isoformat()):
                if bucket(b) != int(now.timestamp() // 1800) % 8 and (
                    not success or now - datetime.fromisoformat(success) < timedelta(hours=5)
                ):
                    continue
            selected.append(b)
    return selected


def maintain(db: sqlite3.Connection, now: datetime) -> None:
    cutoff = (now - timedelta(days=45)).isoformat()
    with db:
        db.execute(
            """UPDATE jobs SET description=NULL WHERE description IS NOT NULL AND
            ((first_seen_at<? AND (NOT is_listing OR eligibility NOT IN ('india_ok','region_ok')))
             OR (NOT is_open AND last_seen_at<?))""",
            (cutoff, cutoff),
        )
        db.execute("CREATE TABLE IF NOT EXISTS maintenance (id INTEGER PRIMARY KEY, vacuumed TEXT)")
    row = db.execute("SELECT vacuumed FROM maintenance WHERE id=1").fetchone()
    if not row or now - datetime.fromisoformat(row[0]) >= timedelta(days=7):
        db.execute("VACUUM")
        with db:
            db.execute("INSERT OR REPLACE INTO maintenance VALUES(1,?)", (now.isoformat(),))
    size = (
        db.execute("PRAGMA page_count").fetchone()[0] * db.execute("PRAGMA page_size").fetchone()[0]
    )
    print(f"SQLite size: {size / 1024**2:.1f} MiB")
