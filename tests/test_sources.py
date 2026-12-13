import json
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError

import pytest
from defusedxml.ElementTree import fromstring, parse

from indiaok.eligibility import classify
from indiaok.models import Company
from indiaok.sources import (
    ashby,
    fetch,
    get_json,
    greenhouse,
    jazzhr,
    lever,
    personio,
    pinpoint,
    recruitee,
    smartrecruiters,
    teamtailor,
    workable,
)

FIXTURES = Path(__file__).parent / "fixtures"


def test_jazzhr_open_only_without_inventing_a_publication_date() -> None:
    company = Company("Example", "jazzhr", "example")
    root = parse(FIXTURES / "jazzhr.xml").getroot()
    with patch("indiaok.sources.get_xml", return_value=root) as request:
        (job,) = fetch(company)
    request.assert_called_once_with("https://app.jazz.co/feeds/export/jobs/example")
    assert job.posted_at is None
    assert job.employment == "Full Time"
    assert job.apply_url == "https://example.applytojob.com/apply/123"
    assert classify(job) == ("india_ok", "India")
    with pytest.raises(ValueError, match="Invalid JazzHR"):
        jazzhr.parse(company, fromstring("<jobs><error/></jobs>"))


def test_teamtailor_multiple_locations_and_pagination() -> None:
    company = Company("Example", "teamtailor", "example")
    root = parse(FIXTURES / "teamtailor.xml").getroot()
    empty = fromstring("<rss><channel/></rss>")
    with (
        patch.object(teamtailor, "PAGE_SIZE", 1),
        patch("indiaok.sources.teamtailor.time.sleep"),
        patch("indiaok.sources.get_xml", side_effect=[root, empty]) as request,
    ):
        (job,) = fetch(company)
        assert request.call_args.args[0].endswith("per_page=1&offset=1")
        with pytest.raises(ValueError, match="Overlapping"):
            teamtailor.fetch(company, lambda _: root)
    assert job.other_locations == ("India",)
    assert classify(job) == ("india_ok", "India")
    assert job.posted_at and job.posted_at.isoformat() == "2026-11-24T14:29:31+00:00"
    for kind in ["temporary", "hybrid", "onsite", "none"]:
        root.find("channel/item/remoteStatus").text = kind
        assert classify(teamtailor.parse(company, root)[0])[0] == "excluded"
    with pytest.raises(ValueError, match="Invalid Teamtailor"):
        teamtailor.parse(company, fromstring("<rss/>"))


def test_lever_eu() -> None:
    with patch("indiaok.sources.get_json", return_value=sample("lever")) as request:
        (job,) = fetch(Company("Example", "lever_eu", "example"))
    request.assert_called_once_with("https://api.eu.lever.co/v0/postings/example?mode=json")
    assert job.source == "lever_eu"


def test_recruitee() -> None:
    (job,) = recruitee.parse(
        Company("Example", "recruitee", "example"), parse(FIXTURES / "recruitee.xml").getroot()
    )
    assert job.description == "Build SQL reports."
    assert classify(job) == ("india_ok", "India")
    assert job.posted_at and job.posted_at.hour == 14


def test_personio() -> None:
    (job,) = personio.parse(
        Company("Example", "personio", "example"), parse(FIXTURES / "personio.xml").getroot()
    )
    assert job.description == "Work in Python."
    assert classify(job) == ("india_ok", "India Remote")
    assert job.posted_at and job.posted_at.hour == 16


def test_pinpoint_date_from_rss() -> None:
    company = Company("Example", "pinpoint", "example")
    data = sample("pinpoint")
    (job,) = pinpoint.parse(company, data, parse(FIXTURES / "pinpoint.xml").getroot())
    assert job.posted_at and job.posted_at.date().isoformat() == "2026-11-10"
    assert classify(job) == ("india_ok", "India")
    with pytest.raises(ValueError, match="Missing Pinpoint RSS date"):
        pinpoint.parse(company, data, fromstring("<rss><channel/></rss>"))


@pytest.mark.parametrize("adapter", [recruitee, personio])
def test_xml_error_is_not_an_empty_feed(adapter: object) -> None:
    with pytest.raises(ValueError):
        adapter.parse(Company("Example", "personio", "example"), fromstring("<error/>"))


def sample(name: str) -> dict:
    return json.loads(
        (Path(__file__).parent / "fixtures" / f"{name}.json").read_text(encoding="utf-8")
    )


def test_greenhouse() -> None:
    board = Company("Example", "greenhouse", "example")
    data = sample(board.ats)
    (job,) = greenhouse.parse(board, data)
    assert (job.id, job.description, job.source) == (
        "123",
        "Build SQL pipelines & models.\nApply today.",
        "greenhouse",
    )
    assert job.posted_at and job.posted_at.isoformat() == "2026-11-03T13:00:00+00:00"
    data["jobs"][0].pop("first_published")
    assert (
        greenhouse.parse(board, data)[0].posted_at is None
    )  # Never use updated_at as publication.
    data["meta"]["total"] = 2
    with pytest.raises(ValueError):
        greenhouse.parse(board, data)


def test_lever() -> None:
    board = Company("Example", "lever", "example")
    (job,) = lever.parse(board, sample(board.ats))
    assert job.posted_at and job.posted_at.year == 2026
    assert job.apply_url.endswith("/a1/apply") and job.employment == "Full-time"
    assert "Experience in Python\nCandidates" in job.description
    assert classify(job) == ("india_ok", "India")


def test_ashby() -> None:
    board = Company("Example", "ashby", "example")
    (job,) = ashby.parse(board, sample(board.ats))
    assert job.id == "xyz" and job.salary == "₹20L – ₹30L" and job.workplace == "remote"
    assert classify(job) == ("india_ok", "Remote - India")


def test_workable_groups_locations() -> None:
    board = Company("Example", "workable", "example")
    (job,) = workable.parse(board, sample(board.ats))
    assert job.description == "SQL required." and job.location == "Canada"
    assert classify(job) == ("india_ok", "India")


def test_smartrecruiters_public_only() -> None:
    board = Company("Example", "smartrecruiters", "example")
    data = sample(board.ats)
    get = MagicMock(side_effect=[{"content": [{"id": "101"}], "totalFound": 1}, data])
    with patch("indiaok.sources.time.sleep"):
        (job,) = smartrecruiters.fetch(board, get)
    assert "destination=PUBLIC" in get.call_args_list[0].args[0]
    assert job.description == "Build data pipelines."
    assert classify(job) == ("india_ok", "Pune, MH, India")


def test_retry_and_timeout() -> None:
    with patch("indiaok.sources.time.sleep") as sleep, patch("indiaok.sources.urlopen") as request:
        request.side_effect = [
            TimeoutError(),
            TimeoutError(),
            HTTPError("url", 404, "Gone", {}, None),
        ]
        with pytest.raises(HTTPError):
            get_json("https://example.org")
        assert [c.args[0] for c in sleep.call_args_list] == [1, 2]
        assert request.call_args.kwargs["timeout"] == 20
