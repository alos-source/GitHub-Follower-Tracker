# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller specification for GitHub Follower Tracker (Windows 11)."""

from pathlib import Path

PROJECT_ROOT = Path(SPECPATH).resolve()
MANIFEST_PATH = PROJECT_ROOT / "packaging" / "app.manifest"

# Never bundle local runtime caches, backups, or environment files.
a = Analysis(
    [str(PROJECT_ROOT / "tracker.py")],
    pathex=[str(PROJECT_ROOT / "src")],
    binaries=[],
    datas=[],
    hiddenimports=[
        "github_follower_tracker._build_info",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "pytest",
        "_pytest",
        "ruff",
    ],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="GitHubFollowerTracker",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    manifest=str(MANIFEST_PATH),
)
