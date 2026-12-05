"""Main Windows 11-styled Tkinter desktop application for GitHub Follower Tracker."""

from __future__ import annotations

import argparse
import ctypes
import logging
import sys
import threading
import tkinter as tk
import webbrowser
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from tkinter import font as tkfont
from tkinter import messagebox, ttk
from typing import Any, Literal

from github_follower_tracker.github_client import (
    EndpointType,
    FetchCancelledError,
    GitHubAPIError,
    GitHubClient,
    GitHubRateLimitError,
    GitHubUserNotFoundError,
)
from github_follower_tracker.logging_config import configure_logging
from github_follower_tracker.models import (
    TrackerState,
    UserDetails,
    validate_github_username,
)
from github_follower_tracker.storage import StorageRepository, get_log_dir
from github_follower_tracker.ui.dialogs import AboutDialog
from github_follower_tracker.version import APP_NAME, get_build_label, get_system_info_text

ViewName = Literal["followers", "following", "not_following_back"]

# Win11 Light Neutral & Semantic Accent Palette
COLOR_SURFACE = "#F3F3F3"
COLOR_NAV_BG = "#EBEBEB"
COLOR_NAV_ACTIVE_BG = "#DCEAF7"
COLOR_NAV_HOVER_BG = "#E2E2E2"
COLOR_ACCENT = "#0067C0"
COLOR_ACCENT_TEXT = "#004E8C"
COLOR_TEXT = "#1B1B1B"
COLOR_TEXT_MUTED = "#5C5C5C"
COLOR_ERROR = "#C42B1C"
COLOR_BORDER = "#D9D9D9"
COLOR_NEW_ROW_BG = "#FFF4CE"
COLOR_STATUS_BG = "#E9E9E9"

NAV_WIDTH_EXPANDED = 210
NAV_WIDTH_COLLAPSED = 56

logger = logging.getLogger(__name__)


def enable_windows_high_dpi() -> None:
    """Enable Per-Monitor V2 High-DPI awareness on Windows."""
    if sys.platform != "win32":
        return
    try:
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except (AttributeError, OSError):
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except (AttributeError, OSError):
            logger.debug("Could not enable Windows High-DPI awareness.")


def parse_timestamp_sort_key(value: str) -> tuple[int, datetime | str]:
    """Build a type-safe sort key for ISO timestamp column cells.

    Empty or unparseable cells sort consistently without raising ``TypeError``.

    :param value: Raw timestamp string displayed in the Treeview cell.
    :return: Tuple sortable across both valid timestamps and fallback strings.
    """
    cleaned = value.strip()
    if cleaned:
        try:
            return (1, datetime.fromisoformat(cleaned))
        except ValueError:
            pass
    return (0, datetime.min)


