"""One freshness query shared by diagnostics and the public export."""

import re
import sqlite3
from collections import Counter, defaultdict
from datetime import datetime, timedelta

from .sources import jazzhr

LABELS = ("india_ok", "region_ok", "unclear", "excluded")


def normalized(value: str) -> str:
    return re.sub(r"[\W_]+", "", value.casefold())


def duplicates(rows: list[sqlite3.Row]) -> set[tuple[str, str, str]]:
    seen: dict[str, list[tuple[str, datetime, sqlite3.Row]]] = defaultdict(list)
    hidden = set()
    for row in sorted(rows, key=lambda r: bool(r["via"])):
        company = normalized(
            re.sub(r"[,\s]+(?:inc|ltd|llc|limited|corp)\.?$", "", row["company"], flags=re.I)
        )
        title = normalized(re.sub(r"\s*\(remote\)$", "", row["title"], flags=re.I))
        posted = datetime.fromisoformat(row["posted_at"] or row["first_seen_at"])
        if row["via"]:
            for brand, when, other in seen[title]:
                if other["source"] == row["source"] or not (
                    brand.startswith(company) or company.startswith(brand)
                ):
                    continue
                if brand == company and abs(when - posted) <= timedelta(days=7):
                    break
                # Edited, undated copies sometimes drop a brand suffix and reset first sighting.
                # Require actual matching text at BOTH ends, never just a similar name.
                if not row["posted_at"] and not other["via"]:
                    text = normalized(other["description"] or "")
                    copy = normalized(row["description"] or "")
                    if len(text) > 800 and text[:300] in copy and text[-300:] in copy:
                        break
            else:
                seen[title].append((company, posted, row))
                continue
            hidden.add((row["source"], row["slug"], row["id"]))
        else:
            seen[title].append((company, posted, row))
    return hidden


def snapshot(
    db: sqlite3.Connection, now: datetime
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
    hidden = duplicates(rows)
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
