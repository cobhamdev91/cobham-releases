"""Staging, .tar.zst compression, and SHA256SUMS verification."""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from .constants import EXCLUDED_DIRS, EXCLUDED_FILES, EXCLUDED_SUFFIXES, ROOT_EXCLUDED_DIRS
from .manifest import AppReleaseConfig
from .targets import TargetSpec


@dataclass(frozen=True)
class PackagedArtifact:
    """Metadata for a built and verified `.tar.zst` platform archive."""

    platform_key: str
    archive_path: Path
    sha256: str
    size_bytes: int


def _ignore_python_junk(_dir: str, names: list[str]) -> set[str]:
    return {
        n
        for n in names
        if n in EXCLUDED_DIRS
        or n in EXCLUDED_FILES
        or n.startswith(".cobham-stage-")
        or n.endswith(EXCLUDED_SUFFIXES)
    }


def stage_manifest_and_assets(config: AppReleaseConfig, stage_dir: Path) -> None:
    """Copy cobham-app.json, declared icon, and clean Python worker project into `stage_dir`."""
    shutil.copy2(config.app_dir / "cobham-app.json", stage_dir / "cobham-app.json")

    icon_rel = str(config.manifest.get("icon") or "").strip().replace("\\", "/")
    if icon_rel:
        dst_icon = stage_dir / icon_rel
        dst_icon.parent.mkdir(parents=True, exist_ok=True)
        candidates = [
            config.app_dir / icon_rel,
            config.wails_dir / icon_rel,
            config.wails_dir / "build/appicon.png",
            config.wails_dir / "assets/appicon.png",
            config.app_dir / "build/appicon.png",
            config.app_dir / "build/windows/icon.ico",
        ]
        for src_icon in candidates:
            if src_icon.is_file() and (
                src_icon.suffix.lower() == dst_icon.suffix.lower() or not dst_icon.suffix
            ):
                shutil.copy2(src_icon, dst_icon)
                break

    if not config.python_project_dir:
        return

    src_py = (config.app_dir / config.python_project_dir).resolve()
    is_repo_root = src_py == config.app_dir.resolve()
    dst_py = stage_dir if is_repo_root else (stage_dir / config.python_project_dir)

    if is_repo_root:
        for item in sorted(src_py.iterdir()):
            name = item.name
            if name.startswith(".cobham-stage-") or name in EXCLUDED_FILES:
                continue
            if item.is_file():
                if (
                    name in {"pyproject.toml", "uv.lock", ".python-version"}
                    or name.startswith(("README", "LICENSE"))
                    or name.endswith((".py", ".pyi"))
                ):
                    shutil.copy2(item, dst_py / name)
            elif item.is_dir() and name not in ROOT_EXCLUDED_DIRS:
                has_py = False
                for _root, dirs, files in os.walk(item):
                    dirs[:] = [
                        d
                        for d in dirs
                        if d not in EXCLUDED_DIRS and not d.startswith(".cobham-stage-")
                    ]
                    if any(f.endswith((".py", ".pyi")) for f in files):
                        has_py = True
                        break
                if has_py or name == "src":
                    shutil.copytree(item, dst_py / name, dirs_exist_ok=True, ignore=_ignore_python_junk)
    else:
        shutil.copytree(src_py, dst_py, dirs_exist_ok=True, ignore=_ignore_python_junk)


def create_tar_zst(
    config: AppReleaseConfig,
    target: TargetSpec,
    stage_dir: Path,
    out_dir: Path,
) -> PackagedArtifact:
    """Compress `stage_dir` into `<app_id>-<version>-<platform_key>.tar.zst` and verify it."""
    out_dir.mkdir(parents=True, exist_ok=True)
    archive_name = f"{config.app_id}-{config.version}-{target.platform_key}.tar.zst"
    archive_path = out_dir / archive_name

    tar_proc = subprocess.Popen(["tar", "-cf", "-", "."], cwd=str(stage_dir), stdout=subprocess.PIPE)
    zstd_proc = subprocess.Popen(
        ["zstd", "-q", "-f", "-T0", "-o", str(archive_path)],
        stdin=tar_proc.stdout,
    )
    assert tar_proc.stdout is not None
    tar_proc.stdout.close()
    zstd_rc = zstd_proc.wait()
    tar_rc = tar_proc.wait()
    if tar_rc != 0 or zstd_rc != 0:
        raise RuntimeError(f"packaging {archive_name} failed: tar={tar_rc}, zstd={zstd_rc}")

    verify_archive(archive_path)
    digest = sha256_file(archive_path)
    return PackagedArtifact(
        platform_key=target.platform_key,
        archive_path=archive_path,
        sha256=digest,
        size_bytes=archive_path.stat().st_size,
    )


def verify_archive(archive_path: Path) -> None:
    """Verify archive readability and ensure cobham-app.json is present at archive root."""
    res = subprocess.run(
        ["tar", "--zstd", "-tf", str(archive_path)],
        capture_output=True,
        text=True,
        check=True,
    )
    entries = {line.strip().lstrip("./") for line in res.stdout.splitlines() if line.strip()}
    if "cobham-app.json" not in entries:
        raise RuntimeError(f"archive {archive_path.name} is missing cobham-app.json")


def sha256_file(path: Path) -> str:
    """Compute lowercase hexadecimal SHA-256 digest of a file."""
    hasher = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def write_and_verify_sha256sums(artifacts: list[PackagedArtifact], out_dir: Path) -> Path:
    """Write `SHA256SUMS` matching `sha256sum *.tar.zst` and verify every entry."""
    lines = [
        f"{art.sha256}  {art.archive_path.name}\n"
        for art in sorted(artifacts, key=lambda a: a.archive_path.name)
    ]
    sums_path = out_dir / "SHA256SUMS"
    sums_path.write_text("".join(lines), encoding="utf-8")

    # Verify using pure-Python recomputation so this works identically on Linux, macOS, and Windows.
    for line in sums_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        expected_hex, filename = line.split("  ", 1)
        actual_hex = sha256_file(out_dir / filename)
        if actual_hex != expected_hex:
            raise RuntimeError(f"SHA256 mismatch for {filename}: expected {expected_hex}, got {actual_hex}")
    return sums_path
