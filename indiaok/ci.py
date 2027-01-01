"""Keep portal content out of Actions caches while preserving clocks and history."""

import argparse
import hashlib
import json
import os
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from http.client import HTTPException
from pathlib import Path
from typing import Any
from urllib.error import HTTPError

from .funnel import identity
from .publication import FEEDS, check_feeds
from .sources import LIVE_DATA, get_json
from .sources.aggregators import HOURS
from .titles import is_listing

CLOCK = Path("feed-clock.json")
Card = dict[str, Any]


def reserve(clock: Path, now: datetime, run_number: int) -> set[str]:
    """Write a separate, timestamp-only reservation BEFORE any portal requests."""
    previous = json.loads(clock.read_text(encoding="utf-8")) if clock.exists() else {}
    # A prefix restore can return a stale entry if the newest reservation was
    # evicted. Never infer permission across a gap in the workflow sequence.
    if previous.get("run") != run_number - 1:
        previous = {}
    ready = set()
    deadlines = {"run": run_number}
    for name, hours in HOURS.items():
        interval = timedelta(hours=hours)
        if name not in previous:
            # After eviction we cannot know when the previous worker last made a request.
            until = now + interval
        else:
            until = datetime.fromisoformat(previous[name])
            if until <= now:
                ready.add(name)
                # Even an interrupted job may make a request near its 20-minute timeout.
                until = now + timedelta(minutes=20) + interval
        deadlines[name] = until.isoformat()
    clock.write_text(json.dumps(deadlines), encoding="utf-8")
    return ready


def digest(*parts: object) -> bytes:
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).digest()


def signature(card: Card) -> bytes:
    # Vite shortens the history date for display. The pipeline recomputes history.
    return digest({key: value for key, value in card.items() if key != "history"})


def enable(db: sqlite3.Connection) -> None:
    db.create_function("digest", -1, digest, deterministic=True)
    db.execute("""CREATE TABLE IF NOT EXISTS sightings (
        item BLOB PRIMARY KEY, employer BLOB, first_seen_at TEXT, last_seen_at TEXT,
        eligibility TEXT, posted_at TEXT, identity BLOB, card_hash BLOB)""")
    db.execute("CREATE INDEX IF NOT EXISTS by_employer ON sightings(employer)")
    # Import the old runner cache once, before refreshing or discarding any rows.
    if db.execute("SELECT 1 FROM jobs WHERE via<>'' LIMIT 1").fetchone():
        remember(db)


def remember(db: sqlite3.Connection) -> None:
    """Retain dates and fingerprints. Only actual vacancies contribute to hiring history."""
    cursor = db.cursor()
    cursor.row_factory = sqlite3.Row
    rows = cursor.execute("SELECT * FROM jobs WHERE via<>''")
    with db:
        db.executemany(
            """INSERT INTO sightings VALUES (?,?,?,?,?,?,?,NULL)
            ON CONFLICT(item) DO UPDATE SET employer=excluded.employer,
                last_seen_at=excluded.last_seen_at, eligibility=excluded.eligibility,
                posted_at=coalesce(excluded.posted_at,sightings.posted_at),
                identity=excluded.identity,card_hash=NULL""",
            (
                (
                    digest(r["source"], r["slug"], r["id"]),
                    digest(r["source"], r["slug"], r["company"]),
                    r["first_seen_at"],
                    r["last_seen_at"],
                    r["eligibility"] if is_listing(r["title"]) else None,
                    r["posted_at"],
                    identity(r),
                )
                for r in rows
            ),
        )
        db.execute("""UPDATE jobs SET (first_seen_at,posted_at)=(
            SELECT first_seen_at,posted_at FROM sightings WHERE item=digest(jobs.source,jobs.slug,jobs.id)
        ) WHERE via<>''""")


class RecoveryError(Exception):
    """A partial refresh must never replace the last usable public snapshot."""


def previous_cards(db: sqlite3.Connection, skipped: set[str]) -> dict[str, Card]:
    """Reuse only unchanged cards from the last publication during a feed's cooldown."""
    if not skipped:
        return {}
    active: dict[str, datetime] = {}
    unknown: set[str] = set()
    for source, enabled, attempted, success in db.execute(
        "SELECT source,active,attempted,success FROM board_state"
    ):
        if source in skipped:
            if enabled and success:
                active[source] = datetime.fromisoformat(success)
            elif not attempted and not success:
                unknown.add(source)
    if not active and not unknown:
        return {}
    # Cache eviction can look like a new installation. Never import unsigned cards
    # or replace a populated portal with zero jobs while waiting for its first poll.
    name = "meta"
    feeds = {}
    try:
        meta = get_json(f"{LIVE_DATA}/meta.json")
        for name in FEEDS:
            feeds[name] = get_json(f"{LIVE_DATA}/{name}.json")
        check_feeds(meta, feeds)
    except (OSError, ValueError, HTTPException) as exc:
        if name == "meta" and not active and isinstance(exc, HTTPError) and exc.code == 404:
            return {}  # First publication.
        raise RecoveryError(
            f"Previous snapshot unavailable or invalid ({type(exc).__name__})"
        ) from None
    expected = {
        r[0] for r in db.execute("SELECT card_hash FROM sightings WHERE card_hash IS NOT NULL")
    }
    published = datetime.fromisoformat(meta["last_run"])
    saved: dict[str, Card] = {}
    for rows in feeds.values():
        for card in rows:
            source = card["source"]
            if source in unknown:
                raise RecoveryError("Missing portal history. Waiting for the next permitted poll.")
            if source not in active:
                continue
            if signature(card) not in expected:
                # A newer successful poll may have legitimately changed a listing.
                if active[source] <= published:
                    raise RecoveryError("Published portal fingerprints disagree with history.")
                continue
            saved[card["id"]] = card
    return saved


