import json
import sqlite3
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from . import ci
from .eligibility import classify
from .funnel import snapshot
from .models import Company, Job
from .schedule import STATE
from .skills import conditions, extract
from .titles import Titles, is_listing

IST = timezone(timedelta(hours=5, minutes=30))

# Only same-ATS renames with unchanged job IDs. Preserve saved links and first sightings.
PREVIOUS_SLUGS = {("workable", "robustagroup"): "robusta"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    source TEXT, slug TEXT, id TEXT, company TEXT, title TEXT,
    location TEXT, other_locations TEXT, workplace TEXT, description TEXT, apply_url TEXT,
    posted_at TEXT, deadline TEXT, employment TEXT, salary TEXT,
    is_data INTEGER, eligibility TEXT, evidence TEXT,
    first_seen_at TEXT, last_seen_at TEXT, is_open INTEGER,
    via TEXT DEFAULT '', hq TEXT DEFAULT '',
    is_listing INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (source, slug, id)
)
"""
UPSERT = """
INSERT INTO jobs (
    source, slug, id, company, title, location, other_locations, workplace, description,
    apply_url, posted_at, deadline, employment, salary, is_data, eligibility, evidence,
    first_seen_at, last_seen_at, is_open, via, hq, is_listing
) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,?,?,?)
ON CONFLICT(source,slug,id) DO UPDATE SET
    company=excluded.company, title=excluded.title, location=excluded.location,
    other_locations=excluded.other_locations, workplace=excluded.workplace,
    description=excluded.description, apply_url=excluded.apply_url,
    posted_at=COALESCE(excluded.posted_at, jobs.posted_at), deadline=excluded.deadline,
    employment=excluded.employment, salary=excluded.salary, is_data=excluded.is_data,
    is_listing=excluded.is_listing, eligibility=excluded.eligibility, evidence=excluded.evidence,
    last_seen_at=excluded.last_seen_at, is_open=1, via=excluded.via, hq=excluded.hq
