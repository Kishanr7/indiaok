"""Read the most recent refresh without making any network requests or writes."""

import argparse
import re
import sqlite3
import sys
from collections import Counter
from contextlib import closing
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from indiaok.ci import restored_identities  # noqa: E402
from indiaok.eligibility import OFFICE, OTHER  # noqa: E402
from indiaok.funnel import LABELS, snapshot  # noqa: E402


def pattern(evidence: str) -> str:
    if OFFICE.search(evidence):
        return "Office/hybrid"
    if re.search("authori[sz]|citizenship|right to work", evidence, re.I):
        return "Work authorization"
    if re.search("must|only|reside|except|exclud", evidence, re.I):
        return "Restriction"
    if OTHER.search(evidence):
        return "Other geography"
    return "Other"


def report(db: sqlite3.Connection, *, counts_only: bool = False) -> None:
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='board_state'").fetchone():
        # Pre-migration baseline. A temporary view leaves the original DB intact.
        db.execute("""CREATE TEMP VIEW board_state AS SELECT DISTINCT source,slug,
            last_seen_at success, 1 active FROM jobs WHERE last_seen_at=(SELECT max(last_seen_at) FROM jobs)""")
    columns = {row[1] for row in db.execute("PRAGMA table_info(jobs)")}
    extra = []
    if "via" not in columns:
        extra.append("'' AS via")
    if "is_listing" not in columns:
        extra.append("is_data AS is_listing")
    if extra:
        db.execute("CREATE TEMP VIEW jobs AS SELECT *, " + ", ".join(extra) + " FROM main.jobs")
    stamp = db.execute("SELECT MAX(success) FROM board_state").fetchone()[0]
    if not stamp:
        print("No successful refresh yet")
        return
    restored = db.execute("SELECT 1 FROM sqlite_master WHERE name='sightings'").fetchone()
    counts, _, rows, _ = snapshot(
        db, datetime.fromisoformat(stamp), restored_identities(db) if restored else None
    )
    keys = [
        "jobs_found",
        "data_jobs",
        "duplicates",
        "recent_jobs",
        "recent_data_jobs",
        *("recent_" + k for k in LABELS),
        "jobs_shown",
    ]
    print(stamp, " | ".join(f"{key}={counts[key]}" for key in keys))
    if counts_only:
        return
    evidence = Counter(r["evidence"] for r in rows if r["eligibility"] == "excluded")
    for group in sorted({pattern(s) for s, _ in evidence.most_common(30)}):
        print(group)
        for s, n in evidence.most_common(30):
            if pattern(s) == group:
                print(f"  {n:4}  {s}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=Path("indiaok.sqlite3"))
    parser.add_argument("--counts-only", action="store_true")
    args = parser.parse_args()
    path = args.database
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        report(db, counts_only=args.counts_only)
