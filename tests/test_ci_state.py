"""Exercise real refreshes, cache projection and cooldowns without external requests."""

import json
import sqlite3
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import pytest
import yaml

from indiaok import ci
from indiaok.discovery import directory
from indiaok.models import Company, Job
from indiaok.run import run
from indiaok.sources.aggregators import HOURS
from indiaok.store import export, ingest, initialize
from indiaok.titles import Titles
from scripts.funnel_report import report

NOW = datetime(2026, 12, 17, tzinfo=UTC)
EMPLOYER = Company("Employer", "greenhouse", "example")
DIRECT = Job(
    "1",
    EMPLOYER.name,
    "Writer",
    "Remote India",
    "Proofreading",
    "https://example.org/1",
    None,
    "greenhouse",
)
PORTAL = Company("Jobiba.com", "jobiba", "all")
FEED_JOB = Job(
    "opaque987",
    "UncachedOrganisation",
    "UX Designer",
    "Remote India",
    "Figma. PrivatePostingBody",
    "https://jobiba.com/uncached",
    None,
    "jobiba",
    via=PORTAL.name,
)


def test_reservation_survives_interruption_and_cache_loss(tmp_path: Path) -> None:
    clock = tmp_path / "clock.json"
    assert not ci.reserve(clock, NOW, 1)
    assert not ci.reserve(clock, NOW + timedelta(minutes=59), 2)
    assert ci.reserve(clock, NOW + timedelta(hours=1), 3) == {k for k, v in HOURS.items() if v == 1}
    # No database or successful refresh is necessary to keep the reservation.
    assert not ci.reserve(clock, NOW + timedelta(hours=2, minutes=19), 4)
    assert set(HOURS) == ci.reserve(clock, NOW + timedelta(hours=6), 5)
    lost = tmp_path / "empty.json"
    assert not ci.reserve(lost, NOW + timedelta(hours=6, minutes=1), 6)
    assert not ci.reserve(lost, NOW + timedelta(hours=7), 7)


def test_older_cache_cannot_repeat_an_interrupted_reservation(tmp_path: Path) -> None:
    clock = tmp_path / "clock.json"
    assert not ci.reserve(clock, NOW, 21)
    older = clock.read_bytes()
    assert "jobiba" in ci.reserve(clock, NOW + timedelta(hours=1), 22)
    clock.write_bytes(older)
    assert not ci.reserve(clock, NOW + timedelta(minutes=90), 23)
    assert "jobiba" in ci.reserve(clock, NOW + timedelta(minutes=150), 24)


def test_workflow_reserves_before_feeds_and_saves_only_projected_history() -> None:
    workflow = yaml.safe_load(Path(".github/workflows/refresh.yml").read_text(encoding="utf-8"))
    steps = workflow["jobs"]["index"]["steps"]
    refresh = next(i for i, s in enumerate(steps) if "python -m indiaok.run" in s.get("run", ""))
    save = [
        (i, s["with"]["path"])
        for i, s in enumerate(steps)
        if s.get("uses", "").startswith("actions/cache/save")
    ]
    assert [p for _, p in save] == ["feed-clock.json", "indiaok.sqlite3"]
    assert save[0][0] < refresh < save[1][0]
    assert "confirmed.outputs.cache-hit" in steps[refresh]["env"]["INDIAOK_PERMITTED_FEEDS"]
    assert "working.sqlite3" in steps[refresh]["run"]
    assert "python -m indiaok.ci project" in steps[save[1][0] - 1]["run"]
    assert "--counts-only" in steps[save[1][0] - 1]["run"]
    gates = {step["id"]: step["if"] for step in steps if "id" in step}
    assert "refs/heads/main" in gates["cooldown"] and "Kishanr7/indiaok" in gates["cooldown"]
    assert "!= 'pull_request'" in gates["cooldown"]
    assert "github.run_attempt == 1" in gates["cooldown"]
    assert "steps.cooldown.outcome" in gates["clocks"]
    assert "steps.clocks.outcome" in steps[save[0][0]]["if"]
    for i in (refresh, save[1][0]):
        assert "!= 'pull_request'" in steps[i]["if"]


