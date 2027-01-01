"""Public Breezy position feed, including employer descriptions."""

from typing import Any

from ..models import Company, Job, timestamp
from .common import plain

URL = "https://{}.breezy.hr/json?verbose=true"


def remote_details(place: dict[str, Any]) -> str | None:
    """Breezy returns either a string or a choice object for each location."""
    value = place.get("remote_details")
    if isinstance(value, dict):
        value = value.get("value")
    return value if isinstance(value, str) else None


def parse(company: Company, data: list[dict[str, Any]]) -> list[Job]:
    if not isinstance(data, list):
        raise ValueError("Invalid Breezy feed")
    jobs = []
    for row in data:
        # The public feed also lists evergreen talent pools without a specific vacancy.
        if row.get("type") == "pool":
            continue
        places = row.get("locations") or [row.get("location") or {}]
        # is_remote is also true for hybrid listings. Never borrow an on-site
        # location from a different office that shares the same application.
        remote = [
            p
            for p in places
            if p.get("is_remote") is True and remote_details(p) in {"remote", "remote-location"}
        ]
        hybrid = any(remote_details(p) == "hybrid" for p in places)
        labels = []
        for place in remote or places:
            name = (place.get("country") or {}).get("name") or place.get("name")
            if name and name not in labels:
                labels.append(name)
        posted = timestamp(row["published_date"])
        if not posted:
            raise ValueError("Missing Breezy publication date")
        jobs.append(
            Job(
                id=row["id"],
                company=company.name,
                title=row["name"].strip(),
                location=labels[0] if labels else "",
                other_locations=tuple(labels[1:]),
                workplace="remote" if remote else ("hybrid" if hybrid else "onsite"),
                description=plain(row["description"] or ""),
                apply_url=row["url"],
                posted_at=posted,
                source=company.ats,
                employment=row["type"]
                if isinstance(row.get("type"), str)
                else (row.get("type") or {}).get("name") or "",
                salary=row.get("salary") or "",
            )
        )
    return jobs
