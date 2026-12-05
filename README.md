# GitHub Follower Tracker

The **GitHub Follower Tracker** is a Python desktop application for analyzing your GitHub network. It retrieves your followers and following lists, highlights new connections, identifies accounts not following you back, and lets you inspect detailed public profile stats and a computed **Community Score**.

## Features

- **Collapsible Win11-style navigation** with dedicated views for **Followers**, **Following**, and **Not Following Back**
- **Non-blocking network fetches** with live progress feedback and cancellation support
- **Local offline cache** with instant filtering, sortable columns, and new-user highlighting
- **User detail panel** showing location, public repos, public gists, followers, following, account creation date, site admin status, and a computed **Community Score**
- **Quick browser access**: double-click any user (or click **Open on GitHub**) to open their profile in your browser
- **Traceable diagnostics**: status bar with clickable copy-to-clipboard build/version info and an **About & Info** dialog with shortcuts to data and log folders

## Prerequisites

- **Python 3.10+** (with Tkinter support)
- **[uv](https://docs.astral.sh/uv/)** for dependency and environment management

## Installation & Running

1. Clone this repository.
2. Sync the project environment with `uv`:
   ```powershell
   uv sync
   ```
3. Launch the application:
   ```powershell
   uv run github-follower-tracker
   ```
   *(Or via the backward-compatible launcher: `uv run tracker.py`)*

## Usage

1. Enter a GitHub username in the top input bar and press **Enter**, or click **Refresh View** / **Refresh All**.
2. Switch between **Followers**, **Following**, and **Not Following Back** in the left navigation rail (uses cached data offline until you refresh).
3. Use the **Filter** field to search usernames or click column headers to sort.
4. Click a user row to view cached details in the bottom panel, and click **Fetch / Refresh Details** to load fresh profile stats from GitHub.
5. Double-click any user row (or click **Open on GitHub**) to open their GitHub profile in your default browser.
6. Click the build metadata in the bottom-right status bar to copy diagnostic info to your clipboard, or open **About & Info** to inspect storage/log paths.

## Data Storage & Logs

- Application data is stored atomically in `%LocalAppData%\GitHubFollowerTracker\github_tracker_data.json` on Windows (or `~/.local/share/GitHubFollowerTracker/` on Linux/macOS).
- If a legacy `github_tracker_data.json` exists in the project directory, it is automatically copied on first launch without deleting the original file.
- Rotating log files are written to `%LocalAppData%\GitHubFollowerTracker\logs\tracker.log`.

## Development & Testing

Run the test suite and linter via `uv`:

```powershell
uv run pytest
uv run ruff check .
```

## Building a Standalone Windows Executable

Install the `build` dependency group and run the build script (which injects Git/build metadata into `_build_info.py`, embeds the Windows 11 `PerMonitorV2` manifest, and smoke-tests `dist\GitHubFollowerTracker.exe`):

```powershell
uv sync --group build
.\scripts\build.ps1 -Clean
```

## Limitations

- Uses the public GitHub REST API (60 requests/hour for unauthenticated requests).
- Only public user information is available.

## License

This project is licensed under the MIT License. See the [LICENSE](LICENSE) file for details.
