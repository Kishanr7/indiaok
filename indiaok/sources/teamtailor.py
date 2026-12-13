"""Teamtailor's public RSS feed with namespaced location fields."""

import time
from collections.abc import Callable
from datetime import UTC
from email.utils import parsedate_to_datetime
from xml.etree.ElementTree import Element

from ..models import Company, Job
from .common import plain

URL = "https://{}.teamtailor.com/jobs.rss?per_page={}&offset={}"
PAGE_SIZE = 100


def parse(company: Company, root: Element) -> list[Job]:
    if root.tag != "rss" or root.find("channel") is None:
        raise ValueError("Invalid Teamtailor RSS")
    jobs = []
    for row in root.findall("channel/item"):
        locations = []
        for place in row.findall("{*}locations/{*}location"):
            label = (
                place.findtext("{*}country")
                or place.findtext("{*}city")
                or place.findtext("{*}name")
            )
            if label and label.strip() and label.strip() not in locations:
                locations.append(label.strip())
        status = row.findtext("remoteStatus", "").strip().lower()
        jobs.append(
            Job(
                id=row.findtext("guid", "").strip(),
                company=company.name,
                title=row.findtext("title", "").strip(),
                location=locations[0] if locations else "",
                other_locations=tuple(locations[1:]),
                description=plain(row.findtext("description") or ""),
                apply_url=row.findtext("link", "").strip(),
                posted_at=parsedate_to_datetime(row.findtext("pubDate", "")).astimezone(UTC),
                source=company.ats,
                workplace={
                    "fully": "remote",
                    "hybrid": "hybrid",
                    "temporary": "hybrid",
                    "onsite": "onsite",
                    "none": "onsite",
                }.get(status, ""),
            )
        )
    return jobs


def fetch(company: Company, get_xml: Callable[[str], Element]) -> list[Job]:
    jobs: list[Job] = []
    seen: set[str] = set()
    while True:
        page = parse(company, get_xml(URL.format(company.slug, PAGE_SIZE, len(jobs))))
        for job in page:
            if job.id in seen:
                raise ValueError("Overlapping Teamtailor RSS pages")
            seen.add(job.id)
        jobs.extend(page)
        if len(page) < PAGE_SIZE:
            return jobs
        time.sleep(0.5)
