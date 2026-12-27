#!/usr/bin/env python3
"""Build a standalone Python zip application and a source archive without local tools."""

import shutil
import stat
import tarfile
import tempfile
import zipapp
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"

BOOT = """import runpy
import sys
import tempfile
import zipfile
from pathlib import Path

if sys.version_info < (3, 11) or sys.platform not in ("linux", "darwin"):
    sys.exit("Tavu requires Linux or macOS and Python 3.11+")
with tempfile.TemporaryDirectory(prefix="tavu-cli-") as work:
    # Only the files bundled by the official build are extracted.
    with zipfile.ZipFile(sys.argv[0]) as package:
        package.extractall(work)
    sys.path.insert(0, work)
    runpy.run_path(str(Path(work) / "tavu.py"), run_name="__main__")
"""


def sources(folder):
    for path in sorted(folder.rglob("*")):
        if path.is_file() and "__pycache__" not in path.parts and not path.name.endswith(".pyc"):
            yield path


def build():
    DIST.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as work:
        source = Path(work)
        for name in ("tavu.py", "chromium.patch"):
            shutil.copyfile(ROOT / name, source / name)
        for path in sources(ROOT / "tavu_core"):
            out = source / path.relative_to(ROOT)
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, out)
        (source / "__main__.py").write_text(BOOT)
        zipapp.create_archive(
            source, DIST / "tavu", interpreter="/usr/bin/env python3", compressed=True
        )
        (DIST / "tavu").chmod(0o755)
    with zipfile.ZipFile(DIST / "tavu-tabs.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for path in sources(ROOT / "tabs"):
            z.write(path, path.relative_to(ROOT / "tabs"))
    with tarfile.open(ROOT / "tavu.tar.gz", "w:gz") as archive:
        for name in (
            "README.md",
            "LICENSE",
            "tavu.py",
            "tavu",
            "chromium.patch",
            "ruff.toml",
            ".gitignore",
        ):
            archive.add(ROOT / name, arcname="tavu/" + name)
        for folder in (
            "native",
            "tavu_core",
            "scripts",
            "example",
            "tests",
            "tabs",
            "benchmarks",
            "docs",
        ):
            for path in sources(ROOT / folder):
                archive.add(path, arcname="tavu/" + str(path.relative_to(ROOT)))
    assert (DIST / "tavu").stat().st_mode & stat.S_IXUSR


if __name__ == "__main__":
    build()
