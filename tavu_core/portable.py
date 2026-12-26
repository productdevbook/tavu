"""Read-only identification of 64-bit PE and Mach-O executables."""

import struct

PE = {0x8664: "x86_64", 0xAA64: "aarch64"}
MACH = {0x01000007: "x86_64", 0x0100000C: "aarch64"}
MH_MAGIC_64 = b"\xcf\xfa\xed\xfe"
FAT = {b"\xca\xfe\xba\xbe": ">IIIII", b"\xca\xfe\xba\xbf": ">IIQQII"}


def _read(stream, offset, length, limit):
    if offset + length > limit:
        raise ValueError("Dosya sınırlarını aşan program başlığı")
    stream.seek(offset)
    data = stream.read(length)
    if len(data) != length:
        raise ValueError("Eksik program başlığı")
    return data


def _pe(stream, size):
    offset = int.from_bytes(_read(stream, 60, 4, size), "little")
    header = _read(stream, offset, 24, size)
    signature, machine, count, optional, flags = struct.unpack("<4sHH12xHH", header)
    if offset < 64 or signature != b"PE\0\0" or machine not in PE:
        raise ValueError("Geçerli bir x64 veya ARM64 PE dosyası gerekli")
    if not flags & 2 or flags & 0x2000 or not 1 <= count <= 96:
        raise ValueError("Çalıştırılabilir PE programı gerekli")
    if optional < 112 or offset + 24 + optional + count * 40 > size:
        raise ValueError("Eksik PE bölüm tablosu")
    if _read(stream, offset + 24, 2, size) != b"\x0b\x02":
        raise ValueError("PE32+ başlığı gerekli")
    return PE[machine]


def _mach(stream, offset, size, expected=None):
    data = _read(stream, offset, 32, offset + size)
    magic, cpu, kind, commands, length = struct.unpack("<4sI4xIII8x", data)
    if magic != MH_MAGIC_64 or cpu not in MACH or kind != 2:
        raise ValueError("64 bit x86 veya ARM Mach-O programı gerekli")
    if expected is not None and cpu != expected:
        raise ValueError("Mach-O mimarisi üst başlıkla eşleşmiyor")
    if not commands or commands * 8 > length or length > size - 32:
        raise ValueError("Geçersiz Mach-O komut tablosu")
    return MACH[cpu]


def _universal(stream, size, layout):
    count = int.from_bytes(_read(stream, 4, 4, size), "big")
    stride = struct.calcsize(layout)
    end = 8 + count * stride
    if not 1 <= count <= 64 or end > size:
        raise ValueError("Geçersiz Mach-O mimari tablosu")
    arches = []
    ranges = []
    for i in range(count):
        entry = _read(stream, 8 + i * stride, stride, size)
        cpu, _, offset, length, *_ = struct.unpack(layout, entry)
        if offset < end or offset + length > size:
            raise ValueError("Dosya sınırlarını aşan Mach-O dilimi")
        if any(offset < stop and offset + length > start for start, stop in ranges):
            raise ValueError("Çakışan Mach-O dilimleri")
        ranges.append((offset, offset + length))
        arches.append(_mach(stream, offset, length, cpu))
    return list(dict.fromkeys(arches))


def inspect_portable(path):
    if not path.is_file():
        return None
    size = path.stat().st_size
    with path.open("rb") as stream:
        magic = stream.read(4)
        if magic.startswith(b"MZ"):
            kind, arches = "PE32+", [_pe(stream, size)]
        elif magic == MH_MAGIC_64:
            kind, arches = "Mach-O", [_mach(stream, 0, size)]
        elif magic in FAT:
            kind, arches = "Mach-O", _universal(stream, size, FAT[magic])
        else:
            return None
    return dict(
        path=str(path),
        format=kind,
        bytes=size,
        arch=arches[0] if len(arches) == 1 else "universal",
        architectures=arches,
        blocked="BOLT dönüşümü yalnızca Linux ELF programlarını destekliyor",
    )
