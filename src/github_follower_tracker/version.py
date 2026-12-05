"""Version, build metadata, and system information helpers.

Reads build-time injected metadata from ``_build_info.py`` when available and
falls back cleanly to package metadata and ``dev``/``local`` markers during
unbuilt local runs.
"""

from __future__ import annotations

import platform
import sys
from importlib import metadata as importlib_metadata
from pathlib import Path

APP_NAME = "GitHub Follower Tracker"
APP_SLUG = "GitHubFollowerTracker"
PACKAGE_DIST_NAME = "github-follower-tracker"


def _resolve_fallback_version() -> str:
    """Resolve the package version from installed metadata when unbuilt.

    :return: Installed package version string or ``"0.0.0-dev"``.
    """
    try:
        return importlib_metadata.version(PACKAGE_DIST_NAME)
    except importlib_metadata.PackageNotFoundError:
        return "0.0.0-dev"


try:
    from github_follower_tracker import _build_info  # type: ignore[attr-defined]

    APP_VERSION: str = str(_build_info.VERSION)
    BUILD_NUMBER: str = str(_build_info.BUILD_NUMBER)
    GIT_COMMIT: str = str(_build_info.GIT_COMMIT)
    IS_DIRTY: bool = bool(_build_info.IS_DIRTY)
    GIT_COMMIT_DISPLAY: str = str(_build_info.GIT_COMMIT_DISPLAY)
    BUILD_TIMESTAMP_UTC: str = str(_build_info.BUILD_TIMESTAMP_UTC)
except ImportError:
    APP_VERSION = _resolve_fallback_version()
    BUILD_NUMBER = "local"
    GIT_COMMIT = "dev"
    IS_DIRTY = False
    GIT_COMMIT_DISPLAY = "dev"
    BUILD_TIMESTAMP_UTC = "local"


def get_git_commit_hash() -> str:
    """Return the build-time Git commit display string (including ``-dirty`` if applicable).

    :return: Short Git commit hash (e.g. ``"fd6276a"`` or ``"fd6276a-dirty"``) or ``"dev"``.
    """
    return GIT_COMMIT_DISPLAY


def get_build_label() -> str:
    """Return the compact build label displayed in the status bar.

    :return: Formatted string containing version, build number, and commit hash.
    """
    return f"v{APP_VERSION} • Build {BUILD_NUMBER} • {GIT_COMMIT_DISPLAY}"


def get_system_info_text(data_dir: Path, log_dir: Path) -> str:
    """Format detailed application and runtime diagnostics for clipboard export.

    :param data_dir: Directory where user data and settings are stored.
    :param log_dir: Directory where rotating application log files are written.
    :return: Multi-line diagnostic summary text.
    """
    return "\n".join(
        [
            f"Application: {APP_NAME}",
            f"Version: {APP_VERSION}",
            f"Build: {BUILD_NUMBER}",
            f"Commit: {GIT_COMMIT_DISPLAY}",
            f"Built (UTC): {BUILD_TIMESTAMP_UTC}",
            f"Python: {sys.version.split()[0]} ({platform.python_implementation()})",
            f"OS: {platform.platform()}",
            f"Data Directory: {data_dir}",
            f"Log Directory: {log_dir}",
        ]
    )
