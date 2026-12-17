from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

Source = Literal[
    "greenhouse",
    "lever",
    "lever_eu",
    "ashby",
    "workable",
    "smartrecruiters",
    "recruitee",
    "personio",
    "pinpoint",
    "jazzhr",
    "teamtailor",
    "breezy",
    "rippling",
    "manatal",
    "himalayas",
    "jobicy",
    "jobiba",
    "remotefirstjobs",
    "remoteok",
    "remotive",
]
Eligibility = Literal["india_ok", "region_ok", "unclear", "excluded"]


@dataclass(frozen=True)
class Company:
    name: str
    ats: Source
    slug: str
    hq: str = ""


@dataclass(frozen=True)
class Job:
    id: str
    company: str
    title: str
    location: str
    description: str
    apply_url: str
    posted_at: datetime | None
    source: Source
    workplace: str = ""
    other_locations: tuple[str, ...] = ()
    deadline: datetime | None = None
    employment: str = ""
    salary: str = ""
    via: str = ""
    hq: str = ""

    def __post_init__(self) -> None:
        if not (self.id and self.title and self.apply_url.startswith("https://")):
            raise ValueError("Invalid job ID, title or employer URL")


def timestamp(value: str | int | None) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, int):
        return datetime.fromtimestamp(value / 1000, UTC)
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)
