#!/usr/bin/env python3
"""Build native helpers or a self-contained executable."""

import argparse
import os
import platform
import subprocess
import sys
import sysconfig
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"


def build(bundle):
    DIST.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=DIST) as folder:
        tmp = Path(folder)
        darwin = sys.platform == "darwin"
        executable = f"tavu-macos-{platform.machine()}" if darwin else "tavu-linux"
        binaries = []
        if not darwin:
            name = "tavu-core"
            subprocess.run(
                [
                    os.environ.get("CXX", "g++"),
                    "-std=c++17",
                    "-Wall",
                    "-Wextra",
                    "-Werror",
                    "-O3",
                    "-s",
                    ROOT / "native/core.cpp",
                    "-o",
                    tmp / name,
                ],
                check=True,
            )
            (tmp / name).replace(DIST / name)
            binaries = ["--add-binary", f"{DIST / name}:."]
        subprocess.run(
            [
                os.environ.get("CC", "gcc"),
                "-std=c11",
                "-Wall",
                "-Wextra",
                "-Werror",
                "-O2",
                *([] if darwin else ["-s"]),
                ROOT / "native/runner.c",
                "-o",
                tmp / "tavu-runner",
            ],
            check=True,
        )
        (tmp / "tavu-runner").replace(DIST / "tavu-runner")
        if bundle:
            license_path = Path(sysconfig.get_path("stdlib")) / "LICENSE.txt"
            notices = ["--add-data", f"{license_path}:licenses/python"] if license_path.is_file() else []
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "PyInstaller",
                    "--onefile",
                    "--clean",
                    "--noconfirm",
                    "--log-level",
                    "WARN",
                    "--distpath",
                    str(tmp / "out"),
                    "--workpath",
                    str(tmp / "build"),
                    "--specpath",
                    str(tmp),
                    "--name",
                    executable,
                    *binaries,
                    "--add-binary",
                    f"{DIST / 'tavu-runner'}:.",
                    "--add-data",
                    f"{ROOT / 'chromium.patch'}:.",
                    "--add-data",
                    f"{ROOT / 'tavu_core/js_rewrite.mjs'}:tavu_core",
                    "--add-data",
                    f"{ROOT / 'tavu_core/vendor'}:tavu_core/vendor",
                    *notices,
                    ROOT / "tavu.py",
                ],
                check=True,
                cwd=ROOT,
            )
            (tmp / "out" / executable).replace(DIST / executable)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", action="store_true")
    build(parser.parse_args().bundle)
