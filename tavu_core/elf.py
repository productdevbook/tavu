"""ELF checks shared by the compiler and the non-executing inspector."""

import json
import os
import platform
import re
import shutil
import stat
import struct
import subprocess
import sys
import zlib
from pathlib import Path

from .portable import inspect_portable

ROOT = Path(__file__).resolve().parents[1]
MACHINES = {62: "x86_64", 183: "aarch64"}
HOST = {"arm64": "aarch64", "amd64": "x86_64"}.get(
    platform.machine().lower(), platform.machine().lower()
)


def architecture(binary):
    if not binary.is_file():
        raise ValueError(f"File not found · {binary}")
    with binary.open("rb") as stream:
        header = stream.read(64)
    if len(header) != 64 or header[:7] != b"\x7fELF\x02\x01\x01":
        raise ValueError("A 64-bit little-endian Linux ELF program is required")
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
        raise ValueError("Supported formats are Linux x86-64 and ARM64 ELF programs")
    return MACHINES[machine]


def safe_mode(binary):
    if binary.stat().st_mode & (stat.S_ISUID | stat.S_ISGID):
        raise ValueError("setuid/setgid files are unsupported")
    if sys.platform != "darwin" and "security.capability" in os.listxattr(binary):
        raise ValueError("Programs with file capabilities are unsupported")


def _readelf(binary, flags):
    return subprocess.check_output(
        ["readelf", flags, binary],
        stderr=subprocess.PIPE,
        env={**os.environ, "LC_ALL": "C"},
        text=True,
        errors="replace",
    )


def section_info(binary):
    return _parse_sections(_readelf(binary, "-SW"))


def _parse_sections(sections):
    names = set(re.findall(r"^\s*\[\s*\d+\]\s+(\.\S+)", sections, re.MULTILINE))
    # readelf -SW columns after the type are address, file offset and size (hex).
    sizes = re.findall(
        r"^[ \t]*\[ *\d+\][ \t]+\.text[ \t]+PROGBITS[ \t]+[\da-fA-F]+[ \t]+[\da-fA-F]+[ \t]+([\da-fA-F]+)\b",
        sections,
        re.MULTILINE,
    )
    return names, int(sizes[0], 16) if len(sizes) == 1 else None


def elf_metadata(binary):
    """Read section headers and notes together without mixing their fields."""
    output = _readelf(binary, "-SWn")
    table, marker, notes = output.partition("\nKey to Flags:")
    if not marker:
        # Other readelf implementations may use a different section footer.
        table = _readelf(binary, "-SW")
        notes = _readelf(binary, "-n")
    names, text_bytes = _parse_sections(table)
    return names, text_bytes, _parse_build_id(notes), table


def sections_of(binary):
    return section_info(binary)[0]


def require_relocations(arch, names):
    if arch == "aarch64" and ".rela.text" not in names:
        raise ValueError("ARM64 requires .rela.text. Use --emit-relocs when linking.")


def elf_sections(binary, *, allow_recovery=False):
    arch = architecture(binary)
    safe_mode(binary)
    names = sections_of(binary)
    _check_sections(arch, names, allow_recovery)
    return names


def _check_sections(arch, names, allow_recovery):
    if ".note.bolt_info" in names:
        raise ValueError("BOLT has already processed this file")
    if ".text" not in names:
        raise ValueError("Executable .text section not found")
    if not allow_recovery:
        require_relocations(arch, names)


def require_native(binary):
    arch = architecture(binary)
    if arch != HOST:
        raise ValueError(
            f"Cannot measure a {arch} program on {HOST}. "
            "Remove measurement options for static rewriting."
        )


def build_id(path):
    return _parse_build_id(_readelf(path, "-n"))


def _parse_build_id(notes):
    match = re.search(r"Build ID: ([0-9a-f]{8,})", notes)
    return match[1] if match else None


def debug_link(original):
    """Read the bounded GNU debuglink record from a little-endian ELF section."""
    return _parse_debug_link(original, _readelf(original, "-SW"))


def _parse_debug_link(original, table):
    match = re.search(
        r"^\s*\[\s*\d+\]\s+\.gnu_debuglink\s+PROGBITS\s+[0-9a-fA-F]+\s+([0-9a-fA-F]+)\s+([0-9a-fA-F]+)\s",
        table,
        re.MULTILINE,
    )
    if not match:
        return None
    offset, size = (int(value, 16) for value in match.groups())
    if not 8 <= size <= 260 or size % 4 or offset + size > original.stat().st_size:
        return None
    with original.open("rb") as stream:
        stream.seek(offset)
        record = stream.read(size)
    name, end, padding = record[:-4].partition(b"\0")
    if (
        len(record) != size
        or not end
        or len(padding) > 3
        or any(padding)
        or name in (b"", b".", b"..")
        or b"/" in name
        or b"\\" in name
        or any(c < 32 for c in name)
    ):
        return None
    return os.fsdecode(name), int.from_bytes(record[-4:], "little")


