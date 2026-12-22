"""Unit tests for the Cobham Release Kernel."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from release_kernel.manifest import discover_workflow_defaults, load_release_config
from release_kernel.notes import extract_release_notes, parse_bilingual_markdown
from release_kernel.packager import PackagedArtifact, stage_manifest_and_assets, write_and_verify_sha256sums
from release_kernel.publisher import build_catalog_dispatch_payload
from release_kernel.targets import preflight_host, resolve_targets


def _make_fake_app(
    root: Path,
    *,
    app_id: str = "sample-app",
    version: str = "1.2.3",
    app_kind: str = "wails",
    wails_dir: str = ".",
    frontend_pm: str = "bun",
    entrypoints: dict[str, str] | None = None,
    with_python: bool = False,
) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "go.mod").write_text("module example.com/sample\n\ngo 1.24\n", encoding="utf-8")
    manifest: dict[str, object] = {
        "schema_version": 1,
        "id": app_id,
        "name": "Sample App",
        "version": version,
        "icon": "assets/appicon.png",
        "entrypoints": entrypoints
        or {
            "windows-amd64": "sample.exe",
            "linux-amd64": "sample",
            "darwin-arm64": "Sample.app/Contents/MacOS/sample",
            "darwin-amd64": "Sample.app/Contents/MacOS/sample",
        },
    }
    if with_python:
        manifest["python"] = {"required": False, "version": "3.12", "project_dir": "pyworker"}
        py_dir = root / "pyworker"
        (py_dir / "worker").mkdir(parents=True, exist_ok=True)
        (py_dir / "pyproject.toml").write_text('[project]\nname = "worker"\nversion = "0.1.0"\n', encoding="utf-8")
        (py_dir / "uv.lock").write_text("# lock\n", encoding="utf-8")
        (py_dir / "worker/server.py").write_text("def run(): pass\n", encoding="utf-8")
        (py_dir / ".venv/bin").mkdir(parents=True, exist_ok=True)
        (py_dir / ".venv/bin/python").write_text("junk", encoding="utf-8")
        (py_dir / "tests").mkdir(parents=True, exist_ok=True)
        (py_dir / "tests/test_worker.py").write_text("junk", encoding="utf-8")

    (root / "cobham-app.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    (root / "assets").mkdir(parents=True, exist_ok=True)
    (root / "assets/appicon.png").write_bytes(b"PNG")

    if app_kind == "wails":
        w_path = root / wails_dir
        w_path.mkdir(parents=True, exist_ok=True)
        (w_path / "wails.json").write_text('{"outputfilename": "sample"}', encoding="utf-8")

    wf_dir = root / ".github/workflows"
    wf_dir.mkdir(parents=True, exist_ok=True)
    wf_lines = [
        "jobs:",
        "  hub-release:",
        "    uses: cobhamdev91/cobham-releases/.github/workflows/reusable-app-release.yml@main",
        "    with:",
        '      app_dir: "."',
        f'      app_kind: "{app_kind}"',
    ]
    if wails_dir != ".":
        wf_lines.append(f'      wails_dir: "{wails_dir}"')
    if app_kind == "wails":
        wf_lines.append(f'      frontend_pm: "{frontend_pm}"')
    (wf_dir / "release-hub.yml").write_text("\n".join(wf_lines) + "\n", encoding="utf-8")
    return root


class ReleaseKernelTest(unittest.TestCase):
    def test_discover_workflow_defaults_and_load_config(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = _make_fake_app(Path(tmp), version="2.0.0-beta.1", wails_dir="apps/desktop", frontend_pm="pnpm")
            wf = discover_workflow_defaults(root)
            self.assertEqual(wf["wails_dir"], "apps/desktop")
            self.assertEqual(wf["frontend_pm"], "pnpm")

            cfg = load_release_config(root)
            self.assertEqual(cfg.app_id, "sample-app")
            self.assertEqual(cfg.channel, "beta")
            self.assertEqual(cfg.release_tag, "sample-app-v2.0.0-beta.1")
            self.assertEqual(cfg.wails_dir, (root / "apps/desktop").resolve())

    def test_resolve_targets_supports_linux_windows_macos_groups_and_webkit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = _make_fake_app(Path(tmp))
            cfg = load_release_config(root)

            # Default on Linux host: webkit41 + windows-amd64 (no macOS, no webkit40).
            default_linux = resolve_targets(cfg, host_os="linux")
            self.assertEqual([t.platform_key for t in default_linux], ["windows-amd64", "linux-amd64-webkit41"])

            # Explicit linux + windows + macos groups.
            lin_win = resolve_targets(cfg, requested_targets=["linux", "windows"], linux_webkit=["41"])
            self.assertEqual([t.platform_key for t in lin_win], ["linux-amd64-webkit41", "windows-amd64"])

            both_webkit = resolve_targets(cfg, requested_targets=["linux"], linux_webkit=["41", "40"])
            self.assertEqual([t.platform_key for t in both_webkit], ["linux-amd64-webkit41", "linux-amd64-webkit40"])

            mac = resolve_targets(cfg, requested_targets=["macos"])
            self.assertEqual([t.platform_key for t in mac], ["darwin-arm64", "darwin-amd64"])

            # Pure-Go app resolves linux-amd64 instead of webkit variants.
            go_root = _make_fake_app(Path(tmp) / "goapp", app_kind="go")
            go_cfg = load_release_config(go_root)
            go_all = resolve_targets(go_cfg, requested_targets=["linux,windows,macos"])
            self.assertEqual(
                [t.platform_key for t in go_all],
                ["linux-amd64", "windows-amd64", "darwin-arm64", "darwin-amd64"],
            )

    def test_preflight_blocks_wails_macos_on_linux_but_allows_pure_go_macos(self) -> None:
        fake_which = lambda cmd: f"/usr/bin/{cmd}" if cmd in {"go", "tar", "zstd", "gh", "wails", "bun"} else None
        fake_pkg = lambda pkg: pkg == "webkit2gtk-4.1"

        with tempfile.TemporaryDirectory() as tmp:
            wails_cfg = load_release_config(_make_fake_app(Path(tmp) / "w"))
            mac_targets = resolve_targets(wails_cfg, requested_targets=["macos"])
            with self.assertRaises(RuntimeError) as ctx:
                preflight_host(
                    wails_cfg,
                    mac_targets,
                    host_os="linux",
                    which_fn=fake_which,
                    pkg_config_exists_fn=fake_pkg,
                )
            self.assertIn("requires a macOS host", str(ctx.exception))

            go_cfg = load_release_config(_make_fake_app(Path(tmp) / "g", app_kind="go"))
            go_mac = resolve_targets(go_cfg, requested_targets=["macos"])
            warnings = preflight_host(
                go_cfg,
                go_mac,
                host_os="linux",
                which_fn=fake_which,
                pkg_config_exists_fn=fake_pkg,
            )
            self.assertEqual(warnings, [])

    def test_bilingual_notes_parsing_and_staging_hygiene(self) -> None:
        md = """# Sample v1.2.3

