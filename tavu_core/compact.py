"""Publish a smaller ELF copy only after checking the loader-visible bytes."""

import json
import os
import struct
import subprocess
import tempfile
from pathlib import Path

from .elf import architecture, safe_mode, sections_of

SECTION = struct.Struct("<IIQQQQIIQQ")


def go_tail(stream, size, shoff, count, strings, end):
    """Recognize the Go linker's front table and contiguous unallocated suffix."""

    def invalid():
        raise ValueError("Unsupported Go section layout or extra data in file")

    if strings != count - 1 or count < 6 or shoff + count * SECTION.size > end:
        invalid()
    stream.seek(shoff)
    table = stream.read(count * SECTION.size)
    rows = list(SECTION.iter_unpack(table))
    names = rows[-1]
    if names[1] != 3 or names[4] + names[5] != size or names[5] > 65536:
        invalid()
    stream.seek(names[4])
    labels = stream.read(names[5])

    def label(row):
        start = row[0]
        stop = labels.find(b"\0", start, start + 128)
        if stop < 0:
            invalid()
        return labels[start:stop]

    # Keep every allocated section in place. No links may point into the suffix.
    first = next((i for i in range(1, count) if not rows[i][2] & 2), count)
    if first > count - 3 or rows[0] != (0,) * 10:
        invalid()
    kept = rows[1:first]
    if not {b".go.buildinfo", b".gopclntab", b".text"} <= {label(row) for row in kept}:
        invalid()
    for _, kind, flags, _, offset, length, link, info, _, _ in kept:
        if (kind != 8 and offset + length > end) or link >= first:
            invalid()
        if (kind in (4, 9) or flags & 0x40) and info >= first:
            invalid()
    if [label(row) for row in rows[-3:]] != [b".symtab", b".strtab", b".shstrtab"]:
        invalid()
    if rows[-3][1] != 2 or rows[-3][6] != count - 2 or rows[-2][1] != 3:
        invalid()
    cut = rows[first][4]
    if cut < end:
        invalid()
    cursor = cut
    for i in range(first, count):
        row = rows[i]
        if row[2] & 2 or row[4] < cursor or row[4] + row[5] > size:
            invalid()
        if i < count - 3 and (row[1] != 1 or not label(row).startswith(b".debug_")):
            invalid()
        gap = row[4] - cursor
        if gap > 15:
            invalid()
        stream.seek(cursor)
        if any(stream.read(gap)):
            invalid()
        cursor = row[4] + row[5]
    # Preserve the old table bytes in the mapped first page. Point e_shoff
    # at a new table after the relocated section-name strings.
    updated = SECTION.pack(*names[:4], cut, *names[5:])
    return cut, labels, table[: first * SECTION.size] + updated


def copy_go(source, candidate, plan):
    cut, labels, table = plan
    with source.open("rb") as src, candidate.open("xb") as dst:
        remaining = cut
        while remaining:
            block = src.read(min(remaining, 1024 * 1024))
            if not block:
                raise ValueError("Incomplete Go program")
            dst.write(block)
            remaining -= len(block)
        dst.write(labels)
        dst.write(bytes(-dst.tell() % 8))
        shoff = dst.tell()
        dst.write(table)
        dst.seek(40)
        dst.write(struct.pack("<Q", shoff))
        dst.seek(60)
        count = len(table) // SECTION.size
        dst.write(struct.pack("<HH", count, count - 1))


def read_layout(path):
    plan = None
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
            or shoff + stride * sections > size
        ):
            raise ValueError("Section table must be at the end of the file. Could not preserve extra data.")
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
                    raise ValueError("Invalid ELF load size")
                loaded |= length > 0
            if kind and length:
                if offset + length > size:
                    raise ValueError("ELF segment extends beyond the file")
                ranges.append((max(offset, 64), offset + length))
        if not loaded:
            raise ValueError("No ELF load segment found")
        if shoff + stride * sections != size:
            if shoff != phoff + count * 56:
                raise ValueError("Section table must be at the end of the file. Could not preserve extra data.")
            plan = go_tail(stream, size, shoff, sections, strings, max(stop for _, stop in ranges))
    return (arch, header, table, sorted(ranges)), plan


def layout(path):
    return read_layout(path)[0]


def check_segments(source, candidate):
    original = layout(source)
    if original != layout(candidate):
        raise ValueError("ELF header or segment table changed")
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
                    raise ValueError("ELF segment contents changed")
                pos += length
            end = stop


def compact(source, output):
    source = source.resolve(strict=True)
    output = output.absolute()
    if output.exists() or output.is_symlink():
        raise ValueError(f"Output already exists · {output}")
    safe_mode(source)
    before = source.stat()
    _, plan = read_layout(source)
    names = sections_of(source)
    if ".text" not in names or not any(
        name == ".symtab" or name.startswith((".debug_", ".zdebug_")) for name in names
    ):
        raise ValueError("No removable symbols or debug sections found")
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        candidate = Path(tmp) / "compact"
        if plan is not None:
            copy_go(source, candidate, plan)
        else:
            subprocess.run(["strip", "--strip-all", "-o", candidate, source], check=True)
        after = candidate.stat().st_size
        if after >= before.st_size:
            raise ValueError("Could not produce a smaller file")
        check_segments(source, candidate)
        current = source.stat()
        if (current.st_dev, current.st_ino, current.st_ctime_ns) != (
            before.st_dev,
            before.st_ino,
            before.st_ctime_ns,
        ):
            raise ValueError("Source changed during processing")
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
    p = commands.add_parser("compact", help="Strip ELF symbols and write a smaller copy")
    p.add_argument("source", type=Path)
    p.add_argument("-o", "--output", required=True, type=Path)
    p.set_defaults(handler=command)
