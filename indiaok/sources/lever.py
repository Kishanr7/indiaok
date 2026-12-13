from typing import Any

from ..models import Company, Job, timestamp
from .common import plain, salary

URL = "https://api.lever.co/v0/postings/{}?mode=json"
EU_URL = "https://api.eu.lever.co/v0/postings/{}?mode=json"


def parse(company: Company, data: list[dict[str, Any]]) -> list[Job]:
    if not isinstance(data, list):
        raise ValueError("Invalid Lever feed")
    jobs = []
    for row in data:
        categories = row.get("categories") or {}
        location = categories.get("location") or ""
        parts = [row.get("descriptionPlain") or plain(row.get("description") or "")]
        for item in row.get("lists") or []:
            parts.extend([item.get("text") or "", plain(item.get("content") or "")])
        parts.append(row.get("additionalPlain") or plain(row.get("additional") or ""))
        pay = row.get("salaryRange") or {}
        jobs.append(
            Job(
                id=str(row["id"]),
                company=company.name,
                title=row["text"].strip(),
                location=location,
                other_locations=tuple(
                    loc for loc in categories.get("allLocations") or [] if loc and loc != location
                ),
                description="\n".join(filter(None, parts)),
                apply_url=row.get("applyUrl") or row["hostedUrl"],
                posted_at=timestamp(row.get("createdAt")),
                source=company.ats,
                workplace=(row.get("workplaceType") or "").lower(),
                employment=categories.get("commitment") or "",
                salary=salary(
                    pay.get("min"), pay.get("max"), pay.get("currency"), pay.get("interval")
                )
                or row.get("salaryDescriptionPlain")
                or "",
            )
        )
    return jobs