def debug_crc(path):
    value = 0
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            value = zlib.crc32(chunk, value)
    return value


def validate_symbols(original, path, identity, link):
    if not path.is_file() or path.samefile(original):
        raise ValueError("A separate symbol file is required")
    if not identity or build_id(path) != identity:
        raise ValueError("Symbol file Build ID does not match the program")
    if link and debug_crc(path) != link[1]:
        raise ValueError("Symbol file does not match the .gnu_debuglink CRC32")
    if ".symtab" not in sections_of(path):
        raise ValueError("No function symbols found in the separate file")


def matching_debug(original, identity, link):
    if not identity:
        return None
    names = [original.name + ".debug"]
    if link:
        names.insert(0, link[0])
    locations = [
        parent / name for name in names for parent in (original.parent, original.parent / ".debug")
    ]
    locations.append(Path("/usr/lib/debug/.build-id") / identity[:2] / (identity[2:] + ".debug"))
    for path in dict.fromkeys(locations):
        try:
            validate_symbols(original, path, identity, link)
            return path
        except (OSError, ValueError, subprocess.CalledProcessError):
            continue
    return None


def check_explicit_symbols(program, symbols):
    if symbols is None:
        return
    names = elf_sections(program, allow_recovery=True)
    link = debug_link(program) if ".gnu_debuglink" in names else None
    if ".gnu_debuglink" in names and link is None:
        raise ValueError("Invalid .gnu_debuglink section")
    validate_symbols(program, symbols, build_id(program), link)


def unstrip_tool():
    local = ROOT / ".tools/usr/bin/eu-unstrip"
    return local if local.is_file() else shutil.which("eu-unstrip")


def prepare_input(original, symbols, folder, info=None):
    names = elf_sections(original, allow_recovery=True)
    if info is not None:
        info.update(
            symbols="embedded" if ".symtab" in names else "stripped",
            relocations=".rela.text" in names,
        )
    if ".symtab" in names and symbols is None:
        require_relocations(architecture(original), names)
        return original, names, []
    identity = build_id(original)
    link = debug_link(original) if ".gnu_debuglink" in names else None
    if ".gnu_debuglink" in names and link is None:
        raise ValueError("Invalid .gnu_debuglink section")
    if symbols is None:
        symbols = matching_debug(original, identity, link)
    else:
        validate_symbols(original, symbols, identity, link)
    if symbols is not None:
        symbols = symbols.resolve()
        tool = unstrip_tool()
        if not tool:
            raise ValueError("Merging symbols requires elfutils")
        merged = folder / "merged"
        subprocess.run([tool, "-o", merged, original, symbols], check=True)
        sections = elf_sections(merged)
        if ".symtab" not in sections or build_id(merged) != identity:
            raise ValueError("Could not restore the symbol table")
        if info is not None:
            info.update(
                symbols="external",
                debug_crc_checked=bool(link),
                relocations=".rela.text" in sections,
            )
        print(f"Matching symbols → {symbols}", file=sys.stderr, flush=True)
        return merged, sections, []
    require_relocations(architecture(original), names)
    if ".eh_frame" not in names:
        raise ValueError("Missing symbol table and .eh_frame. Supply a .debug file with --symbols.")
    print(
        "Experimental processing of stripped files. Verify output before use.",
        file=sys.stderr,
        flush=True,
    )
    return original, names, ["--allow-stripped"]


def inspect_command(a):
    path = a.source.resolve()
    portable = inspect_portable(path)
    if portable is not None:
        print(json.dumps(portable, indent=2, ensure_ascii=False))
        return
    arch = architecture(path)
    names, _, identity, table = elf_metadata(path)
    link = _parse_debug_link(path, table) if ".gnu_debuglink" in names else None
    debug = matching_debug(path, identity, link) if ".symtab" not in names else None
    debug_relocations = bool(debug and ".rela.text" in sections_of(debug))
    blocked = None
    try:
        safe_mode(path)
        _check_sections(arch, names, allow_recovery=debug_relocations)
        if ".symtab" not in names and ".gnu_debuglink" in names and link is None:
            raise ValueError("Invalid .gnu_debuglink section")
        if debug and not unstrip_tool():
            blocked = "elfutils is required"
        elif not debug and not {".symtab", ".eh_frame"} & names:
            blocked = "A symbol file is required"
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
                debug_link=link[0] if link else None,
                debug_crc_checked=bool(debug and link),
                debug_relocations=debug_relocations,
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
