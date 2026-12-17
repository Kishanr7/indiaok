import sqlite3
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from indiaok.funnel import identity, snapshot
from indiaok.models import Company, Job
from indiaok.store import ingest, initialize
from indiaok.titles import Titles

NOW = datetime(2026, 12, 17, tzinfo=UTC)
TITLES = Titles()
EMPLOYER = Company("Example", "ashby", "example")
FEED = Company("Jobiba.com", "jobiba", "all")
DIRECT = Job(
    "1",
    EMPLOYER.name,
    "C# Developer",
    "India",
    "Build a payroll app.",
    "https://example.org/jobs/1",
    NOW,
    EMPLOYER.ats,
    workplace="remote",
)
COPY = replace(DIRECT, id="2", source=FEED.ats, via=FEED.name, apply_url="https://jobiba.com/2")


def visible(*jobs: Job) -> tuple[int, list[str]]:
    with closing(sqlite3.connect(":memory:")) as db:
        initialize(db)
        for board in (EMPLOYER, FEED):
            ingest(db, board, [job for job in jobs if job.source == board.ats], NOW, TITLES)
        counts, _, rows, _ = snapshot(db, NOW)
        ids = [r["id"] for r in rows if r["eligibility"] in {"india_ok", "region_ok"}]
        assert len(ids) == counts["jobs_shown"]
        return counts["duplicates"], sorted(ids)


@pytest.mark.parametrize(
    ("direct", "copy"),
    [
        (DIRECT, replace(COPY, title="C++ Developer")),
        (DIRECT, replace(COPY, title="C Developer")),
        (DIRECT, replace(COPY, description="Maintain a different app.")),
        (replace(DIRECT, location="Pune"), replace(COPY, location="Mumbai")),
        (DIRECT, replace(COPY, other_locations=("Japan",))),
    ],
)
def test_different_openings_at_one_employer_stay_visible(direct: Job, copy: Job) -> None:
    assert visible(direct, copy) == (0, ["1", "2"])


@pytest.mark.parametrize(
    "direct", [replace(DIRECT, location="Canada"), replace(DIRECT, workplace="hybrid")]
)
def test_ineligible_employer_listing_does_not_hide_an_india_opening(direct: Job) -> None:
    assert visible(direct, COPY) == (0, ["2"])


def test_older_employer_listing_still_wins_for_a_real_copy() -> None:
    text = "Build the payroll app and review changes. " * 40
    direct = replace(DIRECT, description=text, posted_at=NOW - timedelta(days=2))
    copy = replace(COPY, location="Remote, India", description=text[:1100].replace(".", "\n") + "…")
    assert visible(direct, copy) == (1, ["1"])


def test_identical_portal_copies_collapse_without_merging_distinct_offers() -> None:
    same = [replace(COPY, id=str(i), apply_url=f"https://jobiba.com/{i}") for i in range(3, 5)]
    different = replace(COPY, id="5", apply_url="https://jobiba.com/5", salary="INR 900000")
    assert visible(COPY, *same, different) == (2, ["2", "5"])


def test_distinct_requisitions_on_an_employers_own_board_are_preserved() -> None:
    direct = replace(DIRECT, id="2", apply_url="https://example.org/jobs/2")
    assert visible(DIRECT, direct) == (0, ["1", "2"])


@pytest.mark.parametrize(
    ("direct", "expected"),
    [
        (DIRECT, ["1"]),
        (replace(DIRECT, location="Pune"), ["1", "2"]),
        (replace(DIRECT, title="C++ Developer"), ["1", "2"]),
        (replace(DIRECT, description="Build a travel app."), ["1", "2"]),
        (replace(DIRECT, posted_at=NOW - timedelta(days=8)), ["1", "2"]),
        (replace(DIRECT, workplace="hybrid"), ["2"]),
    ],
)
def test_restored_portal_cards_only_match_equivalent_new_direct_jobs(
    direct: Job, expected: list[str]
) -> None:
    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        initialize(db)
        job = replace(
            COPY,
            title="C#-Developer (Remote)",
            company="Example, Inc.",
            location="Remote, India",
            description="Build a payroll APP!",
        )
        ingest(db, FEED, [job], NOW, TITLES)
        digest = identity(db.execute("SELECT * FROM jobs").fetchone())
        assert len(digest) == 32
        saved = {(job.source, FEED.slug, job.id): digest}
        # During a cooldown, only fields from the public card and a digest remain.
        db.execute("UPDATE jobs SET location='', other_locations=NULL, description=NULL")
        later = NOW + timedelta(hours=1)
        ingest(db, EMPLOYER, [direct], later, TITLES)
        assert snapshot(db, later)[0]["duplicates"] == 0
        _, _, rows, _ = snapshot(db, later, saved)
        assert sorted(r["id"] for r in rows if r["eligibility"] == "india_ok") == expected
