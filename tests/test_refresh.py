"""Network-free regression tests for cached boards and inexpensive request paths."""

import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError

import pytest

from indiaok.models import Company, Job
from indiaok.run import run
from indiaok.schedule import maintain
from indiaok.sources import Host, aggregators, ashby, breezy, lever
from indiaok.store import SCHEMA, export, ingest, initialize
from indiaok.titles import Titles

NOW = datetime(2026, 12, 14, tzinfo=UTC)
BOARD = Company("Demo", "ashby", "demo")
PARTNER = Company("Jobicy", "jobicy", "all")


def test_talent_pools_are_not_openings() -> None:
    data = json.loads(Path("tests/fixtures/breezy.json").read_text())
    (real,) = breezy.parse(
        Company("Example", "breezy", "example"),
        data
        + [{"type": "pool", "locations": [], "location": None, "name": "Full Stack Engineers"}],
    )
    assert real.id == "abc123"


def test_legacy_db_upgrade_and_weekly_maintenance() -> None:
    legacy = SCHEMA.replace("via TEXT DEFAULT '', hq TEXT DEFAULT '',", "")
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute(legacy)
        initialize(db)
        initialize(db)
        job = Job(
            "1", "Demo", "Copywriter", "India", "Original", "https://example.org", None, "ashby"
        )
        ingest(db, BOARD, [job], NOW, Titles())
        maintain(db, NOW)
        maintain(db, NOW + timedelta(days=6))
        assert db.execute("SELECT vacuumed FROM maintenance").fetchone()[0] == NOW.isoformat()
        maintain(db, NOW + timedelta(days=7))
        assert db.execute("SELECT vacuumed FROM maintenance").fetchone()[0] != NOW.isoformat()
        assert db.execute("SELECT description FROM jobs").fetchone()[0] == "Original"
        maintain(db, NOW + timedelta(days=46))
        assert db.execute("SELECT description,first_seen_at FROM jobs").fetchone() == (
            None,
            NOW.isoformat(),
        )


def test_failed_attempt_still_throttled(tmp_path: Path) -> None:
    path = tmp_path / "history.sqlite3"
    with (
        patch("indiaok.run.companies", return_value=[PARTNER]),
        patch("indiaok.sources.fetch", side_effect=TimeoutError("offline")) as fetch,
    ):
        first = run(path, tmp_path)
        skipped = run(path, tmp_path)
    assert first["sources"]["jobicy"]["failures"] == 1
    assert skipped["companies_checked"] == 0 and fetch.call_count == 1


@pytest.mark.parametrize("code", [404, 410])
def test_missing_board_stays_hidden_and_retries_after_one_day(tmp_path: Path, code: int) -> None:
    missing = HTTPError(ashby.URL.format(BOARD.slug), code, "Gone", {}, None)
    job = Job("1", "Demo", "Writer", "Remote India", "", "https://example.org/1", None, "ashby")
    db = tmp_path / "history.db"
    with (
        patch("indiaok.run.datetime") as clock,
        patch("indiaok.run.companies", return_value=[BOARD]),
        patch("indiaok.sources.fetch", side_effect=[[job], missing, [job]]) as fetch,
    ):
        clock.now.return_value = NOW - timedelta(hours=1)
        assert run(db, tmp_path)["jobs_shown"] == 1
        clock.now.return_value = NOW
        failed = run(db, tmp_path)
        assert failed["jobs_shown"] == 0 and failed["failures"][0]["error"] == f"HTTP {code}"
        clock.now.return_value = NOW + timedelta(hours=23, minutes=59)
        paused = run(db, tmp_path)
        assert paused["companies_checked"] == paused["jobs_shown"] == 0
        clock.now.return_value = NOW + timedelta(days=1)
        assert run(db, tmp_path)["jobs_shown"] == 1
        assert fetch.call_count == 3


@pytest.mark.parametrize(("suffix", "code"), [("/job/1", 404), ("", 503), ("", 429)])
def test_detail_errors_and_temporary_outages_do_not_pause_the_board(
    tmp_path: Path, suffix: str, code: int
) -> None:
    error = HTTPError(ashby.URL.format(BOARD.slug) + suffix, code, "Error", {}, None)
    with (
        patch("indiaok.run.companies", return_value=[BOARD]),
        patch("indiaok.sources.fetch", side_effect=[error, []]),
    ):
        db = tmp_path / "history.db"
        assert run(db, tmp_path)["companies_verified"] == 0
        assert run(db, tmp_path)["companies_verified"] == 1


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (HTTPError("url", 403, "PrivateBody", {}, None), "HTTP 403"),
        (ValueError("PrivateBody"), "Portal refresh failed (ValueError)"),
    ],
)
def test_portal_diagnostics_do_not_leak_content(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], error: Exception, expected: str
) -> None:
    with (
        patch("indiaok.run.companies", return_value=[PARTNER]),
        patch("indiaok.sources.fetch", side_effect=error),
    ):
        meta = run(tmp_path / "history.db", tmp_path)
    assert meta["failures"] == [{"company": PARTNER.name, "error": expected}]
    assert "PrivateBody" not in capsys.readouterr().out + json.dumps(meta)