"""


def initialize(db: sqlite3.Connection) -> None:
    with db:
        db.execute(SCHEMA)
        db.execute(STATE)
        columns = {row[1] for row in db.execute("PRAGMA table_info(jobs)")}
        for field in ("via", "hq"):
            if field not in columns:
                db.execute(f"ALTER TABLE jobs ADD COLUMN {field} TEXT DEFAULT ''")
        if "is_listing" not in columns:
            # Only data jobs had their descriptions checked on earlier refreshes.
            if not db.in_transaction:
                db.execute("BEGIN")
            db.execute("ALTER TABLE jobs ADD COLUMN is_listing INTEGER NOT NULL DEFAULT 0")
            checked = db.execute("SELECT rowid,title FROM jobs WHERE is_data").fetchall()
            db.executemany(
                "UPDATE jobs SET is_listing=1 WHERE rowid=?",
                ((key,) for key, title in checked if is_listing(title)),
            )


def ingest(
    db: sqlite3.Connection, board: Company, jobs: list[Job], now: datetime, titles: Titles
) -> None:
    rows = []
    stamp = now.isoformat()
    for job in jobs:
        listing = is_listing(job.title)
        is_data = listing and titles.matches(job.title, job.description)
        status, evidence = classify(job)
        rows.append(
            (
                board.ats,
                board.slug,
                job.id,
                job.company,
                job.title,
                job.location,
                json.dumps(job.other_locations),
                job.workplace,
                job.description or None,
                job.apply_url,
                job.posted_at.isoformat() if job.posted_at else None,
                job.deadline.isoformat() if job.deadline else None,
                job.employment,
                job.salary,
                is_data,
                status,
                evidence,
                stamp,
                stamp,
                job.via,
                job.hq or board.hq,
                listing,
            )
        )
    if len({job.id for job in jobs}) != len(jobs):
        raise ValueError("Duplicate job IDs in feed")
    # One company per transaction. An error rolls back both closures and updates.
    with db:
        db.execute(STATE)
        if previous := PREVIOUS_SLUGS.get((board.ats, board.slug)):
            # Keep the new endpoint independent of the old board's 404 cooldown.
            db.execute(
                "UPDATE OR IGNORE jobs SET slug=? WHERE source=? AND slug=?",
                (board.slug, board.ats, previous),
            )
        db.execute(
            "UPDATE jobs SET is_open=0 WHERE source=? AND slug=? AND is_open=1",
            (board.ats, board.slug),
        )
        db.executemany(UPSERT, rows)
        cutoff = (now - timedelta(days=30)).isoformat()
        hit = db.execute(
            """SELECT 1 FROM jobs WHERE source=? AND slug=? AND is_open AND is_listing
          AND eligibility IN ('india_ok','region_ok')
          AND first_seen_at>=? AND (posted_at IS NULL OR posted_at BETWEEN ? AND ?)
          AND (deadline IS NULL OR deadline>?) LIMIT 1""",
            (board.ats, board.slug, cutoff, cutoff, stamp, stamp),
        ).fetchone()
        db.execute(
            """INSERT INTO board_state(source,slug,success,data_hit) VALUES(?,?,?,?)
          ON CONFLICT(source,slug) DO UPDATE SET success=excluded.success,
          data_hit=excluded.data_hit, active=1""",
            (board.ats, board.slug, stamp, stamp if hit else None),
        )


def write_json(path: Path, value: object) -> None:
    temp = path.with_suffix(".tmp")
    temp.write_text(
        json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8"
    )
    temp.replace(path)


def hiring_history(
    db: sqlite3.Connection, row: sqlite3.Row, stamp: str, *, private_history: bool = False
) -> dict[str, int | str | None]:
    """Count other postings seen on earlier runs, including those that have closed."""
    # The jobs primary key deduplicates repeat sightings and reopened roles.
    columns = """
        SELECT COUNT(*) FILTER (WHERE eligibility='india_ok') AS india_ok,
               COUNT(*) FILTER (WHERE eligibility='region_ok') AS region_ok,
               COUNT(*) FILTER (WHERE eligibility='unclear') AS unclear,
               COUNT(*) FILTER (WHERE eligibility='excluded') AS excluded,
               MAX(last_seen_at) FILTER (WHERE eligibility='india_ok') AS latest_india_ok
        """
    if private_history and row["via"]:
        summary = db.execute(
            columns + " FROM sightings WHERE employer=? AND item<>? AND first_seen_at<?",
            (
                ci.digest(row["source"], row["slug"], row["company"]),
                ci.digest(row["source"], row["slug"], row["id"]),
                stamp,
            ),
        ).fetchone()
    else:
        summary = db.execute(
            columns
            + """ FROM jobs
            WHERE source=? AND slug=? AND id<>? AND first_seen_at<? AND (via='' OR company=?)
                  AND (is_listing=1 OR vacancy(title))""",
            (row["source"], row["slug"], row["id"], stamp, row["company"]),
        ).fetchone()
    return dict(summary)


def export(
    db: sqlite3.Connection,
    output: Path,
    now: datetime,
    checked: int,
    failures: list[dict[str, str]],
    attempts: dict[str, Counter[str]] | None = None,
    restored: dict[str, ci.Card] | None = None,
    identities: dict[tuple[str, str, str], bytes] | None = None,
    *,
    recovery_failed: bool = False,
) -> dict[str, Any]:
    db.row_factory = sqlite3.Row
    # An old non-data posting can be a real historical vacancy even when it
    # has never been reassessed for public display by the current classifier.
    db.create_function("vacancy", 1, is_listing, deterministic=True)
    stamp = now.isoformat()
    counts, sources, rows, old = snapshot(db, now, identities)
    public = []
    unclear = []
    older = []
    boundary = (now - timedelta(days=30)).isoformat()
    titles = Titles()
    for row in [*rows, *old]:
        if row["eligibility"] not in {"india_ok", "region_ok", "unclear"}:
            continue
        job = {
            k: row[k]
            for k in (
                "company",
                "title",
                "apply_url",
                "posted_at",
                "first_seen_at",
                "source",
                "via",
                "hq",
                "evidence",
                "eligibility",
                "employment",
                "deadline",
            )
        }
        slug = PREVIOUS_SLUGS.get((row["source"], row["slug"]), row["slug"])
        job["id"] = f"{row['source']}:{slug}:{row['id']}"
        job["history"] = hiring_history(db, row, stamp, private_history=restored is not None)
        description = row["description"] or ""
        if restored and job["id"] in restored:
            for key in ("roles", "skills", "conditions"):
                job[key] = restored[job["id"]][key]
        else:
            job["roles"] = titles.professions(row["title"], description)
            job["skills"] = extract(row["title"] + "\n" + description, job["roles"])
            job["conditions"] = conditions(description)
        job["salary"] = row["salary"] if len(row["salary"]) <= 150 else ""
        if (row["posted_at"] or row["first_seen_at"]) < boundary:
            older.append(job)
        elif row["eligibility"] == "unclear":
            job["location"] = row["location"]
            unclear.append(job)
        else:
            public.append(job)
    for source, activity in (attempts or {}).items():
        sources.setdefault(source, Counter()).update(activity)
    fields = (
        "checked",
        "failures",
        "jobs_found",
        "data_jobs",
        "recent_jobs",
        "recent_data_jobs",
        "recent_india_ok",
        "recent_region_ok",
        "recent_unclear",
        "recent_excluded",
        "duplicates",
        "jobs_shown",
    )
    meta = {
        "last_run": stamp,
        "companies_checked": checked,
        "companies_verified": checked - len(failures),
        "failures": failures,
        "jobs_found": counts["jobs_found"],
        "data_jobs": counts["data_jobs"],
        **{k: counts[k] for k in fields[4:-1]},
        "sources": {s: {k: c[k] for k in fields} for s, c in sorted(sources.items())},
        "eligibility": {k: counts[k] for k in ("india_ok", "region_ok", "unclear", "excluded")},
        "jobs_shown": len(public),
        "older_shown": len(older),
        "recovery_failed": recovery_failed,
        "new_today": sum(
            datetime.fromisoformat(j["posted_at"] or j["first_seen_at"]).astimezone(IST).date()
            == now.astimezone(IST).date()
            for j in public
        ),
    }
    output.mkdir(exist_ok=True, parents=True)
    write_json(output / "jobs.json", public)
    write_json(output / "unclear.json", unclear)
    write_json(output / "older.json", older)
    write_json(output / "meta.json", meta)
    return meta
