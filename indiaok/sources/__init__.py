import json
import os
import re
import time
from collections.abc import Iterator
from email.utils import parsedate_to_datetime
from http.client import HTTPException
from pathlib import Path
from typing import Any
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from xml.etree.ElementTree import Element

import yaml
from defusedxml.ElementTree import fromstring

from ..models import Company, Job
from . import (
    ashby,
    breezy,
    greenhouse,
    jazzhr,
    lever,
    manatal,
    personio,
    pinpoint,
    recruitee,
    rippling,
    smartrecruiters,
    teamtailor,
    workable,
)

ADAPTERS = {
    "greenhouse": greenhouse,
    "lever": lever,
    "lever_eu": lever,
    "recruitee": recruitee,
    "pinpoint": pinpoint,
    "personio": personio,
    "ashby": ashby,
    "workable": workable,
    "smartrecruiters": smartrecruiters,
    "jazzhr": jazzhr,
    "teamtailor": teamtailor,
    "breezy": breezy,
    "rippling": rippling,
    "manatal": manatal,
}


def companies(path: Path = Path("companies.yaml")) -> list[Company]:
    boards = [Company(**entry) for entry in yaml.safe_load(path.read_text(encoding="utf-8"))]
    seen = set()
    for board in boards:
        key = board.ats, board.slug
        if (
            key in seen
            or board.ats not in ADAPTERS
            or not board.name
            or not re.fullmatch(r"[A-Za-z0-9_.-]+", board.slug)
        ):
            raise ValueError(f"Invalid or duplicate board: {board}")
        seen.add(key)
    return boards


def _request(url: str, accept: str) -> bytes:
    request = Request(
        url,
        headers={
            "User-Agent": "IndiaOK/1.0 (public job feed reader)",
            "Accept": accept,
        },
    )
    token = os.getenv("SMARTRECRUITERS_API_KEY")
    if token and request.host == "api.smartrecruiters.com":
        request.add_unredirected_header("X-SmartToken", token)
    for attempt in range(3):
        delay = 2**attempt
        try:
            with urlopen(request, timeout=20) as response:
                return response.read()
        except HTTPError as exc:
            if (exc.code < 500 and exc.code not in {408, 429}) or attempt == 2:
                raise
            if exc.code == 429:
                value = exc.headers.get("Retry-After", str(10 * delay))
                seconds = (
                    int(value)
                    if value.isdecimal()
                    else parsedate_to_datetime(value).timestamp() - time.time()
                )
                if seconds > 60:
                    raise
                delay = max(delay, seconds)
        except (OSError, HTTPException):
            if attempt == 2:
                raise
        time.sleep(delay)
    raise RuntimeError("Retries exhausted")


def get_json(url: str) -> dict[str, Any] | list[dict[str, Any]]:
    return json.loads(_request(url, "application/json"))


def get_xml(url: str) -> Element:
    return fromstring(_request(url, "application/xml, text/xml, application/rss+xml"))


def fetch(board: Company) -> list[Job]:
    if board.ats == "rippling":
        return rippling.fetch(board, get_json)
    if board.ats == "manatal":
        return manatal.fetch(board, get_json)
    if board.ats == "teamtailor":
        return teamtailor.fetch(board, get_xml)
    if board.ats == "smartrecruiters":
        return smartrecruiters.fetch(board, get_json)
    if board.ats == "pinpoint":
        data = get_json(pinpoint.URL.format(board.slug))
        time.sleep(0.5)
        return pinpoint.parse(board, data, get_xml(pinpoint.RSS.format(board.slug)))
    if board.ats == "lever_eu":
        return lever.parse(board, get_json(lever.EU_URL.format(board.slug)))
    adapter = ADAPTERS[board.ats]
    if board.ats in {"personio", "recruitee", "jazzhr"}:
        return adapter.parse(board, get_xml(adapter.URL.format(board.slug)))
    return adapter.parse(board, get_json(adapter.URL.format(board.slug)))


def feeds(boards: list[Company]) -> Iterator[tuple[Company, list[Job], str | None]]:
    for index, board in enumerate(boards):
        if index:
            time.sleep(2 if board.ats == "workable" else 0.5)
        try:
            jobs = fetch(board)
        except Exception as exc:
            yield board, [], f"{type(exc).__name__}: {exc}"
        else:
            yield board, jobs, None
