import json
import os
import re
import time
from collections import defaultdict
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor, as_completed
from email.utils import parsedate_to_datetime
from http.client import HTTPException, HTTPMessage, HTTPResponse
from pathlib import Path
from threading import BoundedSemaphore, Lock, local
from typing import Any
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from xml.etree.ElementTree import Element

import yaml
from defusedxml.ElementTree import fromstring

from ..models import Company, Job
from . import (
    aggregators,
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
    **dict.fromkeys(aggregators.HOURS, aggregators),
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
LIVE_DATA = "https://indiaok.kishanr7.com/data"
MAX_RESPONSE_BYTES = 32 * 1024 * 1024


class _NoRedirects(HTTPRedirectHandler):
    def redirect_request(
        self, req: Request, fp: HTTPResponse, code: int, msg: str, headers: HTTPMessage, newurl: str
    ) -> None:
        # Keep every request at the exact endpoint selected by the adapter.
        return None


urlopen = build_opener(_NoRedirects()).open


def _bounded_read(response: HTTPResponse) -> bytes:
    length = response.getheader("Content-Length")
    declared = None
    if isinstance(length, str):
        if not length.isascii() or not length.isdecimal():
            raise ValueError("Invalid Content-Length")
        declared = int(length)
        if declared > MAX_RESPONSE_BYTES:
            raise ValueError("Response exceeds size limit")
    # Bound actual bytes even for chunked responses or an inaccurate header.
    body = response.read(MAX_RESPONSE_BYTES + 1)
    if len(body) > MAX_RESPONSE_BYTES:
        raise ValueError("Response exceeds size limit")
    if declared is not None and declared != len(body):
        raise ValueError("Incomplete response")
    return body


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


class Host:
    def __init__(self) -> None:
        self.slots = BoundedSemaphore(4)
        self.lock = Lock()
        self.ready = 0.0

    def wait(self, delay: float) -> None:
        with self.lock:
            remaining = self.ready - time.monotonic()
            if remaining > 0:
                time.sleep(remaining)
            self.ready = time.monotonic() + delay


_hosts: dict[str, Host] = defaultdict(Host)
_lock = Lock()
_worker = local()


def check_budget() -> None:
    if time.monotonic() >= getattr(_worker, "deadline", float("inf")):
        raise TimeoutError("Refresh budget reached")


def _request(url: str, accept: str) -> bytes:
    check_budget()
    host = urlsplit(url).hostname or ""
    with _lock:
        gate = _hosts[host]
    with gate.slots:
        gate.wait(2 if host.endswith(".workable.com") else 1.1 if host == "himalayas.app" else 0.5)
        return _download(url, accept)


def _download(url: str, accept: str) -> bytes:
    endpoint = urlsplit(url)
    if endpoint.scheme != "https" or not re.fullmatch(r"[A-Za-z0-9_.-]+(?::443)?", endpoint.netloc):
        raise ValueError("Expected an HTTPS feed endpoint")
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
    if request.host == "himalayas.app" and (key := os.getenv("HIMALAYAS_API_KEY")):
        request.add_unredirected_header("Authorization", "Bearer " + key)
    live = request.host == urlsplit(LIVE_DATA).hostname
    if live:
        request.add_header("Cache-Control", "no-cache")
    attempts = 1 if live or request.host in aggregators.HOSTS else 3
    for attempt in range(attempts):
        check_budget()
        delay = 2**attempt
        try:
            with urlopen(request, timeout=10 if live else 20) as response:
                return _bounded_read(response)
        except HTTPError as exc:
            exc.close()
            if (exc.code < 500 and exc.code not in {408, 429}) or attempt == attempts - 1:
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
            if attempt == attempts - 1:
                raise
        time.sleep(delay)
    raise RuntimeError("Retries exhausted")


def get_json(url: str) -> dict[str, Any] | list[dict[str, Any]]:
    return json.loads(_request(url, "application/json"))


def get_xml(url: str) -> Element:
    return fromstring(_request(url, "application/xml, text/xml, application/rss+xml"))


def fetch(board: Company) -> list[Job]:
    if board.ats in aggregators.HOURS:
        return aggregators.fetch(board, get_json)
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


def _timed_fetch(board: Company, deadline: float) -> list[Job]:
    _worker.deadline = deadline
    check_budget()
    return fetch(board)


def missing_board(board: Company, error: Exception) -> bool:
    """A missing individual posting or a paginated detail request is not a dead board."""
    if not isinstance(error, HTTPError) or error.code not in {404, 410}:
        return False
    if board.ats in aggregators.HOURS or board.ats == "teamtailor":
        return False
    url = lever.EU_URL if board.ats == "lever_eu" else ADAPTERS[board.ats].URL
    return error.url == url.format(board.slug)


def feeds(boards: list[Company]) -> Iterator[tuple[Company, list[Job], Exception | None]]:
    deadline = time.monotonic() + 12 * 60
    # Avoid a long queue for one host blocking unrelated sources.
    groups: dict[str, list[Company]] = defaultdict(list)
    for b in boards:
        groups[b.ats].append(b)
    with ThreadPoolExecutor(max_workers=16) as pool:
        pending = {
            pool.submit(_timed_fetch, group[i], deadline): group[i]
            for i in range(max(map(len, groups.values()), default=0))
            for group in groups.values()
            if i < len(group)
        }
        for future in as_completed(pending):
            board = pending.pop(future)
            try:
                jobs = future.result()
            except Exception as exc:
                yield board, [], exc
            else:
                yield board, jobs, None
