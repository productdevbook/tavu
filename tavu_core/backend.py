"""Private helper bundled with the Linux distribution, optional in source checkouts."""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CORE = ROOT / ("tavu-core" if getattr(sys, "frozen", False) else "dist/tavu-core")


def core_path(name="tavu-core"):
    path = CORE.with_name(name)
    if (sys.platform == "darwin" and name != "tavu-runner") or os.environ.get(
        "TAVU_BACKEND", "auto"
    ) == "python":
        return None
    if path.is_file() and os.access(path, os.X_OK):
        return path
    return None
