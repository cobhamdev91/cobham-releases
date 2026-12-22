"""Modular frontend, Wails GUI, pure-Go, and companion binary builders."""

from __future__ import annotations

import json
import os
import plistlib
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from .manifest import AppReleaseConfig
from .targets import TargetSpec, normalize_host_os


def _run_cmd(cmd: list[str], *, cwd: Path, env: dict[str, str] | None = None) -> None:
    print(f"+ ({cwd}) {' '.join(cmd)}", flush=True)
    subprocess.run(cmd, cwd=str(cwd), env=env, check=True)


def run_pre_build(config: AppReleaseConfig) -> None:
    """Execute optional `pre_build_cmd` inside `config.app_dir`."""
    if not config.pre_build_cmd:
        return
    print(f"+ ({config.app_dir}) bash -c {config.pre_build_cmd!r}", flush=True)
    subprocess.run(["bash", "-euo", "pipefail", "-c", config.pre_build_cmd], cwd=str(config.app_dir), check=True)


def build_frontend(config: AppReleaseConfig, *, install_deps: bool = False) -> None:
    """Build Wails frontend production bundle once before compiling target binaries.

    Args:
        config: Validated application release configuration.
        install_deps: Run frozen dependency install before building (default: only when node_modules is missing).
    """
    if config.app_kind != "wails":
        return
    fe_dir = config.wails_dir / "frontend"
    if not fe_dir.is_dir():
        return

    pm = config.frontend_pm
    has_node_modules = (fe_dir / "node_modules").is_dir()

    if pm == "pnpm" and not shutil.which("pnpm") and shutil.which("npm") and has_node_modules:
        _run_cmd(["npm", "run", "build"], cwd=fe_dir)
        return

    if install_deps or not has_node_modules:
        if pm == "bun":
            _run_cmd(["bun", "install", "--frozen-lockfile"], cwd=fe_dir)
        elif pm == "npm":
            _run_cmd(["npm", "ci"], cwd=fe_dir)
        else:
            _run_cmd(["pnpm", "install", "--frozen-lockfile"], cwd=fe_dir)

    _run_cmd([pm, "run", "build"], cwd=fe_dir)


def _windows_build_env(base_env: dict[str, str], windows_cgo: str) -> dict[str, str]:
    env = dict(base_env)
    host_os = normalize_host_os()
    if host_os == "windows":
        return env
    if windows_cgo == "1":
        env["CGO_ENABLED"] = "1"
        env.setdefault("CC", "x86_64-w64-mingw32-gcc")
        env.setdefault("CXX", "x86_64-w64-mingw32-g++")
    elif windows_cgo == "0":
        env["CGO_ENABLED"] = "0"
    else:
        # auto: prefer pure Go (CGO_ENABLED=0) on cross-compile unless explicitly enabled.
        env["CGO_ENABLED"] = "0"
    return env


def build_target_binaries(
    config: AppReleaseConfig,
    target: TargetSpec,
    stage_dir: Path,
    *,
    windows_cgo: str = "auto",
) -> Path:
    """Compile the main GUI/CLI binary and companion binaries into `stage_dir`.

    Args:
        config: Validated application release configuration.
        target: Target platform specification.
        stage_dir: Clean staging directory for this target archive.
        windows_cgo: `auto`, `0`, or `1` for Windows cross-compilation.

    Returns:
        Path to the staged primary executable file.
    """
    entrypoint_rel = target.entrypoint.replace("\\", "/").lstrip("./")
    if config.app_kind == "go":
        dst_entry, companion_dir = _build_go_main(config, target, stage_dir, entrypoint_rel)
    else:
        dst_entry, companion_dir = _build_wails_main(
            config, target, stage_dir, entrypoint_rel, windows_cgo=windows_cgo
        )

    _build_companions(config, target, stage_dir, companion_dir, windows_cgo=windows_cgo)
    return dst_entry


