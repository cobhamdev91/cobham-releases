# Cobham Release Kernel (`tools/release_kernel`)

Zero-dependency Python 3 release kernel shared across Cobham Hub ecosystem apps (`wails` and pure-`go`). Produces the exact `.tar.zst` archive layout, `SHA256SUMS`, GitHub Release assets, and `catalog-update` dispatch payload expected by `.github/workflows/reusable-app-release.yml` and `.github/workflows/publish-catalog.yml`.

## Usage

```bash
# Dry-run plan & toolchain preflight (no build/upload)
python3 /path/to/cobham-releases/tools/release_kernel \
  --repo /path/to/app \
  --targets linux,windows \
  --dry-run

# Build & publish Fedora (webkit41) + Windows (amd64) locally ($0 GitHub Actions)
python3 /path/to/cobham-releases/tools/release_kernel \
  --repo /path/to/app \
  --targets linux,windows

# Linux only (both webkit41 and legacy webkit40 when host supports both)
python3 /path/to/cobham-releases/tools/release_kernel \
  --repo /path/to/app \
  --targets linux \
  --linux-webkit 41,40

# macOS targets (Wails requires macOS host; pure-Go apps cross-compile from Linux)
python3 /path/to/cobham-releases/tools/release_kernel \
  --repo /path/to/app \
  --targets macos
```

## Module Layout

- `constants.py` — SSOT platform specs, target aliases (`linux`, `windows`, `macos`, `all`), and staging exclusions.
- `manifest.py` — `cobham-app.json` + `.github/workflows/release-hub.yml` auto-discovery and validation.
- `targets.py` — `--targets` resolution and host OS/toolchain preflight checks.
- `notes.py` — Bilingual (`vi`/`en`) release notes extraction (`scripts/extract_release_notes.py` + built-in `contexts/release/` fallback).
- `builders.py` — Frontend, Wails GUI, pure-Go, and companion binary compilation.
- `packager.py` — Clean staging, `.tar.zst` compression, archive inspection, and `SHA256SUMS` verification.
- `publisher.py` — Draft release creation, asset upload with retry, publish, `catalog-update` dispatch, and `Publish Catalog` watch.
- `cli.py` / `__main__.py` — CLI orchestration and clean-working-tree guardrails.
