"""Bilingual release notes extraction for Cobham Hub catalog publishing."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

_VI_HEADING_RE = re.compile(r"^##\s+Tiếng\s+Việt(?:\s*\(vi\))?\s*$", re.IGNORECASE)
_EN_HEADING_RE = re.compile(r"^##\s+English(?:\s*\(en\))?\s*$", re.IGNORECASE)
_ANY_H2_RE = re.compile(r"^##\s+")


def parse_bilingual_markdown(markdown_text: str) -> tuple[str, str]:
    """Extract Vietnamese (`vi`) and English (`en`) sections from a release markdown document.

    Args:
        markdown_text: Full markdown content from `contexts/release/...`.

    Returns:
        Tuple `(vi_text, en_text)`.
    """
    vi_lines: list[str] = []
    en_lines: list[str] = []
    section = ""
    for line in markdown_text.splitlines():
        if _VI_HEADING_RE.match(line):
            section = "vi"
            continue
        if _EN_HEADING_RE.match(line):
            section = "en"
            continue
        if _ANY_H2_RE.match(line):
            section = ""
            continue
        if section == "vi":
            vi_lines.append(line)
        elif section == "en":
            en_lines.append(line)
    return "\n".join(vi_lines).strip(), "\n".join(en_lines).strip()


def find_release_notes_file(repo_root: Path, version: str) -> Path | None:
    """Locate the newest `contexts/release/**/*-v<version>.md` file (or `v<version>.md`)."""
    release_dir = repo_root / "contexts/release"
    if not release_dir.is_dir():
        return None
    suffixes = (f"-v{version}.md", f"v{version}.md")
    matches = sorted(
        p for p in release_dir.rglob("*.md")
        if p.is_file() and any(p.name.endswith(s) for s in suffixes)
    )
    return matches[-1] if matches else None


def extract_release_notes(repo_root: Path, version: str) -> dict[str, str]:
    """Extract bilingual release notes using repo script first, then built-in parser fallback.

    Args:
        repo_root: Application repository root directory.
        version: Target SemVer string without leading `v`.

    Returns:
        Dict with keys `vi`, `en`, and `source`.
    """
    helper = repo_root / "scripts/extract_release_notes.py"
    if helper.is_file():
        res = subprocess.run(
            [sys.executable, str(helper), "--version", version],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode == 0 and res.stdout.strip():
            parsed = json.loads(res.stdout)
            return {
                "vi": str(parsed.get("vi") or "").strip(),
                "en": str(parsed.get("en") or "").strip(),
                "source": str(parsed.get("source") or str(helper.relative_to(repo_root))),
            }

    note_file = find_release_notes_file(repo_root, version)
    if note_file is not None:
        vi_text, en_text = parse_bilingual_markdown(note_file.read_text(encoding="utf-8"))
        return {
            "vi": vi_text,
            "en": en_text,
            "source": note_file.relative_to(repo_root).as_posix(),
        }

    return {"vi": "", "en": "", "source": ""}
