import json
import sqlite3
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError

import pytest

from indiaok.discovery import DISCOVERED, SAVE, candidates, directory, hit, location_hit
from indiaok.eligibility import classify
from indiaok.models import Company, Job, Source
from indiaok.schedule import bucket, due_boards, maintain
from indiaok.sources import aggregators, fetch, get_json
from indiaok.store import export, ingest, initialize
from indiaok.titles import Titles
from scripts.funnel_report import report

NOW = datetime(2026, 12, 14, tzinfo=UTC)
BOARD = Company("Example", "greenhouse", "example", "Canada")
JOB = Job(
    "1",
    BOARD.name,
    "Data Engineer",
    "India",
    "SQL",
    "https://example.org/job",
    NOW,
    BOARD.ats,
    "remote",
)


@pytest.mark.parametrize(
    ("title", "role"),
    [
        ("Engineer, Analytics", "engineering"),
        ("Analytics Platform Engineer", "engineering"),
        ("Data Ops Engineer", "engineering"),
        ("DataOps Engineer", "engineering"),
        ("dbt Developer", "engineering"),
        ("Databricks Developer", "engineering"),
        ("Snowflake Developer", "engineering"),
        ("Decision Scientist", "science"),
        ("Analytics Scientist", "science"),
        ("Insights Scientist", "science"),
    ],
)
def test_new_titles(title: str, role: str) -> None:
    assert Titles().roles(title) == [role]


@pytest.mark.parametrize(
    "title",
    [
        "Machine Learning Engineer",
        "ML Engineer",
        "MLOps",
        "ML Platform Engineer",
        "AI Engineer",
        "Applied Scientist",
        "LLM Engineer",
    ],
)
def test_ml_requires_context(title: str) -> None:
    titles = Titles()
    assert titles.candidate(title)
    assert titles.roles(title, "Build and evaluate ML models") == ["ml"]
    assert not titles.matches(title, "Write marketing copy")


@pytest.mark.parametrize(
    "title",
    [
        "Sales Data Analyst",
        "Metadata Engineer",
        "Data Entry Analyst",
        "ML Engineer - Technical Recruiter",
    ],
)
def test_veto_beats_description(title: str) -> None:
    assert not Titles().matches(title, "Data engineering and ML models")


def test_reporting_and_sql_evidence() -> None:
    t = Titles()
    assert t.roles("SQL Developer", "Data warehousing") == ["engineering"]
    assert t.roles("SQL Developer", "ETL") == ["engineering"]
    assert not t.matches("SQL Developer", "Maintain databases")
    assert t.roles("Reporting Analyst", "SQL") == ["analyst"]
    assert t.roles("Reporting Analyst", "Power BI") == ["analyst"]
    assert not t.matches("Reporting Analyst", "Track expenses")


@pytest.mark.parametrize(
    "line",
    [
        "This role will be required to work with a few hours overlap of US (Pacific Time) hours during onboarding.",
        "Experience working with US teams.",
        "You will work with our clients in Europe.",
        "You must have experience working with clients in Europe.",
        "Remote, U.S. Hours",
        "US citizenship may be required for some positions.",
        "You must be legally authorized to work in the USA, Canada, or India.",
        "Benefits for US employees include US work authorization support.",
        "Equal employment opportunity information for candidates authorized to work in the US.",
    ],
)
def test_location_beats_incidental_text(line: str) -> None:
    assert classify(replace(JOB, description=line)) == ("india_ok", "India")
    assert classify(replace(JOB, location="Worldwide", description=line))[0] == "region_ok"
    assert (
        classify(replace(JOB, location="Remote", description=line + "\nWe hire in India."))[0]
        == "india_ok"
    )


@pytest.mark.parametrize(
    "line",
    [
        "Candidates must reside in Germany.",
        "US only.",
        "US work authorization is required.",
        "US citizenship is required for this position.",
        "Equal opportunity employer, US work authorization required.",
        "Qualified candidates must be legally authorized to work in the USA or Canada.",
        "Equal opportunity employer. Candidates must be based in Canada.",
        "Benefits for US employees. We cannot hire in India.",
        "You must live in Europe to serve our clients.",
        "This position is hybrid, requiring on-site presence at the client location.",
    ],
)
def test_hard_veto(line: str) -> None:
    assert classify(replace(JOB, location="Worldwide", description=line))[0] == "excluded"


def test_city_must_have_job_specific_evidence() -> None:
    hiring = "Remote work from India (Chennai preferred), 9:00–18:00 CET."
    assert classify(
        replace(JOB, location="Bengaluru, India", workplace="", description=hiring)
    ) == ("india_ok", hiring)
    job = replace(
        JOB,
        source="lever",
        title="Senior Data Specialist",
        location="Chennai, Tamil Nadu, India",
        description="Senior Lead Data Engineer. Experience with remote teams.",
    )
    assert classify(job)[0] == "unclear"
    assert (
        classify(replace(job, workplace="", description="We are a remote-first company."))[0]
        == "unclear"
    )
    assert classify(replace(job, description="You can work remotely from India."))[0] == "india_ok"
    assert classify(replace(job, location="Gurgaon (Remote)"))[0] == "india_ok"


