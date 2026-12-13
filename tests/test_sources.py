import json
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError

import pytest

from indiaok.eligibility import classify
from indiaok.models import Company
from indiaok.sources import ashby, get_json, greenhouse, lever, smartrecruiters, workable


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
