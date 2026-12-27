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
    try:
        bolt = bolt_path()
    except ValueError:
        bolt = None
    local = ROOT / ".tools/usr/bin"
    tools = [
        ("Zaman ve tepe bellek", core_path("tavu-runner") or "/usr/bin/time"),
        ("ELF tarayıcısı", core_path() or sys.executable),
        ("PSS okuma", "/proc/self/smaps_rollup"),
        ("ELF bilgisi", "readelf"),
        ("ELF küçültme", "strip"),
        ("x86-64 inceleme", "objdump"),
        ("ARM64 inceleme", shutil.which("llvm-objdump-18") or "llvm-objdump"),
        ("ELF dönüşümü", bolt),
        ("Profil birleştirme", merger_path(bolt)),
        ("Sembol birleştirme", unstrip_tool()),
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
        print(f"{label:23} {path or 'bulunamadı'}")
    if sys.version_info < (3, 11) or platform.system() != "Linux":
        raise ValueError("Tavu için Linux ve Python 3.11+ gerekli")


def add_doctor(commands):
    p = commands.add_parser("doctor", help="Yerel araçların bulunup bulunmadığını göster")
    p.set_defaults(handler=doctor)
