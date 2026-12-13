from xml.etree.ElementTree import Element

from ..models import Company, Job, timestamp
from .common import plain

URL = "https://{}.jobs.personio.de/xml?language=en"


def parse(company: Company, root: Element) -> list[Job]:
    if root.tag != "workzag-jobs" or any(row.tag != "position" for row in root):
        raise ValueError("Invalid Personio feed")
    jobs = []
    for row in root:
        description = row.findtext("jobDescriptionCombined") or "\n".join(
            item.text or "" for item in row.findall("jobDescriptions/jobDescription/value")
        )
        jobs.append(
            Job(
                id=row.findtext("id", ""),
                company=company.name,
                title=row.findtext("name", "").strip(),
                location=row.findtext("office", ""),
                other_locations=tuple(
                    office.text for office in row.findall("additionalOffices/office") if office.text
                ),
                description=plain(description),
                apply_url=row.findtext("applyUrl", ""),
                posted_at=timestamp(row.findtext("createdAt")),
                source=company.ats,
                employment=row.findtext("schedule", "").replace("-", " ").capitalize(),
            )
        )
    return jobs
