"""Read-only identification of 64-bit PE and Mach-O executables."""

import struct

PE = {0x8664: "x86_64", 0xAA64: "aarch64"}
MACH = {0x01000007: "x86_64", 0x0100000C: "aarch64"}
MH_MAGIC_64 = b"\xcf\xfa\xed\xfe"
FAT = {b"\xca\xfe\xba\xbe": ">IIIII", b"\xca\xfe\xba\xbf": ">IIQQII"}


def _read(stream, offset, length, limit):
    if offset + length > limit:
        raise ValueError("Program header extends beyond the file")
    stream.seek(offset)
    data = stream.read(length)
    if len(data) != length:
        raise ValueError("Incomplete program header")
    return data


def _name(raw):
    return raw.partition(b"\0")[0].decode("ascii", errors="replace")


def _pe(stream, size):
    offset = int.from_bytes(_read(stream, 60, 4, size), "little")
    header = _read(stream, offset, 24, size)
    signature, machine, count, optional, flags = struct.unpack("<4sHH12xHH", header)
    if offset < 64 or signature != b"PE\0\0" or machine not in PE:
        raise ValueError("A valid x64 or ARM64 PE file is required")
    if not flags & 2 or flags & 0x2000 or not 1 <= count <= 96:
        raise ValueError("An executable PE program is required")
    if optional < 112 or offset + 24 + optional + count * 40 > size:
        raise ValueError("Incomplete PE section table")
    if _read(stream, offset + 24, 2, size) != b"\x0b\x02":
        raise ValueError("A PE32+ header is required")
    symoff, records = struct.unpack_from("<II", header, 12)
    if records and (not symoff or symoff + records * 18 > size):
        raise ValueError("Invalid COFF symbol table")
    # IMAGE_DIRECTORY_ENTRY_EXCEPTION describes unwind data, not a function count.
    directory_count = int.from_bytes(_read(stream, offset + 24 + 108, 4, size), "little")
    if directory_count * 8 > optional - 112:
        raise ValueError("Incomplete PE data directory")
    exception_rva = exception_bytes = 0
    if directory_count > 3:
        entry = _read(stream, offset + 24 + 112 + 3 * 8, 8, size)
        exception_rva, exception_bytes = struct.unpack("<II", entry)
    stride = 12 if PE[machine] == "x86_64" else 8
    exception_records = None if exception_bytes else 0
    sections = []
    for i in range(count):
        raw = _read(stream, offset + 24 + optional + i * 40, 40, size)
        length, start, attributes = struct.unpack_from("<II12xI", raw, 16)
        if length and (not start or start + length > size):
            raise ValueError("PE section extends beyond the file")
        rva = struct.unpack_from("<I", raw, 12)[0]
        if (
            exception_rva
            and exception_bytes
            and exception_bytes % stride == 0
            and 0 <= exception_rva - rva <= length - exception_bytes
        ):
            exception_records = exception_bytes // stride
        if attributes & 0x20:  # IMAGE_SCN_CNT_CODE
            sections.append(dict(name=_name(raw[:8]), file_bytes=length))
    return dict(
        arch=PE[machine],
        code_sections=sections,
        coff_symbol_records=records,
        exception_directory_bytes=exception_bytes,
        exception_directory_records=exception_records,
    )


def _count_starts(stream, offset, length):
    """Count complete nonzero ULEB128 deltas, excluding terminator and padding."""
    if not length:
        return 0
    if length > 4 * 1024 * 1024:
        return None
    data = _read(stream, offset, length, offset + length)
    count = shift = delta = address = 0
    for byte in data:
        if shift == 63 and byte > 1:
            return None
        delta |= (byte & 0x7F) << shift
        if byte & 0x80:
            shift += 7
            continue
        if not delta:
            return count
        address += delta
        if address >= 1 << 64:
            return None
        count += 1
        shift = delta = 0
    return None


