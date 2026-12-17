from datetime import UTC, datetime
from unittest.mock import MagicMock, patch

import pytest

from indiaok.eligibility import classify
from indiaok.models import Company
from indiaok.sources import aggregators, fetch

JOBIBA = Company("Jobiba.com", "jobiba", "all")
RFJ = Company("Remote First Jobs", "remotefirstjobs", "all")
CURSOR = aggregators.JOBIBA_FEED + "/after-20261201123456-f00d.json"
LISTING = {
    "id": "123",
    "company": "Example",
    "title": "Account Manager",
    "description": "<p>Manage accounts.</p>",
    "url": "https://jobiba.com/jobs/example",
    "apply_url": "https://jobiba.com/jobs/example",
    "location": "India",
    "remote_type": "REMOTE",
    "date_posted": "2026-12-12T00:00:00Z",
    "expiry_date": "2026-12-30T00:00:00Z",
}
REMOTE = {
    "id": "456",
    "company_name": "Example",
    "title": "Designer",
    "description": "<p>Design interfaces.</p>",
    "url": "https://remotefirstjobs.com/companies/example/jobs/456",
    "locations": ["United States", "", "India"],
    "published_at": "2026-12-12T00:00:00Z",
}


def test_jobiba_complete_chain_and_original_link() -> None:
    page = dict(jobs=[LISTING, dict(LISTING, id="124", remote_type="HYBRID")], count=2)
    get = MagicMock(side_effect=[dict(page, next_url=CURSOR), dict(page, next_url=None)])
    (job,) = aggregators.fetch(JOBIBA, get)
    assert [call.args[0] for call in get.call_args_list] == [aggregators.URLS["jobiba"], CURSOR]
    assert job.apply_url == LISTING["apply_url"] and job.via == "Jobiba.com"
    assert job.posted_at == datetime(2026, 12, 12, tzinfo=UTC)
    assert job.deadline == datetime(2026, 12, 30, tzinfo=UTC)
    assert classify(job) == ("india_ok", "India")


@pytest.mark.parametrize("cursor", [CURSOR, "https://example.com/jobs", CURSOR + "?other=1"])
def test_jobiba_fails_closed_on_invalid_or_cyclic_page(cursor: str) -> None:
    get = MagicMock(return_value=dict(jobs=[LISTING], count=1, next_url=cursor))
    with pytest.raises(ValueError, match="cursor"):
        aggregators.fetch(JOBIBA, get)
    assert get.call_count == (2 if cursor == CURSOR else 1)


def test_no_partial_feeds_or_external_destinations() -> None:
    with pytest.raises(ValueError, match="Incomplete"):
        aggregators.fetch(JOBIBA, lambda _: dict(jobs=[], count=5, next_url=None))
    with pytest.raises(ValueError, match="destination"):
        aggregators.parse(JOBIBA, dict(jobs=[dict(LISTING, apply_url="https://example.com")]))
    with pytest.raises(ValueError, match="host"):
        aggregators.parse(RFJ, dict(jobs=[dict(REMOTE, url="https://example.com")]))
    with pytest.raises(ValueError, match="Incomplete"):
        aggregators.fetch(RFJ, lambda _: dict(jobs=[], jobs_count=0, page=1))


def test_remote_first_jobs_free_plan_and_deduplication() -> None:
    batch = [dict(REMOTE, id=str(i)) for i in range(100)]
    pages = [dict(jobs=batch, jobs_count=100, page=i) for i in range(5)]
    get = MagicMock(side_effect=[*pages, dict(jobs=[batch[0]], jobs_count=1, page=0)])
    jobs = aggregators.fetch(RFJ, get)
    assert len(jobs) == 100 and get.call_count == 6
    assert get.call_args_list[4].args[0].endswith("?query=India&page=4")
    assert get.call_args.args[0].endswith("?query=worldwide&page=0")
    assert jobs[0].via == RFJ.name and jobs[0].apply_url == REMOTE["url"]
    assert classify(jobs[0]) == ("india_ok", "India")


def test_search_terms_do_not_imply_eligibility() -> None:
    rows = [dict(REMOTE, locations=locations) for locations in ([], [""], ["Germany", ""])]
    assert [classify(j)[0] for j in aggregators.parse(RFJ, dict(jobs=rows))] == [
        "unclear",
        "unclear",
        "excluded",
    ]


def test_workable_checks_full_description_even_without_a_data_title() -> None:
    row = dict(
        title="Recruiter",
        shortcode="abc",
        telecommuting=True,
        country="India",
        description="<p>US only.</p>",
        url="https://apply.workable.com/j/abc/",
        published_on="2026-12-10T00:00:00Z",
    )
    with patch("indiaok.sources.get_json", return_value={"jobs": [row]}) as get:
        (job,) = fetch(Company("Example", "workable", "example-team"))
    get.assert_called_once_with(
        "https://apply.workable.com/api/v1/widget/accounts/example-team?details=true"
    )
    assert job.description == "US only." and job.apply_url == row["url"]
    assert classify(job)[0] == "excluded"
