"""Version, build metadata, and system information helpers."""

from __future__ import annotations

import platform
import subprocess
import sys
from functools import lru_cache
from pathlib import Path

APP_NAME = "GitHub Follower Tracker"
APP_SLUG = "GitHubFollowerTracker"
APP_VERSION = "1.0.0"
BUILD_NUMBER = "2026.11.29.1"


@lru_cache(maxsize=1)
def get_git_commit_hash() -> str:
    """Resolve the short Git commit hash for the current workspace.

    :return: Short commit hash or ``"unknown"`` if Git metadata is unavailable.
    """
    repo_root = Path(__file__).resolve().parents[2]
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            timeout=2,
            check=True,
        )
        commit = result.stdout.strip()
        return commit if commit else "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def get_build_label() -> str:
    """Return the compact build label displayed in the status bar.

    :return: Formatted string containing version, build number, and commit hash.
    """
    return f"v{APP_VERSION} • Build {BUILD_NUMBER} • {get_git_commit_hash()}"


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
            f"Commit: {get_git_commit_hash()}",
            f"Python: {sys.version.split()[0]} ({platform.python_implementation()})",
            f"OS: {platform.platform()}",
            f"Data Directory: {data_dir}",
            f"Log Directory: {log_dir}",
        ]
    )
