from html import unescape
from typing import Any

from ..models import Company, Job, timestamp
from .common import plain

URL = "https://boards-api.greenhouse.io/v1/boards/{}/jobs?content=true"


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
