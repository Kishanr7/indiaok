"""Manatal public career pages omit dates, so constrain creation time at source."""

import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import quote, urlencode

from ..models import Company, Job
from .common import plain

URL = "https://api.manatal.com/open/v3/career-page/{}/jobs/"


def parse(company: Company, row: dict[str, Any]) -> Job:
    key = row["hash"]
    if not key or not key.isalnum():
        raise ValueError("Invalid Manatal job hash")
    return Job(
        id=str(row["id"]),
        company=company.name,
        title=row["position_name"].strip(),
        location=row.get("location_display") or row.get("country") or "",
        workplace="remote" if row["is_remote"] is True else "onsite",
        description=plain(row["description"] or ""),
        apply_url=f"https://www.careers-page.com/{company.slug}/job/{quote(key, safe='')}",
        posted_at=None,
        source=company.ats,
        employment=(row.get("contract_details") or "").replace("_", " ").capitalize(),
    )


def fetch(company: Company, get: Callable[[str], dict[str, Any]]) -> list[Job]:
    cutoff = (datetime.now(UTC) - timedelta(days=30)).isoformat(timespec="seconds")
    page = 1
    jobs: dict[str, Job] = {}
    while True:
        query = urlencode({"created_at__gte": cutoff, "page_size": 100, "page": page})
        data = get(URL.format(company.slug) + "?" + query)
        rows = data["results"]
        if not isinstance(rows, list):
            raise ValueError("Invalid Manatal feed")
        for row in rows:
            job = parse(company, row)
            if job.id in jobs:
                raise ValueError("Overlapping Manatal pages")
            jobs[job.id] = job
        if len(jobs) == data["count"] and not data["next"]:
            return list(jobs.values())
        if not data["next"] or not rows or len(jobs) >= data["count"]:
            raise ValueError("Incomplete Manatal feed")
        page += 1
        time.sleep(0.5)
