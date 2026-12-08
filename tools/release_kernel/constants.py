"""Single Source of Truth constants for the Cobham Release Kernel."""

from __future__ import annotations

import re

DEFAULT_RELEASE_REPO = "cobhamdev91/cobham-releases"
DEFAULT_APP_KIND = "wails"
DEFAULT_FRONTEND_PM = "bun"
SUPPORTED_APP_KINDS = ("wails", "go")
SUPPORTED_FRONTEND_PMS = ("bun", "npm", "pnpm")

APP_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
VERSION_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]*")

# Target platform catalog matching .github/workflows/reusable-app-release.yml.
WAILS_TARGET_SPECS: tuple[dict[str, object], ...] = (
    {
        "platform_key": "windows-amd64",
        "os_group": "windows",
        "wails_platform": "windows/amd64",
        "tags": "",
        "webkit_pkg": "",
        "goos": "windows",
        "goarch": "amd64",
        "candidates": ("windows-amd64", "windows", "default"),
    },
    {
        "platform_key": "linux-amd64-webkit41",
        "os_group": "linux",
        "webkit_variant": "41",
        "wails_platform": "linux/amd64",
        "tags": "webkit2_41",
        "webkit_pkg": "webkit2gtk-4.1",
        "goos": "linux",
        "goarch": "amd64",
        "candidates": ("linux-amd64-webkit41", "linux-amd64", "linux", "default"),
    },
    {
        "platform_key": "linux-amd64-webkit40",
        "os_group": "linux",
        "webkit_variant": "40",
        "wails_platform": "linux/amd64",
        "tags": "webkit2_40",
        "webkit_pkg": "webkit2gtk-4.0",
        "goos": "linux",
        "goarch": "amd64",
        "candidates": ("linux-amd64-webkit40", "linux-amd64", "linux", "default"),
    },
    {
        "platform_key": "darwin-arm64",
        "os_group": "macos",
        "wails_platform": "darwin/arm64",
        "tags": "",
        "webkit_pkg": "",
        "goos": "darwin",
        "goarch": "arm64",
        "candidates": ("darwin-arm64", "darwin", "default"),
    },
    {
        "platform_key": "darwin-amd64",
        "os_group": "macos",
        "wails_platform": "darwin/amd64",
        "tags": "",
        "webkit_pkg": "",
        "goos": "darwin",
        "goarch": "amd64",
        "candidates": ("darwin-amd64", "darwin", "default"),
    },
)

GO_TARGET_SPECS: tuple[dict[str, object], ...] = (
    {
        "platform_key": "windows-amd64",
        "os_group": "windows",
        "wails_platform": "",
        "tags": "",
        "webkit_pkg": "",
        "goos": "windows",
        "goarch": "amd64",
        "candidates": ("windows-amd64", "windows", "default"),
    },
    {
        "platform_key": "linux-amd64",
        "os_group": "linux",
        "wails_platform": "",
        "tags": "",
        "webkit_pkg": "",
        "goos": "linux",
        "goarch": "amd64",
        "candidates": ("linux-amd64", "linux", "default"),
    },
    {
        "platform_key": "darwin-arm64",
        "os_group": "macos",
        "wails_platform": "",
        "tags": "",
        "webkit_pkg": "",
        "goos": "darwin",
        "goarch": "arm64",
        "candidates": ("darwin-arm64", "darwin", "default"),
    },
    {
        "platform_key": "darwin-amd64",
        "os_group": "macos",
        "wails_platform": "",
        "tags": "",
        "webkit_pkg": "",
        "goos": "darwin",
        "goarch": "amd64",
        "candidates": ("darwin-amd64", "darwin", "default"),
    },
)

TARGET_GROUP_ALIASES: dict[str, str] = {
    "win": "windows",
    "windows": "windows",
    "linux": "linux",
    "mac": "macos",
    "macos": "macos",
    "darwin": "macos",
    "osx": "macos",
    "all": "all",
}

EXCLUDED_DIRS: frozenset[str] = frozenset({
    ".venv",
    "venv",
    ".uv-cache",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    ".mypy_cache",
    ".git",
    ".github",
    ".worktrees",
    ".superpowers",
    "tests",
    "test",
    ".tox",
})

ROOT_EXCLUDED_DIRS: frozenset[str] = EXCLUDED_DIRS | frozenset({
    "node_modules",
    "frontend",
    "build",
    "dist",
    "bin",
    "cmd",
    "internal",
    "pkg",
    "contexts",
    "docs",
    "scripts",
})

EXCLUDED_FILES: frozenset[str] = frozenset({
    ".DS_Store",
    "Thumbs.db",
    "go.mod",
    "go.sum",
    "wails.json",
    "Makefile",
})

EXCLUDED_SUFFIXES: tuple[str, ...] = (".pyc", ".pyo", ".go", ".test", ".out")
