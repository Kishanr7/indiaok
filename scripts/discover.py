"""Scan StoreSignal weekly or print the current candidates for human review."""

import argparse
import sqlite3
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import ExitStack, closing
from datetime import UTC, datetime
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from indiaok.discovery import SAVE, candidates, directory, hit  # noqa: E402
from indiaok.models import Company  # noqa: E402
from indiaok.sources import companies  # noqa: E402


def scan(db: sqlite3.Connection, boards: list[Company], limit: int = 0) -> None:
    today = datetime.now(UTC).date()
    candidates(db, today)
    checked, hits, failures = Counter(), Counter(), Counter()
    groups: dict[str, list[Company]] = defaultdict(list)
    for b in boards:
        groups[b.ats].append(b)
    if not groups:
        raise ValueError("No supported boards in directory")
    with ExitStack() as stack:
        pending = {}
        for group in groups.values():
            pool = stack.enter_context(ThreadPoolExecutor(max_workers=4))
            for b in group[: limit or None]:
                pending[pool.submit(hit, b)] = b
        for future in as_completed(pending):
            b = pending.pop(future)
            checked[b.ats] += 1
            try:
                found = future.result()
            except Exception as exc:
                failures[b.ats] += 1
                if failures[b.ats] <= 2:
                    print(b.ats, b.slug, type(exc).__name__, str(exc)[:120], flush=True)
                continue
            if found:
                hits[b.ats] += 1
                with db:
                    db.execute(SAVE, (b.ats, b.slug, b.name, today.isoformat()))
            if sum(checked.values()) % 500 == 0:
                print(
                    f"Checked {sum(checked.values())}, matched {sum(hits.values())}, errors {sum(failures.values())}",
                    flush=True,
                )
    for source in sorted(groups):
        print(f"{source}: checked={checked[source]} hits={hits[source]} errors={failures[source]}")
    if checked == failures:
        raise RuntimeError("No reachable directory boards")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=Path("indiaok.sqlite3"))
    parser.add_argument(
        "--limit-per-source", type=int, default=0, help="Sample the largest boards only"
    )
    parser.add_argument(
        "--write-yaml", action="store_true", help="Print saved candidates without network calls"
    )
    args = parser.parse_args()
    curated = companies()
    with closing(sqlite3.connect(args.database)) as db:
        if args.write_yaml:
            existing = {(b.ats, b.slug.lower()) for b in curated}
            print(
                yaml.safe_dump(
                    [
                        dict(name=b.name, ats=b.ats, slug=b.slug)
                        for b in candidates(db, datetime.now(UTC).date())
                        if (b.ats, b.slug.lower()) not in existing
                    ],
                    allow_unicode=True,
                    sort_keys=False,
                )
            )
        else:
            scan(db, list(directory(curated)), args.limit_per_source)
