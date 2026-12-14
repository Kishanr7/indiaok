"""Check the configured public endpoints without modifying the index."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from indiaok.sources import aggregators, companies, feeds  # noqa: E402


def main() -> int:
    boards = [b for b in companies() if b.ats not in aggregators.HOURS]
    failures = 0
    for board, jobs, error in feeds(boards):
        status = error or (f"OK ({len(jobs)} jobs)" if jobs else "EMPTY (check slug)")
        print(f"{board.name} [{board.ats}/{board.slug}] {status}", flush=True)
        failures += int(bool(error) or not jobs)
    print(f"{len(boards) - failures}/{len(boards)} boards verified")
    return int(failures > 0)


if __name__ == "__main__":
    sys.exit(main())
