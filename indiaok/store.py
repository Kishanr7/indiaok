import json
import sqlite3
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .eligibility import classify
from .models import Company, Job
from .skills import conditions, extract
from .sources import jazzhr
from .titles import Titles

IST = timezone(timedelta(hours=5, minutes=30))

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    source TEXT, slug TEXT, id TEXT, company TEXT, title TEXT,
    location TEXT, other_locations TEXT, workplace TEXT, description TEXT, apply_url TEXT,
    posted_at TEXT, deadline TEXT, employment TEXT, salary TEXT,
    is_data INTEGER, eligibility TEXT, evidence TEXT,
    first_seen_at TEXT, last_seen_at TEXT, is_open INTEGER,
    PRIMARY KEY (source, slug, id)
)
"""
UPSERT = """
INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1)
ON CONFLICT(source,slug,id) DO UPDATE SET
    company=excluded.company, title=excluded.title, location=excluded.location,
    other_locations=excluded.other_locations, workplace=excluded.workplace,
    description=excluded.description, apply_url=excluded.apply_url,
    posted_at=COALESCE(excluded.posted_at, jobs.posted_at), deadline=excluded.deadline,
    employment=excluded.employment, salary=excluded.salary, is_data=excluded.is_data,
    eligibility=excluded.eligibility, evidence=excluded.evidence,
    last_seen_at=excluded.last_seen_at, is_open=1
"""


def ingest(
    db: sqlite3.Connection, board: Company, jobs: list[Job], now: datetime, titles: Titles
) -> None:
    rows = []
    stamp = now.isoformat()
    for job in jobs:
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
                job.description,
                job.apply_url,
                job.posted_at.isoformat() if job.posted_at else None,
                job.deadline.isoformat() if job.deadline else None,
                job.employment,
                job.salary,
                titles.matches(job.title, job.description),
                status,
                evidence,
                stamp,
                stamp,
            )
        )
    if len({job.id for job in jobs}) != len(jobs):
        raise ValueError("Duplicate job IDs in feed")
    # One company per transaction. An error rolls back both closures and updates.
    with db:
        db.execute(
            "UPDATE jobs SET is_open=0 WHERE source=? AND slug=? AND is_open=1",
            (board.ats, board.slug),
        )
        db.executemany(UPSERT, rows)


def write_json(path: Path, value: object) -> None:
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(path)


def hiring_history(
    db: sqlite3.Connection, row: sqlite3.Row, stamp: str
) -> dict[str, int | str | None]:
    """Count other postings seen on earlier runs, including those that have closed."""
    # The jobs primary key deduplicates repeat sightings and reopened roles.
    summary = db.execute(
        """
        SELECT COUNT(*) FILTER (WHERE eligibility='india_ok') AS india_ok,
               COUNT(*) FILTER (WHERE eligibility='region_ok') AS region_ok,
               COUNT(*) FILTER (WHERE eligibility='unclear') AS unclear,
               COUNT(*) FILTER (WHERE eligibility='excluded') AS excluded,
               MAX(last_seen_at) FILTER (WHERE eligibility='india_ok') AS latest_india_ok
        FROM jobs
        WHERE source=? AND slug=? AND id<>? AND first_seen_at<?
        """,
        (row["source"], row["slug"], row["id"], stamp),
    ).fetchone()
    return dict(summary)


def export(
    db: sqlite3.Connection,
    output: Path,
    now: datetime,
    checked: int,
    failures: list[dict[str, str]],
) -> dict[str, Any]:
    db.row_factory = sqlite3.Row
    stamp = now.isoformat()
    cutoff = (now - timedelta(days=30)).isoformat()
    counts = Counter()
    # Stale results from an unreachable or removed board never reach the public feed.
    for row in db.execute(
        "SELECT is_data, eligibility, COUNT(*) n FROM jobs WHERE is_open AND last_seen_at=? "
        "GROUP BY is_data, eligibility",
        (stamp,),
    ):
        counts["jobs_found"] += row["n"]
        if row["is_data"]:
            counts["data_jobs"] += row["n"]
            counts[row["eligibility"]] += row["n"]
    rows = db.execute(
        """
        SELECT * FROM jobs WHERE is_open AND is_data AND last_seen_at=:stamp
        AND first_seen_at >= :cutoff
        AND (posted_at IS NULL OR posted_at BETWEEN :cutoff AND :stamp)
        AND (deadline IS NULL OR deadline > :stamp)
        ORDER BY COALESCE(posted_at,first_seen_at) DESC, company, id
    """,
        {"stamp": stamp, "cutoff": cutoff},
    )
    public = []
    unclear = []
    titles = Titles()
    recent = Counter()
    for row in rows:
        if row["source"] == "jazzhr" and jazzhr.predates_window(
            row["id"], (now - timedelta(days=30)).date()
        ):
            continue
        recent[row["eligibility"]] += 1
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
                "evidence",
                "eligibility",
                "employment",
                "deadline",
            )
        }
        job["id"] = f"{row['source']}:{row['slug']}:{row['id']}"
        job["history"] = hiring_history(db, row, stamp)
        job["roles"] = titles.roles(row["title"], row["description"])
        job["skills"] = extract(row["title"] + "\n" + row["description"], job["roles"])
        job["conditions"] = conditions(row["description"])
        job["salary"] = row["salary"] if len(row["salary"]) <= 150 else ""
        if row["eligibility"] == "unclear":
            job["location"] = row["location"]
            unclear.append(job)
        else:
            public.append(job)
    meta = {
        "last_run": stamp,
        "companies_checked": checked,
        "companies_verified": checked - len(failures),
        "failures": failures,
        "jobs_found": counts["jobs_found"],
        "data_jobs": counts["data_jobs"],
        "recent_data_jobs": sum(recent.values()),
        "recent_excluded": recent.get("excluded", 0),
        "recent_unclear": recent.get("unclear", 0),
        "eligibility": {k: counts[k] for k in ("india_ok", "region_ok", "unclear", "excluded")},
        "jobs_shown": len(public),
        "new_today": sum(
            datetime.fromisoformat(j["posted_at"] or j["first_seen_at"]).astimezone(IST).date()
            == now.astimezone(IST).date()
            for j in public
        ),
    }
    output.mkdir(exist_ok=True, parents=True)
    write_json(output / "jobs.json", public)
    write_json(output / "unclear.json", unclear)
    write_json(output / "meta.json", meta)
    return meta
