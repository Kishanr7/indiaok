from xml.etree.ElementTree import Element

from ..models import Company, Job, timestamp
from .common import plain

URL = "https://{}.recruitee.com/api/feeds/offers.xml"


def parse(company: Company, root: Element) -> list[Job]:
    if root.tag != "offers" or any(row.tag != "offer" for row in root):
        raise ValueError("Invalid Recruitee feed")
    jobs = []
    for row in root:
        location = row.findtext("location") or row.findtext("country") or ""
        alternatives = [
            place.findtext("country") or place.findtext("name")
            for place in row.findall("locations/location")
        ]
        remote = row.findtext("remote") == "true"
        hybrid = row.findtext("hybrid") == "true"
        jobs.append(
            Job(
                id=row.findtext("id", ""),
                company=company.name,
                title=row.findtext("title", "").strip(),
                location=location,
                other_locations=tuple(
                    dict.fromkeys(name for name in alternatives if name and name != location)
                ),
                description="\n".join(
                    plain(row.findtext(k) or "") for k in ("description", "requirements")
                ).strip(),
                apply_url=row.findtext("careers_url") or row.findtext("apply_url", ""),
                posted_at=timestamp(row.findtext("published_at", "").replace(" UTC", "+00:00")),
                deadline=timestamp(row.findtext("close_at", "").replace(" UTC", "+00:00")),
                source=company.ats,
                workplace="hybrid" if hybrid else ("remote" if remote else "onsite"),
            )
        )
    return jobs
