import json
import sqlite3
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import pytest

from indiaok.models import Company, Job
from indiaok.run import run
from indiaok.schedule import maintain
from indiaok.store import SCHEMA, export, ingest, initialize
from indiaok.titles import Titles
from scripts.funnel_report import report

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
        3,
        2,
    )
    assert meta["eligibility"] == {"india_ok": 5, "region_ok": 1, "unclear": 1, "excluded": 1}
    assert meta["recent_jobs"] == meta["sources"][BOARD.ats]["recent_jobs"] == 5
    assert (meta["recent_data_jobs"], meta["recent_excluded"], meta["recent_unclear"]) == (4, 1, 1)
    first, writer, second = json.loads((tmp_path / "jobs.json").read_text())
    assert first["skills"] == ["SQL", "Spark"] and "description" not in first
    assert writer["roles"] == ["writing"]
    assert second["evidence"] == "Remote, APAC"


def test_legacy_non_data_waits_for_recheck(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "legacy.sqlite3"
    sales = replace(JOB, id="2", title="Account Executive")
    titles = Titles()
    with closing(sqlite3.connect(path)) as db:
        initialize(db)
        ingest(db, BOARD, [JOB, sales], NOW, titles)
        db.execute("ALTER TABLE jobs DROP COLUMN is_listing")
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        report(db)
        assert "recent_jobs=1" in capsys.readouterr().out
    with closing(sqlite3.connect(path)) as db:
        # A legacy board could have mistaken a data-themed talent pool for a job.
        db.execute(
            """INSERT INTO jobs (source,slug,id,title,is_data,is_open,first_seen_at,last_seen_at,
            eligibility) VALUES (?,?, 'pool', 'Data Engineer Talent Pool',1,1,?,?,'india_ok')""",
            (BOARD.ats, BOARD.slug, NOW.isoformat(), NOW.isoformat()),
        )
        initialize(db)
        initialize(db)
        assert export(db, tmp_path, NOW, 0, [])["jobs_shown"] == 1
        assert [j["title"] for j in json.loads((tmp_path / "jobs.json").read_text())] == [JOB.title]
        later = NOW + timedelta(hours=1)
        ingest(db, BOARD, [JOB, sales], later, titles)
        assert export(db, tmp_path, later, 1, [])["jobs_shown"] == 2
        _, card = json.loads((tmp_path / "jobs.json").read_text())
        assert card["roles"] == ["sales"] and card["first_seen_at"] == NOW.isoformat()


def test_non_data_evidence_retention_and_board_priority(tmp_path: Path) -> None:
    designer = replace(
        JOB,
        title="Product Designer",
        location="Remote",
        description="Applications are open to candidates based in India. Figma required.",
    )
    blocked = replace(JOB, id="2", title="Chef", description="Applicants must be based in Canada.")
    signup = replace(JOB, id="3", title="General Application")
    unclear = replace(JOB, id="4", title="Teacher", location="Remote")
    titles = Titles()
    with closing(sqlite3.connect(":memory:")) as db:
        initialize(db)
        ingest(db, BOARD, [designer, blocked, signup, unclear], NOW, titles)
        assert db.execute("SELECT data_hit FROM board_state").fetchone()[0] == NOW.isoformat()
        meta = export(db, tmp_path, NOW, 1, [])
        assert meta["recent_jobs"] == 3 and meta["recent_data_jobs"] == 0
        assert meta["recent_excluded"] == meta["recent_unclear"] == meta["jobs_shown"] == 1
        (card,) = json.loads((tmp_path / "jobs.json").read_text())
        assert card["roles"] == ["design"] and "based in India" in card["evidence"]
        (pending,) = json.loads((tmp_path / "unclear.json").read_text())
        assert pending["roles"] == ["education"]
        later = NOW + timedelta(hours=1)
        ingest(db, BOARD, [blocked, signup, unclear], later, titles)
        assert db.execute("SELECT data_hit FROM board_state").fetchone()[0] is None
        ingest(db, BOARD, [designer], later, titles)
        older = NOW + timedelta(days=46)
        maintain(db, older)
        export(db, tmp_path, older, 0, [])
        (card,) = json.loads((tmp_path / "older.json").read_text())
        assert card["skills"] == ["Figma"]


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


def test_general_applications_do_not_count_as_previous_openings(tmp_path: Path) -> None:
    with closing(sqlite3.connect(":memory:")) as db:
        initialize(db)
        titles = Titles()
        ingest(db, BOARD, [replace(JOB, title="General Application")], NOW, titles)
        later = NOW + timedelta(hours=2)
        ingest(db, BOARD, [replace(JOB, id="2", location="Remote")], later, titles)
        export(db, tmp_path, later, 1, [])
        (card,) = json.loads((tmp_path / "unclear.json").read_text())
        assert card["history"]["india_ok"] == 0
        assert card["history"]["latest_india_ok"] is None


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
