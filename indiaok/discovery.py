"""Identify candidate boards using public listing fields, never directory-provided URLs."""

import csv
import io
import re
import sqlite3
from collections.abc import Iterator
from datetime import date, timedelta
from typing import Any

from .eligibility import BLOCK, INDIA, OFFICE, OTHER, REGION, REMOTE
from .models import Company
from .sources import (
    _request,
    ashby,
    breezy,
    get_json,
    get_xml,
    greenhouse,
    lever,
    personio,
    pinpoint,
    recruitee,
    rippling,
    smartrecruiters,
    teamtailor,
)

DIRECTORY = "https://raw.githubusercontent.com/storesignalhq/ats-job-boards/main/boards.csv"
WORKABLE = "https://apply.workable.com/api/v1/widget/accounts/{}"
SUPPORTED = {
    "lever",
    "greenhouse",
    "ashby",
    "smartrecruiters",
    "workable",
    "recruitee",
    "personio",
    "teamtailor",
    "breezy",
    "rippling",
    "pinpoint",
}
DISCOVERED = """
CREATE TABLE IF NOT EXISTS discovered (
    source TEXT, slug TEXT, name TEXT, last_hit TEXT, PRIMARY KEY(source, slug)
)"""
SAVE = """INSERT INTO discovered VALUES(?,?,?,?) ON CONFLICT(source,slug) DO UPDATE SET
    name=excluded.name, last_hit=excluded.last_hit WHERE excluded.last_hit>=discovered.last_hit"""

# Match the ATS and slug together. Names can be shared by unrelated employers.
RETIRED_BOARDS = {
    ("greenhouse", "firstprinciples"),  # Now on Ashby
    ("greenhouse", "nuitee"),  # Now on Ashby
    ("greenhouse", "samainc"),  # No verified replacement
    ("workable", "robusta"),  # Renamed to robustagroup
}

# Syndicators also have ATS accounts. Their reposts aren't employer listings.
SYNDICATORS = {
    "jobgether",
    "jobsforhumanity",
    "remotive",
    "remoteok",
    "himalayas",
    "jobicy",
    "jobiba",
    "jobibacom",
    "remotefirstjobs",
    "wellfound",
    "weworkremotely",
    "talentify",
    "weekday",
    "huzzle",
    "remotewoman",
    "indeed",
    "linkedin",
    "naukri",
    "glassdoor",
}


def allowed(slug: str, name: str) -> bool:
    return all(re.sub("[^a-z]", "", s.lower()) not in SYNDICATORS for s in (slug, name))


def directory(curated: list[Company], raw: bytes | None = None) -> Iterator[Company]:
    seen = RETIRED_BOARDS | {(b.ats, b.slug.lower()) for b in curated}
    data = raw if raw is not None else _request(DIRECTORY, "text/csv")
    for row in csv.DictReader(io.StringIO(data.decode("utf-8-sig"))):
        slug, ats = row["slug"].strip(), row["ats"]
        key = (ats, slug.lower())
        if (
            ats not in SUPPORTED
            or key in seen
            or not allowed(slug, row["company_name"])
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", slug)
        ):
            continue
        seen.add(key)
        yield Company(" ".join(row["company_name"].split()) or slug, ats, slug)


def candidates(db: sqlite3.Connection, today: date) -> list[Company]:
    with db:
        db.execute(DISCOVERED)
        db.execute(
            "DELETE FROM discovered WHERE last_hit<=?", ((today - timedelta(days=90)).isoformat(),)
        )
    return [
        Company(*row)
        for row in db.execute("SELECT name,source,slug FROM discovered ORDER BY source,slug")
        if (row[1], row[2].lower()) not in RETIRED_BOARDS and allowed(row[2], row[0])
    ]


def location_hit(label: str, remote: bool | None = None) -> bool:
    return bool(
        remote is not False
        and (remote or REMOTE.search(label))
        and not OFFICE.search(label)
        and not BLOCK.search(label)
        and (INDIA.search(label) or (REGION.search(label) and not OTHER.search(label)))
    )


def hit(board: Company) -> bool:
    ats, slug = board.ats, board.slug
    if ats == "greenhouse":
        data = get_json(greenhouse.URL.split("?")[0].format(slug))
        return any(location_hit((r.get("location") or {}).get("name") or "") for r in data["jobs"])
    if ats == "smartrecruiters":
        data = get_json(smartrecruiters.URL.format(slug) + smartrecruiters.QUERY)
        return any(
            loc.get("remote")
            and not loc.get("hybrid")
            and (
                loc.get("country", "").lower() == "in"
                or location_hit(loc.get("fullLocation", ""), True)
            )
            for loc in (r["location"] for r in data["content"])
        )
    if ats == "workable":
        data = get_json(WORKABLE.format(slug))
        return any(
            r.get("telecommuting")
            and location_hit(" ".join(filter(None, (loc.get("country"), loc.get("city")))), True)
            for r in data["jobs"]
            for loc in (r.get("locations") or [r])
            if not loc.get("hidden")
        )
    if ats == "ashby":
        data = get_json(ashby.URL.split("?")[0].format(slug))
        return any(
            location_hit(
                label or "",
                r["workplaceType"].lower() == "remote"
                if r.get("workplaceType")
                else r.get("isRemote"),
            )
            for r in data["jobs"]
            if r.get("isListed") is not False
            for label in [
                r.get("location"),
                *(s.get("location") for s in r.get("secondaryLocations") or []),
            ]
        )
    if ats == "lever":
        return any(
            location_hit(
                label or "",
                r["workplaceType"].lower() == "remote"
                if r.get("workplaceType") and r["workplaceType"] != "unspecified"
                else None,
            )
            for r in get_json(lever.URL.format(slug))
            for label in [
                r["categories"].get("location"),
                *(r["categories"].get("allLocations") or []),
            ]
        )
    if ats == "rippling":
        return any(
            location_hit((r.get("workLocation") or {}).get("label") or "")
            for r in get_json(rippling.URL.format(slug))
        )
    if ats == "pinpoint":
        return any(
            location_hit(
                " ".join(str(v) for v in (r.get("location") or {}).values()),
                r.get("workplace_type") == "remote",
            )
            for r in get_json(pinpoint.URL.format(slug))["data"]
        )
    if ats == "breezy":
        data = get_json(breezy.URL.split("?")[0].format(slug))
        return any(
            location_hit(
                loc.get("name") or (loc.get("country") or {}).get("name") or "",
                loc.get("is_remote"),
            )
            for r in data
            if r.get("type") != "pool"
            for loc in (r.get("locations") or [r.get("location") or {}])
            if breezy.remote_details(loc) != "hybrid"
        )
    if ats == "teamtailor":
        jobs = teamtailor.fetch(board, get_xml)
    else:
        adapter: Any = recruitee if ats == "recruitee" else personio
        jobs = adapter.parse(board, get_xml(adapter.URL.format(slug)))
    return any(
        location_hit(loc, j.workplace == "remote" if j.workplace else None)
        for j in jobs
        for loc in (j.location, *j.other_locations)
    )