def _build_go_main(
    config: AppReleaseConfig,
    target: TargetSpec,
    stage_dir: Path,
    entrypoint_rel: str,
) -> tuple[Path, Path]:
    entry_stem = Path(entrypoint_rel).stem
    main_pkg = "."
    for cand in (config.app_dir / "cmd" / config.app_id, config.app_dir / "cmd" / entry_stem):
        if cand.is_dir():
            main_pkg = "./" + cand.relative_to(config.app_dir).as_posix()
            break

    ldflags = f"-s -w -X main.hubAppVersion={config.version}"
    if target.goos == "windows":
        ldflags += " -H windowsgui"

    go_env = os.environ.copy()
    go_env["CGO_ENABLED"] = "0"
    go_env["GOOS"] = target.goos
    go_env["GOARCH"] = target.goarch

    dst_entry = stage_dir / entrypoint_rel
    dst_entry.parent.mkdir(parents=True, exist_ok=True)
    _run_cmd(
        ["go", "build", "-trimpath", f"-ldflags={ldflags}", "-o", str(dst_entry), main_pkg],
        cwd=config.app_dir,
        env=go_env,
    )
    if target.goos != "windows":
        dst_entry.chmod(0o755)

    if target.goos == "darwin" and ".app/" in entrypoint_rel:
        bundle_rel = entrypoint_rel.split(".app/", 1)[0] + ".app"
        dst_bundle = stage_dir / bundle_rel
        contents_dir = dst_bundle / "Contents"
        macos_dir = contents_dir / "MacOS"
        contents_dir.mkdir(parents=True, exist_ok=True)
        bundle_id = "com.cobham." + re.sub(r"[^A-Za-z0-9.-]+", "-", config.app_id).strip("-").lower()
        plist_data = {
            "CFBundleExecutable": dst_entry.name,
            "CFBundleName": str(config.manifest.get("name") or config.app_id),
            "CFBundleIdentifier": bundle_id,
            "CFBundleVersion": config.version,
            "CFBundleShortVersionString": config.version.split("+", 1)[0].split("-", 1)[0],
            "CFBundlePackageType": "APPL",
            "LSUIElement": True,
        }
        with (contents_dir / "Info.plist").open("wb") as fh:
            plistlib.dump(plist_data, fh)
        return dst_entry, macos_dir

    return dst_entry, dst_entry.parent