def restore_skipped(
    db: sqlite3.Connection, skipped: set[str], data_groups: set[str]
) -> tuple[dict[str, Card], dict[tuple[str, str, str], bytes]]:
    # The temporary working DB is never cached. Pass these rows through the same
    # time, closure and eligibility checks as freshly imported employer postings.
    cards = previous_cards(db, skipped)
    with db:
        for card in cards.values():
            source, slug, key = card["id"].split(":", 2)
            db.execute(
                """INSERT OR IGNORE INTO jobs (
                    source,slug,id,company,title,location,apply_url,posted_at,deadline,
                    employment,salary,is_data,eligibility,evidence,first_seen_at,
                    last_seen_at,is_open,via,hq,is_listing)
                SELECT :source,:slug,:key,:company,:title,:location,:apply_url,:posted_at,
                    :deadline,:employment,:salary,:is_data,:eligibility,:evidence,
                    :first_seen_at,b.success,1,:via,:hq,1
                FROM board_state b JOIN sightings s ON s.last_seen_at=b.success
                WHERE b.source=:source AND b.slug=:slug AND b.active
                  AND s.item=digest(:source,:slug,:key) AND s.eligibility=:eligibility""",
                {
                    **card,
                    "slug": slug,
                    "key": key,
                    "location": card.get("location", ""),
                    "is_data": bool(data_groups.intersection(card["roles"])),
                },
            )
    return cards, restored_identities(db)


def restored_identities(db: sqlite3.Connection) -> dict[tuple[str, str, str], bytes]:
    db.create_function("digest", -1, digest, deterministic=True)
    return {
        (source, slug, job_id): fingerprint
        for source, slug, job_id, fingerprint in db.execute("""
            SELECT j.source,j.slug,j.id,s.identity FROM jobs j
            JOIN sightings s ON s.item=digest(j.source,j.slug,j.id)
            WHERE j.via<>'' AND j.description IS NULL AND j.is_open""")
    }


def project(working: Path, destination: Path, output: Path) -> None:
    """Produce a fresh SQLite file, without copied free pages, WALs or raw portal text."""
    from .discovery import DISCOVERED, allowed
    from .store import initialize

    if destination.exists():
        raise FileExistsError(destination)
    if not working.is_file():
        raise FileNotFoundError(working)
    with closing(sqlite3.connect(destination)) as db:
        initialize(db)
        enable(db)
        db.create_function("employer", 2, allowed)
        db.execute("ATTACH DATABASE ? AS raw", (str(working),))
        with db:
            # Only copy known tables and never write portal text to this database,
            # even transiently. Older caches can contain additional tables.
            db.execute(DISCOVERED)
            db.execute(
                "INSERT INTO main.discovered SELECT * FROM raw.discovered WHERE employer(slug,name)"
            )
            db.execute("INSERT INTO main.board_state SELECT * FROM raw.board_state")
            db.execute("CREATE TABLE maintenance (id INTEGER PRIMARY KEY, vacuumed TEXT)")
            db.execute("INSERT INTO main.maintenance SELECT * FROM raw.maintenance")
            placeholders = ",".join("?" for _ in HOURS)
            columns = ",".join(r[1] for r in db.execute("PRAGMA main.table_info(jobs)"))
            db.execute(
                f"INSERT INTO main.jobs SELECT {columns} FROM raw.jobs WHERE COALESCE(via,'')='' "
                f"AND source NOT IN ({placeholders}) AND employer(slug,company) AND employer(slug,source)",
                tuple(HOURS),
            )
            db.execute("INSERT INTO main.sightings SELECT * FROM raw.sightings")
            for name in ("jobs", "unclear", "older"):
                cards = json.loads((output / f"{name}.json").read_text(encoding="utf-8"))
                db.executemany(
                    "UPDATE sightings SET card_hash=? WHERE item=?",
                    ((signature(c), digest(*c["id"].split(":", 2))) for c in cards if c["via"]),
                )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("reserve", "project"))
    if parser.parse_args().action == "reserve":
        permitted = reserve(CLOCK, datetime.now(UTC), int(os.environ["GITHUB_RUN_NUMBER"]))
        with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as handle:
            print("permitted=" + ",".join(sorted(permitted)), file=handle)
    else:
        project(Path("working.sqlite3"), Path("indiaok.sqlite3"), Path("site/data"))
