"""Logging configuration with rotating file output."""

from __future__ import annotations

import logging
import platform
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from github_follower_tracker.version import APP_NAME, APP_VERSION, BUILD_NUMBER, get_git_commit_hash

LOG_FILE_NAME = "tracker.log"
MAX_LOG_BYTES = 2 * 1024 * 1024
LOG_BACKUP_COUNT = 3


def configure_logging(log_dir: Path, level: int = logging.INFO) -> Path:
    """Configure root logging with a rotating UTF-8 file handler.

    :param log_dir: Directory where log files will be created.
    :param level: Minimum logging level to record.
    :return: Full path to the active log file.
    """
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / LOG_FILE_NAME

    root_logger = logging.getLogger()
    root_logger.setLevel(level)

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    if not any(
        isinstance(handler, RotatingFileHandler) and Path(handler.baseFilename) == log_path
        for handler in root_logger.handlers
    ):
        file_handler = RotatingFileHandler(
            log_path,
            maxBytes=MAX_LOG_BYTES,
            backupCount=LOG_BACKUP_COUNT,
            encoding="utf-8",
        )
        file_handler.setFormatter(formatter)
        root_logger.addHandler(file_handler)

    logger = logging.getLogger(__name__)
    logger.info(
        "Starting %s v%s (Build %s, Commit %s) on Python %s / %s",
        APP_NAME,
        APP_VERSION,
        BUILD_NUMBER,
        get_git_commit_hash(),
        sys.version.split()[0],
        platform.platform(),
    )
    return log_path
