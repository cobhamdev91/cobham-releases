"""Manifest and release-workflow discovery and validation."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .constants import (
    APP_ID_RE,
    DEFAULT_APP_KIND,
    DEFAULT_FRONTEND_PM,
    DEFAULT_RELEASE_REPO,
    SUPPORTED_APP_KINDS,
    SUPPORTED_FRONTEND_PMS,
    VERSION_RE,
)

_WORKFLOW_WITH_RE = re.compile(
    r"^\s*(app_dir|wails_dir|app_kind|frontend_pm|pre_build_cmd|release_repo)\s*:\s*(.+?)\s*$"
)


@dataclass(frozen=True)
class AppReleaseConfig:
    """Validated release configuration resolved from cobham-app.json and CLI/workflow overrides."""

    repo_root: Path
    app_dir: Path
    wails_dir: Path
    app_id: str
    version: str
    channel: str
    release_tag: str
    app_kind: str
    frontend_pm: str
    pre_build_cmd: str
    python_project_dir: str
    release_repo: str
    manifest: dict[str, Any]


def _validate_rel_path(raw: str, label: str) -> str:
    """Validate that a manifest/input relative path cannot escape the repository root."""
    cleaned = raw.strip()
    if not cleaned or cleaned.startswith("/") or "\\" in cleaned or ".." in Path(cleaned).parts:
        raise ValueError(f"unsafe {label}: {raw!r}")
    return cleaned


def _unquote_yaml_scalar(raw: str) -> str:
    """Strip matching surrounding YAML single/double quotes and inline comments."""
    text = raw.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in ('"', "'"):
        return text[1:-1]
    if " #" in text:
        text = text.split(" #", 1)[0].strip()
    return text


def discover_workflow_defaults(repo_root: Path) -> dict[str, str]:
    """Read reusable-app-release.yml inputs declared in .github/workflows/release-hub.yml.

    Args:
        repo_root: Application repository root directory.

    Returns:
        Dictionary of discovered workflow `with:` keys (if present).
    """
    wf_path = repo_root / ".github/workflows/release-hub.yml"
    if not wf_path.is_file():
        return {}
    lines = wf_path.read_text(encoding="utf-8").splitlines()
    found: dict[str, str] = {}
    in_reusable_job = False
    in_with_block = False
    with_indent = 0
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(line) - len(line.lstrip(" "))
        if "reusable-app-release.yml" in stripped:
            in_reusable_job = True
            in_with_block = False
            continue
        if in_reusable_job and stripped == "with:":
            in_with_block = True
            with_indent = indent
            continue
        if in_with_block:
            if indent <= with_indent:
                in_with_block = False
                continue
            match = _WORKFLOW_WITH_RE.match(line)
            if match:
                key, raw_val = match.group(1), match.group(2)
                if "${{" not in raw_val:
                    found[key] = _unquote_yaml_scalar(raw_val)
    return found


def load_release_config(
    repo_root: Path,
    *,
    app_dir_override: str | None = None,
    wails_dir_override: str | None = None,
    app_kind_override: str | None = None,
    frontend_pm_override: str | None = None,
    pre_build_cmd_override: str | None = None,
    release_repo_override: str | None = None,
    channel_override: str | None = None,
) -> AppReleaseConfig:
    """Load and validate an application's cobham-app.json and release settings.

    Args:
        repo_root: Application repository root path.
        app_dir_override: Optional relative path containing cobham-app.json & go.mod.
        wails_dir_override: Optional relative path containing wails.json & frontend/.
        app_kind_override: Optional `wails` or `go`.
        frontend_pm_override: Optional `bun`, `npm`, or `pnpm`.
        pre_build_cmd_override: Optional shell command executed prior to Go/Wails build.
        release_repo_override: Optional distribution repository (`owner/name`).
        channel_override: Optional `auto`, `stable`, or `beta`.

    Returns:
        Validated :class:`AppReleaseConfig`.
    """
    root = repo_root.resolve()
    wf_defaults = discover_workflow_defaults(root)

    app_dir_rel = _validate_rel_path(
        app_dir_override if app_dir_override is not None else (wf_defaults.get("app_dir") or "."),
        "app_dir",
    )
    wails_dir_rel = _validate_rel_path(
        wails_dir_override
        if wails_dir_override is not None
        else (wf_defaults.get("wails_dir") or app_dir_rel),
        "wails_dir",
    )

    app_dir = (root / app_dir_rel).resolve()
    wails_dir = (root / wails_dir_rel).resolve()

    manifest_path = app_dir / "cobham-app.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"missing cobham-app.json at {manifest_path}")
    if not (app_dir / "go.mod").is_file():
        raise FileNotFoundError(f"missing go.mod at {app_dir / 'go.mod'}")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    app_id = str(manifest.get("id") or "").strip()
    version = str(manifest.get("version") or "").strip()
    if not APP_ID_RE.fullmatch(app_id) or ".." in app_id:
        raise ValueError(f"invalid manifest id: {app_id!r}")
    if not VERSION_RE.fullmatch(version) or ".." in version:
        raise ValueError(f"invalid manifest version: {version!r}")

    entrypoints = manifest.get("entrypoints")
    if not isinstance(entrypoints, dict) or not entrypoints:
        raise ValueError("cobham-app.json must define non-empty entrypoints")
    for plat_key, entry_val in entrypoints.items():
        if not isinstance(entry_val, str):
            raise ValueError(f"entrypoint for {plat_key!r} must be a string")
        _validate_rel_path(entry_val, f"entrypoint[{plat_key}]")

    inferred_kind = wf_defaults.get("app_kind")
    if not inferred_kind:
        inferred_kind = "wails" if (wails_dir / "wails.json").is_file() else "go"
    app_kind = (app_kind_override or inferred_kind or DEFAULT_APP_KIND).strip().lower()
    if app_kind not in SUPPORTED_APP_KINDS:
        raise ValueError(f"unsupported app_kind {app_kind!r}; expected {SUPPORTED_APP_KINDS}")
    if app_kind == "wails" and not (wails_dir / "wails.json").is_file():
        raise FileNotFoundError(f"missing wails.json at {wails_dir / 'wails.json'}")

    frontend_pm = (
        frontend_pm_override or wf_defaults.get("frontend_pm") or DEFAULT_FRONTEND_PM
    ).strip().lower()
    if frontend_pm not in SUPPORTED_FRONTEND_PMS:
        raise ValueError(f"unsupported frontend_pm {frontend_pm!r}; expected {SUPPORTED_FRONTEND_PMS}")

    pre_build_cmd = (
        pre_build_cmd_override
        if pre_build_cmd_override is not None
        else wf_defaults.get("pre_build_cmd", "")
    ).strip()

    py_spec = manifest.get("python") or {}
    py_dir = ""
    if isinstance(py_spec, dict):
        py_dir = str(py_spec.get("project_dir") or "").strip()
        if not py_dir and (bool(py_spec.get("required")) or len(manifest.get("addons") or []) > 0):
            py_dir = "."
    if py_dir:
        py_dir = _validate_rel_path(py_dir, "python.project_dir")
        if not (app_dir / py_dir / "pyproject.toml").is_file():
            raise FileNotFoundError(f"missing pyproject.toml in {app_dir / py_dir}")
        if not (app_dir / py_dir / "uv.lock").is_file():
            raise FileNotFoundError(f"missing uv.lock in {app_dir / py_dir}")

    core_pre = version.split("+", 1)[0]
    auto_channel = "beta" if "-" in core_pre else "stable"
    channel = auto_channel if (not channel_override or channel_override == "auto") else channel_override.strip().lower()
    if channel not in ("stable", "beta"):
        raise ValueError(f"unsupported channel {channel!r}; expected stable or beta")

    release_repo = (
        release_repo_override or wf_defaults.get("release_repo") or DEFAULT_RELEASE_REPO
    ).strip()

    return AppReleaseConfig(
        repo_root=root,
        app_dir=app_dir,
        wails_dir=wails_dir,
        app_id=app_id,
        version=version,
        channel=channel,
        release_tag=f"{app_id}-v{version}",
        app_kind=app_kind,
        frontend_pm=frontend_pm,
        pre_build_cmd=pre_build_cmd,
        python_project_dir=py_dir,
        release_repo=release_repo,
        manifest=manifest,
    )
