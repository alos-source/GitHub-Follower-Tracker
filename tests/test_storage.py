"""Unit tests for persistent JSON storage, migration, and corrupt recovery."""

from __future__ import annotations

import json
from pathlib import Path

from github_follower_tracker.models import TrackerState, UserDetails
from github_follower_tracker.storage import DATA_FILE_NAME, StorageRepository


class TestStorageRepository:
    """Tests for StorageRepository load, save, migration, and corruption handling."""

    def test_save_and_load_roundtrip(self, tmp_path: Path) -> None:
        repo = StorageRepository(data_dir=tmp_path, legacy_search_dirs=[])
        state = TrackerState()
        state.metadata.last_username = "octocat"
        state.metadata.window_geometry = "1024x768+10+20"
        state.metadata.nav_collapsed = True

        user_data = state.get_or_create_user("octocat")
        user_data.followers = {"alice", "bob"}
        user_data.following = {"bob", "charlie"}
        user_data.follower_timestamps = {"alice": "2026-01-01 12:00:00"}
        user_data.last_update = {"followers": "2026-01-01 12:00:00"}

        state.user_details["alice"] = UserDetails(
            location="Berlin",
            public_repos=12,
            public_gists=3,
            following=5,
            followers=40,
            created_at="2020-01-01T00:00:00Z",
            site_admin=False,
            score=113,
        )

        repo.save(state)
        loaded, warning = repo.load()

        assert warning is None
        assert loaded.metadata.last_username == "octocat"
        assert loaded.metadata.window_geometry == "1024x768+10+20"
        assert loaded.metadata.nav_collapsed is True
        assert loaded.users["octocat"].followers == {"alice", "bob"}
        assert loaded.users["octocat"].following == {"bob", "charlie"}
        assert loaded.user_details["alice"].location == "Berlin"
        assert loaded.user_details["alice"].score == 113

    def test_legacy_migration_is_lossless(self, tmp_path: Path) -> None:
        legacy_dir = tmp_path / "legacy"
        appdata_dir = tmp_path / "appdata"
        legacy_dir.mkdir()

        legacy_file = legacy_dir / DATA_FILE_NAME
        legacy_payload = {
            "_metadata": {"last_username": "legacyuser"},
            "users": {
                "legacyuser": {
                    "followers": ["u1", "u2"],
                    "following": ["u2"],
                    "follower_timestamps": {"u1": "2025-01-01 00:00:00"},
                    "following_timestamps": {},
                    "last_update": {"followers": "2025-01-01 00:00:00"},
                }
            },
            "user_details": {},
        }
        legacy_file.write_text(json.dumps(legacy_payload), encoding="utf-8")

        repo = StorageRepository(data_dir=appdata_dir, legacy_search_dirs=[legacy_dir])
        loaded, warning = repo.load()

        assert warning is None
        assert legacy_file.exists()  # Original legacy file preserved
        assert repo.data_file.exists()
        assert loaded.metadata.last_username == "legacyuser"
        assert loaded.users["legacyuser"].followers == {"u1", "u2"}

    def test_corrupt_json_is_backed_up_and_reset(self, tmp_path: Path) -> None:
        repo = StorageRepository(data_dir=tmp_path, legacy_search_dirs=[])
        repo.data_file.write_text("{not valid json", encoding="utf-8")

        loaded, warning = repo.load()

        assert warning is not None
        assert ".corrupt" in warning
        assert loaded.users == {}
        corrupt_backups = list(tmp_path.glob("*.corrupt"))
        assert len(corrupt_backups) == 1
