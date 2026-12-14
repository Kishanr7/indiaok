import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from urllib.error import URLError

import pytest

from scripts.check_deploy import deploy_reason

NOW = datetime(2026, 12, 13, 9, tzinfo=UTC)


@pytest.fixture
def data(tmp_path: Path) -> Path:
    for name in ("jobs", "unclear"):
        (tmp_path / f"{name}.json").write_text(json.dumps([{"id": name}]), encoding="utf-8")
    return tmp_path


@pytest.mark.parametrize("name", ["jobs", "unclear"])
def test_changed_feed_publishes(data: Path, name: str) -> None:
    live = {
        "jobs": [{"id": "jobs"}],
        "unclear": [{"id": "unclear"}],
        "meta": {"last_run": (NOW - timedelta(hours=2)).isoformat()},
    }
    live[name] = []
    with patch("scripts.check_deploy.fetch", side_effect=live.__getitem__):
        assert deploy_reason(data, NOW) == f"{name}.json changed"


@pytest.mark.parametrize("age, publish", [(1, False), (10800, False), (10801, True)])
def test_only_last_run_matters_for_unchanged_feeds(data: Path, age: int, publish: bool) -> None:
    meta = {"last_run": (NOW - timedelta(seconds=age)).isoformat(), "jobs_found": 100}
    with patch(
        "scripts.check_deploy.fetch", side_effect=[[{"id": "jobs"}], [{"id": "unclear"}], meta]
    ):
        assert bool(deploy_reason(data, NOW)) is publish


def test_missing_or_invalid_live_site_publishes(data: Path) -> None:
    with patch("scripts.check_deploy.fetch", side_effect=URLError("offline")):
        assert deploy_reason(data, NOW)
    with patch("scripts.check_deploy.fetch", side_effect=[[], [], {"last_run": "invalid"}]):
        assert deploy_reason(data, NOW)


@pytest.mark.parametrize("age", [0, 60, 7199])
def test_recent_live_site_holds_changes(
    data: Path, age: int, capsys: pytest.CaptureFixture[str]
) -> None:
    meta = {"last_run": (NOW - timedelta(seconds=age)).isoformat()}
    with patch("scripts.check_deploy.fetch", side_effect=[[], [], meta]):
        assert deploy_reason(data, NOW) is None
    assert "two hours" in capsys.readouterr().out


@pytest.mark.parametrize("feed", [None, {}, "bad JSON", [{}], [None]])
def test_invalid_feed_bypasses_minimum_gap(data: Path, feed: object) -> None:
    with patch("scripts.check_deploy.fetch", side_effect=[feed, [], {"last_run": NOW.isoformat()}]):
        assert "invalid" in (deploy_reason(data, NOW) or "")