def _build_wails_main(
    config: AppReleaseConfig,
    target: TargetSpec,
    stage_dir: Path,
    entrypoint_rel: str,
    *,
    windows_cgo: str,
) -> tuple[Path, Path]:
    wails_root = config.wails_dir
    created_appicon = False
    wails_icon = wails_root / "build/appicon.png"
    src_icon_asset = wails_root / "assets/appicon.png"
    if not wails_icon.is_file() and src_icon_asset.is_file():
        wails_icon.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_icon_asset, wails_icon)
        created_appicon = True

    build_bin_dir = wails_root / "build/bin"
    try:
        wails_cmd = [
            "wails",
            "build",
            "-clean",
            "-s",
            "-platform",
            target.wails_platform,
            "-ldflags",
            f"-X main.hubAppVersion={config.version}",
        ]
        if target.tags:
            wails_cmd.extend(["-tags", target.tags])

        env = os.environ.copy()
        if target.goos == "windows":
            env = _windows_build_env(env, windows_cgo)

        _run_cmd(wails_cmd, cwd=wails_root, env=env)

        wails_cfg = {}
        wails_json = wails_root / "wails.json"
        if wails_json.is_file():
            wails_cfg = json.loads(wails_json.read_text(encoding="utf-8"))
        out_filename = str(wails_cfg.get("outputfilename") or config.app_id).strip()

        if target.goos == "darwin" and ".app/" in entrypoint_rel:
            bundle_rel = entrypoint_rel.split(".app/", 1)[0] + ".app"
            app_bundles = sorted(build_bin_dir.glob("*.app"))
            if not app_bundles:
                raise RuntimeError(f"no .app bundle produced in {build_bin_dir}")
            dst_bundle = stage_dir / bundle_rel
            dst_bundle.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(app_bundles[0], dst_bundle, symlinks=True)
            dst_entry = stage_dir / entrypoint_rel
            macos_dir = dst_bundle / "Contents" / "MacOS"
            info_plist = dst_bundle / "Contents" / "Info.plist"
            plist_data = None
            if info_plist.is_file():
                raw_plist = info_plist.read_bytes()
                try:
                    plist_data = plistlib.loads(raw_plist)
                except plistlib.InvalidFileException:
                    plist_data = plistlib.loads(raw_plist, fmt=plistlib.FMT_XML)
            if not dst_entry.is_file():
                orig_name = str((plist_data or {}).get("CFBundleExecutable") or "").strip()
                src_exe = (macos_dir / orig_name) if orig_name and (macos_dir / orig_name).is_file() else None
                if src_exe is None:
                    cands = sorted(p for p in macos_dir.iterdir() if p.is_file())
                    if not cands:
                        raise RuntimeError(f"missing executable inside {macos_dir}")
                    src_exe = cands[0]
                dst_entry.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(src_exe), str(dst_entry))
            if (
                plist_data is not None
                and dst_entry.parent == macos_dir
                and plist_data.get("CFBundleExecutable") != dst_entry.name
            ):
                plist_data["CFBundleExecutable"] = dst_entry.name
                with info_plist.open("wb") as fh:
                    plistlib.dump(plist_data, fh)
            dst_entry.chmod(0o755)
            return dst_entry, macos_dir

        suffix = ".exe" if target.goos == "windows" else ""
        candidates: list[Path] = []
        if out_filename:
            if (build_bin_dir / f"{out_filename}{suffix}").is_file():
                candidates.append(build_bin_dir / f"{out_filename}{suffix}")
            elif (build_bin_dir / out_filename).is_file():
                candidates.append(build_bin_dir / out_filename)
        if not candidates:
            candidates = [p for p in sorted(build_bin_dir.iterdir()) if p.is_file()]
        if not candidates:
            raise RuntimeError(f"no Wails binary produced in {build_bin_dir}")

        dst_entry = stage_dir / entrypoint_rel
        dst_entry.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(candidates[0], dst_entry)
        if target.goos != "windows":
            dst_entry.chmod(0o755)
        return dst_entry, dst_entry.parent
    finally:
        if created_appicon and wails_icon.exists():
            wails_icon.unlink()
        if build_bin_dir.exists():
            shutil.rmtree(build_bin_dir, ignore_errors=True)


def _parse_cargo_bin_name(cargo_toml: Path) -> str:
    """Extract the primary binary name from a Rust crate's Cargo.toml."""
    raw = cargo_toml.read_text(encoding="utf-8")
    try:
        import tomllib  # Python 3.11+

        data = tomllib.loads(raw)
        bins = data.get("bin")
        if isinstance(bins, list) and bins and isinstance(bins[0], dict):
            name = str(bins[0].get("name") or "").strip()
            if name:
                return name
        pkg = data.get("package")
        if isinstance(pkg, dict):
            name = str(pkg.get("name") or "").strip()
            if name:
                return name
    except Exception:
        pass
    match = re.search(r'(?m)^\s*name\s*=\s*"([^"]+)"', raw)
    if match:
        return match.group(1).strip()
    return cargo_toml.parent.name


def _rust_target_triple(goos: str, goarch: str) -> str:
    mapping = {
        ("windows", "amd64"): "x86_64-pc-windows-gnu",
        ("linux", "amd64"): "x86_64-unknown-linux-gnu",
        ("darwin", "arm64"): "aarch64-apple-darwin",
        ("darwin", "amd64"): "x86_64-apple-darwin",
    }
    return mapping.get((goos, goarch), "")


