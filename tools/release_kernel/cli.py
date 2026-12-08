"""Command-line entrypoint for the Cobham Release Kernel."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Sequence

from .builders import build_frontend, build_target_binaries, run_pre_build
from .manifest import load_release_config
from .notes import extract_release_notes
from .packager import PackagedArtifact, create_tar_zst, stage_manifest_and_assets, write_and_verify_sha256sums
from .publisher import publish_release_and_catalog
from .targets import normalize_host_os, preflight_host, resolve_targets


def _check_git_clean(repo_root: Path) -> bool:
    res = subprocess.run(
        ["git", "-C", str(repo_root), "status", "--porcelain"],
        capture_output=True,
        text=True,
        check=False,
    )
    return res.returncode == 0 and res.stdout.strip() == ""


def build_arg_parser() -> argparse.ArgumentParser:
    """Create the CLI argument parser for the Cobham Release Kernel."""
    parser = argparse.ArgumentParser(
        prog="release_kernel",
        description="Build, verify, and publish Cobham Hub application releases locally.",
    )
    parser.add_argument(
        "--repo",
        default=".",
        help="Path to the application repository root (default: current directory).",
    )
    parser.add_argument(
        "--targets",
        action="append",
        default=[],
        help=(
            "Target platforms to build (repeatable or comma-separated): "
            "linux, windows, macos, all, or exact keys such as "
            "linux-amd64-webkit41, linux-amd64-webkit40, linux-amd64, windows-amd64, darwin-arm64, darwin-amd64."
        ),
    )
    parser.add_argument(
        "--linux-webkit",
        default="41",
        help="Comma-separated Linux WebKitGTK variants when selecting `linux` for Wails apps (default: 41).",
    )
    parser.add_argument("--app-dir", default=None, help="Override relative app_dir containing cobham-app.json.")
    parser.add_argument("--wails-dir", default=None, help="Override relative wails_dir containing wails.json.")
    parser.add_argument("--app-kind", choices=("wails", "go"), default=None, help="Override build kind.")
    parser.add_argument("--frontend-pm", choices=("bun", "npm", "pnpm"), default=None, help="Override frontend PM.")
    parser.add_argument("--pre-build-cmd", default=None, help="Override shell command run before Go/Wails build.")
    parser.add_argument("--release-repo", default=None, help="Override distribution repo (default: cobhamdev91/cobham-releases).")
    parser.add_argument("--channel", choices=("auto", "stable", "beta"), default="auto", help="Release catalog channel.")
    parser.add_argument(
        "--windows-cgo",
        choices=("auto", "0", "1"),
        default="auto",
        help="Windows cross-compile CGO mode on Linux/macOS hosts (default: auto = CGO_ENABLED=0).",
    )
    parser.add_argument("--out-dir", default="", help="Optional output directory for .tar.zst and SHA256SUMS.")
    parser.add_argument("--install-frontend", action="store_true", help="Force frozen frontend dependency install.")
    parser.add_argument("--dry-run", action="store_true", help="Print resolved plan, targets, and preflight checks without building.")
    parser.add_argument("--build-only", action="store_true", help="Build and verify archives locally without uploading to GitHub.")
    parser.add_argument("--no-watch", action="store_true", help="Skip waiting for Publish Catalog workflow after dispatch.")
    parser.add_argument("--keep-artifacts", action="store_true", help="Keep output directory after publishing.")
    parser.add_argument("--allow-dirty", action="store_true", help="Allow running even when git working tree has uncommitted changes.")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the Cobham Release Kernel CLI."""
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    config = load_release_config(
        Path(args.repo),
        app_dir_override=args.app_dir,
        wails_dir_override=args.wails_dir,
        app_kind_override=args.app_kind,
        frontend_pm_override=args.frontend_pm,
        pre_build_cmd_override=args.pre_build_cmd,
        release_repo_override=args.release_repo,
        channel_override=args.channel,
    )

    linux_webkit = [part.strip() for part in args.linux_webkit.split(",") if part.strip()]
    targets = resolve_targets(
        config,
        requested_targets=args.targets,
        linux_webkit=linux_webkit,
    )
    notes = extract_release_notes(config.repo_root, config.version)

    require_gh = not args.build_only
    warnings = preflight_host(
        config,
        targets,
        require_gh=require_gh,
        windows_cgo=args.windows_cgo,
    )

    plan = {
        "app_id": config.app_id,
        "version": config.version,
        "channel": config.channel,
        "release_tag": config.release_tag,
        "release_repo": config.release_repo,
        "app_kind": config.app_kind,
        "app_dir": str(config.app_dir),
        "wails_dir": str(config.wails_dir),
        "frontend_pm": config.frontend_pm if config.app_kind == "wails" else "",
        "pre_build_cmd": config.pre_build_cmd,
        "python_project_dir": config.python_project_dir,
        "host_os": normalize_host_os(),
        "targets": [t.platform_key for t in targets],
        "release_notes_source": notes.get("source", ""),
        "release_notes_has_vi": bool(notes.get("vi")),
        "release_notes_has_en": bool(notes.get("en")),
        "warnings": warnings,
    }
    print(json.dumps(plan, indent=2, ensure_ascii=False))

    if args.dry_run:
        return 0

    if not args.allow_dirty and not _check_git_clean(config.repo_root):
        raise SystemExit(
            "Refusing to run release on a dirty git working tree; commit/clean first or pass --allow-dirty."
        )

    temp_root: Path | None = None
    if args.out_dir:
        out_dir = Path(args.out_dir).resolve()
        out_dir.mkdir(parents=True, exist_ok=True)
    else:
        temp_root = Path(tempfile.mkdtemp(prefix=f"cobham-release-{config.app_id}-{config.version}-"))
        out_dir = temp_root / "dist"
        out_dir.mkdir(parents=True, exist_ok=True)

    stage_root = Path(tempfile.mkdtemp(prefix=f"cobham-stage-{config.app_id}-{config.version}-"))
    try:
        build_frontend(config, install_deps=args.install_frontend)
        run_pre_build(config)

        artifacts: list[PackagedArtifact] = []
        for target in targets:
            stage_dir = stage_root / target.platform_key
            if stage_dir.exists():
                shutil.rmtree(stage_dir)
            stage_dir.mkdir(parents=True, exist_ok=True)

            stage_manifest_and_assets(config, stage_dir)
            dst_entry = build_target_binaries(
                config,
                target,
                stage_dir,
                windows_cgo=args.windows_cgo,
            )
            if shutil.which("file"):
                subprocess.run(["file", str(dst_entry)], check=False)
            artifact = create_tar_zst(config, target, stage_dir, out_dir)
            print(f"Packaged {artifact.archive_path.name} ({artifact.size_bytes:,} bytes, sha256={artifact.sha256[:12]}...)")
            artifacts.append(artifact)

        sums_path = write_and_verify_sha256sums(artifacts, out_dir)
        print(f"Verified {sums_path}")

        if args.build_only:
            print(f"Build-only complete. Artifacts saved in: {out_dir}")
            return 0

        publish_release_and_catalog(
            config,
            artifacts,
            sums_path,
            notes,
            out_dir,
            watch_catalog=not args.no_watch,
        )
        print(f"Published {config.release_tag} to {config.release_repo}")
        return 0
    finally:
        shutil.rmtree(stage_root, ignore_errors=True)
        if temp_root is not None and not args.build_only and not args.keep_artifacts:
            shutil.rmtree(temp_root, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
