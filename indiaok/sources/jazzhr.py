"""Public JazzHR XML export. The feed has no authoritative posting date."""

import re
from datetime import date
from xml.etree.ElementTree import Element

from ..models import Company, Job
from .common import plain

URL = "https://app.jazz.co/feeds/export/jobs/{}"


def predates_window(job_id: str, cutoff: date) -> bool:
    # Use an old creation stamp only to suppress stale imports. Never display it
    # as a posting date or use it to extend this listing's first-seen window.
    match = re.match(r"job_(\d{8})\d{6}_", job_id)
    if not match:
        return False
    try:
        return date.fromisoformat(match[1]) < cutoff
    except ValueError:
        return False


def parse(company: Company, root: Element) -> list[Job]:
    if root.tag != "jobs" or root.findtext("publisher") != "JazzHR" or not root.findtext("company"):
        raise ValueError("Invalid JazzHR feed")
    jobs = []
    for row in root.findall("job"):
        status = row.findtext("status", "").strip().lower()
        if status in {"closed", "filled", "archived", "draft"}:
            continue
        if status != "open":
            raise ValueError("Unknown JazzHR job status")
        jobs.append(
            Job(
                id=row.findtext("id", "").strip(),
                company=company.name,
                title=row.findtext("title", "").strip(),
                location=(row.findtext("country") or row.findtext("city") or "").strip(),
                description=plain(row.findtext("description") or ""),
                apply_url=row.findtext("url", "").strip(),
                posted_at=None,
                source=company.ats,
                employment=row.findtext("type", "").strip(),
            )
        )
    return jobs
