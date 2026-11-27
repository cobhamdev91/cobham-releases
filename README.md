# Cobham Ecosystem Releases (`cobham-releases`)

Public binary distribution hub, static application/toolchain catalogs, shared CI release workflows, and community issue tracker for the Cobham Local-First Application Ecosystem.

> **Security & Source Separation:** This repository contains **zero application source code**. Source repositories remain private under `github.com/cobhamdev91/*`. Only compiled binaries, SHA-256 verified release manifests, static catalogs, and reusable release orchestration workflows live here.

## Download Cobham Hub

Download the latest **Cobham Hub** installer for your operating system from the [`hub-v*` releases](https://github.com/cobhamdev91/cobham-releases/releases):

- **Windows (x64, User-Scope Installer):** `CobhamHub-Setup-x64.exe`
  Installs `cobham-hub.exe`, `cobham-run.exe`, and `cobham-cli.exe` into `%LOCALAPPDATA%\Programs\CobhamHub\` without requiring Administrator elevation and registers the `cobham-hub://` protocol handler under `HKCU\Software\Classes\cobham-hub`.
- **Linux (x86_64):**
  - AppImage (WebKit2GTK 4.1 — Ubuntu 24.04+, Fedora, Arch): `CobhamHub-x86_64-webkit41.AppImage`
  - AppImage (WebKit2GTK 4.0 — Ubuntu 22.04 / older distros): `CobhamHub-x86_64-webkit40.AppImage`
  - Tarball + Installer Script: `CobhamHub-linux-amd64-webkit41.tar.zst` (or `webkit40`) + `install.sh`
- **macOS (Apple Silicon & Intel Universal):** `CobhamHub-universal.dmg`
  Drag `Cobham Hub.app` into `/Applications` or `~/Applications`.

## Static Catalog Endpoints

Cobham Hub fetches static release assets directly without querying unauthenticated `api.github.com` endpoints:

- **Stable channel (default):**
  `https://github.com/cobhamdev91/cobham-releases/releases/download/catalog-stable/catalog.json`
- **Beta channel (opt-in pre-releases):**
  `https://github.com/cobhamdev91/cobham-releases/releases/download/catalog-beta/catalog.json`

## Community Bug Reports & Diagnostics

If an application or runtime fails on your machine:

1. Open **Cobham Hub → System Doctor**.
2. Click **Copy Diagnostic Report** (automatically redacts OS usernames, local home directories, and URL query credentials).
3. Open a new issue at [github.com/cobhamdev91/cobham-releases/issues](https://github.com/cobhamdev91/cobham-releases/issues) and paste the redacted Markdown report.

## Calling the Reusable App Release Workflow (Private App Repos)

Any private Cobham application repository containing `cobham-app.json` can publish to `cobham-releases` with a minimal workflow:

```yaml
name: Release to Cobham Hub

on:
  push:
    tags:
      - "v*"
  workflow_dispatch:

jobs:
  release:
    uses: cobhamdev91/cobham-releases/.github/workflows/reusable-app-release.yml@main
    with:
      app_dir: "."
      frontend_pm: "bun" # bun | npm | pnpm
    secrets:
      COBHAM_RELEASE_PAT: ${{ secrets.COBHAM_RELEASE_PAT }}
```

### Required Repository Secret

- `COBHAM_RELEASE_PAT`: Fine-grained GitHub PAT scoped **exclusively** to `cobhamdev91/cobham-releases` with `Contents: Read and write` and `Actions: Read and write` (for `repository_dispatch` catalog compilation).

## Repository Layout

- `manifests/toolchains.json`: Shared `uv`, default Python version, and open-ended data-driven sidecar registry (`ffmpeg`, `ffprobe`, `pandoc`, `typst`, `pdftotext`, `resvg`, `vtracer`, `yt-dlp`, plus any future tools).
- `manifests/hub.json` & `manifests/hub-beta.json`: Latest Cobham Hub self-update metadata.
- `manifests/stable/<app-id>.json`: Latest stable application release manifests.
- `manifests/beta/<app-id>.json`: Pre-release application manifests routed exclusively to the `beta` channel until promoted to `stable`.
- `.github/workflows/reusable-app-release.yml`: Cross-platform build, test, `.tar.zst` packaging, and release dispatch workflow for private app repos.
- `.github/workflows/publish-catalog.yml`: Concurrency-locked (`catalog-publish`) catalog compiler publishing atomic `catalog.json` to `catalog-stable` and `catalog-beta`.
- `.github/workflows/update-yt-dlp.yml`: Weekly scheduled workflow refreshing pinned `yt-dlp` binaries and `SHA2-256SUMS`.
