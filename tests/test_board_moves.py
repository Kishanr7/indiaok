"""An obsolete board must stay out of both fresh discovery and cached refreshes."""

import json
import sqlite3
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import pytest

from indiaok.discovery import DISCOVERED, SAVE, candidates, directory
from indiaok.models import Company, Job
from indiaok.schedule import due_boards
from indiaok.sources import companies, fetch
from indiaok.store import export, ingest, initialize
from indiaok.titles import Titles

NOW = datetime(2027, 1, 2, tzinfo=UTC)
OLD = [
    ("greenhouse", "firstprinciples", "FirstPrinciples"),
    ("greenhouse", "nuitee", "Nuitée"),
    ("greenhouse", "samainc", "Sama"),
    ("workable", "robusta", "Robusta"),
]


@pytest.mark.parametrize(
    ("name", "url"),
    [
        ("Nuitée", "https://api.ashbyhq.com/posting-api/job-board/nuitee?includeCompensation=true"),
        (
            "FirstPrinciples",
            "https://api.ashbyhq.com/posting-api/job-board/FirstPrinciples?includeCompensation=true",
        ),
        ("Robusta", "https://apply.workable.com/api/v1/widget/accounts/robustagroup?details=true"),
    ],
)
def test_verified_board_urls(name: str, url: str) -> None:
    (board,) = (b for b in companies() if b.name == name)
    fixture = Path(f"tests/fixtures/{board.ats}.json")
    with patch(
        "indiaok.sources.get_json", return_value=json.loads(fixture.read_text("utf-8"))
    ) as get:
        assert fetch(board)
    get.assert_called_once_with(url)


def test_retired_endpoints_do_not_return_from_discovery_or_cache(tmp_path: Path) -> None:
    curated = companies()
    assert not {(b.ats, b.slug.lower()) for b in curated}.intersection(
        (source, slug) for source, slug, _ in OLD
    )
    rows = [
        *OLD,
        ("ashby", "FirstPrinciples", "FirstPrinciples"),
        ("ashby", "nuitee", "Nuitée"),
        ("workable", "robustagroup", "Robusta"),
        ("lever", "other", "Sama"),
    ]
    csv = "ats,slug,company_name\n" + "".join(",".join(row) + "\n" for row in rows)
    assert list(directory(curated, csv.encode())) == [Company("Sama", "lever", "other")]
    inbox = tmp_path / "discovery.sqlite3"
    with closing(sqlite3.connect(inbox)) as scan, closing(sqlite3.connect(":memory:")) as db:
        initialize(db)
        scan.execute(DISCOVERED)
        scan.executemany(SAVE, [(*row, NOW.date().isoformat()) for row in rows[:-1]])
        scan.commit()
        # An old weekly scan can reintroduce retired entries even after a successful migration.
        for _ in range(2):
            selected = due_boards(db, curated, NOW, inbox, permitted_feeds=set())
            assert not any((b.ats, b.slug.lower()) == (s, k) for b in selected for s, k, _ in OLD)
            assert sum(b.name in {"Robusta", "Nuitée", "FirstPrinciples"} for b in selected) == 3
        assert {b.slug for b in candidates(db, NOW.date())} == {
            "FirstPrinciples",
            "nuitee",
            "robustagroup",
        }


def test_workable_rename_preserves_age_history_and_saved_links(tmp_path: Path) -> None:
    old = Company("Robusta", "workable", "robusta")
    current = replace(old, slug="robustagroup")
    job = Job(
        "shared",
        old.name,
        "Engineer",
        "Remote India",
        "Python",
        "https://apply.workable.com/j/shared",
        None,
        old.ats,
    )
    titles = Titles()
    earlier = NOW - timedelta(days=35)
    with closing(sqlite3.connect(":memory:")) as db:
        initialize(db)
        ingest(db, old, [job, replace(job, id="closed")], earlier, titles)
        db.execute("UPDATE board_state SET active=0,attempted=?", (NOW.isoformat(),))
        assert due_boards(db, [current], NOW) == [current]
        for cycle in range(2):
            now = NOW + timedelta(minutes=cycle)
            ingest(db, current, [job], now, titles)
            meta = export(db, tmp_path, now, 1, [])
            assert meta["jobs_shown"] == 0 and meta["older_shown"] == 1
            (card,) = json.loads((tmp_path / "older.json").read_text())
            assert card["id"] == "workable:robusta:shared"
            assert card["first_seen_at"] == earlier.isoformat()
            assert card["history"]["india_ok"] == 1
            assert db.execute("SELECT is_open FROM jobs WHERE id='closed'").fetchone()[0] == 0