def _mach(stream, offset, size, expected=None):
    data = _read(stream, offset, 32, offset + size)
    magic, cpu, kind, commands, length = struct.unpack("<4sI4xIII8x", data)
    if magic != MH_MAGIC_64 or cpu not in MACH or kind != 2:
        raise ValueError("A 64-bit x86 or ARM Mach-O program is required")
    if expected is not None and cpu != expected:
        raise ValueError("Mach-O architecture does not match the outer header")
    if not commands or commands * 8 > length or length > size - 32:
        raise ValueError("Invalid Mach-O command table")
    if commands > 4096 or length > 4 * 1024 * 1024:
        raise ValueError("Mach-O command table exceeds the inspection limit")
    table = _read(stream, offset + 32, length, offset + size)
    cursor = records = starts_bytes = starts_offset = 0
    sections = []
    for _ in range(commands):
        if cursor + 8 > length:
            raise ValueError("Incomplete Mach-O command")
        cmd, step = struct.unpack_from("<II", table, cursor)
        if step < 8 or step % 8 or cursor + step > length:
            raise ValueError("Invalid Mach-O command size")
        if cmd == 0x19:  # LC_SEGMENT_64
            if step < 72:
                raise ValueError("Incomplete Mach-O segment")
            count = struct.unpack_from("<I", table, cursor + 64)[0]
            if step != 72 + count * 80:
                raise ValueError("Invalid Mach-O section table")
            for pos in range(cursor + 72, cursor + step, 80):
                section_size, start, flags = struct.unpack_from("<QI12xI", table, pos + 40)
                if flags & 0x80000400:  # PURE_INSTRUCTIONS or SOME_INSTRUCTIONS
                    if start + section_size > size or len(sections) >= 4096:
                        raise ValueError("Invalid Mach-O code section")
                    sections.append(
                        dict(name=_name(table[pos : pos + 16]), file_bytes=section_size)
                    )
        elif cmd == 2:  # LC_SYMTAB
            if step != 24:
                raise ValueError("Invalid Mach-O symbol command")
            start, records = struct.unpack_from("<II", table, cursor + 8)
            if start + records * 16 > size:
                raise ValueError("Invalid Mach-O symbol table")
        elif cmd == 0x26:  # LC_FUNCTION_STARTS
            if step != 16:
                raise ValueError("Invalid Mach-O function command")
            starts_offset, starts_bytes = struct.unpack_from("<II", table, cursor + 8)
            if starts_offset + starts_bytes > size:
                raise ValueError("Invalid Mach-O function table")
        cursor += step
    if cursor != length:
        raise ValueError("Mach-O command table length mismatch")
    return dict(
        arch=MACH[cpu],
        code_sections=sections,
        symbol_records=records,
        function_starts_bytes=starts_bytes,
        function_starts_records=_count_starts(stream, offset + starts_offset, starts_bytes),
    )


def _universal(stream, size, layout):
    count = int.from_bytes(_read(stream, 4, 4, size), "big")
    stride = struct.calcsize(layout)
    end = 8 + count * stride
    if not 1 <= count <= 64 or end > size:
        raise ValueError("Invalid Mach-O architecture table")
    images = []
    ranges = []
    for i in range(count):
        entry = _read(stream, 8 + i * stride, stride, size)
        cpu, _, offset, length, *_ = struct.unpack(layout, entry)
        if offset < end or offset + length > size:
            raise ValueError("Mach-O slice extends beyond the file")
        if any(offset < stop and offset + length > start for start, stop in ranges):
            raise ValueError("Overlapping Mach-O slices")
        ranges.append((offset, offset + length))
        images.append(_mach(stream, offset, length, cpu))
    return images


def inspect_portable(path):
    if not path.is_file():
        return None
    size = path.stat().st_size
    with path.open("rb") as stream:
        magic = stream.read(4)
        if magic.startswith(b"MZ"):
            kind, images = "PE32+", [_pe(stream, size)]
        elif magic == MH_MAGIC_64:
            kind, images = "Mach-O", [_mach(stream, 0, size)]
        elif magic in FAT:
            kind, images = "Mach-O", _universal(stream, size, FAT[magic])
        else:
            return None
    arches = list(dict.fromkeys(image["arch"] for image in images))
    return dict(
        images=images,
        path=str(path),
        format=kind,
        bytes=size,
        arch=arches[0] if len(arches) == 1 else "universal",
        architectures=arches,
        blocked="BOLT rewriting supports only Linux ELF programs",
    )
