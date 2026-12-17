"""Keep generated listings out of Git and third-party job indexes."""

import json
import re
import subprocess
from pathlib import Path

import pytest

from indiaok.sources.aggregators import HOURS

ROOT = Path(__file__).resolve().parents[1]


def test_tracked_site_data_is_employer_only() -> None:
    # Check the index, including force-added files in nested directories.
    # Local, ignored refresh output legitimately contains aggregator listings.
    paths = subprocess.check_output(["git", "ls-files", "-z", "--", "site/data/"], cwd=ROOT)
    for name in paths.decode().split("\0"):
        if not name:
            continue
        staged = subprocess.check_output(["git", "show", f":{name}"], cwd=ROOT)
        check_data(name, staged)
        path = ROOT / name
        if path.is_file() and (current := path.read_bytes()) != staged:
            check_data(name, current)


def check_data(name: str, data: bytes) -> None:
    def check_record(record: dict[str, object]) -> dict[str, object]:
        for key in ("via", "source"):
            label = re.sub(r"[^a-z0-9]", "", str(record.get(key, "")).lower())
            if label in HOURS or label == "jobibacom":
                pytest.fail(f"{name} contains {key}={label}. Never commit refresh output.", pytrace=False)
        return record

    # object_hook also checks jobs nested inside metadata or other containers.
    json.loads(data, object_hook=check_record)


@pytest.mark.parametrize("field", ["via", "source"])
@pytest.mark.parametrize("name", ["Jobiba.com", "jobiba", "Remote First Jobs", "remotefirstjobs"])
def test_new_sources_stay_out_of_git(field: str, name: str) -> None:
    with pytest.raises(pytest.fail.Exception, match="Never commit"):
        check_data("file.json", json.dumps({"jobs": [{field: name}]}).encode())


def test_site_emits_no_jobposting_schema() -> None:
    # Check the page templates, client scripts and build plugin before Vite runs.
    for path in [ROOT / "vite.config.ts", *(ROOT / "site").rglob("*")]:
        if path.suffix in {".html", ".js", ".ts", ".jsonld"}:
            assert not re.search(r"\bJobPosting\b", path.read_text("utf-8"), re.I), path
