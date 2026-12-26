#!/usr/bin/env python3
"""Check both packages from a clean directory, without changing installed programs."""

import hashlib
import json
import os
import runpy
import shutil
import subprocess
import tarfile
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"


def run_check(program, folder, standalone):
    def execute(*args, isolated=False, ok=True):
        env = os.environ.copy()
        env.pop("TAVU_BACKEND", None)
        if isolated:
            env["PATH"] = "/nonexistent"
        return subprocess.run(
            [program, *args], cwd=folder, env=env, capture_output=True, timeout=60, check=ok
        )

    version = execute("--version", isolated=standalone).stdout.decode().strip()
    expected = runpy.run_path(str(ROOT / "tavu_core/__init__.py"))["VERSION"]
    if version != f"Tavu {expected}":
        raise ValueError(version)
    if standalone:
        row = json.loads(
            execute("measure", "/usr/bin/printf", "--arg", "Tavu", isolated=True).stdout
        )
        if row["stdout_sha256"] != [hashlib.sha256(b"Tavu").hexdigest()]:
            raise ValueError("isolated executable did not reproduce output")
    (folder / "input.txt").write_text("sample\n")
    execute(
        "optimize",
        "--runs",
        "3",
        "--no-bolt",
        "--output-file",
        "copy.txt",
        "-o",
        "result",
        "--",
        "/bin/cp",
        "input.txt",
        "{output}",
    )
    execute("verify", "result")
    subprocess.run([folder / "result/run", "copy.txt"], cwd=folder, check=True)
    if (folder / "copy.txt").read_bytes() != (folder / "input.txt").read_bytes():
        raise ValueError("file round trip failed")
    (folder / "result/report.json").write_text("{}")
    if not execute("verify", "result", ok=False).returncode:
        raise ValueError("modified report accepted")
    execute("analyze", "--report", "scan.json", "/bin/echo", ROOT / "example/rows.cjs")
    data = json.loads((folder / "scan.json").read_text())
    if data["files"][0]["scanner"] != ("native" if standalone else "python"):
        raise ValueError("unexpected scanner")
    print(program.name, version, "OK")


def main():
    with tempfile.TemporaryDirectory() as work:
        for name in ("tavu", "tavu-linux"):
            folder = Path(work) / name
            folder.mkdir()
            program = folder / name
            shutil.copy(DIST / name, program)
            run_check(program, folder, name == "tavu-linux")
    with zipfile.ZipFile(DIST / "tavu-tabs.zip") as archive:
        if archive.testzip() or "manifest.json" not in archive.namelist():
            raise ValueError("extension package invalid")
        files = {
            path.relative_to(ROOT / "tabs").as_posix(): path
            for path in (ROOT / "tabs").rglob("*")
            if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc"
        }
        if sorted(archive.namelist()) != sorted(files):
            raise ValueError("extension package file list outdated")
        for name, path in files.items():
            if archive.read(name) != path.read_bytes():
                raise ValueError(f"extension package outdated: {name}")
    with tarfile.open(ROOT / "tavu.tar.gz") as archive:
        for member in archive:
            if set(Path(member.name).parts) & {
                ".work",
                ".tools",
                "sonuclar",
                "dist",
                "__pycache__",
            }:
                raise ValueError("unexpected local data")
        for path in [
            "native/runner.c",
            "native/core.cpp",
            "tavu.py",
            "README.md",
            "docs/sonuclar.html",
            "tavu_core/verify.py",
        ]:
            if archive.extractfile("tavu/" + path).read() != (ROOT / path).read_bytes():
                raise ValueError(f"source archive outdated: {path}")
    with (DIST / "SHA256SUMS").open("w") as checks:
        for name in (
            "dist/tavu-linux",
            "dist/tavu",
            "dist/tavu-tabs.zip",
            "tavu.tar.gz",
            "docs/sonuclar.html",
        ):
            with (ROOT / name).open("rb") as stream:
                checks.write(hashlib.file_digest(stream, "sha256").hexdigest() + "  " + name + "\n")


if __name__ == "__main__":
    main()
