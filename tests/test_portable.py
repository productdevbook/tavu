import json
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tavu_core.portable import inspect_portable

CLI = Path(__file__).resolve().parents[1] / "tavu.py"
X86 = 0x01000007
ARM = 0x0100000C


def mach(cpu):
    return struct.pack("<8I", 0xFEEDFACF, cpu, 0, 2, 1, 24, 0, 0) + struct.pack(
        "<IIQQ", 0x80000028, 24, 0, 0
    )


def pe(cpu):
    dos = b"MZ" + bytes(58) + struct.pack("<I", 64)
    coff = struct.pack("<4sHH12xHH", b"PE\0\0", cpu, 1, 240, 2)
    return dos + coff + struct.pack("<H", 0x20B) + bytes(238 + 40)


def fat(wide=False, second=568):
    magic, layout = (0xCAFEBABF, ">IIQQII") if wide else (0xCAFEBABE, ">IIIII")
    table = struct.pack(">II", magic, 2)
    for cpu, pos in [(X86, 512), (ARM, second)]:
        table += struct.pack(layout, cpu, 0, pos, 56, 0, *([0] if wide else []))
    return table.ljust(512, b"\0") + mach(X86) + mach(ARM)


class PortableTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "sample"

    def test_headers(self):
        for data, kind, arch in [
            (pe(0x8664), "PE32+", "x86_64"),
            (pe(0xAA64), "PE32+", "aarch64"),
            (mach(ARM), "Mach-O", "aarch64"),
            (mach(X86), "Mach-O", "x86_64"),
            (fat(), "Mach-O", "universal"),
            (fat(True), "Mach-O", "universal"),
        ]:
            with self.subTest(kind=kind, arch=arch):
                self.path.write_bytes(data)
                result = inspect_portable(self.path)
                self.assertEqual((result["format"], result["arch"]), (kind, arch))
                self.assertTrue(result["blocked"])
                self.assertEqual(
                    result["architectures"],
                    ["x86_64", "aarch64"] if arch == "universal" else [arch],
                )
                self.assertEqual(self.path.read_bytes(), data)

    def test_invalid_headers(self):
        for data in [
            b"MZ",
            pe(0x8664)[:-1],
            pe(0),
            pe(0x8664).replace(b"PE\0\0", b"BAD!"),
            mach(ARM)[:-1],
            mach(0),
            fat(second=512),
            fat(second=2**31),
            fat()[:-56] + mach(X86),
            b"\xca\xfe\xba\xbe" + bytes(4),
        ]:
            self.path.write_bytes(data)
            with self.assertRaises(ValueError):
                inspect_portable(self.path)

    def test_cli_does_not_execute_input(self):
        self.path.write_bytes(pe(0x8664))
        result = subprocess.check_output([sys.executable, CLI, "inspect", self.path])
        self.assertEqual(json.loads(result)["format"], "PE32+")

    def test_elf_stays_on_original_path(self):
        self.path.write_bytes(b"\x7fELF")
        self.assertIsNone(inspect_portable(self.path))

    @unittest.skipUnless(sys.platform in ("darwin", "win32"), "Requires Mach-O or PE host")
    def test_native_interpreter(self):
        result = subprocess.check_output([sys.executable, CLI, "inspect", sys.executable])
        self.assertEqual(
            json.loads(result)["format"], "Mach-O" if sys.platform == "darwin" else "PE32+"
        )
