"""Target platform matrix resolution and host capability preflight checks."""

from __future__ import annotations

import shutil
import subprocess
import sys
from dataclasses import dataclass
from typing import Callable, Iterable

from .constants import GO_TARGET_SPECS, TARGET_GROUP_ALIASES, WAILS_TARGET_SPECS
from .manifest import AppReleaseConfig


@dataclass(frozen=True)
class TargetSpec:
    """Resolved build target specification for one platform artifact."""

    platform_key: str
    os_group: str
    goos: str
    goarch: str
    wails_platform: str
    tags: str
    webkit_pkg: str
    entrypoint: str


def normalize_host_os(platform_str: str | None = None) -> str:
    """Normalize `sys.platform` into `linux`, `windows`, or `macos`."""
    raw = (platform_str or sys.platform).lower()
    if raw.startswith("linux"):
        return "linux"
    if raw.startswith("darwin"):
        return "macos"
    if raw.startswith(("win", "cygwin", "msys")):
        return "windows"
    return raw


def _available_manifest_targets(config: AppReleaseConfig) -> list[TargetSpec]:
    """Return every target supported by the app's cobham-app.json entrypoints."""
    specs = GO_TARGET_SPECS if config.app_kind == "go" else WAILS_TARGET_SPECS
    entrypoints = config.manifest.get("entrypoints") or {}
    resolved: list[TargetSpec] = []
    for raw in specs:
        rel_entry = ""
        for cand in raw["candidates"]:  # type: ignore[index]
            val = entrypoints.get(cand, "")
            if isinstance(val, str) and val.strip():
                rel_entry = val.strip()
                break
        if rel_entry:
            resolved.append(
                TargetSpec(
                    platform_key=str(raw["platform_key"]),
                    os_group=str(raw["os_group"]),
                    goos=str(raw["goos"]),
                    goarch=str(raw["goarch"]),
                    wails_platform=str(raw["wails_platform"]),
                    tags=str(raw["tags"]),
                    webkit_pkg=str(raw["webkit_pkg"]),
                    entrypoint=rel_entry,
                )
            )
    if not resolved:
        raise ValueError("no supported platform entrypoints found in cobham-app.json")
    return resolved


def resolve_targets(
    config: AppReleaseConfig,
    *,
    requested_targets: Iterable[str] | None = None,
    linux_webkit: Iterable[str] = ("41",),
    host_os: str | None = None,
) -> list[TargetSpec]:
    """Resolve user-requested platform options (`linux`, `windows`, `macos`, or exact keys).

    Args:
        config: Validated application release configuration.
        requested_targets: Optional list of OS groups (`linux`, `windows`, `macos`, `all`)
            or exact platform keys (`linux-amd64-webkit41`, `windows-amd64`, `darwin-arm64`, etc.).
            When omitted or empty, selects targets compatible with the current host OS.
        linux_webkit: WebKit variants (`41`, `40`) enabled when selecting the `linux` group
            for Wails apps (default `("41",)` for Fedora / Ubuntu 24+).
        host_os: Optional normalized host OS override for testing.

    Returns:
        Deduplicated ordered list of :class:`TargetSpec`.
    """
    available = _available_manifest_targets(config)
    by_key = {spec.platform_key: spec for spec in available}
    allowed_webkit = {w.strip() for w in linux_webkit if w.strip()}
    if not allowed_webkit:
        allowed_webkit = {"41"}

    tokens: list[str] = []
    for raw in requested_targets or ():
        for part in str(raw).split(","):
            cleaned = part.strip().lower()
            if cleaned:
                tokens.append(cleaned)

    resolved_host = normalize_host_os(host_os)

    if not tokens:
        # Default safe selection for local builds: host-compatible targets.
        selected = [
            spec
            for spec in available
            if _is_default_host_target(config.app_kind, spec, resolved_host, allowed_webkit)
        ]
        if not selected:
            raise ValueError(
                f"no manifest targets compatible with host {resolved_host!r}; "
                f"available manifest targets: {[s.platform_key for s in available]}"
            )
        return selected

    selected_keys: list[str] = []
    seen: set[str] = set()

    def add_spec(spec: TargetSpec) -> None:
        if spec.platform_key not in seen:
            seen.add(spec.platform_key)
            selected_keys.append(spec.platform_key)

    for tok in tokens:
        if tok in by_key:
            add_spec(by_key[tok])
            continue
        group = TARGET_GROUP_ALIASES.get(tok)
        if group == "all":
            for spec in available:
                if config.app_kind == "wails" and spec.os_group == "linux":
                    if _matches_webkit(spec, allowed_webkit):
                        add_spec(spec)
                else:
                    add_spec(spec)
            continue
        if group in ("linux", "windows", "macos"):
            matches = [spec for spec in available if spec.os_group == group]
            if group == "linux" and config.app_kind == "wails":
                filtered = [spec for spec in matches if _matches_webkit(spec, allowed_webkit)]
                matches = filtered or matches
            if not matches:
                raise ValueError(
                    f"requested target group {tok!r} is not declared in cobham-app.json entrypoints "
                    f"(available: {[s.platform_key for s in available]})"
                )
            for spec in matches:
                add_spec(spec)
            continue
        raise ValueError(
            f"unknown target {tok!r}; expected linux, windows, macos, all, or one of {sorted(by_key)}"
        )

    return [by_key[k] for k in selected_keys]


