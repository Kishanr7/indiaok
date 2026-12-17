import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from indiaok.eligibility import classify
from indiaok.models import Company
from indiaok.sources import rippling, smartrecruiters


def test_rippling_checks_details_once_for_non_data_roles() -> None:
    data = json.loads(Path("tests/fixtures/rippling.json").read_text())
    board = Company("Example", "rippling", "example")
    detail = dict(data["detail"], name="Recruiter", description={"role": "US only."})
    rows = [dict(row, name="Recruiter", url=detail["url"]) for row in data["board"]]
    get = MagicMock(side_effect=[rows, detail])
    with patch("indiaok.sources.rippling.time.sleep"):
        (job,) = rippling.fetch(board, get)
    assert get.call_count == 2 and job.posted_at
    assert job.title == "Recruiter" and classify(job)[0] == "excluded"


def test_smartrecruiters_checks_non_data_visibility_and_details() -> None:
    detail = json.loads(Path("tests/fixtures/smartrecruiters.json").read_text())
    board = Company("Example", "smartrecruiters", "example")
    detail["name"] = "Account Executive"
    detail["jobAd"]["sections"]["jobDescription"]["text"] = "Manage sales."
    summary = dict(id=detail["id"], name=detail["name"], location=detail["location"])
    page = {"content": [summary, dict(summary, id="102")], "totalFound": 2}
    get = MagicMock(side_effect=[page, detail, dict(detail, id="102", visibility="PRIVATE")])
    with patch("indiaok.sources.smartrecruiters.time.sleep"):
        (job,) = smartrecruiters.fetch(board, get)
        with pytest.raises(ValueError, match="Mismatched"):
            smartrecruiters.fetch(board, MagicMock(side_effect=[page, dict(detail, id="103")]))
    assert job.description == "Manage sales." and job.posted_at
    assert job.title == "Account Executive" and classify(job)[0] == "india_ok"
