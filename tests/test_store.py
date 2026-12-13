import json
import sqlite3
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from indiaok.models import Company, Job
from indiaok.run import run
from indiaok.store import SCHEMA, export, ingest
from indiaok.titles import Titles

BOARD = Company("Demo", "greenhouse", "demo")
OTHER = Company("Other", "greenhouse", "other")
NOW = datetime(2026, 12, 13, 10, tzinfo=UTC)
JOB = Job(
    "1",
    "Demo",
    "Data Engineer",
    "Remote, India",
    "SQL and Spark",
    "https://example.org/jobs/1",
    None,
    "greenhouse",
)


def test_company_closure_reopening_and_first_seen(tmp_path: Path) -> None:
    titles = Titles()
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute(SCHEMA)
        ingest(db, BOARD, [JOB], NOW, titles)
        ingest(db, OTHER, [replace(JOB, company=OTHER.name)], NOW, titles)
        later = NOW + timedelta(hours=1)
        ingest(db, BOARD, [], later, titles)
        assert db.execute("SELECT slug,is_open FROM jobs ORDER BY slug").fetchall() == [
            ("demo", 0),
            ("other", 1),
        ]
        assert (
            db.execute("SELECT last_seen_at FROM jobs WHERE slug='demo'").fetchone()[0]
            == NOW.isoformat()
        )
        ingest(db, BOARD, [replace(JOB, title="Lead Data Engineer")], later, titles)
        assert db.execute(
            "SELECT title,first_seen_at,last_seen_at,is_open FROM jobs WHERE slug='demo'"
        ).fetchone() == ("Lead Data Engineer", NOW.isoformat(), later.isoformat(), 1)
        # The other board is not due. Its last successful snapshot stays visible.
        assert export(db, tmp_path, later, 1, [])["jobs_shown"] == 2
        old = NOW + timedelta(days=31)
        ingest(db, BOARD, [JOB], old, titles)
        assert export(db, tmp_path, old, 1, [])["jobs_shown"] == 0


def test_visibility_and_audit(tmp_path: Path) -> None:
    jobs = [
        JOB,
        replace(JOB, id="2", posted_at=NOW - timedelta(days=31)),
        replace(JOB, id="3", location="Remote, USA"),
        replace(JOB, id="4", location="Remote"),
        replace(JOB, id="5", title="Writer"),
        replace(JOB, id="6", deadline=NOW),
        replace(JOB, id="7", posted_at=NOW + timedelta(days=1)),
        replace(JOB, id="8", location="Remote, APAC", posted_at=NOW - timedelta(days=30)),
    ]
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute(SCHEMA)
        ingest(db, BOARD, jobs, NOW, Titles())
        meta = export(db, tmp_path, NOW, 1, [])
    assert (meta["jobs_found"], meta["data_jobs"], meta["jobs_shown"], meta["new_today"]) == (
        8,
        7,
        2,
        1,
    )
    assert meta["eligibility"] == {"india_ok": 4, "region_ok": 1, "unclear": 1, "excluded": 1}
    assert (meta["recent_data_jobs"], meta["recent_excluded"], meta["recent_unclear"]) == (4, 1, 1)
    first, second = json.loads((tmp_path / "jobs.json").read_text())
    assert first["skills"] == ["SQL", "Spark"] and "description" not in first
    assert second["evidence"] == "Remote, APAC"


def test_jazzhr_old_ids_stay_in_audit_without_becoming_new_jobs(tmp_path: Path) -> None:
    company = Company("Demo", "jazzhr", "demo")
    old = replace(JOB, source="jazzhr", id="job_20230403120855_FIRST")
    recent = replace(old, id="job_20261130093005_SECOND")
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute(SCHEMA)
        ingest(db, company, [old, recent], NOW, Titles())
        meta = export(db, tmp_path, NOW, 1, [])
        assert meta["jobs_found"] == 2 and meta["jobs_shown"] == 1
        (card,) = json.loads((tmp_path / "jobs.json").read_text())
        assert card["id"].endswith("SECOND") and card["posted_at"] is None


def test_company_history_counts_prior_postings_once_and_skips_self(tmp_path: Path) -> None:
    titles = Titles()
    original = [
        JOB,
        replace(JOB, id="2", location="Remote, APAC"),
        replace(JOB, id="3", location="Remote"),
        replace(JOB, id="4", location="Remote, USA"),
        replace(JOB, id="5", title="Writer"),
    ]
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute(SCHEMA)
        ingest(db, BOARD, original, NOW, titles)
        ingest(db, OTHER, [replace(JOB, company=OTHER.name)], NOW, titles)
        export(db, tmp_path, NOW, 2, [])
        empty = dict(india_ok=0, region_ok=0, unclear=0, excluded=0, latest_india_ok=None)
        assert all(j["history"] == empty for j in json.loads((tmp_path / "jobs.json").read_text()))
        later = NOW + timedelta(days=1)
        ingest(db, BOARD, original[:4], later, titles)
        ingest(db, OTHER, [], later, titles)
        export(db, tmp_path, later, 1, [])
        first, apac = json.loads((tmp_path / "jobs.json").read_text())
        assert first["history"] == dict(
            india_ok=1, region_ok=1, unclear=1, excluded=1, latest_india_ok=NOW.isoformat()
        )
        assert apac["history"]["region_ok"] == 0
        last = later + timedelta(days=35)
        ingest(
            db, BOARD, [replace(JOB, id="6", location="Remote"), replace(JOB, id="7")], last, titles
        )
        stats = export(db, tmp_path, last, 1, [])
        assert stats["jobs_shown"] == stats["recent_unclear"] == 1
        (pending,) = json.loads((tmp_path / "unclear.json").read_text())
        assert pending["history"] == dict(
            india_ok=2, region_ok=1, unclear=1, excluded=1, latest_india_ok=later.isoformat()
        )


def test_failed_feed_keeps_history_but_hides_jobs(tmp_path: Path) -> None:
    path = tmp_path / "db.sqlite3"
    with (
        patch("indiaok.run.companies", return_value=[BOARD, OTHER]),
        patch("indiaok.sources.time.sleep"),
        patch(
            "indiaok.sources.fetch",
            side_effect=[[JOB], [], TimeoutError("offline"), [replace(JOB, company=OTHER.name)]],
        ),
    ):
        run(path, tmp_path)
        meta = run(path, tmp_path)
    assert meta["failures"] == [{"company": "Demo", "error": "TimeoutError: offline"}]
    assert meta["jobs_shown"] == 1
    assert json.loads((tmp_path / "jobs.json").read_text())[0]["company"] == OTHER.name
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT count(*) FROM jobs WHERE is_open").fetchone() == (2,)
