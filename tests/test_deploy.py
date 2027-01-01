import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from urllib.error import URLError

import pytest

from indiaok.publication import check_build
from scripts.check_deploy import deploy_reason, publication_reason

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


@pytest.fixture
def build(tmp_path: Path) -> Path:
    card = {
        "id": "lever:firm:1",
        "source": "lever",
        "title": "Editor",
        "company": "Firm",
        "eligibility": "india_ok",
        "evidence": "Remote India",
        "apply_url": "https://example.org/job",
        "first_seen_at": NOW.isoformat(),
    }
    meta = {
        "last_run": NOW.isoformat(),
        "companies_verified": 1,
        "jobs_shown": 1,
        "recent_india_ok": 1,
        "recent_region_ok": 0,
        "recent_unclear": 0,
        "older_shown": 0,
    }
    for name, value in {"jobs": [card], "unclear": [], "older": [], "meta": meta}.items():
        (tmp_path / f"{name}.json").write_text(json.dumps(value), encoding="utf-8")
    return tmp_path


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("last_run", (NOW - timedelta(minutes=21)).isoformat()),
        ("last_run", (NOW + timedelta(minutes=1)).isoformat()),
        ("companies_verified", 0),
        ("jobs_shown", 0),
        ("jobs_shown", 2),
        ("recent_region_ok", 1),
        ("older_shown", 1),
        ("recent_unclear", 1),
    ],
)
def test_invalid_build_cannot_publish(build: Path, field: str, value: object) -> None:
    path = build / "meta.json"
    meta = json.loads(path.read_text())
    meta[field] = value
    path.write_text(json.dumps(meta))
    with pytest.raises(ValueError):
        check_build(build, NOW)


@pytest.mark.parametrize(
    "changes",
    [
        {"source": "ashby", "id": "ashby:example:demo"},
        {"eligibility": "unclear"},
        {"eligibility": "excluded"},
        {"evidence": ""},
        {"apply_url": "javascript:alert(1)"},
        {"apply_url": "https:///job"},
        {"first_seen_at": (NOW - timedelta(days=31)).isoformat()},
        {"posted_at": (NOW + timedelta(seconds=1)).isoformat()},
        {"deadline": NOW.isoformat()},
        {"source": "himalayas", "id": "himalayas:all:1"},
    ],
)
def test_unsafe_cards_cannot_publish(build: Path, changes: dict[str, str]) -> None:
    path = build / "jobs.json"
    (row,) = json.loads(path.read_text())
    path.write_text(json.dumps([row | changes]))
    with pytest.raises(ValueError):
        check_build(build, NOW)


def test_duplicate_across_feeds_cannot_publish(build: Path) -> None:
    (build / "older.json").write_bytes((build / "jobs.json").read_bytes())
    path = build / "meta.json"
    path.write_text(json.dumps(dict(json.loads(path.read_text()), older_shown=1)))
    with pytest.raises(ValueError, match="Duplicate"):
        check_build(build, NOW)


def test_publication_checks_older_window_at_snapshot_time(build: Path) -> None:
    (row,) = json.loads((build / "jobs.json").read_text())
    meta = build / "meta.json"
    meta.write_text(json.dumps(dict(json.loads(meta.read_text()), older_shown=1)))
    older = build / "older.json"
    row["id"] = "lever:firm:2"
    for days in (30, 31, 60, 61):
        row["posted_at"] = (NOW - timedelta(days=days)).isoformat()
        older.write_text(json.dumps([row]))
        if days in (31, 60):
            check_build(build, NOW + timedelta(minutes=5))
        else:
            with pytest.raises(ValueError):
                check_build(build, NOW)


def test_valid_build_preserves_push_and_schedule_rules(build: Path) -> None:
    with patch("scripts.check_deploy.fetch", side_effect=URLError("offline")) as fetch:
        assert publication_reason(build, NOW, push=True)
        fetch.assert_not_called()
        assert "unavailable" in publication_reason(build, NOW, push=False)
    with patch("scripts.check_deploy.fetch", side_effect=[[], [], {"last_run": NOW.isoformat()}]):
        assert publication_reason(build, NOW, push=False) is None
