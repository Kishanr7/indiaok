from collections import defaultdict
from typing import Any

from ..models import Company, Job, timestamp
from .common import plain

URL = "https://apply.workable.com/api/v1/widget/accounts/{}?details=true"


def parse(company: Company, data: dict[str, Any]) -> list[Job]:
    if not isinstance(data["jobs"], list):
        raise ValueError("Invalid Workable feed")
    # A single application often appears once per country. Preserve the actual labels.
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in data["jobs"]:
        groups[row["shortcode"]].append(row)
    jobs = []
    for code, rows in groups.items():
        remote = [row for row in rows if row.get("telecommuting") is True]
        row = (remote or rows)[0]
        locations = []
        for item in remote or rows:
            for place in item.get("locations") or [item]:
                if place.get("hidden"):
                    continue
                label = place.get("country") or place.get("city")
                if label and label not in locations:
                    locations.append(label)
        jobs.append(
            Job(
                id=code,
                company=company.name,
                title=row["title"].strip(),
                location=locations[0] if locations else "",
                other_locations=tuple(locations[1:]),
                workplace="remote" if remote else "onsite",
                description=plain(row.get("description") or ""),
                apply_url=row["url"],
                posted_at=timestamp(row.get("published_on")),
                source="workable",
                employment=row.get("employment_type") or "",
            )
        )
    return jobs
