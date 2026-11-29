"""Modal dialogs for GitHub Follower Tracker."""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import tkinter as tk
from pathlib import Path
from tkinter import ttk

from github_follower_tracker.version import (
    APP_NAME,
    APP_VERSION,
    BUILD_NUMBER,
    get_git_commit_hash,
    get_system_info_text,
)

logger = logging.getLogger(__name__)


def open_directory_in_explorer(directory: Path) -> bool:
    """Open a filesystem directory in the OS file manager.

    :param directory: Directory path to open.
    :return: ``True`` if the OS launch succeeded, otherwise ``False``.
    """
    try:
        directory.mkdir(parents=True, exist_ok=True)
        if sys.platform == "win32":
            os.startfile(str(directory))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(directory)])
        else:
            subprocess.Popen(["xdg-open", str(directory)])
        return True
    except OSError:
        logger.exception("Failed to open directory: %s", directory)
        return False


class AboutDialog(tk.Toplevel):
    """Information dialog displaying build traceability and data/log folder shortcuts."""

    def __init__(
        self,
        parent: tk.Misc,
        data_dir: Path,
        log_dir: Path,
        font_ui: tuple[str, int],
        font_mono: tuple[str, int],
    ) -> None:
        """Initialize the About & System Info dialog.

        :param parent: Parent Tk window.
        :param data_dir: Application data directory path.
        :param log_dir: Application log directory path.
        :param font_ui: Default UI font tuple.
        :param font_mono: Monospace font tuple for paths and build metadata.
        """
        super().__init__(parent)
        self._data_dir = data_dir
        self._log_dir = log_dir
        self._font_ui = font_ui
        self._font_mono = font_mono
        self._feedback_var = tk.StringVar(value="")

        self.title(f"About {APP_NAME}")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()

        self._build_ui()
        self._center_on_parent(parent)

    def _build_ui(self) -> None:
        """Construct dialog widgets and layout."""
        container = ttk.Frame(self, padding=16)
        container.pack(fill=tk.BOTH, expand=True)

        ttk.Label(
            container,
            text=APP_NAME,
            font=(self._font_ui[0], 14, "bold"),
        ).pack(anchor="w")

        ttk.Label(
            container,
            text=f"v{APP_VERSION} • Build {BUILD_NUMBER} • {get_git_commit_hash()}",
            font=self._font_mono,
        ).pack(anchor="w", pady=(2, 12))

        info_frame = ttk.LabelFrame(container, text="System & Storage Paths", padding=12)
        info_frame.pack(fill=tk.X, pady=(0, 12))

        info_text = get_system_info_text(self._data_dir, self._log_dir)
        info_widget = tk.Text(
            info_frame,
            height=8,
            width=66,
            font=self._font_mono,
            relief=tk.FLAT,
            wrap=tk.NONE,
            bg="#F5F5F5",
            fg="#1F1F1F",
            padx=6,
            pady=6,
        )
        info_widget.insert("1.0", info_text)
        info_widget.configure(state=tk.DISABLED)
        info_widget.pack(fill=tk.X)

        actions_frame = ttk.Frame(container)
        actions_frame.pack(fill=tk.X, pady=(0, 8))

        ttk.Button(
            actions_frame,
            text="Copy System Info",
            command=self._copy_system_info,
        ).pack(side=tk.LEFT, padx=(0, 8))

        ttk.Button(
            actions_frame,
            text="Open Data Folder",
            command=lambda: open_directory_in_explorer(self._data_dir),
        ).pack(side=tk.LEFT, padx=(0, 8))

        ttk.Button(
            actions_frame,
            text="Open Logs Folder",
            command=lambda: open_directory_in_explorer(self._log_dir),
        ).pack(side=tk.LEFT)

        ttk.Button(
            actions_frame,
            text="Close",
            command=self.destroy,
        ).pack(side=tk.RIGHT)

        ttk.Label(
            container,
            textvariable=self._feedback_var,
            foreground="#0F7B0F",
            font=(self._font_ui[0], 9),
        ).pack(anchor="w")

    def _copy_system_info(self) -> None:
        """Copy formatted system and build metadata to the system clipboard."""
        text = get_system_info_text(self._data_dir, self._log_dir)
        self.clipboard_clear()
        self.clipboard_append(text)
        self.update_idletasks()
        self._feedback_var.set("System information copied to clipboard.")

    def _center_on_parent(self, parent: tk.Misc) -> None:
        """Center this dialog relative to its parent window.

        :param parent: Parent window used as reference coordinates.
        """
        self.update_idletasks()
        width = self.winfo_reqwidth()
        height = self.winfo_reqheight()
        parent_x = parent.winfo_rootx()
        parent_y = parent.winfo_rooty()
        parent_w = parent.winfo_width()
        parent_h = parent.winfo_height()
        pos_x = max(0, parent_x + (parent_w - width) // 2)
        pos_y = max(0, parent_y + (parent_h - height) // 2)
        self.geometry(f"+{pos_x}+{pos_y}")
