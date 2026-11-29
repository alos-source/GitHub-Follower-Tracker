"""Domain models, validation, and Community Score calculation."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

GITHUB_USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?$")


def validate_github_username(raw_username: str) -> str:
    """Strip and validate a GitHub username.

    :param raw_username: Raw user input string.
    :return: Cleaned valid GitHub username.
    :raises ValueError: If the username is empty or contains invalid characters.
    """
    username = raw_username.strip()
    if not username:
        raise ValueError("Please enter a GitHub username.")
    if not GITHUB_USERNAME_PATTERN.match(username):
        raise ValueError(
            "Invalid GitHub username. Use 1-39 alphanumeric characters or hyphens "
            "(cannot start or end with a hyphen)."
        )
    return username


def _safe_int(value: Any, default: int = 0) -> int:
    """Convert an arbitrary value to an integer with a safe fallback.

    :param value: Input value to parse.
    :param default: Fallback integer if conversion fails.
    :return: Parsed integer or default.
    """
    try:
        return int(value) if value is not None else default
    except (TypeError, ValueError):
        return default


def calculate_community_score(
    followers: int,
    public_repos: int,
    public_gists: int,
    created_at: str,
    site_admin: bool,
    now: datetime | None = None,
) -> int:
    """Calculate the Community Score for a GitHub user.

    :param followers: Number of followers.
    :param public_repos: Number of public repositories.
    :param public_gists: Number of public gists.
    :param created_at: ISO-8601 account creation timestamp (UTC).
    :param site_admin: Whether the account is a GitHub site administrator.
    :param now: Optional reference UTC datetime for deterministic testing.
    :return: Integer Community Score.
    """
    reference_time = now or datetime.now(timezone.utc)
    if reference_time.tzinfo is None:
        reference_time = reference_time.replace(tzinfo=timezone.utc)

    years = 0.0
    if created_at and created_at != "-":
        try:
            normalized = created_at.replace("Z", "+00:00")
            created_dt = datetime.fromisoformat(normalized)
            if created_dt.tzinfo is None:
                created_dt = created_dt.replace(tzinfo=timezone.utc)
            years = max(0.0, (reference_time - created_dt).days / 365.25)
        except ValueError:
            years = 0.0

    score = (
        followers * 2
        + public_repos * 1.5
        + public_gists * 1
        + years * 2
        + (20 if site_admin else 0)
    )
    return int(score)


@dataclass
class UserDetails:
    """Cached public profile details for a single GitHub user."""

    location: str = "-"
    public_repos: int = 0
    public_gists: int = 0
    following: int = 0
    followers: int = 0
    created_at: str = "-"
    site_admin: bool = False
    score: int = 0

    @classmethod
    def from_api_payload(cls, payload: dict[str, Any]) -> UserDetails:
        """Build a UserDetails instance from a GitHub REST API user payload.

        :param payload: Deserialized JSON response from ``/users/{username}``.
        :return: Populated UserDetails instance with computed Community Score.
        """
        followers = _safe_int(payload.get("followers"), 0)
        public_repos = _safe_int(payload.get("public_repos"), 0)
        public_gists = _safe_int(payload.get("public_gists"), 0)
        following = _safe_int(payload.get("following"), 0)
        location = str(payload.get("location") or "-")
        created_at = str(payload.get("created_at") or "-")
        site_admin = bool(payload.get("site_admin", False))
        score = calculate_community_score(
            followers=followers,
            public_repos=public_repos,
            public_gists=public_gists,
            created_at=created_at,
            site_admin=site_admin,
        )
        return cls(
            location=location,
            public_repos=public_repos,
            public_gists=public_gists,
            following=following,
            followers=followers,
            created_at=created_at,
            site_admin=site_admin,
            score=score,
        )

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> UserDetails:
        """Deserialize UserDetails from persisted cache JSON.

        :param data: Dictionary loaded from JSON storage.
        :return: Populated UserDetails instance.
        """
        followers = _safe_int(data.get("followers"), 0)
        public_repos = _safe_int(data.get("public_repos"), 0)
        public_gists = _safe_int(data.get("public_gists"), 0)
        following = _safe_int(data.get("following"), 0)
        location = str(data.get("location") or "-")
        created_at = str(data.get("created_at") or "-")
        site_admin = bool(data.get("site_admin", False))
        score = (
            _safe_int(data.get("score"), 0)
            if "score" in data and data.get("score") not in (None, "-")
            else calculate_community_score(
                followers=followers,
                public_repos=public_repos,
                public_gists=public_gists,
                created_at=created_at,
                site_admin=site_admin,
            )
        )
        return cls(
            location=location,
            public_repos=public_repos,
            public_gists=public_gists,
            following=following,
            followers=followers,
            created_at=created_at,
            site_admin=site_admin,
            score=score,
        )

    def to_dict(self) -> dict[str, Any]:
        """Serialize UserDetails to a JSON-compatible dictionary.

        :return: Dictionary representation for JSON storage.
        """
        return {
            "location": self.location,
            "public_repos": self.public_repos,
            "public_gists": self.public_gists,
            "following": self.following,
            "followers": self.followers,
            "created_at": self.created_at,
            "site_admin": self.site_admin,
            "score": self.score,
        }


@dataclass
class UserNetworkData:
    """Tracked followers, following, and timestamps for a GitHub account."""

    followers: set[str] = field(default_factory=set)
    following: set[str] = field(default_factory=set)
    follower_timestamps: dict[str, str] = field(default_factory=dict)
    following_timestamps: dict[str, str] = field(default_factory=dict)
    last_update: dict[str, str] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> UserNetworkData:
        """Deserialize UserNetworkData from persisted cache JSON.

        :param data: Dictionary loaded from JSON storage.
        :return: Populated UserNetworkData instance.
        """
        return cls(
            followers=set(data.get("followers", []) or []),
            following=set(data.get("following", []) or []),
            follower_timestamps=_coerce_str_dict(data.get("follower_timestamps")),
            following_timestamps=_coerce_str_dict(data.get("following_timestamps")),
            last_update=_coerce_str_dict(data.get("last_update")),
        )

    def to_dict(self) -> dict[str, Any]:
        """Serialize UserNetworkData to a JSON-compatible dictionary.

        :return: Dictionary representation with deterministic sorted lists.
        """
        return {
            "followers": sorted(self.followers),
            "following": sorted(self.following),
            "follower_timestamps": dict(self.follower_timestamps),
            "following_timestamps": dict(self.following_timestamps),
            "last_update": dict(self.last_update),
        }


@dataclass
class AppMetadata:
    """Application UI preferences and session metadata."""

    last_username: str = ""
    window_geometry: str = "1120x780"
    nav_collapsed: bool = False

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AppMetadata:
        """Deserialize AppMetadata from persisted JSON.

        :param data: Metadata dictionary from JSON storage.
        :return: Populated AppMetadata instance.
        """
        return cls(
            last_username=str(data.get("last_username") or ""),
            window_geometry=str(data.get("window_geometry") or "1120x780"),
            nav_collapsed=bool(data.get("nav_collapsed", False)),
        )

    def to_dict(self) -> dict[str, Any]:
        """Serialize AppMetadata to a JSON-compatible dictionary.

        :return: Dictionary representation for JSON storage.
        """
        return {
            "last_username": self.last_username,
            "window_geometry": self.window_geometry,
            "nav_collapsed": self.nav_collapsed,
        }


@dataclass
class TrackerState:
    """Top-level persistent state for the GitHub Follower Tracker."""

    metadata: AppMetadata = field(default_factory=AppMetadata)
    users: dict[str, UserNetworkData] = field(default_factory=dict)
    user_details: dict[str, UserDetails] = field(default_factory=dict)

    def get_or_create_user(self, username: str) -> UserNetworkData:
        """Return existing network data for a username or create an empty record.

        :param username: GitHub username key.
        :return: UserNetworkData for the specified username.
        """
        if username not in self.users:
            self.users[username] = UserNetworkData()
        return self.users[username]


def _coerce_str_dict(raw: Any) -> dict[str, str]:
    """Safely coerce a dict or list of pairs into a string-to-string dict.

    :param raw: Raw value from JSON.
    :return: Dictionary mapping string keys to string values.
    """
    if isinstance(raw, dict):
        return {str(k): str(v) for k, v in raw.items()}
    if isinstance(raw, list):
        try:
            return {str(k): str(v) for k, v in dict(raw).items()}
        except (TypeError, ValueError):
            return {}
    return {}