## Tiếng Việt (vi)
- Tính năng A

## English (en)
- Feature A
"""
        vi, en = parse_bilingual_markdown(md)
        self.assertEqual(vi, "- Tính năng A")
        self.assertEqual(en, "- Feature A")

        with tempfile.TemporaryDirectory() as tmp:
            root = _make_fake_app(Path(tmp), with_python=True)
            note_dir = root / "contexts/release/2026-12-08"
            note_dir.mkdir(parents=True, exist_ok=True)
            (note_dir / "083000-v1.2.3.md").write_text(md, encoding="utf-8")

            notes = extract_release_notes(root, "1.2.3")
            self.assertEqual(notes["vi"], "- Tính năng A")
            self.assertEqual(notes["en"], "- Feature A")
            self.assertTrue(notes["source"].endswith("083000-v1.2.3.md"))

            cfg = load_release_config(root)
            stage = Path(tmp) / "stage"
            stage.mkdir()
            stage_manifest_and_assets(cfg, stage)

            self.assertTrue((stage / "cobham-app.json").is_file())
            self.assertTrue((stage / "assets/appicon.png").is_file())
            self.assertTrue((stage / "pyworker/worker/server.py").is_file())
            self.assertFalse((stage / "pyworker/.venv").exists())
            self.assertFalse((stage / "pyworker/tests").exists())

            out_dir = Path(tmp) / "out"
            out_dir.mkdir()
            fake_arc = out_dir / "sample-app-1.2.3-linux-amd64-webkit41.tar.zst"
            fake_arc.write_bytes(b"fake-zst")
            art = PackagedArtifact(
                platform_key="linux-amd64-webkit41",
                archive_path=fake_arc,
                sha256="2b6c2e2e2f7f05c83cb5a20f62c0b7a8a3e6bb67f2c27f9d4c4c90b7d3b4d111",
                size_bytes=fake_arc.stat().st_size,
            )
            # Recompute real digest via write_and_verify_sha256sums
            from release_kernel.packager import sha256_file

            real_art = PackagedArtifact(
                platform_key=art.platform_key,
                archive_path=fake_arc,
                sha256=sha256_file(fake_arc),
                size_bytes=fake_arc.stat().st_size,
            )
            sums = write_and_verify_sha256sums([real_art], out_dir)
            self.assertIn(fake_arc.name, sums.read_text(encoding="utf-8"))

            payload = build_catalog_dispatch_payload(cfg, [real_art], notes)
            self.assertEqual(payload["event_type"], "catalog-update")
            self.assertEqual(payload["client_payload"]["app_id"], "sample-app")
            self.assertEqual(payload["client_payload"]["release"]["release_notes"]["vi"], "- Tính năng A")

    def test_parse_cargo_bin_name_supports_package_and_explicit_bin(self) -> None:
        from release_kernel.builders import _parse_cargo_bin_name

        with tempfile.TemporaryDirectory() as tmp:
            pkg_toml = Path(tmp) / "Cargo.toml"
            pkg_toml.write_text('[package]\nname = "cvt-renderer"\nversion = "0.9.1"\n', encoding="utf-8")
            self.assertEqual(_parse_cargo_bin_name(pkg_toml), "cvt-renderer")

            bin_toml = Path(tmp) / "CargoBin.toml"
            bin_toml.write_text(
                '[package]\nname = "my-crate"\n\n[[bin]]\nname = "custom-bin"\npath = "src/main.rs"\n',
                encoding="utf-8",
            )
            self.assertEqual(_parse_cargo_bin_name(bin_toml), "custom-bin")


if __name__ == "__main__":
    unittest.main()
