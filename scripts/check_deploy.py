"""Decide whether the freshly built Pages snapshot needs publishing."""

import json
import os
from datetime import UTC, datetime, timedelta
from http.client import HTTPException
from pathlib import Path
from urllib.request import Request, urlopen

LIVE = "https://indiaok.kishanr7.com/data"


def fetch(name: str) -> object:
    request = Request(f"{LIVE}/{name}.json", headers={"Cache-Control": "no-cache"})
    with urlopen(request, timeout=10) as response:
        return json.load(response)


def deploy_reason(data: Path, now: datetime) -> str | None:
    # Broken local builds must fail, even if the live site is unreachable.
    built = {}
    for name in ("jobs", "unclear"):
        rows = json.loads((data / f"{name}.json").read_text(encoding="utf-8"))
        if not isinstance(rows, list):
            raise ValueError(f"Invalid local {name}.json")
        built[name] = rows
    try:
        live = {name: fetch(name) for name in (*built, "meta")}
        meta = live["meta"]
        if not isinstance(meta, dict) or not all(
            isinstance(live[k], list)
            and all(
                isinstance(row, dict) and isinstance(row.get("id"), str) and row["id"]
                for row in live[k]
            )
            for k in built
        ):
            raise ValueError("Invalid live metadata")
        last_run = datetime.fromisoformat(meta["last_run"])
        if last_run.tzinfo is None or last_run > now:
            raise ValueError("Invalid last_run")
    except (OSError, HTTPException, ValueError, KeyError, TypeError) as error:
        return f"Live feed unavailable or invalid ({type(error).__name__})"
    if now - last_run < timedelta(hours=2):
        print("Live snapshot is under two hours old, skipped")
        return None
    for name, rows in built.items():
        if live[name] != rows:
            return f"{name}.json changed"
    if now - last_run > timedelta(hours=3):
        return "Live snapshot is over three hours old"
    print("no change, skipped")
    return None


if __name__ == "__main__":
    reason = deploy_reason(Path("dist/data"), datetime.now(UTC))
    if reason:
        print(reason)
        with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as output:
            print("deploy=true", file=output)
