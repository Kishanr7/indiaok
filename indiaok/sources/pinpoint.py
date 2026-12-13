from datetime import UTC
from email.utils import parsedate_to_datetime
from typing import Any
from xml.etree.ElementTree import Element

from ..models import Company, Job, timestamp
from .common import plain

URL = "https://{}.pinpointhq.com/postings.json"
RSS = "https://{}.pinpointhq.com/jobs.rss"


def parse(company: Company, data: dict[str, Any], rss: Element) -> list[Job]:
    # The public JSON supplies the workplace and location. RSS supplies the publication date.
    if not isinstance(data["data"], list) or rss.find("channel") is None:
        raise ValueError("Invalid Pinpoint feed")
    dates = {}
    for item in rss.findall("channel/item"):
        path = item.findtext("link", "").split("?")[0].rstrip("/")
        if date := item.findtext("pubDate"):
            dates[path.rsplit("/", 1)[-1]] = parsedate_to_datetime(date).astimezone(UTC)
    jobs = []
    for row in data["data"]:
        loc = row.get("location") or {}
        fields = ["description", "key_responsibilities", "skills_knowledge_expertise", "benefits"]
        posted = dates.get(str(row["job"]["id"]))
        if not posted:
            # Never treat a missing date join as a newly published job.
            raise ValueError(f"Missing Pinpoint RSS date for job {row['job']['id']}")
        jobs.append(
            Job(
                id=str(row["id"]),
                company=company.name,
                title=row["title"].strip(),
                location=loc.get("name") or loc.get("city") or "",
                description="\n".join(plain(row.get(k) or "") for k in fields),
                apply_url=row["url"],
                posted_at=posted,
                source=company.ats,
                workplace=(row.get("workplace_type") or "").lower(),
                deadline=timestamp(row.get("deadline_at")),
                employment=row.get("employment_type_text") or "",
                salary=row.get("compensation") or "" if row.get("compensation_visible") else "",
            )
        )
    return jobs
