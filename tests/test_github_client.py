"""Unit tests for GitHubClient pagination, errors, and cancellation."""

from __future__ import annotations

import threading
from typing import Any
from unittest.mock import MagicMock

import pytest
import requests

from github_follower_tracker.github_client import (
    PER_PAGE,
    FetchCancelledError,
    GitHubClient,
    GitHubRateLimitError,
    GitHubUserNotFoundError,
)


def _make_response(
    status_code: int = 200,
    json_data: Any = None,
    headers: dict[str, str] | None = None,
) -> MagicMock:
    """Create a mock ``requests.Response`` object."""
    resp = MagicMock(spec=requests.Response)
    resp.status_code = status_code
    resp.headers = headers or {}
    resp.json.return_value = json_data
    if status_code >= 400:
        resp.raise_for_status.side_effect = requests.HTTPError(f"HTTP {status_code}")
    else:
        resp.raise_for_status.return_value = None
    return resp


class TestGitHubClient:
    """Tests for GitHubClient network operations."""

    def test_pagination_fetches_multiple_pages(self) -> None:
        page1 = [{"login": f"user_{i}"} for i in range(PER_PAGE)]
        page2 = [{"login": "last_user"}]

        session = MagicMock(spec=requests.Session)
        session.headers = {}
        session.get.side_effect = [
            _make_response(200, page1),
            _make_response(200, page2),
        ]

        progress_updates: list[tuple[int, int]] = []
        client = GitHubClient(session=session)
        logins = client.fetch_network_list(
            "octocat",
            "followers",
            on_progress=lambda page, total: progress_updates.append((page, total)),
        )

        assert len(logins) == PER_PAGE + 1
        assert logins[-1] == "last_user"
        assert progress_updates == [(1, PER_PAGE), (2, PER_PAGE + 1)]

    def test_rate_limit_raises_specific_error(self) -> None:
        session = MagicMock(spec=requests.Session)
        session.headers = {}
        session.get.return_value = _make_response(403, {"message": "rate limit exceeded"})

        client = GitHubClient(session=session)
        with pytest.raises(GitHubRateLimitError):
            client.fetch_network_list("octocat", "followers")

    def test_not_found_raises_specific_error(self) -> None:
        session = MagicMock(spec=requests.Session)
        session.headers = {}
        session.get.return_value = _make_response(404, {"message": "Not Found"})

        client = GitHubClient(session=session)
        with pytest.raises(GitHubUserNotFoundError):
            client.fetch_user_details("nonexistent-user-xyz")

    def test_cancellation_stops_before_request(self) -> None:
        session = MagicMock(spec=requests.Session)
        session.headers = {}
        cancel_event = threading.Event()
        cancel_event.set()

        client = GitHubClient(session=session)
        with pytest.raises(FetchCancelledError):
            client.fetch_network_list("octocat", "following", cancel_event=cancel_event)
        session.get.assert_not_called()

    def test_fetch_user_details_parses_payload(self) -> None:
        session = MagicMock(spec=requests.Session)
        session.headers = {}
        session.get.return_value = _make_response(
            200,
            {
                "location": None,
                "public_repos": 8,
                "public_gists": 2,
                "following": 15,
                "followers": 30,
                "created_at": "2021-01-01T00:00:00Z",
                "site_admin": False,
            },
        )

        client = GitHubClient(session=session)
        details = client.fetch_user_details("octocat")

        assert details.location == "-"
        assert details.public_repos == 8
        assert details.followers == 30
        assert details.score > 0
