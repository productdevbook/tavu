"""Publish a smaller ELF copy only after checking the loader-visible bytes."""

import json
import os
import struct
import subprocess
import tempfile
from pathlib import Path

from .elf import architecture, safe_mode, sections_of


def layout(path):
    arch = architecture(path)
    size = path.stat().st_size
    with path.open("rb") as stream:
        header = bytearray(stream.read(64))
        phoff, shoff = struct.unpack_from("<QQ", header, 32)
        count, stride, sections, strings = struct.unpack_from("<4H", header, 56)
        if (
            stride != 64
            or not 0 < strings < sections
            or shoff < phoff + count * 56
            or shoff + stride * sections != size
        ):
            raise ValueError("Bölüm tablosu dosya sonunda olmalı. Ek veri korunamadı.")
        # Only section table location, count and string table index may change.
        header[40:48] = bytes(8)
        header[60:64] = bytes(4)
        stream.seek(phoff)
        table = stream.read(count * 56)
        ranges = []
        loaded = False
        for kind, _, offset, _, _, length, memory, _ in struct.iter_unpack("<II6Q", table):
            if kind == 1:
                if length > memory:
                    raise ValueError("Geçersiz ELF yükleme boyutu")
                loaded |= length > 0
            if kind and length:
                if offset + length > size:
                    raise ValueError("ELF segmenti dosya sınırlarını aşıyor")
                ranges.append((max(offset, 64), offset + length))
        if not loaded:
            raise ValueError("ELF yükleme segmenti bulunamadı")
    return arch, header, table, sorted(ranges)


def check_segments(source, candidate):
    original = layout(source)
    if original != layout(candidate):
        raise ValueError("ELF başlığı veya segment tablosu değişti")
    with source.open("rb") as a, candidate.open("rb") as b:
        end = 64
        for start, stop in original[-1]:
            pos = max(start, end)
            if pos >= stop:
                continue
            a.seek(pos)
            b.seek(pos)
            while pos < stop:
                length = min(stop - pos, 1024 * 1024)
                block = a.read(length)
                if len(block) != length or block != b.read(length):
                    raise ValueError("ELF segment içeriği değişti")
                pos += length
            end = stop


def compact(source, output):
    source = source.resolve(strict=True)
    output = output.absolute()
    if output.exists() or output.is_symlink():
        raise ValueError(f"Çıktı zaten var — {output}")
    safe_mode(source)
    layout(source)
    before = source.stat()
    names = sections_of(source)
    if ".text" not in names or not any(
        name == ".symtab" or name.startswith((".debug_", ".zdebug_")) for name in names
    ):
        raise ValueError("Ayıklanabilir sembol veya hata ayıklama bölümü bulunamadı")
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        candidate = Path(tmp) / "compact"
        subprocess.run(["strip", "--strip-all", "-o", candidate, source], check=True)
        after = candidate.stat().st_size
        if after >= before.st_size:
            raise ValueError("Daha küçük dosya elde edilemedi")
        check_segments(source, candidate)
        current = source.stat()
        if (current.st_dev, current.st_ino, current.st_ctime_ns) != (
            before.st_dev,
            before.st_ino,
            before.st_ctime_ns,
        ):
            raise ValueError("Kaynak işlem sırasında değişti")
        candidate.chmod(before.st_mode & 0o755)
        os.link(candidate, output)
    return dict(
        original_bytes=before.st_size,
        compact_bytes=after,
        saved_bytes=before.st_size - after,
        saved_pct=round(100 * (1 - after / before.st_size), 3),
        segments_checked=True,
    )


def command(args):
    print(json.dumps(compact(args.source, args.output), indent=2))


def add_compact(commands):
    p = commands.add_parser("compact", help="ELF sembollerini ayıklayıp daha küçük bir kopya yaz")
    p.add_argument("source", type=Path)
    p.add_argument("-o", "--output", required=True, type=Path)
    p.set_defaults(handler=command)
