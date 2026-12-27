import shutil
import struct
import tempfile
import unittest
from pathlib import Path

from tavu_core.compact import SECTION, check_segments, compact, layout
from tavu_core.elf import sections_of

SHOFF = 64 + 56


def fixture():
    # A non-executed ELF with a mapped header page and a Go-style symbol tail.
    names = bytearray(b"\0")
    headers = [bytes(64)]

    def add(name, kind, flags, offset, length, link=0):
        headers.append(SECTION.pack(len(names), kind, flags, 0, offset, length, link, 0, 1, 0))
        names.extend(name + b"\0")

    add(b".text", 1, 6, 1024, 256)
    add(b".go.buildinfo", 1, 2, 1280, 64)
    add(b".gopclntab", 1, 2, 1344, 128)
    add(b".debug_info", 1, 0, 2048, 1024)
    add(b".symtab", 2, 0, 3072, 240, 6)
    add(b".strtab", 3, 0, 3312, 16)
    add(b".shstrtab", 3, 0, 3328, len(names) + 10)
    data = bytearray(3328)
    data[:7] = b"\x7fELF\x02\x01\x01"
    struct.pack_into("<HHIQQQ", data, 16, 2, 62, 1, 0x401000, 64, SHOFF)
    struct.pack_into("<6H", data, 52, 64, 56, 1, 64, len(headers), 7)
    struct.pack_into("<II6Q", data, 64, 1, 5, 0, 0x400000, 0x400000, 2048, 2048, 4096)
    data[SHOFF : SHOFF + 64 * len(headers)] = b"".join(headers)
    data.extend(names)
    return data


class GoCompactTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.src = Path(tmp.name) / "before"
        self.dst = Path(tmp.name) / "after"
        self.src.write_bytes(fixture())

    @unittest.skipUnless(shutil.which("readelf"), "binutils required")
    def test_move_table_without_mutating_loaded_page(self):
        result = compact(self.src, self.dst)
        self.assertTrue(result["segments_checked"])
        self.assertGreater(result["saved_bytes"], 0)
        check_segments(self.src, self.dst)
        self.assertEqual(self.src.read_bytes(), fixture())
        self.assertEqual(self.src.read_bytes()[64:2048], self.dst.read_bytes()[64:2048])
        self.assertEqual(
            sections_of(self.dst), {".text", ".go.buildinfo", ".gopclntab", ".shstrtab"}
        )

    def test_reject_overlays_and_unknown_sections(self):
        for data in [
            fixture() + b"appended",
            fixture().replace(b".debug_info", b".extra_data"),
            fixture().replace(b".go.buildinfo", b".no.buildinfo"),
        ]:
            self.src.write_bytes(data)
            with self.assertRaises(ValueError):
                layout(self.src)

    def test_reject_unsafe_offsets_and_links(self):
        for index, field, value in [
            (1, 6, 4),
            (1, 5, 9999),
            (4, 4, 1900),
            (4, 5, 1030),
            (5, 6, 7),
            (6, 2, 2),
            (7, 4, 3330),
            (7, 0, 9999),
        ]:
            with self.subTest(section=index, field=field):
                data = fixture()
                off = SHOFF + index * 64
                row = list(SECTION.unpack_from(data, off))
                row[field] = value
                SECTION.pack_into(data, off, *row)
                self.src.write_bytes(data)
                with self.assertRaises(ValueError):
                    layout(self.src)