@pytest.mark.parametrize(
    ("ats", "name", "expected"),
    [
        ("himalayas", "Himalayas", "india_ok"),
        ("jobicy", "Jobicy", "region_ok"),
        ("remoteok", "Remote OK", "region_ok"),
        ("remotive", "Remotive", "excluded"),
    ],
)
def test_partner_rows(ats: Source, name: str, expected: str) -> None:
    data = json.loads(Path(f"tests/fixtures/{ats}.json").read_text())
    board = Company(name, ats, "all")
    (job,) = aggregators.parse(board, data)
    assert job.company == "Example" and job.via == name and classify(job)[0] == expected
    assert job.apply_url.startswith(f"https://{ats}.")
    assert Titles().matches(job.title, job.description)
    if ats == "himalayas":
        assert job.apply_url == data["jobs"][0]["applicationLink"] and "USD" in job.salary
        data["jobs"][0]["locationRestrictions"] = []
        assert classify(aggregators.parse(board, data)[0])[0] == "region_ok"
        data["jobs"][0]["timezoneRestrictions"] = [-8]
        assert classify(aggregators.parse(board, data)[0])[0] == "excluded"
    if ats == "jobicy":
        assert "EUR" in job.salary and job.hq == "Germany"
        data["jobs"][0]["url"] = "https://example.com/"
        with pytest.raises(ValueError):
            aggregators.parse(board, data)
    if ats == "remoteok":
        assert job.id == "21" and job.description == "SQL & Tableau"


def test_remote_ok_mixed_case_links_keep_attribution_and_original_url() -> None:
    board = Company("Remote OK", "remoteok", "all")
    data = json.loads(Path("tests/fixtures/remoteok.json").read_text())
    url = "https://remoteOK.com/remote-jobs/Example-21?ref=RemoteOK"
    data[1]["url"] = url
    get = MagicMock(return_value=data)
    (job,) = aggregators.fetch(board, get)
    get.assert_called_once_with("https://remoteok.com/api")
    assert job.apply_url == url and job.via == board.name
    assert aggregators.HOURS[board.ats] == 6


@pytest.mark.parametrize(
    "url",
    [
        "http://remoteOK.com/job",
        "https://remoteOK.com.example.org/job",
        "https://example.org@remoteOK.com/job",
        "https://remoteOK.com@example.org/job",
        "https://remoteOK.com:8443/job",
        "https://remoteO\N{KELVIN SIGN}.com/job",
    ],
)
def test_remote_ok_rejects_other_authorities(url: str) -> None:
    board = Company("Remote OK", "remoteok", "all")
    data = json.loads(Path("tests/fixtures/remoteok.json").read_text())
    data[1]["url"] = url
    with pytest.raises(ValueError):
        aggregators.parse(board, data)