def test_history_only_cache_round_trip(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    raw, cache = tmp_path / "raw.db", tmp_path / "clean.db"
    output = tmp_path / "data"
    blocked = replace(FEED_JOB, id="second", title="HR Manager", location="Remote US only")
    with (
        patch("indiaok.run.companies", return_value=[EMPLOYER, PORTAL]),
        patch(
            "indiaok.run.feeds",
            return_value=[(EMPLOYER, [DIRECT], None), (PORTAL, [FEED_JOB, blocked], None)],
        ),
    ):
        assert run(raw, output, permitted_feeds={"jobiba"})["jobs_shown"] == 2
    with closing(sqlite3.connect(raw)) as db:
        report(db, counts_only=True)
        db.execute("CREATE TABLE internal AS SELECT * FROM jobs")
        # Legacy portal records may lack a credit or use the domain as their name.
        db.execute("UPDATE jobs SET via='' WHERE id='second'")
        db.execute(
            "INSERT INTO jobs(source,slug,id,company,title) VALUES (?,?,?,?,?)",
            ("lever", "jobiba-com", "archived", "Jobiba.com", "PortalLeak"),
        )
        db.commit()
    assert "Remote US only" not in capsys.readouterr().out
    live = {
        name: json.loads((output / f"{name}.json").read_text("utf8"))
        for name in ("jobs", "unclear", "older")
    }
    original = next(j for j in live["jobs"] if j["via"])
    ci.project(raw, cache, output)
    with closing(sqlite3.connect(cache)) as db:
        assert db.execute("SELECT source, title FROM jobs").fetchall() == [("greenhouse", "Writer")]
        assert db.execute("SELECT count(*) FROM sightings").fetchone() == (2,)
        assert db.execute(
            "SELECT count(*) FROM sqlite_master WHERE name='internal'"
        ).fetchone() == (0,)
    for marker in (
        "PortalLeak",
        "opaque987",
        "PrivatePostingBody",
        "UncachedOrganisation",
        "Remote US only",
        "jobiba.com/uncached",
        "UX Designer",
    ):
        assert marker.encode() not in cache.read_bytes()
    with (
        patch("indiaok.run.companies", return_value=[EMPLOYER, PORTAL]),
        patch("indiaok.run.feeds", return_value=[(EMPLOYER, [DIRECT], None)]) as feeds,
        patch("indiaok.ci.get_json", side_effect=lambda url: live[Path(url).stem]),
    ):
        meta = run(cache, output, permitted_feeds=set())
    feeds.assert_called_once_with([EMPLOYER])
    assert meta["jobs_shown"] == 2
    served = next(j for j in json.loads((output / "jobs.json").read_text("utf8")) if j["via"])
    assert served["history"]["excluded"] == 1
    assert ci.signature(original) == ci.signature(served)
    assert served["roles"] == ["design"] and "Figma" in served["skills"]
    # An independently edited live card or a closed role must not return.
    next_cache = tmp_path / "next.db"
    ci.project(cache, next_cache, output)
    with (
        patch("indiaok.run.companies", return_value=[PORTAL]),
        patch("indiaok.ci.get_json", return_value=[dict(original, title="Altered")]),
        patch("indiaok.sources.fetch") as fetch,
    ):
        assert run(next_cache, output, permitted_feeds=set())["jobs_shown"] == 0
        fetch.assert_not_called()
    with (
        patch("indiaok.run.companies", return_value=[PORTAL]),
        patch("indiaok.run.feeds", return_value=[(PORTAL, [FEED_JOB], None)]),
        patch("indiaok.run.datetime") as clock,
    ):
        clock.now.return_value = datetime.now(UTC) + timedelta(hours=3)
        run(next_cache, output, permitted_feeds={"jobiba"})
    (again,) = json.loads((output / "jobs.json").read_text("utf8"))
    assert again["first_seen_at"] == original["first_seen_at"]
    assert again["history"]["excluded"] == 1


def test_discovery_filters_jobiba_domain_and_slug() -> None:
    data = b"ats,slug,company_name\nlever,jobiba-com,Board\nashby,sample,Jobiba.com\nlever,other,Example\n"
    assert [b.slug for b in directory([], data)] == ["other"]


@pytest.mark.parametrize(("board", "job"), [(EMPLOYER, DIRECT), (PORTAL, FEED_JOB)])
def test_legacy_history_keeps_closed_roles_without_counting_signups(
    board: Company, job: Job, tmp_path: Path
) -> None:
    titles = Titles()
    with closing(sqlite3.connect(":memory:")) as db:
        initialize(db)
        ingest(db, board, [job, replace(job, id="form", title="General Application")], NOW, titles)
        ingest(db, board, [], NOW + timedelta(minutes=1), titles)
        db.execute("ALTER TABLE jobs DROP COLUMN is_listing")
        initialize(db)
        ci.enable(db)
        later = NOW + timedelta(hours=2)
        ingest(db, board, [replace(job, id="new", location="Remote")], later, titles)
        ci.remember(db)
        export(db, tmp_path, later, 1, [], restored={})
        (card,) = json.loads((tmp_path / "unclear.json").read_text(encoding="utf-8"))
        assert card["history"]["india_ok"] == 1
        assert card["history"]["latest_india_ok"] == NOW.isoformat()


def test_cache_preserves_age_and_cannot_revive_closed_or_expired_jobs(tmp_path: Path) -> None:
    raw, cache, out = tmp_path / "raw.db", tmp_path / "cache.db", tmp_path / "out"
    stale = replace(FEED_JOB, posted_at=NOW - timedelta(days=35))
    valid = replace(FEED_JOB, id="2", title="Nurse")
    with (
        patch("indiaok.run.companies", return_value=[PORTAL]),
        patch("indiaok.run.datetime") as clock,
        patch("indiaok.sources.fetch") as fetch,
    ):
        clock.now.return_value = NOW
        fetch.return_value = [stale, valid]
        assert run(raw, out, permitted_feeds={"jobiba"})["jobs_shown"] == 1
        live = json.loads((out / "jobs.json").read_text(encoding="utf-8"))
        ci.project(raw, cache, out)
        clock.now.return_value = NOW + timedelta(hours=2)
        # The old listing loses its date, the newer one closes.
        fetch.return_value = [FEED_JOB]
        assert run(cache, out, permitted_feeds={"jobiba"})["jobs_shown"] == 0
        assert fetch.call_count == 2
        fresh = tmp_path / "fresh.db"
        ci.project(cache, fresh, out)
        with patch("indiaok.ci.get_json", return_value=live):
            assert run(fresh, out, permitted_feeds=set())["jobs_shown"] == 0
        assert fetch.call_count == 2


def test_disrupted_live_read_recovers_without_a_new_portal_call(tmp_path: Path) -> None:
    out = tmp_path / "data"
    paths = [tmp_path / f"w{n}.db" for n in range(3)]
    with (
        patch("indiaok.run.companies", return_value=[PORTAL]),
        patch("indiaok.sources.fetch", return_value=[FEED_JOB]) as fetch,
    ):
        run(paths[0], out, permitted_feeds={"jobiba"})
        saved = json.loads((out / "jobs.json").read_text(encoding="utf-8"))
        ci.project(paths[0], paths[1], out)
        with patch("indiaok.ci.get_json", side_effect=TimeoutError):
            assert run(paths[1], out, permitted_feeds=set())["jobs_shown"] == 0
        ci.project(paths[1], paths[2], out)
        with patch("indiaok.ci.get_json", side_effect=[saved, [], []]):
            assert run(paths[2], out, permitted_feeds=set())["jobs_shown"] == 1
        fetch.assert_called_once_with(PORTAL)