def test_jobicy_cursors_are_part_of_one_pass() -> None:
    page = json.loads(Path("tests/fixtures/jobicy.json").read_text())
    get = MagicMock(side_effect=[dict(page, hasMore=True, nextCursor="safe+cursor"), page])
    (job,) = aggregators.fetch(PARTNER, get)
    assert job.via == "Jobicy"
    assert "geo=apac,anywhere&count=100" in get.call_args.args[0]
    assert get.call_args.args[0].endswith("cursor=safe%2Bcursor")
    broken = MagicMock(return_value=dict(page, hasMore=True, nextCursor="repeat"))
    with pytest.raises(ValueError, match="Repeated"):
        aggregators.fetch(PARTNER, broken)


def test_himalayas_search_key_controls_depth_not_public_links(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    board = Company("Himalayas", "himalayas", "all")
    data = json.loads(Path("tests/fixtures/himalayas.json").read_text())
    data["jobs"][0]["pubDate"] = int(datetime.now(UTC).timestamp())
    data["totalCount"] = 100
    get = MagicMock(return_value=data)
    monkeypatch.setattr(aggregators, "TERMS", ("data engineer",))
    monkeypatch.delenv("HIMALAYAS_API_KEY", raising=False)
    (job,) = aggregators.fetch(board, get)
    assert get.call_count == 8
    assert "country=IN" in get.call_args_list[0].args[0]
    assert "&q=" not in get.call_args_list[0].args[0]
    assert "&q=data+engineer" in get.call_args.args[0]
    get.reset_mock()
    monkeypatch.setenv("HIMALAYAS_API_KEY", "SECRET-MARKER")
    assert aggregators.fetch(board, get) == [job] and get.call_count == 40
    assert "SECRET-MARKER" not in str(get.call_args_list) + str(job)
    data["jobs"][0]["pubDate"] = 1
    assert not aggregators.fetch(board, get)


def test_after_seven_days_distinct_jobs_stay_visible(tmp_path: Path) -> None:
    with closing(sqlite3.connect(":memory:")) as db:
        initialize(db)
        direct = Job(
            "1",
            "Demo",
            "Data Analyst",
            "India",
            "SQL",
            "https://example.org",
            NOW - timedelta(days=8),
            "ashby",
            "remote",
        )
        partner = Job(
            "2",
            "Demo",
            "Data Analyst",
            "India",
            "SQL",
            "https://jobicy.com/jobs/2",
            NOW,
            "jobicy",
            "remote",
            via="Jobicy",
        )
        ingest(db, BOARD, [direct], NOW, Titles())
        ingest(db, PARTNER, [partner], NOW, Titles())
        assert export(db, tmp_path, NOW, 2, [])["jobs_shown"] == 2


def test_unknown_date_repost_requires_matching_text(tmp_path: Path) -> None:
    description = "Build pipelines for a large retail chain. " * 35
    direct = Job(
        "1",
        "Demo",
        "Data Analyst (Remote)",
        "India",
        description,
        "https://example.org",
        NOW - timedelta(days=35),
        "ashby",
        "remote",
    )
    partner = Job(
        "2",
        "Demo",
        "Data Analyst",
        "India",
        description,
        "https://himalayas.app/jobs/2",
        None,
        "himalayas",
        "remote",
        via="Himalayas",
    )
    with closing(sqlite3.connect(":memory:")) as db:
        initialize(db)
        ingest(db, BOARD, [direct], NOW, Titles())
        ingest(db, Company("Himalayas", "himalayas", "all"), [partner], NOW, Titles())
        assert export(db, tmp_path, NOW, 2, [])["duplicates"] == 1
        assert json.loads((tmp_path / "older.json").read_text())[0]["source"] == "ashby"


def test_lever_currency() -> None:
    record = dict(
        text="ML Engineer",
        id="1",
        applyUrl="https://example.org/job",
        salaryRange=dict(currency="GBP", min=30000, max=35000, interval="per-year"),
    )
    (job,) = lever.parse(Company("Example", "lever", "example"), [record])
    assert job.salary == "GBP 30000–35000 per-year"


def test_host_budget_is_shared_and_other_hosts_start_immediately() -> None:
    host = Host()
    with (
        patch("indiaok.sources.time.monotonic", return_value=50.0),
        patch("indiaok.sources.time.sleep") as sleep,
    ):
        host.wait(0.5)
        Host().wait(0.5)
        sleep.assert_not_called()
        host.wait(0.5)
        sleep.assert_called_once_with(0.5)
    assert [host.slots.acquire(blocking=False) for _ in range(5)] == [True] * 4 + [False]
