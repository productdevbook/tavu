"""ELF checks shared by the compiler and the non-executing inspector."""

import json
import os
import platform
import re
import shutil
import stat
import struct
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MACHINES = {62: "x86_64", 183: "aarch64"}
HOST = {"arm64": "aarch64", "amd64": "x86_64"}.get(
    platform.machine().lower(), platform.machine().lower()
)


def architecture(binary):
    if not binary.is_file():
        raise ValueError(f"Dosya bulunamadı — {binary}")
    with binary.open("rb") as stream:
        header = stream.read(64)
    if len(header) != 64 or header[:7] != b"\x7fELF\x02\x01\x01":
        raise ValueError("64 bit küçük sonlu Linux ELF programı gerekli")
    kind, machine, version, entry, offset = struct.unpack_from("<HHIQQ", header, 16)
    size, phsize, phnum = struct.unpack_from("<HHH", header, 52)
    if (
        header[7] not in (0, 3)
        or kind not in (2, 3)
        or machine not in MACHINES
        or version != 1
        or not entry
        or size != 64
        or phsize != 56
        or not phnum
        or offset < size
        or offset + phsize * phnum > binary.stat().st_size
    ):
        raise ValueError("Desteklenen biçimler Linux x86-64 ve ARM64 ELF programlarıdır")
    return MACHINES[machine]


def safe_mode(binary):
    if binary.stat().st_mode & (stat.S_ISUID | stat.S_ISGID):
        raise ValueError("setuid/setgid dosyaları desteklenmiyor")
    if "security.capability" in os.listxattr(binary):
        raise ValueError("Dosya yetenekleri olan programlar desteklenmiyor")


def sections_of(binary):
    sections = subprocess.check_output(
        ["readelf", "-SW", binary], env={**os.environ, "LC_ALL": "C"}, text=True, errors="replace"
    )
    return set(re.findall(r"^\s*\[\s*\d+\]\s+(\.\S+)", sections, re.MULTILINE))


def elf_sections(binary):
    arch = architecture(binary)
    safe_mode(binary)
    names = sections_of(binary)
    if ".note.bolt_info" in names:
        raise ValueError("Dosya daha önce BOLT ile işlenmiş")
    if ".text" not in names:
        raise ValueError("Çalıştırılabilir .text bölümü bulunamadı")
    if arch == "aarch64" and ".rela.text" not in names:
        raise ValueError("ARM64 için .rela.text gerekli. Bağlama sırasında --emit-relocs kullanın.")
    return names


def require_native(binary):
    arch = architecture(binary)
    if arch != HOST:
        raise ValueError(
            f"{arch} programı {HOST} üzerinde ölçülemez. "
            "Statik dönüşüm için ölçüm seçeneklerini kaldırın."
        )


def build_id(path):
    notes = subprocess.check_output(
        ["readelf", "-n", path],
        stderr=subprocess.PIPE,
        env={**os.environ, "LC_ALL": "C"},
        text=True,
        errors="replace",
    )
    match = re.search(r"Build ID: ([0-9a-f]{8,})", notes)
    return match[1] if match else None


def matching_debug(original, identity):
    if identity:
        locations = [
            original.with_name(original.name + ".debug"),
            original.parent / ".debug" / (original.name + ".debug"),
            Path("/usr/lib/debug/.build-id") / identity[:2] / (identity[2:] + ".debug"),
        ]
        for path in locations:
            try:
                if path.is_file() and build_id(path) == identity:
                    return path
            except (OSError, subprocess.CalledProcessError):
                continue
    return None


def unstrip_tool():
    local = ROOT / ".tools/usr/bin/eu-unstrip"
    return local if local.is_file() else shutil.which("eu-unstrip")


def prepare_input(original, symbols, folder):
    names = elf_sections(original)
    if ".symtab" in names and symbols is None:
        return original, names, []
    identity = build_id(original)
    if symbols is None:
        symbols = matching_debug(original, identity)
    if symbols is not None:
        symbols = symbols.resolve()
        if not identity or build_id(symbols) != identity:
            raise ValueError("Sembol dosyasının Build ID değeri programla eşleşmiyor")
        tool = unstrip_tool()
        if not tool:
            raise ValueError("Sembol birleştirme için elfutils gerekli")
        merged = folder / "merged"
        subprocess.run([tool, "-o", merged, original, symbols], check=True)
        sections = elf_sections(merged)
        if ".symtab" not in sections or build_id(merged) != identity:
            raise ValueError("Sembol tablosu geri yüklenemedi")
        print(f"Eşleşen semboller → {symbols}", flush=True)
        return merged, sections, []
    if ".eh_frame" not in names:
        raise ValueError("Sembol tablosu ve .eh_frame eksik. --symbols ile .debug dosyası verin.")
    print("Deneysel sembolsüz işlem. Kullanımdan önce çıktıyı doğrulayın.", flush=True)
    return original, names, ["--allow-stripped"]


def inspect_command(a):
    path = a.source.resolve()
    arch = architecture(path)
    names = sections_of(path)
    identity = build_id(path)
    debug = matching_debug(path, identity) if ".symtab" not in names else None
    blocked = None
    try:
        elf_sections(path)
        if debug and not unstrip_tool():
            blocked = "elfutils gerekli"
        elif not debug and not {".symtab", ".eh_frame"} & names:
            blocked = "Sembol dosyası gerekli"
    except ValueError as exc:
        blocked = str(exc)
    print(
        json.dumps(
            dict(
                path=str(path),
                arch=arch,
                bytes=path.stat().st_size,
                build_id=identity,
                symbols=".symtab" in names,
                debug_file=str(debug) if debug else None,
                relocations=".rela.text" in names,
                processed=".note.bolt_info" in names,
                native=arch == HOST,
                blocked=blocked,
            ),
            indent=2,
            ensure_ascii=False,
        )
    )
