"""Unit tests for build metadata injection and version formatting."""

from __future__ import annotations

from pathlib import Path

from github_follower_tracker.version import get_build_label, get_system_info_text


def test_build_label_contains_version_build_and_commit() -> None:
    label = get_build_label()
    assert label.startswith("v")
    assert "Build " in label
    assert label.count("•") == 2


def test_system_info_text_contains_required_fields(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    log_dir = tmp_path / "logs"
    info = get_system_info_text(data_dir, log_dir)

    assert "Application: GitHub Follower Tracker" in info
    assert "Version:" in info
    assert "Build:" in info
    assert "Commit:" in info
    assert "Built (UTC):" in info
    assert str(data_dir) in info
    assert str(log_dir) in info
