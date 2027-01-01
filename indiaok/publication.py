"""Check the public feed contract before reusing or replacing a Pages snapshot."""

import json
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .sources.aggregators import HOURS

FEEDS = {"jobs": "jobs_shown", "unclear": "recent_unclear", "older": "older_shown"}


def _time(value: object) -> datetime:
    try:
        stamp = datetime.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        stamp = None
    if not stamp or stamp.tzinfo is None:
        raise ValueError("Invalid or missing timestamp in snapshot")
    return stamp


def _check_window(row: dict[str, Any], name: str, stamp: datetime) -> None:
    seen = _time(row.get("first_seen_at"))
    posted = _time(row["posted_at"]) if row.get("posted_at") else seen
    start = stamp - timedelta(days=60 if name == "older" else 30)
    if not start <= seen <= stamp or not start <= posted <= stamp:
        raise ValueError(f"Out-of-window listing in {name}.json")
    if name == "older" and posted >= stamp - timedelta(days=30):
        raise ValueError("Recent listing in older.json")
    if row.get("deadline") and _time(row["deadline"]) <= stamp:
        raise ValueError(f"Expired listing in {name}.json")


def check_feeds(
    meta: object, feeds: dict[str, Any], *, publishing_at: datetime | None = None
) -> None:
    """Errors identify the file or invariant, never individual portal records."""
    if not isinstance(meta, dict) or not isinstance(meta.get("last_run"), str):
        raise ValueError("Invalid snapshot metadata")
    if meta.get("recovery_failed"):
        raise ValueError(
            "Portal recovery incomplete. Keep the live snapshot and retry the refresh."
        )
    stamp = _time(meta["last_run"])
    if publishing_at is not None:
        # The entire refresh job has a 20-minute timeout.
        if not timedelta() <= publishing_at - stamp <= timedelta(minutes=20):
            raise ValueError("Stale or future build. Refresh the feeds before publishing.")
        if not meta.get("companies_verified") or not meta.get("jobs_shown"):
            raise ValueError("Empty production snapshot. Check the refresh before publishing.")

    seen: set[str] = set()
    for name, count in FEEDS.items():
        rows = feeds[name]
        # Older deployments predate the older_shown counter.
        legacy = publishing_at is None and name == "older" and count not in meta
        if not isinstance(rows, list) or (not legacy and len(rows) != meta.get(count)):
            raise ValueError(f"Invalid or incomplete {name}.json")
        labels = {"unclear"} if name == "unclear" else {"india_ok", "region_ok"}
        for row in rows:
            if not isinstance(row, dict) or not all(
                isinstance(row.get(key), str) and row[key].strip()
                for key in ("id", "source", "company", "title", "apply_url", "eligibility")
            ):
                raise ValueError(f"Malformed card in {name}.json")
            key = row["id"]
            if (
                key in seen
                or key == "ashby:example:demo"
                or not key.startswith(row["source"] + ":")
            ):
                raise ValueError(f"Duplicate, demo or invalid ID in {name}.json")
            seen.add(key)
            if row["eligibility"] not in labels or (name != "unclear" and not row.get("evidence")):
                raise ValueError(f"Incorrect eligibility or missing evidence in {name}.json")
            url = urlsplit(row["apply_url"])
            if (
                url.scheme != "https"
                or not url.hostname
                or (row["source"] in HOURS and not row.get("via"))
            ):
                raise ValueError(f"Invalid link or missing portal credit in {name}.json")
            _check_window(row, name, stamp)

    shown = Counter(row["eligibility"] for row in feeds["jobs"])
    if any(shown[label] != meta.get(f"recent_{label}") for label in ("india_ok", "region_ok")):
        raise ValueError("Eligibility counts disagree with jobs.json")


def check_build(data: Path, now: datetime) -> None:
    def read(name: str) -> object:
        return json.loads((data / f"{name}.json").read_text(encoding="utf-8"))

    check_feeds(read("meta"), {name: read(name) for name in FEEDS}, publishing_at=now)
