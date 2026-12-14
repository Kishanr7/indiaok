"""Public feeds. Preserve attribution URLs, including country and pay metadata."""

import os
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote_plus, urlsplit

from ..models import Company, Job, timestamp
from .common import plain, salary

HOURS = {"himalayas": 6, "jobicy": 1, "remoteok": 6, "remotive": 6}
URLS = {
    "jobicy": "https://jobicy.com/api/jobs?geo=apac,anywhere&industry=data-science&count=100",
    "remoteok": "https://remoteok.com/api",
    "remotive": "https://remotive.com/api/remote-jobs?category=data",
}
SEARCH = "https://himalayas.app/jobs/api/search?q={}&country=IN&sort=recent&page={}"
TERMS = (
    "data engineer",
    "data scientist",
    "data analyst",
    "machine learning engineer",
    "analytics engineer",
    "BI developer",
    "AI engineer",
)


def seconds(value: int | None) -> datetime | None:
    return datetime.fromtimestamp(value, UTC) if value else None


def himalayas(row: dict[str, Any]) -> dict[str, Any]:
    places = row["locationRestrictions"]
    if not isinstance(places, list) or not all(isinstance(x, str) and x.strip() for x in places):
        raise ValueError("Invalid Himalayas location restrictions")
    offsets = row.get("timezoneRestrictions") or []
    return dict(
        id=row["guid"],
        company=row["companyName"],
        title=row["title"],
        location=places[0] if places else "Worldwide",
        other_locations=tuple(places[1:]),
        description=plain(row["description"]),
        apply_url=row["applicationLink"],
        # pubDate denotes an edit. Fetch rejects stale edits, age starts at first sighting.
        posted_at=None,
        deadline=seconds(row.get("expiryDate")),
        employment=row.get("employmentType") or "",
        salary=salary(
            row.get("minSalary"), row.get("maxSalary"), row.get("currency"), row.get("salaryPeriod")
        ),
        workplace="timezone restricted" if offsets and "5.5" not in map(str, offsets) else "remote",
    )


def jobicy(row: dict[str, Any]) -> dict[str, Any]:
    return dict(
        id=str(row["id"]),
        company=row["companyName"],
        title=row["jobTitle"],
        location=row["jobGeo"],
        description=plain(row["jobDescription"]),
        apply_url=row["url"],
        posted_at=timestamp(row["pubDate"]),
        deadline=timestamp(row.get("expiryDate")),
        employment=", ".join(row["jobType"])
        if isinstance(row.get("jobType"), list)
        else row.get("jobType") or "",
        salary=salary(
            row.get("salaryMin"),
            row.get("salaryMax"),
            row.get("salaryCurrency"),
            row.get("salaryPeriod"),
        ),
    )


def remoteok(row: dict[str, Any]) -> dict[str, Any]:
    return dict(
        id=str(row["id"]),
        company=row["company"],
        title=row["position"],
        location=row.get("location") or "",
        description=plain(row.get("description") or ""),
        apply_url=row["url"],
        posted_at=timestamp(row["date"]),
        salary=salary(row.get("salary_min"), row.get("salary_max"), row.get("salary_currency")),
    )


def remotive(row: dict[str, Any]) -> dict[str, Any]:
    return dict(
        id=str(row["id"]),
        company=row["company_name"],
        title=row["title"],
        location=row["candidate_required_location"],
        description=plain(row["description"]),
        apply_url=row["url"],
        posted_at=timestamp(row["publication_date"]),
        employment=(row.get("job_type") or "").replace("_", " "),
        salary=row.get("salary") or "",
    )


PARSERS = {"himalayas": himalayas, "jobicy": jobicy, "remoteok": remoteok, "remotive": remotive}


def parse(board: Company, data: dict[str, Any] | list[dict[str, Any]]) -> list[Job]:
    ats = board.ats
    if ats == "remoteok":
        if not isinstance(data, list) or not data or "legal" not in data[0]:
            raise ValueError("Missing Remote OK notice")
        rows = data[1:]
    else:
        rows = data["jobs"]
    if not isinstance(rows, list):
        raise ValueError("Invalid job list")
    jobs = []
    for row in rows:
        fields = PARSERS[ats](row)
        fields.setdefault("workplace", "remote")
        host = urlsplit(fields["apply_url"]).hostname
        if host != urlsplit(URLS.get(ats, SEARCH)).hostname:
            raise ValueError("Unexpected application host")
        hq = row.get("companyHQ") or row.get("company_hq") or row.get("companyCountry") or ""
        jobs.append(Job(source=ats, via=board.name, hq=hq, **fields))
    return jobs


def fetch(board: Company, get: Callable[[str], Any]) -> list[Job]:
    jobs: dict[str, Job] = {}
    if board.ats == "himalayas":
        pages = 5 if os.getenv("HIMALAYAS_API_KEY") else 1
        for term in TERMS:
            for page in range(1, pages + 1):
                data = get(SEARCH.format(quote_plus(term), page))
                batch = parse(board, data)
                for job, row in zip(batch, data["jobs"], strict=True):
                    updated = seconds(row.get("pubDate"))
                    if updated and (datetime.now(UTC) - updated).total_seconds() > 30 * 86400:
                        continue
                    jobs[job.id] = job
                if not batch or data.get("offset", 0) + len(batch) >= data.get("totalCount", 0):
                    break
    else:
        base = URLS[board.ats]
        url = base
        seen = set()
        while url not in seen:
            seen.add(url)
            data = get(url)
            for job in parse(board, data):
                jobs[job.id] = job
            if board.ats != "jobicy" or not data.get("hasMore"):
                break
            if not data.get("nextCursor"):
                raise ValueError("Missing Jobicy cursor")
            url = base + "&cursor=" + quote_plus(data["nextCursor"])
        else:
            raise ValueError("Repeated Jobicy cursor")
    return list(jobs.values())
