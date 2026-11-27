# Third-Party Notices

This distribution hub distributes **Cobham Hub**, its companion launch utilities (`cobham-run`, `cobham-cli`), and SHA-256 verified upstream toolchains/sidecars managed on demand inside the user's chosen Cobham ecosystem `<Root>` directory.

## Cobham Hub Application & Embedded Frameworks

- **Cobham Hub / `cobham-run` / `cobham-cli`**
  - Copyright (c) 2026 Cobham
- **Wails v2** — MIT License (https://wails.io/)
- **Vue 3**, **Pinia**, **Vite**, **Tailwind CSS**, **Lucide (`lucide-vue-next`)** — MIT / ISC Licenses
- **Go runtime packages** (`github.com/klauspost/compress` BSD-3-Clause, `github.com/ulikunitz/xz` BSD-3-Clause, `github.com/wailsapp/go-webview2` MIT, `golang.org/x/*` BSD-3-Clause)

## Shared Toolchain & Sidecar Registry (`manifests/toolchains.json`)

All binaries below are downloaded from their upstream project releases and verified against pinned SHA-256 digests recorded in `manifests/toolchains.json` and `catalog.json`:

- **uv** (`0.13.10`)
  - Website: https://github.com/astral-sh/uv
  - License: Apache License 2.0 OR MIT License (dual-licensed)
  - Purpose: Isolated Python toolchain provisioning and `uv sync --frozen` virtual environment management.

- **FFmpeg & FFprobe** (`n8.1.3` Linux/Windows GPL-8.1 builds; `9.1` macOS builds)
  - Website: https://ffmpeg.org/
  - Upstream builds: https://github.com/BtbN/FFmpeg-Builds and https://ffmpeg.martin-riedl.de/
  - License: GNU General Public License v3.0 (GPL-3.0) when built with GPL components (`libx264`, `libx265`, etc.) / LGPL-2.1+
  - Purpose: Audio, video, and image transcoding, probing, and stream processing.

- **Pandoc** (`3.14`)
  - Website: https://pandoc.org/
  - Upstream releases: https://github.com/jgm/pandoc
  - License: GNU General Public License v2.0 or later (GPL-2.0-or-later)
  - Purpose: Universal document format conversion across Markdown, DOCX, ODT, HTML, and plain text.

- **Typst** (`v0.15.1`)
  - Website: https://typst.app/
  - Upstream releases: https://github.com/typst/typst
  - License: Apache License 2.0
  - Purpose: Fast offline PDF typesetting engine.

- **Poppler (`pdftotext`)** (`v26.06.0-1` Linux/macOS; `v26.09.0-0` Windows)
  - Website: https://poppler.freedesktop.org/
  - Upstream releases: https://github.com/unpins/poppler-utils and https://github.com/oschwartz10612/poppler-windows
  - License: GNU General Public License v2.0 or later (GPL-2.0-or-later)
  - Purpose: PDF text-layer extraction and inspection. (On Windows, matching Poppler sibling `.dll` libraries are unpacked alongside `pdftotext.exe`.)

- **resvg** (`v0.50.0`)
  - Website: https://github.com/linebender/resvg
  - License: Mozilla Public License 2.0 (MPL-2.0)
  - Purpose: High-accuracy SVG rendering and rasterization.

- **vtracer** (`0.6.4`)
  - Website: https://github.com/visioncortex/vtracer
  - License: MIT License
  - Purpose: Raster-to-SVG vectorization engine.

- **yt-dlp** (`2026.11.23`, refreshed weekly via `update-yt-dlp.yml`)
  - Website: https://github.com/yt-dlp/yt-dlp
  - License: The Unlicense (Public Domain)
  - Purpose: Media stream extraction and audio/radio playback URL resolution.

## Copyleft License Compliance & Source Code Offers

1. **GPL / LGPL / MPL Components:** Sidecar tools licensed under GPL-2.0-or-later, GPL-3.0, LGPL-2.1-or-later, or MPL-2.0 are executed strictly as standalone external child processes via CLI (`<Root>/bin/sidecars/`), never statically linked into proprietary Cobham application binaries.
2. **Corresponding Source Availability:** Full corresponding upstream source code for every GPL/LGPL/MPL binary referenced or mirrored through `cobham-releases` is available directly from the respective upstream project repositories linked above (matching the exact pinned version tags in `manifests/toolchains.json`). If any GPL/LGPL binary is directly mirrored on `cobham-releases`, the corresponding source archive or written offer valid for three years will be provided alongside that release asset in compliance with GPL Section 3 / GPLv3 Section 6.
