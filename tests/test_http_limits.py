from collections.abc import Iterator
from email.message import Message
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError

import pytest

from indiaok.models import Company
from indiaok.sources import LIVE_DATA, aggregators, get_json, workable
from scripts.check_deploy import fetch


@pytest.fixture(autouse=True)
def offline() -> Iterator[None]:
    with (
        patch("indiaok.sources.Host.wait"),
        patch("http.client.HTTPConnection.connect", side_effect=AssertionError("Network disabled")),
    ):
        yield


@pytest.mark.parametrize(
    "url",
    ["http://example.org", "file:///jobs", "https://user@example.org", "https://example.org:8080"],
)
def test_only_https_endpoints(url: str) -> None:
    with patch("indiaok.sources.urlopen") as request, pytest.raises(ValueError, match="HTTPS"):
        get_json(url)
    request.assert_not_called()


@pytest.mark.parametrize(
    "url", [aggregators.URLS["jobiba"], f"{LIVE_DATA}/meta.json", workable.URL.format("example")]
)
@pytest.mark.parametrize(
    "target", ["/moved", "http://example.org/jobs", "https://elsewhere.example/list"]
)
def test_redirect_is_blocked_before_second_request(url: str, target: str) -> None:
    headers = Message()
    headers["Location"] = target
    redirect = MagicMock(code=302, msg="Moved", headers=headers)
    # Exercise the real urllib redirect handling without opening a socket.
    with patch("urllib.request.HTTPSHandler.https_open", return_value=redirect) as send:
        with pytest.raises(HTTPError, match="302"):
            get_json(url)
        send.assert_called_once()
        redirect.read.assert_not_called()


def test_workable_widget_keeps_throttle_and_credentials_scoped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SMARTRECRUITERS_API_KEY", "test-only")
    monkeypatch.setenv("HIMALAYAS_API_KEY", "test-only")
    with patch("indiaok.sources.Host.wait") as wait, patch("indiaok.sources.urlopen") as send:
        response = send.return_value.__enter__.return_value
        response.getheader.return_value = None
        response.read.return_value = b'{"jobs":[]}'
        assert get_json(workable.URL.format("example")) == {"jobs": []}
    wait.assert_called_once_with(2)
    send.assert_called_once()
    headers = {name.lower() for name, _ in send.call_args.args[0].header_items()}
    assert headers.isdisjoint({"authorization", "x-smarttoken"})


@pytest.mark.parametrize("length", ["5", "-1", "unknown"])
def test_bad_declared_size_is_rejected_before_reading(length: str) -> None:
    with patch("indiaok.sources.MAX_RESPONSE_BYTES", 4), patch("indiaok.sources.urlopen") as send:
        response = send.return_value.__enter__.return_value
        response.getheader.return_value = length
        with pytest.raises(ValueError):
            get_json(aggregators.URLS["jobiba"])
        response.read.assert_not_called()
        send.assert_called_once()


@pytest.mark.parametrize("length", [None, "1"])
def test_actual_size_capped_even_without_reliable_header(length: str | None) -> None:
    with patch("indiaok.sources.MAX_RESPONSE_BYTES", 4), patch("indiaok.sources.urlopen") as send:
        response = send.return_value.__enter__.return_value
        response.getheader.return_value = length
        response.read.return_value = b"[123]"
        with pytest.raises(ValueError, match="size limit"):
            fetch("jobs")
        response.read.assert_called_once_with(5)
        send.assert_called_once()
        assert send.call_args.args[0].get_header("Cache-control") == "no-cache"
        assert send.call_args.kwargs["timeout"] == 10


def test_accept_limit_and_reject_truncated_valid_json() -> None:
    with patch("indiaok.sources.MAX_RESPONSE_BYTES", 4), patch("indiaok.sources.urlopen") as send:
        response = send.return_value.__enter__.return_value
        response.getheader.return_value = "4"
        response.read.return_value = b"[12]"
        assert get_json(aggregators.URLS["jobicy"]) == [12]
        response.read.return_value = b"[]"
        with pytest.raises(ValueError, match="Incomplete response"):
            get_json(aggregators.URLS["jobicy"])


@pytest.mark.parametrize(
    "board", [Company("Jobiba.com", "jobiba", "all"), Company("Jobicy", "jobicy", "all")]
)
def test_distinct_cursors_still_have_bounds(board: Company) -> None:
    def page(cursor: str) -> dict[str, object]:
        return {
            "count": 0,
            "jobs": [],
            "next_url": f"{aggregators.JOBIBA_FEED}/after-123-{cursor}.json",
            "hasMore": True,
            "nextCursor": cursor,
        }

    get = MagicMock(side_effect=[page(str(i)) for i in range(aggregators.MAX_CURSOR_PAGES)])
    with pytest.raises(ValueError, match="page limit"):
        aggregators.fetch(board, get)
    assert get.call_count == aggregators.MAX_CURSOR_PAGES
    oversized = MagicMock(return_value=page("a" * (aggregators.MAX_CURSOR_LENGTH + 1)))
    with pytest.raises(ValueError, match="cursor"):
        aggregators.fetch(board, oversized)
    oversized.assert_called_once()


def test_cursor_limit_includes_url_encoding() -> None:
    board = Company("Jobicy", "jobicy", "all")
    page = {"jobs": [], "hasMore": True, "nextCursor": "+" * 500}
    with pytest.raises(ValueError, match="Oversized Jobicy"):
        aggregators.fetch(board, lambda _: page)


@pytest.mark.parametrize(
    "state",
    [
        {},
        {"nextCursor": "valid"},
        {"hasMore": None},
        {"hasMore": 0},
        {"hasMore": "false"},
        {"hasMore": True},
        {"hasMore": False, "nextCursor": "still-more"},
    ],
)
def test_jobicy_malformed_pagination_fails_the_whole_read(state: dict[str, object]) -> None:
    get = MagicMock(
        side_effect=[
            {"jobs": [], "hasMore": True, "nextCursor": "next"},
            {"jobs": [], **state},
        ]
    )
    with pytest.raises(ValueError, match="Jobicy"):
        aggregators.fetch(Company("Jobicy", "jobicy", "all"), get)
    assert get.call_count == 2


@pytest.mark.parametrize("state", [{}, {"nextCursor": None}, {"nextCursor": ""}])
def test_jobicy_explicit_last_page(state: dict[str, object]) -> None:
    page = {"jobs": [], "hasMore": False, **state}
    assert aggregators.fetch(Company("Jobicy", "jobicy", "all"), lambda _: page) == []
