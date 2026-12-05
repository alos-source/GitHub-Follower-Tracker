"""Persistent JSON storage with %LocalAppData% paths, migration, and atomic saves."""

from __future__ import annotations

import json
import logging
import os
import shutil
import sys
import threading
from datetime import datetime
from pathlib import Path

from github_follower_tracker.models import (
    AppMetadata,
    TrackerState,
    UserDetails,
    UserNetworkData,
)
from github_follower_tracker.version import APP_SLUG

DATA_FILE_NAME = "github_tracker_data.json"

logger = logging.getLogger(__name__)


def get_app_data_dir() -> Path:
    """Resolve and ensure the per-user application data directory.

    On Windows this resolves to ``%LocalAppData%\\GitHubFollowerTracker``.
    On other platforms it falls back to ``~/.local/share/GitHubFollowerTracker``.

    :return: Path to the application data directory.
    """
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        base_dir = Path(local_app_data) / APP_SLUG
    else:
        base_dir = Path.home() / ".local" / "share" / APP_SLUG
    base_dir.mkdir(parents=True, exist_ok=True)
    return base_dir


def get_log_dir(data_dir: Path | None = None) -> Path:
    """Resolve and ensure the application log directory.

    :param data_dir: Optional base data directory override.
    :return: Path to the logs directory.
    """
    base = data_dir or get_app_data_dir()
    log_dir = base / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    return log_dir


def _default_legacy_search_dirs() -> list[Path]:
    """Return candidate directories for one-time legacy data file migration.

    Handles both unfrozen source runs and frozen PyInstaller executables safely.

    :return: Ordered list of directories to inspect for a legacy data file.
    """
    if getattr(sys, "frozen", False):
        app_dir = Path(sys.executable).resolve().parent
    else:
        app_dir = Path(__file__).resolve().parents[2]
    return [Path.cwd(), app_dir]


class StorageRepository:
    """Thread-safe JSON repository with legacy migration and atomic writes."""

    def __init__(
        self,
        data_dir: Path | None = None,
        legacy_search_dirs: list[Path] | None = None,
    ) -> None:
        """Initialize the storage repository.

        :param data_dir: Directory where the primary data file is stored.
        :param legacy_search_dirs: Optional directories to check for one-time legacy migration.
        """
        self._data_dir = data_dir or get_app_data_dir()
        self._data_dir.mkdir(parents=True, exist_ok=True)
        self._data_file = self._data_dir / DATA_FILE_NAME
        self._legacy_search_dirs = (
            legacy_search_dirs
            if legacy_search_dirs is not None
            else _default_legacy_search_dirs()
        )
        self._lock = threading.RLock()

    @property
    def data_dir(self) -> Path:
        """Return the active application data directory.

        :return: Path to the data directory.
        """
        return self._data_dir

    @property
    def data_file(self) -> Path:
        """Return the path to the JSON data file.

        :return: Path to ``github_tracker_data.json``.
        """
        return self._data_file

    def migrate_legacy_if_needed(self) -> Path | None:
        """Perform a one-time lossless copy of a legacy data file into AppData.

        :return: Source path if migration occurred, otherwise ``None``.
        """
        with self._lock:
            if self._data_file.exists():
                return None

            seen: set[Path] = set()
            for search_dir in self._legacy_search_dirs:
                candidate = (search_dir / DATA_FILE_NAME).resolve()
                if candidate in seen or candidate == self._data_file.resolve():
                    continue
                seen.add(candidate)
                if candidate.is_file():
                    shutil.copy2(candidate, self._data_file)
                    logger.info(
                        "Migrated legacy data file from %s to %s",
                        candidate,
                        self._data_file,
                    )
                    return candidate
            return None

    def load(self) -> tuple[TrackerState, str | None]:
        """Load tracker state from disk, migrating legacy files and handling corruption.

        :return: Tuple of ``(TrackerState, warning_message_or_none)``.
        """
        with self._lock:
            self.migrate_legacy_if_needed()

            if not self._data_file.exists():
                logger.info("No existing data file at %s; starting fresh.", self._data_file)
                return TrackerState(), None

            try:
                raw_text = self._data_file.read_text(encoding="utf-8")
                payload = json.loads(raw_text)
                if not isinstance(payload, dict):
                    raise ValueError("Root JSON payload must be an object.")
            except (OSError, json.JSONDecodeError, ValueError) as exc:
                backup_path = self._backup_corrupt_file()
                logger.exception("Failed to load data file %s: %s", self._data_file, exc)
                warning = (
                    f"Stored data could not be loaded ({exc}). "
                    f"Backed up corrupt file to {backup_path.name} and reset to defaults."
                    if backup_path
                    else f"Stored data could not be loaded ({exc}). Reset to defaults."
                )
                return TrackerState(), warning

            metadata = AppMetadata.from_dict(payload.get("_metadata", {}) or {})
            users: dict[str, UserNetworkData] = {}
            for username, user_payload in (payload.get("users", {}) or {}).items():
                if isinstance(user_payload, dict):
                    users[str(username)] = UserNetworkData.from_dict(user_payload)

            user_details: dict[str, UserDetails] = {}
            for login, details_payload in (payload.get("user_details", {}) or {}).items():
                if isinstance(details_payload, dict):
                    user_details[str(login)] = UserDetails.from_dict(details_payload)

            logger.info(
                "Loaded state from %s (%d tracked accounts, %d cached user profiles).",
                self._data_file,
                len(users),
                len(user_details),
            )
            return TrackerState(metadata=metadata, users=users, user_details=user_details), None

    def save(self, state: TrackerState) -> None:
        """Persist tracker state atomically to UTF-8 JSON.

        :param state: Current application state to write.
        :raises OSError: If writing or replacing the target file fails.
        """
        with self._lock:
            payload = {
                "_metadata": state.metadata.to_dict(),
                "users": {
                    username: network_data.to_dict()
                    for username, network_data in state.users.items()
                },
                "user_details": {
                    login: details.to_dict() for login, details in state.user_details.items()
                },
            }
            tmp_path = self._data_file.with_suffix(".json.tmp")
            serialized = json.dumps(payload, indent=4, ensure_ascii=False)
            tmp_path.write_text(serialized, encoding="utf-8")
            os.replace(tmp_path, self._data_file)
            logger.debug("Saved tracker state to %s", self._data_file)

    def _backup_corrupt_file(self) -> Path | None:
        """Rename a corrupted data file with a timestamped ``.corrupt`` suffix.

        :return: Path to the backup file if created, otherwise ``None``.
        """
        if not self._data_file.exists():
            return None
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_path = self._data_file.with_name(f"{self._data_file.name}.{timestamp}.corrupt")
        try:
            shutil.move(str(self._data_file), str(backup_path))
            return backup_path
        except OSError:
            logger.exception("Could not move corrupt data file to %s", backup_path)
            return None