def _select_windows_rust_toolchain() -> str:
    """Prefer installed GNU toolchain on Windows when MSVC link.exe is unavailable."""
    if shutil.which("link"):
        return ""
    if not shutil.which("rustup"):
        return ""
    res = subprocess.run(
        ["rustup", "toolchain", "list"],
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        return ""
    for line in res.stdout.splitlines():
        name = line.strip().split()[0] if line.strip() else ""
        if name == "stable-x86_64-pc-windows-gnu":
            return name
    for line in res.stdout.splitlines():
        name = line.strip().split()[0] if line.strip() else ""
        if "x86_64-pc-windows-gnu" in name:
            return name
    return ""


def _build_rust_companion(
    config: AppReleaseConfig,
    target: TargetSpec,
    stage_dir: Path,
    companion_dir: Path,
    comp_dir: Path,
) -> None:
    """Compile a Rust crate declared in companion_binaries into companion_dir."""
    cargo_toml = comp_dir / "Cargo.toml"
    bin_stem = _parse_cargo_bin_name(cargo_toml)
    bin_name = f"{bin_stem}.exe" if target.goos == "windows" else bin_stem

    host_os = normalize_host_os()
    cmd = ["cargo"]
    cross_triple = ""

    if host_os == "windows" and target.goos == "windows":
        gnu_tc = _select_windows_rust_toolchain()
        if gnu_tc:
            cmd.append(f"+{gnu_tc}")
    elif (host_os == "linux" and target.goos != "linux") or (
        host_os == "macos" and target.goos != "darwin"
    ) or (host_os == "windows" and target.goos != "windows"):
        cross_triple = _rust_target_triple(target.goos, target.goarch)
        if not cross_triple:
            raise RuntimeError(
                f"unsupported Rust cross-compilation from {host_os} to {target.goos}/{target.goarch}"
            )

    with tempfile.TemporaryDirectory(prefix=f"cobham-rust-{bin_stem}-") as rust_target_tmp:
        cmd.extend(["build", "--release", "--manifest-path", str(cargo_toml), "--target-dir", rust_target_tmp])
        if cross_triple:
            cmd.extend(["--target", cross_triple])
        _run_cmd(cmd, cwd=config.app_dir)

        built_bin = (
            Path(rust_target_tmp) / cross_triple / "release" / bin_name
            if cross_triple
            else Path(rust_target_tmp) / "release" / bin_name
        )
        if not built_bin.is_file():
            raise RuntimeError(f"Rust companion build succeeded but binary not found: {built_bin}")

        out_bin = companion_dir / bin_name
        out_bin.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(built_bin, out_bin)
        if target.goos != "windows":
            out_bin.chmod(0o755)
        if target.goos == "darwin":
            root_copy = stage_dir / bin_stem
            if not root_copy.exists():
                shutil.copy2(out_bin, root_copy)
                root_copy.chmod(0o755)


def _build_companions(
    config: AppReleaseConfig,
    target: TargetSpec,
    stage_dir: Path,
    companion_dir: Path,
    *,
    windows_cgo: str,
) -> None:
    env = os.environ.copy()
    env["GOOS"] = target.goos
    env["GOARCH"] = target.goarch
    if config.app_kind == "go":
        env["CGO_ENABLED"] = "0"
    elif target.goos == "windows":
        env = _windows_build_env(env, windows_cgo)

    for comp in config.manifest.get("companion_binaries") or []:
        comp_str = str(comp).strip()
        if not comp_str:
            continue
        comp_path = (config.app_dir / comp_str).resolve()
        if (comp_path / "Cargo.toml").is_file():
            _build_rust_companion(config, target, stage_dir, companion_dir, comp_path)
            continue
        name = Path(comp_str).name
        if target.goos == "windows" and not name.lower().endswith(".exe"):
            name += ".exe"
        out_bin = companion_dir / name
        out_bin.parent.mkdir(parents=True, exist_ok=True)
        _run_cmd(
            ["go", "build", "-trimpath", "-ldflags=-s -w", "-o", str(out_bin), comp_str],
            cwd=config.app_dir,
            env=env,
        )
        if target.goos != "windows":
            out_bin.chmod(0o755)
        if target.goos == "darwin":
            root_copy = stage_dir / Path(comp_str).name
            if not root_copy.exists():
                shutil.copy2(out_bin, root_copy)
                root_copy.chmod(0o755)
