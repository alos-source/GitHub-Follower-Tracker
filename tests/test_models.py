"""Unit tests for domain models, validation, sorting, and Community Score."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from github_follower_tracker.models import (
    UserDetails,
    calculate_community_score,
    validate_github_username,
)
from github_follower_tracker.ui.app import parse_timestamp_sort_key


class TestValidateGitHubUsername:
    """Tests for GitHub username validation."""

    def test_valid_username_is_stripped(self) -> None:
        assert validate_github_username("  octo-cat123  ") == "octo-cat123"

    def test_single_character_username(self) -> None:
        assert validate_github_username("a") == "a"

    @pytest.mark.parametrize(
        "invalid",
        ["", "   ", "-leading", "trailing-", "has space", "bad/slash", "a" * 40],
    )
    def test_invalid_usernames_raise(self, invalid: str) -> None:
        with pytest.raises(ValueError):
            validate_github_username(invalid)


class TestCommunityScoreAndUserDetails:
    """Tests for Community Score calculation and API payload normalization."""

    def test_calculate_community_score_deterministic(self) -> None:
        ref_now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        score = calculate_community_score(
            followers=10,
            public_repos=4,
            public_gists=2,
            created_at="2024-01-01T00:00:00Z",
            site_admin=True,
            now=ref_now,
        )
        # 10*2 (20) + 4*1.5 (6) + 2*1 (2) + ~2*2 (4) + 20 = 52
        assert score == 52

    def test_null_location_defaults_to_dash(self) -> None:
        details = UserDetails.from_api_payload(
            {
                "location": None,
                "public_repos": 5,
                "public_gists": 1,
                "following": 10,
                "followers": 20,
                "created_at": "2020-06-01T12:00:00Z",
                "site_admin": False,
            }
        )
        assert details.location == "-"
        assert details.followers == 20
        assert details.score > 0


class TestTimestampSortKey:
    """Tests for type-safe Treeview timestamp sorting."""

    def test_mixed_valid_and_empty_timestamps_sort_without_type_error(self) -> None:
        values = ["2025-05-01 10:00:00", "", "2024-01-01 08:30:00", "invalid"]
        sorted_vals = sorted(values, key=parse_timestamp_sort_key)
        assert sorted_vals[-2:] == ["2024-01-01 08:30:00", "2025-05-01 10:00:00"]
