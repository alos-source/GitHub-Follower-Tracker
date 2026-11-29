"""GitHub REST API client with pagination, timeouts, and cancellation."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Literal

import requests

from github_follower_tracker.models import UserDetails, validate_github_username
from github_follower_tracker.version import APP_VERSION

API_BASE_URL = "https://api.github.com"
DEFAULT_TIMEOUT_SECONDS = 15.0
PER_PAGE = 100

EndpointType = Literal["followers", "following"]
ProgressCallback = Callable[[int, int], None]

logger = logging.getLogger(__name__)


class GitHubAPIError(Exception):
    """Base exception for GitHub API errors."""


class GitHubRateLimitError(GitHubAPIError):
    """Raised when the GitHub API rate limit is exceeded."""


class GitHubUserNotFoundError(GitHubAPIError):
    """Raised when the requested GitHub user does not exist."""


class FetchCancelledError(GitHubAPIError):
    """Raised when an in-flight API fetch is cancelled by the user."""


class GitHubClient:
    """HTTP client for public GitHub user and network endpoints."""

    def __init__(
        self,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        session: requests.Session | None = None,
    ) -> None:
        """Initialize the GitHub API client.

        :param timeout: Per-request HTTP timeout in seconds.
        :param session: Optional pre-configured ``requests.Session`` (useful for testing).
        """
        self._timeout = timeout
        self._session = session or requests.Session()
        self._session.headers.update(
            {
                "Accept": "application/vnd.github+json",
                "User-Agent": f"GitHubFollowerTracker/{APP_VERSION}",
            }
        )

    def fetch_network_list(
        self,
        username: str,
        endpoint_type: EndpointType,
        cancel_event: threading.Event | None = None,
        on_progress: ProgressCallback | None = None,
    ) -> list[str]:
        """Fetch all paginated logins for a user's followers or following list.

        :param username: GitHub username to query.
        :param endpoint_type: Either ``"followers"`` or ``"following"``.
        :param cancel_event: Optional event checked between page fetches to support cancellation.
        :param on_progress: Optional callback receiving ``(page_number, total_loaded)``.
        :return: List of GitHub logins returned by the endpoint.
        :raises FetchCancelledError: If ``cancel_event`` is set during pagination.
        :raises GitHubRateLimitError: If GitHub returns HTTP 403 or 429.
        :raises GitHubUserNotFoundError: If GitHub returns HTTP 404.
        :raises GitHubAPIError: For other network or HTTP failures.
        """
        clean_username = validate_github_username(username)
        all_logins: list[str] = []
        page = 1

        while True:
            if cancel_event and cancel_event.is_set():
                raise FetchCancelledError("Operation cancelled by user.")

            url = (
                f"{API_BASE_URL}/users/{clean_username}/{endpoint_type}"
                f"?per_page={PER_PAGE}&page={page}"
            )
            response = self._get(url, clean_username)
            data = response.json()
            if not isinstance(data, list):
                raise GitHubAPIError(f"Unexpected response format from {endpoint_type} endpoint.")

            logins = [
                str(item["login"]) for item in data if isinstance(item, dict) and "login" in item
            ]
            all_logins.extend(logins)

            if on_progress:
                on_progress(page, len(all_logins))

            if len(data) < PER_PAGE:
                break
            page += 1

        logger.info(
            "Fetched %d %s for user '%s' across %d page(s).",
            len(all_logins),
            endpoint_type,
            clean_username,
            page,
        )
        return all_logins

    def fetch_user_details(
        self,
        username: str,
        cancel_event: threading.Event | None = None,
    ) -> UserDetails:
        """Fetch detailed public profile statistics for a GitHub user.

        :param username: GitHub username to inspect.
        :param cancel_event: Optional cancellation event checked before the request.
        :return: Populated ``UserDetails`` instance.
        :raises FetchCancelledError: If ``cancel_event`` is set.
        :raises GitHubRateLimitError: If GitHub returns HTTP 403 or 429.
        :raises GitHubUserNotFoundError: If GitHub returns HTTP 404.
        :raises GitHubAPIError: For other network or HTTP failures.
        """
        if cancel_event and cancel_event.is_set():
            raise FetchCancelledError("Operation cancelled by user.")

        clean_username = validate_github_username(username)
        url = f"{API_BASE_URL}/users/{clean_username}"
        response = self._get(url, clean_username)
        payload = response.json()
        if not isinstance(payload, dict):
            raise GitHubAPIError("Unexpected response format from user profile endpoint.")

        details = UserDetails.from_api_payload(payload)
        logger.info(
            "Fetched profile details for user '%s' (score=%d).", clean_username, details.score
        )
        return details

    def _get(self, url: str, username: str) -> requests.Response:
        """Execute a GET request and translate common GitHub HTTP errors.

        :param url: Full GitHub API endpoint URL.
        :param username: Username being queried (used for error context).
        :return: Successful ``requests.Response`` object.
        """
        try:
            response = self._session.get(url, timeout=self._timeout)
        except requests.Timeout as exc:
            logger.warning("GitHub API request timed out for '%s': %s", username, exc)
            raise GitHubAPIError("Request timed out while contacting GitHub.") from exc
        except requests.RequestException as exc:
            logger.warning("GitHub API network error for '%s': %s", username, exc)
            raise GitHubAPIError(f"Network error while contacting GitHub: {exc}") from exc

        if response.status_code in (403, 429):
            reset_hint = _format_rate_limit_reset(response.headers.get("X-RateLimit-Reset"))
            logger.warning("GitHub API rate limit hit (HTTP %d).", response.status_code)
            raise GitHubRateLimitError(
                f"GitHub API rate limit reached.{reset_hint} Showing cached data when available."
            )

        if response.status_code == 404:
            raise GitHubUserNotFoundError(f"GitHub user '{username}' was not found.")

        try:
            response.raise_for_status()
        except requests.HTTPError as exc:
            logger.warning("GitHub API HTTP %d for '%s'.", response.status_code, username)
            raise GitHubAPIError(f"GitHub API returned HTTP {response.status_code}.") from exc

        return response


def _format_rate_limit_reset(reset_header: str | None) -> str:
    """Format the ``X-RateLimit-Reset`` Unix timestamp header into a human-readable hint.

    :param reset_header: Raw header value from GitHub response.
    :return: Formatted reset hint string or empty string.
    """
    if not reset_header:
        return ""
    try:
        reset_dt = datetime.fromtimestamp(int(reset_header), tz=timezone.utc).astimezone()
        return f" Resets at {reset_dt.strftime('%H:%M:%S')}."
    except (ValueError, OSError):
        return ""
