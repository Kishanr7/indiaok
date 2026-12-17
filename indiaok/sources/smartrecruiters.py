import time
from collections.abc import Callable
from typing import Any
from urllib.parse import quote

from ..models import Company, Job, timestamp
from .common import plain

URL = "https://api.smartrecruiters.com/v1/companies/{}/postings"
QUERY = "?country=in&locationType=REMOTE&destination=PUBLIC&limit=100"


def parse(company: Company, row: dict[str, Any]) -> Job:
    location = row["location"]
    sections = row["jobAd"]["sections"]
    return Job(
        id=str(row["id"]),
        company=company.name,
        title=row["name"].strip(),
        location=location["fullLocation"],
        description="\n".join(plain(s.get("text") or "") for s in sections.values() if s),
        apply_url=row["postingUrl"],
        posted_at=timestamp(row["releasedDate"]),
        source="smartrecruiters",
        employment=(row.get("typeOfEmployment") or {}).get("label") or "",
        workplace="remote" if location.get("remote") and not location.get("hybrid") else "onsite",
    )


def fetch(company: Company, get: Callable[[str], dict[str, Any]]) -> list[Job]:
    url = URL.format(company.slug)
    ids: dict[str, None] = {}
    while True:
        page = get(url + QUERY + f"&offset={len(ids)}")
        before = len(ids)
        ids.update(dict.fromkeys(str(row["id"]) for row in page["content"]))
        if len(ids) == page["totalFound"]:
            break
        if len(ids) <= before or len(ids) > page["totalFound"]:
            raise ValueError("Incomplete SmartRecruiters feed")
        time.sleep(0.4)
    jobs = []
    for job_id in ids:
        time.sleep(0.4)
        row = get(f"{url}/{quote(job_id, safe='')}")
        if str(row["id"]) != job_id:
            raise ValueError("Mismatched SmartRecruiters job ID")
        if row.get("active") is not False and row.get("visibility", "PUBLIC") == "PUBLIC":
            jobs.append(parse(company, row))
    return jobs