def _matches_webkit(spec: TargetSpec, allowed_webkit: set[str]) -> bool:
    if spec.platform_key.endswith("webkit41"):
        return "41" in allowed_webkit
    if spec.platform_key.endswith("webkit40"):
        return "40" in allowed_webkit
    return True


def _is_default_host_target(
    app_kind: str,
    spec: TargetSpec,
    host_os: str,
    allowed_webkit: set[str],
) -> bool:
    if app_kind == "go":
        return True
    if spec.os_group == "linux":
        return host_os == "linux" and _matches_webkit(spec, allowed_webkit)
    if spec.os_group == "windows":
        return host_os in ("linux", "windows", "macos")
    if spec.os_group == "macos":
        return host_os == "macos"
    return False


def _default_pkg_config_exists(pkg_name: str) -> bool:
    if not shutil.which("pkg-config"):
        return False
    res = subprocess.run(
        ["pkg-config", "--exists", pkg_name],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    return res.returncode == 0


def preflight_host(
    config: AppReleaseConfig,
    targets: list[TargetSpec],
    *,
    require_gh: bool = True,
    windows_cgo: str = "auto",
    host_os: str | None = None,
    which_fn: Callable[[str], str | None] = shutil.which,
    pkg_config_exists_fn: Callable[[str], bool] = _default_pkg_config_exists,
) -> list[str]:
    """Validate host OS capabilities and required toolchains before building.

    Args:
        config: Validated application release configuration.
        targets: Resolved build targets.
        require_gh: Require `gh` CLI (True when publishing; False for `--build-only`).
        windows_cgo: `auto`, `0`, or `1` for Windows CGO handling.
        host_os: Optional host OS override for testing.
        which_fn: Injectable command lookup for testing.
        pkg_config_exists_fn: Injectable `pkg-config --exists` check for testing.

    Returns:
        List of non-fatal warnings; raises `RuntimeError` if any hard blocker exists.
    """
    resolved_host = normalize_host_os(host_os)
    errors: list[str] = []
    warnings: list[str] = []

    for tool in ("go", "tar", "zstd"):
        if not which_fn(tool):
            errors.append(f"missing required tool in PATH: {tool}")
    if require_gh and not which_fn("gh"):
        errors.append("missing required GitHub CLI in PATH: gh (needed for publishing)")

    if config.app_kind == "wails":
        if not which_fn("wails"):
            errors.append("missing required Wails CLI in PATH: wails (install github.com/wailsapp/wails/v2/cmd/wails)")
        if not which_fn(config.frontend_pm):
            if config.frontend_pm == "pnpm" and which_fn("npm") and (config.wails_dir / "frontend/node_modules").is_dir():
                warnings.append(
                    "pnpm not in PATH; falling back to `npm run build` using existing frontend/node_modules"
                )
            else:
                errors.append(f"missing frontend package manager in PATH: {config.frontend_pm}")

    for target in targets:
        if config.app_kind == "wails" and target.os_group == "macos" and resolved_host != "macos":
            errors.append(
                f"target {target.platform_key!r} requires a macOS host for Wails builds "
                f"(current host: {resolved_host}); omit macos or run on macOS"
            )
        if config.app_kind == "wails" and target.os_group == "linux":
            if resolved_host != "linux":
                errors.append(
                    f"target {target.platform_key!r} requires a Linux host for Wails WebKitGTK builds "
                    f"(current host: {resolved_host})"
                )
            elif target.webkit_pkg and not pkg_config_exists_fn(target.webkit_pkg):
                errors.append(
                    f"target {target.platform_key!r} requires pkg-config package {target.webkit_pkg!r}, "
                    "which is not installed on this host"
                )
        if target.os_group == "windows" and resolved_host != "windows":
            if windows_cgo == "1" and not which_fn("x86_64-w64-mingw32-gcc"):
                errors.append(
                    "windows_cgo=1 requested on non-Windows host but x86_64-w64-mingw32-gcc is missing"
                )
            elif windows_cgo == "auto" and not which_fn("x86_64-w64-mingw32-gcc"):
                warnings.append(
                    f"cross-compiling {target.platform_key} with CGO_ENABLED=0 (pure Go); "
                    "apps needing Windows CGO require x86_64-w64-mingw32-gcc"
                )

    if errors:
        raise RuntimeError("Preflight check failed:\n- " + "\n- ".join(errors))
    return warnings
