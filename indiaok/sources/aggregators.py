"""Public feeds. Preserve attribution URLs, including country and pay metadata."""

import os
import re
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote_plus, urlsplit

from ..models import Company, Job, timestamp
from .common import plain, salary

HOURS = {
    "himalayas": 6,
    "jobicy": 1,
    "jobiba": 1,
    "remotefirstjobs": 1,
    "remoteok": 6,
    "remotive": 6,
}
JOBIBA_FEED = "https://jobiba.com/feeds/search/country-in/mode-remote/days-30/feed"
MAX_CURSOR_PAGES = 25
MAX_CURSOR_LENGTH = 1024
URLS = {
    "jobicy": "https://jobicy.com/api/jobs?geo=apac,anywhere&count=100",
    "jobiba": JOBIBA_FEED + ".json",
    "remotefirstjobs": "https://remotefirstjobs.com/api/search-jobs",
    "remoteok": "https://remoteok.com/api",
    "remotive": "https://remotive.com/api/remote-jobs",
}
SEARCH = "https://himalayas.app/jobs/api/search?country=IN&sort=recent&page={}"
HOSTS = {urlsplit(url).hostname for url in (*URLS.values(), SEARCH)}
# Keep deeper coverage of the original professions alongside the unfiltered pages.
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


def jobiba(row: dict[str, Any]) -> dict[str, Any]:
    if row["apply_url"] != row["url"]:
        raise ValueError("Unexpected Jobiba application destination")
    return dict(
        id=str(row["id"]),
        company=row["company"],
        title=row["title"],
        location=row.get("location") or "",
        description=plain(row["description"]),
        apply_url=row["apply_url"],
        posted_at=timestamp(row.get("date_posted")),
        deadline=timestamp(row.get("expiry_date")),
        employment=(row.get("employment_type") or "").replace("_", " ").lower(),
        salary=salary(
            row.get("salary_min"),
            row.get("salary_max"),
            row.get("salary_currency") or "",
            (row.get("salary_period") or "").lower(),
        ),
    )


def remotefirstjobs(row: dict[str, Any]) -> dict[str, Any]:
    places = row["locations"]
    if not isinstance(places, list) or not all(isinstance(s, str) for s in places):
        raise ValueError("Invalid Remote First Jobs locations")
    # Empty strings occur in the feed. Missing geography never implies worldwide.
    places = [s for s in places if s.strip()]
    return dict(
        id=str(row["id"]),
        company=row["company_name"],
        title=row["title"],
        location=places[0] if places else "",
        other_locations=tuple(places[1:]),
        description=plain(row["description"]),
        apply_url=row["url"],
        posted_at=timestamp(row["published_at"]),
    )


PARSERS = {
    "himalayas": himalayas,
    "jobicy": jobicy,
    "jobiba": jobiba,
    "remotefirstjobs": remotefirstjobs,
    "remoteok": remoteok,
    "remotive": remotive,
}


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
    expected_host = urlsplit(URLS.get(ats, SEARCH)).netloc.lower()
    jobs = []
    for row in rows:
        if ats == "jobiba" and row.get("remote_type") != "REMOTE":
            continue
        fields = PARSERS[ats](row)
        fields.setdefault("workplace", "remote")
        destination = urlsplit(fields["apply_url"])
        # Remote OK uses remoteOK.com. Compare the whole ASCII authority so
        # credentials, ports and lookalike domains still fail. Keep the original URL.
        if (
            destination.scheme != "https"
            or not destination.netloc.isascii()
            or destination.netloc.lower() != expected_host
        ):
            raise ValueError("Unexpected application host")
        hq = row.get("companyHQ") or row.get("company_hq") or row.get("companyCountry") or ""
        jobs.append(Job(source=ats, via=board.name, hq=hq, **fields))
    return jobs


def fetch(board: Company, get: Callable[[str], Any]) -> list[Job]:
    jobs: dict[str, Job] = {}
    if board.ats == "himalayas":
        pages = 5 if os.getenv("HIMALAYAS_API_KEY") else 1
        for term in ("", *TERMS):
            depth = pages if term else pages * 7
            for page in range(1, depth + 1):
                query = "&q=" + quote_plus(term) if term else ""
                data = get(SEARCH.format(page) + query)
                batch = parse(board, data)
                for job, row in zip(batch, data["jobs"], strict=True):
                    updated = seconds(row.get("pubDate"))
                    if updated and (datetime.now(UTC) - updated).total_seconds() > 30 * 86400:
                        continue
                    jobs[job.id] = job
                if not batch or data.get("offset", 0) + len(batch) >= data.get("totalCount", 0):
                    break
    elif board.ats == "remotefirstjobs":
        # Full-text search only narrows the window. It does not establish eligibility.
        for query in ("India", "worldwide"):
            for page in range(5):
                data = get(f"{URLS[board.ats]}?query={query}&page={page}")
                batch = parse(board, data)
                if data["page"] != page or data["jobs_count"] != len(batch):
                    raise ValueError("Incomplete Remote First Jobs page")
                jobs.update((job.id, job) for job in batch)
                if len(batch) < 100:
                    break
    else:
        base = URLS[board.ats]
        url = base
        seen = set()
        while url not in seen:
            if len(seen) >= MAX_CURSOR_PAGES:
                raise ValueError(f"Incomplete {board.name} feed: page limit reached")
            seen.add(url)
            data = get(url)
            for job in parse(board, data):
                jobs[job.id] = job
            if board.ats == "jobiba":
                if data["count"] != len(data["jobs"]):
                    raise ValueError("Incomplete Jobiba page")
                url = data["next_url"]
                if url is None:
                    break
                if (
                    not isinstance(url, str)
                    or len(url) > MAX_CURSOR_LENGTH
                    or not re.fullmatch(
                        re.escape(JOBIBA_FEED) + r"/after-[0-9]+-[a-f0-9]+\.json", url
                    )
                ):
                    raise ValueError("Unexpected Jobiba cursor")
                continue
            if board.ats != "jobicy":
                break
            more = data.get("hasMore")
            cursor = data.get("nextCursor")
            if not isinstance(more, bool) or (not more and cursor not in (None, "")):
                raise ValueError("Inconsistent Jobicy pagination")
            if not more:
                break
            if not isinstance(cursor, str) or not cursor.strip() or len(cursor) > MAX_CURSOR_LENGTH:
                raise ValueError("Missing or invalid Jobicy cursor")
            encoded = quote_plus(cursor)
            if len(encoded) > MAX_CURSOR_LENGTH:
                raise ValueError("Oversized Jobicy cursor")
            url = base + "&cursor=" + encoded
        else:
            raise ValueError(f"Repeated {board.name} cursor")
    return list(jobs.values())
