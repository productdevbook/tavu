"""Non-executing availability checks for optional backends."""

import platform
import shutil
import sys
from pathlib import Path

from .backend import core_path
from .bolt import bolt_path, merger_path
from .elf import ROOT, unstrip_tool


def cmake_path():
    local = ROOT / ".tools/cmake/bin/cmake"
    return shutil.which("cmake") or (local if local.is_file() else "cmake")


def doctor(a):
    print(f"{platform.system()} {platform.machine()} · Python {platform.python_version()}")
    if sys.platform == "darwin":
        from .darwin import accounting

        _, seconds_per_tick = accounting()
        print(f"Mach clock              {seconds_per_tick * 1e9:.4f} ns/tick")
        print("Browser memory          libproc physical footprint")
        print("Command memory          wait4 peak RSS")
        for app in ("Google Chrome", "Chromium", "Google Chrome for Testing"):
            binary = Path("/Applications") / (app + ".app") / "Contents" / "MacOS" / app
            if binary.is_file():
                print(f"Browser                 {binary}")
        if sys.version_info < (3, 11):
            raise ValueError("Tavu requires Python 3.11+")
        return
    try:
        bolt = bolt_path()
    except ValueError:
        bolt = None
    local = ROOT / ".tools/usr/bin"
    tools = [
        ("Time and peak memory", core_path("tavu-runner") or "/usr/bin/time"),
        ("ELF scanner", core_path() or sys.executable),
        ("PSS reading", "/proc/self/smaps_rollup"),
        ("ELF information", "readelf"),
        ("ELF size reduction", "strip"),
        ("x86-64 inspection", "objdump"),
        ("ARM64 inspection", shutil.which("llvm-objdump-18") or "llvm-objdump"),
        ("ELF rewriting", bolt),
        ("Profile merging", merger_path(bolt)),
        ("Symbol merging", unstrip_tool()),
        ("Node.js", "node"),
        ("Bun", "bun"),
        ("Java", "java"),
        ("CMake", cmake_path()),
        ("GCC", "gcc"),
        ("Chrome", shutil.which("google-chrome") or "chromium"),
    ]
    for name in ("wasm-opt", "wasm-validate"):
        tools.append((name, local / name if (local / name).is_file() else name))
    for label, item in tools:
        if item and str(item).startswith("/proc/"):
            path = item if Path(item).is_file() else None
        else:
            path = shutil.which(str(item)) if item else None
        print(f"{label:23} {path or 'not found'}")
    if sys.version_info < (3, 11) or platform.system() != "Linux":
        raise ValueError("Tavu requires Linux and Python 3.11+")


def add_doctor(commands):
    p = commands.add_parser("doctor", help="Show which local tools are available")
    p.set_defaults(handler=doctor)
