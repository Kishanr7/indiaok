from typing import Any

from ..models import Company, Job, timestamp
from .common import plain

URL = "https://api.ashbyhq.com/posting-api/job-board/{}?includeCompensation=true"


def parse(company: Company, data: dict[str, Any]) -> list[Job]:
    if not isinstance(data["jobs"], list):
        raise ValueError("Invalid Ashby feed")
    jobs = []
    for row in data["jobs"]:
        if row.get("isListed") is False:
            continue
        workplace = row.get("workplaceType")
        if not workplace and row.get("isRemote") is not None:
            workplace = "remote" if row["isRemote"] else "onsite"
        jobs.append(
            Job(
                id=str(row["id"]),
                company=company.name,
                title=row["title"].strip(),
                location=row.get("location") or "",
                other_locations=tuple(
                    loc["location"]
                    for loc in row.get("secondaryLocations") or []
                    if loc.get("location")
                ),
                description=row.get("descriptionPlain") or plain(row.get("descriptionHtml") or ""),
                apply_url=row.get("applyUrl") or row["jobUrl"],
                posted_at=timestamp(row.get("publishedAt")),
                source="ashby",
                workplace=(workplace or "").lower(),
                employment=row.get("employmentType") or "",
                salary=(row.get("compensation") or {}).get("compensationTierSummary") or "",
            )
        )
    return jobs
