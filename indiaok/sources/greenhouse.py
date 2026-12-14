from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from html import unescape
from typing import Any
from urllib.error import HTTPError
from urllib.parse import quote

from ..models import Company, Job, timestamp
from ..titles import Titles
from .common import plain

URL = "https://boards-api.greenhouse.io/v1/boards/{}/jobs?content=true"


def fetch(company: Company, get: Callable[[str], Any], titles: Titles) -> list[Job]:
    url = URL.split("?")[0].format(company.slug)
    jobs = parse(company, get(url))
    cutoff = datetime.now(UTC) - timedelta(days=60)
    result = []
    for job in jobs:
        if titles.candidate(job.title) and (not job.posted_at or job.posted_at >= cutoff):
            try:
                detail = get(f"{url}/{quote(job.id, safe='')}")
            except HTTPError as exc:
                if exc.code == 404:
                    continue
                raise
            if str(detail["id"]) != job.id:
                raise ValueError("Mismatched Greenhouse ID")
            job = parse(company, {"jobs": [detail]})[0]
        result.append(job)
    return result


def parse(company: Company, data: dict[str, Any]) -> list[Job]:
    rows = data["jobs"]
    if not isinstance(rows, list) or data.get("meta", {}).get("total", len(rows)) != len(rows):
        raise ValueError("Incomplete Greenhouse feed")
    return [
        Job(
            id=str(row["id"]),
            company=company.name,
            title=row["title"].strip(),
            location=(row.get("location") or {}).get("name") or "",
            description=plain(unescape(row.get("content") or "")),
            apply_url=row["absolute_url"],
            posted_at=timestamp(row.get("first_published")),
            source="greenhouse",
            deadline=timestamp(row.get("application_deadline")),
        )
        for row in rows
    ]
