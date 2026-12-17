"""One freshness query shared by diagnostics and the public export."""

import hashlib
import json
import re
import sqlite3
from collections import Counter, defaultdict
from datetime import datetime, timedelta

from .sources import jazzhr

LABELS = ("india_ok", "region_ok", "unclear", "excluded")
Identities = dict[tuple[str, str, str], bytes]


def normalized(value: str) -> str:
    # Hyphens often replace spaces, but C, C# and C++ describe different jobs.
    return re.sub(r"[\s_–—-]+", " ", value.casefold()).strip()


def _company(row: sqlite3.Row) -> str:
    return normalized(
        re.sub(r"[,\s]+(?:inc|ltd|llc|limited|corp)\.?$", "", row["company"], flags=re.I)
    )


def _title(row: sqlite3.Row) -> str:
    return normalized(re.sub(r"\s*\(remote\)$", "", row["title"], flags=re.I))


def _text(row: sqlite3.Row) -> str:
    # HTML lists and plain text render the same sentences with different separators.
    return re.sub(r"[^\w+#]+", "", (row["description"] or "").casefold())


def _locations(row: sqlite3.Row) -> frozenset[str]:
    places = [row["location"], *json.loads(row["other_locations"] or "[]")]
    return frozenset(
        label
        for place in places
        if (label := normalized(re.sub(r"\bremote\b", "", place or "", flags=re.I)).strip(" ,()"))
    )


def identity(row: sqlite3.Row) -> bytes:
    """Compare a public card with fresh listings without caching its location or text."""
    fields = (_company(row), _title(row), row["eligibility"], sorted(_locations(row)), _text(row))
    return hashlib.sha256(json.dumps(fields).encode()).digest()


def _same_posting(
    row: sqlite3.Row, other: sqlite3.Row, nearby: bool, identities: Identities | None
) -> bool:
    if not row["description"] or not other["description"]:
        # Restored cards can only establish an exact match. Never guess from the
        # company and title, or merge two unrelated jobs with empty descriptions.
        if not identities or not nearby or row["source"] == other["source"]:
            return False
        card, fresh = (row, other) if not row["description"] else (other, row)
        saved = identities.get((card["source"], card["slug"], card["id"]))
        return bool(saved and fresh["description"] and saved == identity(fresh))
    if _locations(row) != _locations(other):
        return False
    if row["source"] == other["source"]:
        # A portal can issue multiple IDs and application URLs for identical content.
        fields = (
            "slug",
            "company",
            "title",
            "workplace",
            "description",
            "posted_at",
            "deadline",
            "employment",
            "salary",
        )
        return nearby and all(row[field] == other[field] for field in fields)
    if nearby and row["description"] == other["description"]:
        return True
    text = _text(other)
    copy = _text(row)
    if nearby:
        # A feed may contain just the opening paragraphs.
        short, long = sorted((text, copy), key=len)
        return bool(short) and (short == long or (len(short) > 800 and short in long))
    # Undated reposts may reset first sighting and shorten the employer's name.
    return (
        not row["posted_at"]
        and not other["via"]
        and len(text) > 800
        and text[:300] in copy
        and text[-300:] in copy
    )


def duplicates(
    rows: list[sqlite3.Row], identities: Identities | None = None
) -> set[tuple[str, str, str]]:
    seen: dict[tuple[str, str], list[tuple[str, datetime, sqlite3.Row]]] = defaultdict(list)
    hidden = set()
    for row in sorted(rows, key=lambda r: bool(r["via"])):
        company = _company(row)
        # Evidence for another region or an ineligible employer row cannot displace
        # a verified India vacancy with the same title.
        group = seen[_title(row), row["eligibility"]]
        posted = datetime.fromisoformat(row["posted_at"] or row["first_seen_at"])
        if row["via"]:
            for brand, when, other in group:
                if not (brand.startswith(company) or company.startswith(brand)):
                    continue
                nearby = brand == company and abs(when - posted) <= timedelta(days=7)
                if _same_posting(row, other, nearby, identities):
                    break
            else:
                group.append((company, posted, row))
                continue
            hidden.add((row["source"], row["slug"], row["id"]))
        else:
            group.append((company, posted, row))
    return hidden


def snapshot(
    db: sqlite3.Connection, now: datetime, identities: Identities | None = None
) -> tuple[Counter[str], dict[str, Counter[str]], list[sqlite3.Row], list[sqlite3.Row]]:
    db.row_factory = sqlite3.Row
    counts: Counter[str] = Counter()
    sources: dict[str, Counter[str]] = defaultdict(Counter)
    since = now - timedelta(days=60)
    boundary = (now - timedelta(days=30)).isoformat()
    params = {"stamp": now.isoformat(), "cutoff": since.isoformat()}
    current = """FROM jobs j JOIN board_state b USING(source,slug)
             WHERE j.is_open AND b.active AND j.last_seen_at=b.success"""
    for src, is_listing, is_data, status, n in db.execute(
        "SELECT source,is_listing,is_data,eligibility,COUNT(*) "
        + current
        + " GROUP BY source,is_listing,is_data,eligibility"
    ):
        for counter in (counts, sources[src]):
            counter["jobs_found"] += n
            if is_data:
                counter["data_jobs"] += n
            if is_listing:
                counter[status] += n
    rows = [
        r
        for r in db.execute(
            "SELECT j.* "
            + current
            + """
        AND is_listing AND first_seen_at BETWEEN :cutoff AND :stamp
        AND (posted_at IS NULL OR posted_at BETWEEN :cutoff AND :stamp)
        AND (deadline IS NULL OR deadline>:stamp)
        ORDER BY COALESCE(posted_at,first_seen_at) DESC,company,id,source,slug""",
            params,
        )
        if r["source"] != "jazzhr" or not jazzhr.predates_window(r["id"], since.date())
    ]
    hidden = duplicates(rows, identities)
    unique = []
    older = []
    for r in rows:
        duplicate = (r["source"], r["slug"], r["id"]) in hidden
        if (r["posted_at"] or r["first_seen_at"]) < boundary:
            if not duplicate and r["eligibility"] in ("india_ok", "region_ok"):
                older.append(r)
            continue
        if r["first_seen_at"] < boundary or (
            r["source"] == "jazzhr"
            and jazzhr.predates_window(r["id"], (now - timedelta(days=30)).date())
        ):
            continue
        for counter in (counts, sources[r["source"]]):
            if duplicate:
                counter["duplicates"] += 1
                continue
            counter["recent_jobs"] += 1
            if r["is_data"]:
                counter["recent_data_jobs"] += 1
            counter["recent_" + r["eligibility"]] += 1
            if r["eligibility"] in ("india_ok", "region_ok"):
                counter["jobs_shown"] += 1
        if not duplicate:
            unique.append(r)
    return counts, dict(sorted(sources.items())), unique, older
