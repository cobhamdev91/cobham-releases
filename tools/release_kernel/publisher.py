"""GitHub Releases upload, catalog-update dispatch, and Publish Catalog verification."""

from __future__ import annotations

import datetime
import json
import subprocess
import time
from pathlib import Path
from typing import Any

from .manifest import AppReleaseConfig
from .packager import PackagedArtifact


def _run_gh(cmd: list[str], *, capture: bool = False) -> str:
    print(f"+ {' '.join(cmd)}", flush=True)
    res = subprocess.run(cmd, check=True, text=True, capture_output=capture)
    return res.stdout if capture else ""


def build_catalog_dispatch_payload(
    config: AppReleaseConfig,
    artifacts: list[PackagedArtifact],
    notes: dict[str, str],
) -> dict[str, Any]:
    """Construct the exact `catalog-update` repository_dispatch payload expected by publish-catalog.yml."""
    if not artifacts:
        raise ValueError("cannot build catalog dispatch payload with zero artifacts")
    artifact_map: dict[str, Any] = {}
    for art in sorted(artifacts, key=lambda a: a.platform_key):
        artifact_map[art.platform_key] = {
            "url": (
                f"https://github.com/{config.release_repo}/releases/download/"
                f"{config.release_tag}/{art.archive_path.name}"
            ),
            "sha256": art.sha256,
            "size_bytes": art.size_bytes,
            "archive_type": "tar.zst",
        }
    return {
        "event_type": "catalog-update",
        "client_payload": {
            "kind": "app",
            "app_id": config.app_id,
            "channel": config.channel,
            "release": {
                "manifest": config.manifest,
                "published_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "release_notes": {
                    "vi": notes.get("vi", ""),
                    "en": notes.get("en", ""),
                },
                "artifacts": artifact_map,
            },
        },
    }


def publish_release_and_catalog(
    config: AppReleaseConfig,
    artifacts: list[PackagedArtifact],
    sums_path: Path,
    notes: dict[str, str],
    out_dir: Path,
    *,
    watch_catalog: bool = True,
) -> None:
    """Upload built archives + SHA256SUMS to cobham-releases, publish, and dispatch catalog-update."""
    existing = _run_gh(
        [
            "gh",
            "api",
            f"repos/{config.release_repo}/releases",
            "--paginate",
            "--jq",
            f'.[] | select(.tag_name == "{config.release_tag}") | .id',
        ],
        capture=True,
    ).strip()

    if not existing:
        create_cmd = [
            "gh",
            "release",
            "create",
            config.release_tag,
            "--repo",
            config.release_repo,
            "--draft",
            "--title",
            f"{config.app_id} v{config.version}",
            "--notes",
            f"Release of {config.app_id} v{config.version} ({config.channel} channel).",
        ]
        if config.channel == "beta":
            create_cmd.append("--prerelease")
        _run_gh(create_cmd)

    upload_files = [str(art.archive_path) for art in artifacts] + [str(sums_path)]
    for attempt in (1, 2, 3):
        try:
            _run_gh([
                "gh",
                "release",
                "upload",
                config.release_tag,
                "--repo",
                config.release_repo,
                "--clobber",
                *upload_files,
            ])
            break
        except subprocess.CalledProcessError:
            if attempt == 3:
                raise
            time.sleep(attempt * 3)

    _run_gh([
        "gh",
        "release",
        "edit",
        config.release_tag,
        "--repo",
        config.release_repo,
        "--draft=false",
        "--latest=false",
    ])

    payload = build_catalog_dispatch_payload(config, artifacts, notes)
    payload_path = out_dir / "catalog-dispatch.json"
    payload_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    # Record latest Publish Catalog run ID before dispatch so we watch the newly triggered run.
    prev_run_id = _latest_publish_catalog_run_id(config.release_repo)
    _run_gh([
        "gh",
        "api",
        "--method",
        "POST",
        f"repos/{config.release_repo}/dispatches",
        "--input",
        str(payload_path),
    ])

    if watch_catalog:
        run_id = _wait_for_new_catalog_run(config.release_repo, prev_run_id)
        if run_id:
            _run_gh([
                "gh",
                "run",
                "watch",
                run_id,
                "--repo",
                config.release_repo,
                "--exit-status",
            ])


def _latest_publish_catalog_run_id(release_repo: str) -> str:
    res = subprocess.run(
        [
            "gh",
            "run",
            "list",
            "--repo",
            release_repo,
            "--workflow",
            "publish-catalog.yml",
            "--limit",
            "1",
            "--json",
            "databaseId",
            "-q",
            ".[0].databaseId // empty",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    return res.stdout.strip()


def _wait_for_new_catalog_run(release_repo: str, prev_run_id: str, timeout_sec: int = 30) -> str:
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        current = _latest_publish_catalog_run_id(release_repo)
        if current and current != prev_run_id:
            return current
        time.sleep(2)
    return _latest_publish_catalog_run_id(release_repo)
