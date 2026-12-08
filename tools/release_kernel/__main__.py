"""Executable module entrypoint: `python3 -m tools.release_kernel` or `python3 tools/release_kernel`."""

from __future__ import annotations

import sys
from pathlib import Path

# Support direct execution via `python3 /path/to/cobham-releases/tools/release_kernel ...`.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from release_kernel.cli import main  # type: ignore[import-not-found]
else:
    from .cli import main

raise SystemExit(main())
