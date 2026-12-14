"""Read the public board and fetch qualifying location details once per job."""

import time
from collections.abc import Callable
from typing import Any
from urllib.parse import quote

from ..eligibility import INDIA, NEUTRAL, REGION
from ..models import Company, Job, timestamp
from ..titles import Titles
from .common import plain

URL = "https://api.rippling.com/platform/api/ats/v1/board/{}/jobs"


def parse(company: Company, detail: dict[str, Any]) -> Job:
    locations = detail["workLocations"]
    if not isinstance(locations, list) or not all(isinstance(s, str) for s in locations):
        raise ValueError("Invalid Rippling locations")
    description = detail["description"]
    posted = timestamp(detail["createdOn"])
    if not posted:
        raise ValueError("Missing Rippling creation time")
    return Job(
        id=detail["uuid"],
        company=company.name,
        title=detail["name"].strip(),
        location=locations[0] if locations else "",
        other_locations=tuple(locations[1:]),
        description="\n".join(plain(description.get(k) or "") for k in ("role", "company")).strip(),
        apply_url=detail["url"],
        posted_at=posted,
        source=company.ats,
        employment=(detail.get("employmentType") or {}).get("id") or "",
    )


def fetch(company: Company, get: Callable[[str], Any]) -> list[Job]:
    url = URL.format(company.slug)
    rows = get(url)
    if not isinstance(rows, list):
        raise ValueError("Invalid Rippling board")
    ids: dict[str, None] = {}
    titles = Titles()
    summaries: dict[str, Job] = {}
    for row in rows:
        label = (row["workLocation"] or {}).get("label") or ""
        if INDIA.search(label) or REGION.search(label) or NEUTRAL.fullmatch(label):
            if row.get("name") and not titles.candidate(row["name"]):
                if row.get("url"):
                    summaries[row["uuid"]] = Job(
                        row["uuid"],
                        company.name,
                        row["name"],
                        label,
                        "",
                        row["url"],
                        None,
                        company.ats,
                    )
                continue
            ids[row["uuid"]] = None
    jobs = list(summaries.values())
    for uid in ids:
        time.sleep(0.5)
        detail = get(f"{url}/{quote(uid, safe='')}")
        if detail["uuid"] != uid:
            raise ValueError("Mismatched Rippling job ID")
        if not detail.get("unlistedFromSearch"):
            jobs.append(parse(company, detail))
    return jobs
