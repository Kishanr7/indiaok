import time
from collections.abc import Callable
from typing import Any
from urllib.parse import quote

from ..models import Company, Job, timestamp
from ..titles import Titles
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
    ids: dict[str, dict[str, Any]] = {}
    while True:
        page = get(url + QUERY + f"&offset={len(ids)}")
        before = len(ids)
        ids.update({str(row["id"]): row for row in page["content"]})
        if len(ids) == page["totalFound"]:
            break
        if len(ids) <= before or len(ids) > page["totalFound"]:
            raise ValueError("Incomplete SmartRecruiters feed")
        time.sleep(0.4)
    jobs = []
    titles = Titles()
    for job_id, summary in ids.items():
        if summary.get("name") and not titles.candidate(summary["name"]):
            loc = summary["location"]
            jobs.append(
                Job(
                    job_id,
                    company.name,
                    summary["name"],
                    loc.get("fullLocation") or "",
                    "",
                    f"https://jobs.smartrecruiters.com/{company.slug}/{quote(job_id, safe='')}",
                    timestamp(summary.get("releasedDate")),
                    company.ats,
                    workplace="remote" if loc.get("remote") and not loc.get("hybrid") else "onsite",
                )
            )
            continue
        time.sleep(0.4)
        row = get(f"{url}/{quote(job_id, safe='')}")
        if row.get("active") is not False and row.get("visibility", "PUBLIC") == "PUBLIC":
            jobs.append(parse(company, row))
    return jobs