def test_key_limited_to_himalayas_and_remotive_no_retries(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HIMALAYAS_API_KEY", "test-only")
    with patch("indiaok.sources.urlopen") as request:
        request.return_value.__enter__.return_value.read.return_value = b"{}"
        get_json("https://himalayas.app/jobs/api/search")
        assert request.call_args.args[0].unredirected_hdrs["Authorization"] == "Bearer test-only"
        request.side_effect = HTTPError("url", 503, "Offline", {}, None)
        with pytest.raises(HTTPError):
            get_json("https://remotive.com/api/remote-jobs")
        assert (
            request.call_count == 2
            and "Authorization" not in request.call_args.args[0].unredirected_hdrs
        )


@pytest.mark.parametrize("ats", list(aggregators.HOURS))
def test_intervals_and_retention(ats: Source, tmp_path: Path) -> None:
    board = Company("Feed", ats, "all")
    with closing(sqlite3.connect(":memory:")) as db:
        initialize(db)
        assert due_boards(db, [board], NOW) == [board]
        end = NOW + timedelta(hours=aggregators.HOURS[ats])
        assert not due_boards(db, [board], end - timedelta(seconds=1))
        ingest(db, board, [replace(JOB, source=ats, via="Feed")], NOW, Titles())
        assert export(db, tmp_path, end, 0, [])["jobs_shown"] == 1
        card = json.loads((tmp_path / "jobs.json").read_text())[0]
        assert (card["via"], card["company"]) == ("Feed", JOB.company)
        assert due_boards(db, [board], end) == [board]
        ingest(db, board, [], end, Titles())
        assert export(db, tmp_path, end, 1, [])["jobs_shown"] == 0


def test_discovery_inbox_and_rotation(tmp_path: Path) -> None:
    path = tmp_path / "inbox.sqlite3"
    with closing(sqlite3.connect(path)) as inbox, closing(sqlite3.connect(":memory:")) as db:
        initialize(db)
        inbox.execute(DISCOVERED)
        inbox.execute(SAVE, (BOARD.ats, BOARD.slug, BOARD.name, NOW.date().isoformat()))
        inbox.commit()
        selected = [due_boards(db, [], NOW + timedelta(minutes=i * 30), path) for i in range(8)]
        assert sum(map(len, selected)) == 1
        candidate = candidates(db, NOW.date())[0]
        assert bucket(candidate) == bucket(BOARD)
        ingest(db, candidate, [JOB], NOW, Titles())
        assert due_boards(db, [], NOW + timedelta(hours=1), path) == [candidate]
        assert due_boards(db, [], NOW + timedelta(days=90), path) == []
        assert not candidates(db, (NOW + timedelta(days=90)).date())


def test_directory_ignores_untrusted_urls_and_non_employers() -> None:
    data = b"ats,slug,company_name,api_url\nlever,other,Other,https://untrusted/\nlever,jobgether,Jobgether,\nlever,../test,Test,\ngreenhouse,example,Example,\n"
    assert list(directory([BOARD], data)) == [Company("Other", "lever", "other")]
    assert location_hit("APAC - Remote") and not location_hit("Chennai")
    assert not location_hit("Remote EU") and not location_hit("India", False)
    fixtures = json.loads(Path("tests/fixtures/discovery.json").read_text())
    for name, rows in fixtures.items():
        with patch("indiaok.discovery.get_json", return_value=rows) as get:
            assert hit(Company("Test", name, "other")) == (name != "greenhouse")
            assert "content=true" not in get.call_args.args[0]


@pytest.mark.parametrize("details", ["hybrid", "remote-location"])
def test_breezy_discovery_handles_string_locations(details: str) -> None:
    place = {"name": "India", "is_remote": True, "remote_details": details}
    with patch("indiaok.discovery.get_json", return_value=[{"location": place}]):
        assert hit(Company("Example", "breezy", "example")) == (details == "remote-location")


def test_greenhouse_fetches_all_descriptions_in_one_request() -> None:
    row = json.loads(Path("tests/fixtures/greenhouse.json").read_text())["jobs"][0]
    editor = dict(row, title="Editor", id=2, content="<p>Edit articles.</p>", first_published=None)
    get = MagicMock(return_value={"jobs": [editor, row]})
    with patch("indiaok.sources.get_json", get):
        editor_job, engineer = fetch(BOARD)
    assert editor_job.description == "Edit articles." and editor_job.posted_at is None
    assert "SQL" in engineer.description
    get.assert_called_once_with("https://boards-api.greenhouse.io/v1/boards/example/jobs?content=true")


def test_dedupe_retention_age_history_and_report(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    board = Company("Jobicy", "jobicy", "all")
    with closing(sqlite3.connect(":memory:")) as db:
        initialize(db)
        ingest(
            db,
            BOARD,
            [
                replace(JOB, posted_at=NOW - timedelta(days=7)),
                replace(JOB, id="us", location="USA only"),
            ],
            NOW,
            Titles(),
        )
        copy = replace(
            JOB, source=board.ats, company="Example, Inc.", via=board.name, title="DATA-ENGINEER"
        )
        ingest(db, board, [copy, replace(copy, id="unrelated", company="Other")], NOW, Titles())
        meta = export(db, tmp_path, NOW + timedelta(hours=1), 0, [])
        assert meta["duplicates"] == 1 and meta["jobs_shown"] == 2
        assert meta["sources"]["jobicy"]["jobs_shown"] == 1
        jobs = json.loads((tmp_path / "jobs.json").read_text())
        assert jobs[0]["history"]["india_ok"] == 0 and jobs[1]["hq"] == "Canada"
        report(db)
        text = capsys.readouterr().out
        assert "jobs_shown=2" in text and "USA only" in text
        assert export(db, tmp_path, NOW + timedelta(days=31), 0, [])["jobs_shown"] == 0
        assert len(json.loads((tmp_path / "older.json").read_text())) == 2
        export(db, tmp_path, NOW + timedelta(days=61), 0, [])
        assert json.loads((tmp_path / "older.json").read_text()) == []
        ingest(db, BOARD, [], NOW + timedelta(hours=2), Titles())
        maintain(db, NOW + timedelta(days=46))
        assert not db.execute("SELECT description FROM jobs WHERE slug='example'").fetchone()[0]
        assert db.execute("SELECT description FROM jobs WHERE slug='all'").fetchone()[0] == "SQL"