class FollowerTrackerApp:
    """Main Tkinter desktop application controller and view."""

    def __init__(
        self,
        root: tk.Tk,
        storage: StorageRepository,
        client: GitHubClient,
    ) -> None:
        """Initialize the application window, state, and UI components.

        :param root: Root ``tk.Tk`` instance.
        :param storage: Persistent storage repository.
        :param client: GitHub REST API client.
        """
        self._root = root
        self._storage = storage
        self._client = client
        self._log_dir = get_log_dir(storage.data_dir)

        self._state: TrackerState = TrackerState()
        self._active_view: ViewName = "followers"
        self._nav_collapsed: bool = False
        self._new_logins: set[str] = set()
        self._selected_login: str | None = None
        self._is_busy: bool = False
        self._cancel_event: threading.Event | None = None
        self._sort_state: dict[str, bool] = {}

        # Font selection
        self._font_ui_family = self._pick_font(["Segoe UI Variable", "Segoe UI", "Arial"])
        self._font_mono_family = self._pick_font(["Cascadia Mono", "Consolas", "Courier New"])
        self._font_ui = (self._font_ui_family, 10)
        self._font_ui_bold = (self._font_ui_family, 10, "bold")
        self._font_heading = (self._font_ui_family, 13, "bold")
        self._font_mono = (self._font_mono_family, 9)

        # Tk variables
        self._username_var = tk.StringVar()
        self._validation_var = tk.StringVar()
        self._filter_var = tk.StringVar()
        self._view_title_var = tk.StringVar(value="Followers")
        self._followers_count_var = tk.StringVar(value="Followers: 0")
        self._following_count_var = tk.StringVar(value="Following: 0")
        self._not_back_count_var = tk.StringVar(value="Not following back: 0")
        self._last_update_var = tk.StringVar(value="Last update: -")
        self._status_var = tk.StringVar(value="Ready")
        self._detail_header_var = tk.StringVar(value="Select a user to inspect details")

        self._detail_vars: dict[str, tk.StringVar] = {
            "location": tk.StringVar(value="-"),
            "public_repos": tk.StringVar(value="-"),
            "public_gists": tk.StringVar(value="-"),
            "followers": tk.StringVar(value="-"),
            "following": tk.StringVar(value="-"),
            "created_at": tk.StringVar(value="-"),
            "site_admin": tk.StringVar(value="-"),
            "score": tk.StringVar(value="-"),
        }

        # Widget references initialized during UI build
        self._nav_frame: tk.Frame | None = None
        self._nav_items: dict[ViewName, dict[str, Any]] = {}
        self._nav_toggle_btn: tk.Button | None = None
        self._about_nav_btn: tk.Button | None = None
        self._username_entry: ttk.Entry | None = None
        self._refresh_current_btn: ttk.Button | None = None
        self._refresh_all_btn: ttk.Button | None = None
        self._cancel_btn: ttk.Button | None = None
        self._progress_bar: ttk.Progressbar | None = None
        self._tree: ttk.Treeview | None = None
        self._fetch_details_btn: ttk.Button | None = None
        self._open_profile_btn: ttk.Button | None = None

        self._configure_root()
        self._configure_styles()
        self._load_initial_state()
        self._build_layout()
        self._apply_nav_state()
        self._refresh_view_from_cache()

    def _pick_font(self, candidates: list[str]) -> str:
        """Select the first available font family from a prioritized list.

        :param candidates: Ordered list of preferred font family names.
        :return: First installed font family name, or the last fallback.
        """
        available = set(tkfont.families(self._root))
        for name in candidates:
            if name in available:
                return name
        return candidates[-1]

    def _configure_root(self) -> None:
        """Configure root window title, minimum size, background, and close handler."""
        self._root.title(APP_NAME)
        self._root.minsize(960, 680)
        self._root.configure(bg=COLOR_SURFACE)
        self._root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _configure_styles(self) -> None:
        """Configure ttk styles for a clean Windows 11 appearance."""
        style = ttk.Style(self._root)
        if "vista" in style.theme_names():
            style.theme_use("vista")
        elif "clam" in style.theme_names():
            style.theme_use("clam")

        style.configure(".", font=self._font_ui, background=COLOR_SURFACE, foreground=COLOR_TEXT)
        style.configure("TFrame", background=COLOR_SURFACE)
        style.configure("TLabel", background=COLOR_SURFACE, foreground=COLOR_TEXT)
        style.configure("Muted.TLabel", background=COLOR_SURFACE, foreground=COLOR_TEXT_MUTED)
        style.configure("Error.TLabel", background=COLOR_SURFACE, foreground=COLOR_ERROR)
        style.configure("Heading.TLabel", font=self._font_heading, background=COLOR_SURFACE)
        style.configure("TLabelframe", background=COLOR_SURFACE)
        style.configure("TLabelframe.Label", background=COLOR_SURFACE, font=self._font_ui_bold)
        style.configure("Primary.TButton", font=self._font_ui_bold)
        style.configure("Treeview", font=self._font_ui, rowheight=26)
        style.configure("Treeview.Heading", font=self._font_ui_bold)

    def _load_initial_state(self) -> None:
        """Load persisted application state and restore window geometry."""
        state, warning = self._storage.load()
        self._state = state
        self._nav_collapsed = state.metadata.nav_collapsed
        if state.metadata.last_username:
            self._username_var.set(state.metadata.last_username)

        try:
            self._root.geometry(state.metadata.window_geometry)
        except tk.TclError:
            self._root.geometry("1120x780")

        if warning:
            self._root.after(150, lambda: messagebox.showwarning("Data Recovery", warning))

    def _build_layout(self) -> None:
        """Build the 3-part Windows 11 layout: navigation rail, workspace, and status bar."""
        self._root.grid_rowconfigure(0, weight=1)
        self._root.grid_rowconfigure(1, weight=0)
        self._root.grid_columnconfigure(0, weight=0)
        self._root.grid_columnconfigure(1, weight=1)

        self._build_navigation_rail()
        self._build_workspace()
        self._build_status_bar()

    def _build_navigation_rail(self) -> None:
        """Build the collapsible left navigation rail with Win11 active indicator."""
        nav = tk.Frame(self._root, bg=COLOR_NAV_BG, width=NAV_WIDTH_EXPANDED)
        nav.grid(row=0, column=0, sticky="nsew")
        nav.grid_propagate(False)
        self._nav_frame = nav

        # Collapse/expand button
        self._nav_toggle_btn = tk.Button(
            nav,
            text="☰  Navigation",
            anchor="w",
            font=self._font_ui_bold,
            bg=COLOR_NAV_BG,
            fg=COLOR_TEXT,
            activebackground=COLOR_NAV_HOVER_BG,
            relief=tk.FLAT,
            bd=0,
            padx=12,
            pady=10,
            cursor="hand2",
            command=self._toggle_navigation,
        )
        self._nav_toggle_btn.pack(fill=tk.X, pady=(8, 8))

        nav_definitions: list[tuple[ViewName, str, str]] = [
            ("followers", "👥", "Followers"),
            ("following", "➡", "Following"),
            ("not_following_back", "⚠", "Not Following Back"),
        ]

        for view_key, icon, label in nav_definitions:
            row_frame = tk.Frame(nav, bg=COLOR_NAV_BG, height=40)
            row_frame.pack(fill=tk.X, padx=6, pady=2)
            row_frame.pack_propagate(False)

            indicator = tk.Frame(row_frame, bg=COLOR_NAV_BG, width=4)
            indicator.pack(side=tk.LEFT, fill=tk.Y, pady=6)

            button = tk.Button(
                row_frame,
                text=f" {icon}   {label}",
                anchor="w",
                font=self._font_ui,
                bg=COLOR_NAV_BG,
                fg=COLOR_TEXT,
                activebackground=COLOR_NAV_ACTIVE_BG,
                relief=tk.FLAT,
                bd=0,
                padx=8,
                cursor="hand2",
                command=lambda key=view_key: self._select_view(key),
            )
            button.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

            self._nav_items[view_key] = {
                "frame": row_frame,
                "indicator": indicator,
                "button": button,
                "icon": icon,
                "label": label,
            }

        # Spacer pushes About button to the bottom of the navigation rail
        tk.Frame(nav, bg=COLOR_NAV_BG).pack(fill=tk.BOTH, expand=True)

        self._about_nav_btn = tk.Button(
            nav,
            text=" ⓘ   About & Info",
            anchor="w",
            font=self._font_ui,
            bg=COLOR_NAV_BG,
            fg=COLOR_TEXT,
            activebackground=COLOR_NAV_HOVER_BG,
            relief=tk.FLAT,
            bd=0,
            padx=12,
            pady=10,
            cursor="hand2",
            command=self._open_about_dialog,
        )
        self._about_nav_btn.pack(fill=tk.X, padx=6, pady=(4, 12))

    def _build_workspace(self) -> None:
        """Build the main workspace with username bar, table, and user detail panel."""
        workspace = ttk.Frame(self._root, padding=16)
        workspace.grid(row=0, column=1, sticky="nsew")
        workspace.grid_rowconfigure(3, weight=1)
        workspace.grid_columnconfigure(0, weight=1)

        # Row 0: Username input & action bar
        top_bar = ttk.Frame(workspace)
        top_bar.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        top_bar.grid_columnconfigure(1, weight=1)

        ttk.Label(top_bar, text="GitHub Username:", font=self._font_ui_bold).grid(
            row=0, column=0, sticky="w", padx=(0, 8)
        )

        self._username_entry = ttk.Entry(top_bar, textvariable=self._username_var, width=28)
        self._username_entry.grid(row=0, column=1, sticky="ew", padx=(0, 8))
        self._username_entry.bind("<Return>", lambda _event: self._on_username_submit())
        self._username_var.trace_add("write", lambda *_: self._validation_var.set(""))

        self._refresh_current_btn = ttk.Button(
            top_bar,
            text="Refresh View",
            style="Primary.TButton",
            command=self._on_refresh_current,
        )
        self._refresh_current_btn.grid(row=0, column=2, padx=(0, 8))

        self._refresh_all_btn = ttk.Button(
            top_bar,
            text="Refresh All",
            command=self._on_refresh_all,
        )
        self._refresh_all_btn.grid(row=0, column=3, padx=(0, 8))

        self._cancel_btn = ttk.Button(
            top_bar,
            text="Cancel",
            command=self._on_cancel_fetch,
            state=tk.DISABLED,
        )
        self._cancel_btn.grid(row=0, column=4)

        # Inline validation label directly under the username field
        ttk.Label(
            top_bar,
            textvariable=self._validation_var,
            style="Error.TLabel",
            font=(self._font_ui_family, 9),
        ).grid(row=1, column=1, columnspan=4, sticky="w", pady=(2, 0))

        # Row 1: View header, filter box, and progress indicator
        header_row = ttk.Frame(workspace)
        header_row.grid(row=1, column=0, sticky="ew", pady=(4, 8))
        header_row.grid_columnconfigure(0, weight=1)

        ttk.Label(header_row, textvariable=self._view_title_var, style="Heading.TLabel").grid(
            row=0, column=0, sticky="w"
        )

        filter_frame = ttk.Frame(header_row)
        filter_frame.grid(row=0, column=1, sticky="e")

        ttk.Label(filter_frame, text="Filter:", style="Muted.TLabel").pack(
            side=tk.LEFT, padx=(0, 6)
        )
        filter_entry = ttk.Entry(filter_frame, textvariable=self._filter_var, width=22)
        filter_entry.pack(side=tk.LEFT)
        self._filter_var.trace_add("write", lambda *_: self._refresh_view_from_cache())

        self._progress_bar = ttk.Progressbar(workspace, mode="indeterminate", length=200)
        self._progress_bar.grid(row=2, column=0, sticky="ew", pady=(0, 8))
        self._progress_bar.grid_remove()

        # Row 3: Treeview table + scrollbar
        tree_frame = ttk.Frame(workspace)
        tree_frame.grid(row=3, column=0, sticky="nsew", pady=(0, 8))
        tree_frame.grid_rowconfigure(0, weight=1)
        tree_frame.grid_columnconfigure(0, weight=1)

        columns = ("username", "timestamp", "follows_back")
        self._tree = ttk.Treeview(
            tree_frame,
            columns=columns,
            show="headings",
            selectmode="browse",
        )
        self._tree.heading(
            "username",
            text="Username",
            command=lambda: self._sort_column("username"),
        )
        self._tree.heading(
            "timestamp",
            text="First seen / following since",
            command=lambda: self._sort_column("timestamp"),
        )
        self._tree.heading(
            "follows_back",
            text="Follows back?",
            command=lambda: self._sort_column("follows_back"),
        )

        self._tree.column("username", width=220, minwidth=140, anchor="w")
        self._tree.column("timestamp", width=200, minwidth=150, anchor="w")
        self._tree.column("follows_back", width=120, minwidth=90, anchor="center")

        self._tree.tag_configure("new_user", background=COLOR_NEW_ROW_BG, foreground=COLOR_TEXT)
        self._tree.tag_configure("placeholder", foreground=COLOR_TEXT_MUTED)

        self._tree.bind("<<TreeviewSelect>>", self._on_tree_select)
        self._tree.bind("<Double-1>", self._on_tree_double_click)

        scrollbar = ttk.Scrollbar(tree_frame, orient=tk.VERTICAL, command=self._tree.yview)
        self._tree.configure(yscrollcommand=scrollbar.set)

        self._tree.grid(row=0, column=0, sticky="nsew")
        scrollbar.grid(row=0, column=1, sticky="ns")

        # Row 4: Summary metrics bar
        metrics_row = ttk.Frame(workspace)
        metrics_row.grid(row=4, column=0, sticky="ew", pady=(0, 12))

        ttk.Label(
            metrics_row, textvariable=self._followers_count_var, font=self._font_ui_bold
        ).pack(side=tk.LEFT, padx=(0, 16))
        ttk.Label(
            metrics_row, textvariable=self._following_count_var, font=self._font_ui_bold
        ).pack(side=tk.LEFT, padx=(0, 16))
        ttk.Label(metrics_row, textvariable=self._not_back_count_var, font=self._font_ui_bold).pack(
            side=tk.LEFT, padx=(0, 16)
        )
        ttk.Label(
            metrics_row,
            textvariable=self._last_update_var,
            style="Muted.TLabel",
            font=self._font_mono,
        ).pack(side=tk.RIGHT)

        # Row 5: User Details panel
        detail_frame = ttk.LabelFrame(workspace, text="User Details", padding=12)
        detail_frame.grid(row=5, column=0, sticky="ew")
        detail_frame.grid_columnconfigure(1, weight=1)
        detail_frame.grid_columnconfigure(3, weight=1)

        detail_top = ttk.Frame(detail_frame)
        detail_top.grid(row=0, column=0, columnspan=4, sticky="ew", pady=(0, 8))

        ttk.Label(
            detail_top,
            textvariable=self._detail_header_var,
            font=self._font_ui_bold,
        ).pack(side=tk.LEFT)

        self._open_profile_btn = ttk.Button(
            detail_top,
            text="Open on GitHub",
            command=self._on_open_selected_profile,
            state=tk.DISABLED,
        )
        self._open_profile_btn.pack(side=tk.RIGHT)

        self._fetch_details_btn = ttk.Button(
            detail_top,
            text="Fetch / Refresh Details",
            command=self._on_fetch_selected_details,
            state=tk.DISABLED,
        )
        self._fetch_details_btn.pack(side=tk.RIGHT, padx=(0, 8))

        fields_left = [
            ("Location:", "location"),
            ("Public repos:", "public_repos"),
            ("Public gists:", "public_gists"),
            ("Community Score:", "score"),
        ]
        fields_right = [
            ("Followers:", "followers"),
            ("Following:", "following"),
            ("Created at:", "created_at"),
            ("Site admin:", "site_admin"),
        ]

        for idx, (label_text, key) in enumerate(fields_left, start=1):
            ttk.Label(detail_frame, text=label_text, style="Muted.TLabel").grid(
                row=idx, column=0, sticky="w", padx=(0, 8), pady=2
            )
            ttk.Label(detail_frame, textvariable=self._detail_vars[key]).grid(
                row=idx, column=1, sticky="w", padx=(0, 16), pady=2
            )

        for idx, (label_text, key) in enumerate(fields_right, start=1):
            ttk.Label(detail_frame, text=label_text, style="Muted.TLabel").grid(
                row=idx, column=2, sticky="w", padx=(0, 8), pady=2
            )
            ttk.Label(detail_frame, textvariable=self._detail_vars[key]).grid(
                row=idx, column=3, sticky="w", pady=2
            )

    def _build_status_bar(self) -> None:
        """Build the bottom 26px status bar with clickable copyable build metadata."""
        status_bar = tk.Frame(
            self._root,
            bg=COLOR_STATUS_BG,
            height=26,
            highlightthickness=1,
            highlightbackground=COLOR_BORDER,
        )
        status_bar.grid(row=1, column=0, columnspan=2, sticky="ew")
        status_bar.grid_propagate(False)

        tk.Label(
            status_bar,
            textvariable=self._status_var,
            bg=COLOR_STATUS_BG,
            fg=COLOR_TEXT,
            font=(self._font_ui_family, 9),
            anchor="w",
            padx=10,
        ).pack(side=tk.LEFT, fill=tk.Y)

        build_label = tk.Label(
            status_bar,
            text=get_build_label(),
            bg=COLOR_STATUS_BG,
            fg=COLOR_TEXT_MUTED,
            font=self._font_mono,
            anchor="e",
            padx=10,
            cursor="hand2",
        )
        build_label.pack(side=tk.RIGHT, fill=tk.Y)
        build_label.bind("<Button-1>", self._on_copy_build_info)

    # ------------------------------------------------------------------
    # Navigation & View State
    # ------------------------------------------------------------------

    def _toggle_navigation(self) -> None:
        """Toggle the left navigation rail between expanded and collapsed states."""
        self._nav_collapsed = not self._nav_collapsed
        self._state.metadata.nav_collapsed = self._nav_collapsed
        self._apply_nav_state()

    def _select_view(self, view: ViewName) -> None:
        """Switch the active navigation view and refresh displayed rows from cache.

        :param view: Target view identifier.
        """
        self._active_view = view
        self._new_logins.clear()
        self._apply_nav_state()
        self._refresh_view_from_cache()

    def _apply_nav_state(self) -> None:
        """Apply visual styling for collapsed/expanded rail and active navigation item."""
        if self._nav_frame is None:
            return

        target_width = NAV_WIDTH_COLLAPSED if self._nav_collapsed else NAV_WIDTH_EXPANDED
        self._nav_frame.configure(width=target_width)

        if self._nav_toggle_btn:
            self._nav_toggle_btn.configure(
                text="☰" if self._nav_collapsed else "☰  Navigation",
                anchor="center" if self._nav_collapsed else "w",
            )

        if self._about_nav_btn:
            self._about_nav_btn.configure(
                text="ⓘ" if self._nav_collapsed else " ⓘ   About & Info",
                anchor="center" if self._nav_collapsed else "w",
            )

        for key, widgets in self._nav_items.items():
            is_active = key == self._active_view
            bg = COLOR_NAV_ACTIVE_BG if is_active else COLOR_NAV_BG
            fg = COLOR_ACCENT_TEXT if is_active else COLOR_TEXT
            indicator_color = COLOR_ACCENT if is_active else COLOR_NAV_BG
            font = self._font_ui_bold if is_active else self._font_ui
            text = (
                widgets["icon"]
                if self._nav_collapsed
                else f" {widgets['icon']}   {widgets['label']}"
            )

            widgets["frame"].configure(bg=bg)
            widgets["indicator"].configure(bg=indicator_color)
            widgets["button"].configure(
                text=text,
                bg=bg,
                fg=fg,
                font=font,
                anchor="center" if self._nav_collapsed else "w",
            )

    # ------------------------------------------------------------------
    # User Actions & Async Fetching
    # ------------------------------------------------------------------

    def _get_validated_username(self) -> str | None:
        """Validate the username entry and display inline validation feedback on error.

        :return: Clean valid username, or ``None`` if invalid.
        """
        try:
            username = validate_github_username(self._username_var.get())
            self._validation_var.set("")
            self._username_var.set(username)
            return username
        except ValueError as exc:
            self._validation_var.set(str(exc))
            return None

    def _on_username_submit(self) -> None:
        """Handle pressing Enter in the username box."""
        username = self._get_validated_username()
        if not username:
            return
        self._state.metadata.last_username = username
        self._refresh_view_from_cache()

        network = self._state.users.get(username)
        if not network or (not network.followers and not network.following):
            self._on_refresh_all()

    def _on_refresh_current(self) -> None:
        """Refresh the dataset(s) needed by the currently active view."""
        if self._is_busy:
            return
        username = self._get_validated_username()
        if not username:
            return

        if self._active_view == "followers":
            endpoints: list[EndpointType] = ["followers"]
        elif self._active_view == "following":
            endpoints = ["following"]
        else:
            endpoints = ["followers", "following"]

        self._start_network_fetch(username, endpoints)

    def _on_refresh_all(self) -> None:
        """Refresh both followers and following lists for the current username."""
        if self._is_busy:
            return
        username = self._get_validated_username()
        if not username:
            return
        self._start_network_fetch(username, ["followers", "following"])

    def _on_cancel_fetch(self) -> None:
        """Signal any in-flight background fetch to cancel."""
        if self._cancel_event:
            self._cancel_event.set()
            self._status_var.set("Cancelling...")

    def _set_busy(self, busy: bool, status_text: str = "") -> None:
        """Toggle loading state, progress indicator, and action button availability.

        :param busy: ``True`` while a background operation is running.
        :param status_text: Optional status bar message.
        """
        self._is_busy = busy
        action_state = tk.DISABLED if busy else tk.NORMAL
        cancel_state = tk.NORMAL if busy else tk.DISABLED

        if self._refresh_current_btn:
            self._refresh_current_btn.configure(state=action_state)
        if self._refresh_all_btn:
            self._refresh_all_btn.configure(state=action_state)
        if self._cancel_btn:
            self._cancel_btn.configure(state=cancel_state)
        if self._progress_bar:
            if busy:
                self._progress_bar.grid()
                self._progress_bar.start(12)
            else:
                self._progress_bar.stop()
                self._progress_bar.grid_remove()
        if status_text:
            self._status_var.set(status_text)

    def _start_network_fetch(self, username: str, endpoints: list[EndpointType]) -> None:
        """Fetch one or more GitHub network endpoints on a background daemon thread.

        :param username: Validated GitHub username.
        :param endpoints: Endpoints to fetch (``"followers"``, ``"following"``).
        """
        cancel_event = threading.Event()
        self._cancel_event = cancel_event
        self._set_busy(True, f"Fetching {', '.join(endpoints)} for {username}...")

        def worker() -> None:
            results: dict[EndpointType, list[str]] = {}
            try:
                for endpoint in endpoints:

                    def on_progress(
                        page: int,
                        count: int,
                        ep: str = endpoint,
                    ) -> None:
                        self._marshal(
                            lambda: self._status_var.set(
                                f"Fetching {ep} for {username} (page {page}, {count} loaded)..."
                            )
                        )

                    results[endpoint] = self._client.fetch_network_list(
                        username=username,
                        endpoint_type=endpoint,
                        cancel_event=cancel_event,
                        on_progress=on_progress,
                    )
            except FetchCancelledError:
                self._marshal(lambda: self._finish_network_fetch_cancelled())
                return
            except (GitHubRateLimitError, GitHubUserNotFoundError, GitHubAPIError) as exc:
                error_msg = str(exc)
                is_rate_limit = isinstance(exc, GitHubRateLimitError)
                self._marshal(lambda: self._finish_network_fetch_error(error_msg, is_rate_limit))
                return

            self._marshal(lambda: self._finish_network_fetch_success(username, results))

        threading.Thread(target=worker, daemon=True).start()

    def _finish_network_fetch_success(
        self,
        username: str,
        results: dict[EndpointType, list[str]],
    ) -> None:
        """Merge fetched network results into state, persist, and update UI on main thread.

        :param username: GitHub username whose data was fetched.
        :param results: Mapping of endpoint name to fetched list of logins.
        """
        self._cancel_event = None
        now_iso = datetime.now().isoformat(sep=" ", timespec="seconds")
        network = self._state.get_or_create_user(username)
        self._state.metadata.last_username = username

        newly_seen: set[str] = set()
        for endpoint, logins in results.items():
            fetched_set = set(logins)
            if endpoint == "followers":
                previous_set = network.followers
                if previous_set:
                    newly_seen.update(fetched_set - previous_set)
                for login in logins:
                    network.follower_timestamps.setdefault(login, now_iso)
                network.followers = fetched_set
            else:
                previous_set = network.following
                if previous_set:
                    newly_seen.update(fetched_set - previous_set)
                for login in logins:
                    network.following_timestamps.setdefault(login, now_iso)
                network.following = fetched_set

            network.last_update[endpoint] = now_iso

        self._new_logins = newly_seen
        self._persist_state()
        self._set_busy(False, f"Updated {', '.join(results.keys())} for {username}.")
        self._refresh_view_from_cache()

    def _finish_network_fetch_cancelled(self) -> None:
        """Handle cancelled fetch completion on the UI thread."""
        self._cancel_event = None
        self._set_busy(False, "Fetch cancelled.")

    def _finish_network_fetch_error(self, message: str, is_rate_limit: bool) -> None:
        """Display fetch error on the UI thread and fall back to cached view.

        :param message: Human-readable error message.
        :param is_rate_limit: Whether the error was caused by GitHub rate limiting.
        """
        self._cancel_event = None
        self._set_busy(False, message)
        if is_rate_limit:
            messagebox.showwarning("Rate Limit", message)
        else:
            messagebox.showerror("Fetch Error", message)
        self._refresh_view_from_cache()

    # ------------------------------------------------------------------
    # Table Population, Sorting & Details
    # ------------------------------------------------------------------

    def _refresh_view_from_cache(self) -> None:
        """Populate the Treeview and counters strictly from local cached state."""
        if self._tree is None:
            return

        for item_id in self._tree.get_children():
            self._tree.delete(item_id)

        username = self._username_var.get().strip()
        network = self._state.users.get(username)
        followers = network.followers if network else set()
        following = network.following if network else set()
        not_following_back = following - followers

        # Always compute counts from current up-to-date state
        self._followers_count_var.set(f"Followers: {len(followers)}")
        self._following_count_var.set(f"Following: {len(following)}")
        self._not_back_count_var.set(f"Not following back: {len(not_following_back)}")

        filter_query = self._filter_var.get().strip().lower()

        if self._active_view == "followers":
            self._view_title_var.set(f"Followers of {username}" if username else "Followers")
            last_upd = network.last_update.get("followers", "-") if network else "-"
            rows = [
                (
                    login,
                    network.follower_timestamps.get(login, "") if network else "",
                    "Yes" if login in following else "No",
                )
                for login in sorted(followers, key=str.lower)
            ]
            empty_msg = "(No cached followers. Click 'Refresh View' to fetch from GitHub.)"
        elif self._active_view == "following":
            self._view_title_var.set(f"Users {username} is following" if username else "Following")
            last_upd = network.last_update.get("following", "-") if network else "-"
            has_followers_cache = bool(network and "followers" in network.last_update)
            rows = [
                (
                    login,
                    network.following_timestamps.get(login, "") if network else "",
                    ("Yes" if login in followers else "No") if has_followers_cache else "?",
                )
                for login in sorted(following, key=str.lower)
            ]
            empty_msg = "(No cached following list. Click 'Refresh View' to fetch from GitHub.)"
        else:
            self._view_title_var.set(
                f"Not Following {username} Back" if username else "Not Following Back"
            )
            last_upd = (
                network.last_update.get("following") or network.last_update.get("followers") or "-"
                if network
                else "-"
            )
            rows = [
                (
                    login,
                    network.following_timestamps.get(login, "") if network else "",
                    "No",
                )
                for login in sorted(not_following_back, key=str.lower)
            ]
            empty_msg = "(No users found. Click 'Refresh All' to compare followers and following.)"

        self._last_update_var.set(f"Last update: {last_upd}")

        if filter_query:
            rows = [row for row in rows if filter_query in row[0].lower()]

        if rows:
            for login, timestamp, follows_back in rows:
                tags = ("new_user",) if login in self._new_logins else ()
                self._tree.insert("", tk.END, values=(login, timestamp, follows_back), tags=tags)
        else:
            self._tree.insert("", tk.END, values=(empty_msg, "", ""), tags=("placeholder",))

        self._clear_detail_panel()

    def _sort_column(self, col: str) -> None:
        """Sort Treeview rows by the selected column, toggling ascending/descending order.

        :param col: Column identifier (``"username"``, ``"timestamp"``, or ``"follows_back"``).
        """
        if self._tree is None:
            return

        reverse = self._sort_state.get(col, False)
        children = self._tree.get_children("")
        if not children:
            return

        # Keep placeholder row unsorted
        if len(children) == 1 and "placeholder" in self._tree.item(children[0], "tags"):
            return

        items = [(self._tree.set(item_id, col), item_id) for item_id in children]
        if col == "timestamp":
            items.sort(key=lambda pair: parse_timestamp_sort_key(pair[0]), reverse=reverse)
        else:
            items.sort(key=lambda pair: pair[0].lower(), reverse=reverse)

        for index, (_, item_id) in enumerate(items):
            self._tree.move(item_id, "", index)

        self._sort_state[col] = not reverse

    def _get_selected_login_from_tree(self) -> str | None:
        """Return the currently selected GitHub login in the Treeview, if valid.

        :return: Selected login string or ``None``.
        """
        if self._tree is None:
            return None
        selection = self._tree.selection()
        if not selection:
            return None
        if "placeholder" in self._tree.item(selection[0], "tags"):
            return None
        values = self._tree.item(selection[0], "values")
        if not values or not values[0]:
            return None
        return str(values[0])

    def _on_tree_select(self, _event: tk.Event[Any]) -> None:
        """Display cached profile details when a row is selected."""
        login = self._get_selected_login_from_tree()
        self._selected_login = login

        if not login:
            self._clear_detail_panel()
            return

        if self._fetch_details_btn:
            self._fetch_details_btn.configure(state=tk.NORMAL)
        if self._open_profile_btn:
            self._open_profile_btn.configure(state=tk.NORMAL)

        cached = self._state.user_details.get(login)
        if cached:
            self._detail_header_var.set(f"{login} (cached)")
            self._populate_detail_panel(cached)
        else:
            self._detail_header_var.set(f"{login} (not fetched yet)")
            for var in self._detail_vars.values():
                var.set("-")

    def _on_tree_double_click(self, event: tk.Event[Any]) -> None:
        """Open the double-clicked user's GitHub profile in the default browser."""
        if self._tree is None:
            return
        row_id = self._tree.identify_row(event.y)
        if not row_id or "placeholder" in self._tree.item(row_id, "tags"):
            return
        values = self._tree.item(row_id, "values")
        if values and values[0]:
            self._open_github_profile(str(values[0]))

    def _on_open_selected_profile(self) -> None:
        """Open the currently selected user's GitHub profile in the browser."""
        if self._selected_login:
            self._open_github_profile(self._selected_login)

    def _open_github_profile(self, login: str) -> None:
        """Launch the user's public GitHub profile page in a new browser tab.

        :param login: GitHub username to open.
        """
        url = f"https://github.com/{login}"
        webbrowser.open_new_tab(url)
        self._status_var.set(f"Opened {url}")

    def _on_fetch_selected_details(self) -> None:
        """Fetch fresh profile details for the currently selected user in a background thread."""
        login = self._selected_login
        if not login:
            return

        self._detail_header_var.set(f"{login} (loading...)")
        for var in self._detail_vars.values():
            var.set("...")
        self._status_var.set(f"Fetching profile details for {login}...")

        def worker() -> None:
            try:
                details = self._client.fetch_user_details(login)
            except (GitHubRateLimitError, GitHubUserNotFoundError, GitHubAPIError) as exc:
                error_msg = str(exc)
                self._marshal(lambda: self._finish_details_error(login, error_msg))
                return

            self._marshal(lambda: self._finish_details_success(login, details))

        threading.Thread(target=worker, daemon=True).start()

    def _finish_details_success(self, login: str, details: UserDetails) -> None:
        """Store fetched user details and update the panel if the user is still selected.

        :param login: GitHub username that was fetched.
        :param details: Fetched ``UserDetails`` object.
        """
        self._state.user_details[login] = details
        self._persist_state()
        self._status_var.set(f"Loaded details for {login}.")

        if self._selected_login == login:
            self._detail_header_var.set(f"{login}")
            self._populate_detail_panel(details)

    def _finish_details_error(self, login: str, message: str) -> None:
        """Handle failed profile detail fetch on the UI thread.

        :param login: GitHub username that failed to load.
        :param message: Error message to display.
        """
        self._status_var.set(message)
        if self._selected_login == login:
            self._detail_header_var.set(f"{login} (fetch failed)")
            for var in self._detail_vars.values():
                var.set("-")
        messagebox.showerror(
            "Profile Details Error", f"Could not fetch details for {login}.\n{message}"
        )

    def _populate_detail_panel(self, details: UserDetails) -> None:
        """Update detail StringVars from a ``UserDetails`` record.

        :param details: User details to display.
        """
        self._detail_vars["location"].set(details.location)
        self._detail_vars["public_repos"].set(str(details.public_repos))
        self._detail_vars["public_gists"].set(str(details.public_gists))
        self._detail_vars["followers"].set(str(details.followers))
        self._detail_vars["following"].set(str(details.following))
        self._detail_vars["created_at"].set(details.created_at)
        self._detail_vars["site_admin"].set("Yes" if details.site_admin else "No")
        self._detail_vars["score"].set(str(details.score))

    def _clear_detail_panel(self) -> None:
        """Reset the detail panel to its empty unselected state."""
        self._selected_login = None
        self._detail_header_var.set(
            "Select a user to inspect details (double-click to open profile)"
        )
        for var in self._detail_vars.values():
            var.set("-")
        if self._fetch_details_btn:
            self._fetch_details_btn.configure(state=tk.DISABLED)
        if self._open_profile_btn:
            self._open_profile_btn.configure(state=tk.DISABLED)

    # ------------------------------------------------------------------
    # Status Bar, Dialogs & Lifecycle
    # ------------------------------------------------------------------

    def _on_copy_build_info(self, _event: tk.Event[Any]) -> None:
        """Copy full build and runtime info to the clipboard when clicking status bar metadata."""
        text = get_system_info_text(self._storage.data_dir, self._log_dir)
        self._root.clipboard_clear()
        self._root.clipboard_append(text)
        self._root.update_idletasks()
        self._status_var.set("Copied build & system info to clipboard.")

    def _open_about_dialog(self) -> None:
        """Open the modal About & System Info dialog."""
        AboutDialog(
            parent=self._root,
            data_dir=self._storage.data_dir,
            log_dir=self._log_dir,
            font_ui=self._font_ui,
            font_mono=self._font_mono,
        )

    def _persist_state(self) -> None:
        """Save current state to disk, showing an error dialog if persistence fails."""
        try:
            self._storage.save(self._state)
        except OSError as exc:
            logger.exception("Failed to save tracker state.")
            messagebox.showerror("Save Error", f"Could not save data: {exc}")

    def _marshal(self, callback: Callable[[], None]) -> None:
        """Schedule a callback to run safely on the Tkinter main thread.

        :param callback: Zero-argument callable to execute on the UI thread.
        """
        try:
            self._root.after(0, callback)
        except tk.TclError:
            logger.debug("Skipped UI marshal because root window is already closed.")

    def _on_close(self) -> None:
        """Persist window geometry and preferences before exiting cleanly."""
        if self._cancel_event:
            self._cancel_event.set()

        self._state.metadata.window_geometry = self._root.geometry()
        self._state.metadata.nav_collapsed = self._nav_collapsed
        current_username = self._username_var.get().strip()
        if current_username:
            self._state.metadata.last_username = current_username

        try:
            self._storage.save(self._state)
        except OSError:
            logger.exception("Failed to persist state on shutdown.")

        logger.info("Shutting down %s.", APP_NAME)
        self._root.destroy()


def main(argv: list[str] | None = None) -> None:
    """Application entry point.

    :param argv: Optional CLI argument list (defaults to ``sys.argv[1:]``).
    """
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--print-build-info", action="store_true")
    parser.add_argument("--build-info-out", type=Path, default=None)
    args, _unknown = parser.parse_known_args(argv)

    storage = StorageRepository()
    log_dir = get_log_dir(storage.data_dir)
    configure_logging(log_dir)

    if args.print_build_info or args.build_info_out is not None:
        info_text = get_system_info_text(storage.data_dir, log_dir)
        if args.build_info_out is not None:
            args.build_info_out.parent.mkdir(parents=True, exist_ok=True)
            args.build_info_out.write_text(info_text + "\n", encoding="utf-8")
        if args.print_build_info and sys.stdout is not None:
            sys.stdout.write(info_text + "\n")
            sys.stdout.flush()
        return

    enable_windows_high_dpi()
    client = GitHubClient()
    root = tk.Tk()
    FollowerTrackerApp(root=root, storage=storage, client=client)
    root.mainloop()


if __name__ == "__main__":
    main()
