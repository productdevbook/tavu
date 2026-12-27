import json
import platform
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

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

    def test_code_and_metadata(self):
        image = bytearray(pe(0x8664))
        struct.pack_into("<II", image, 64 + 12, len(image) + 8, 2)
        struct.pack_into("<I", image, 88 + 108, 4)
        struct.pack_into("<II", image, 88 + 112 + 24, 4096, 12)
        struct.pack_into("<8s8xII12xI", image, 328, b".text", 8, len(image), 0x60000020)
        self.path.write_bytes(image + bytes(8 + 36))
        report = inspect_portable(self.path)["images"][0]
        self.assertEqual(report["code_sections"], [{"name": ".text", "file_bytes": 8}])
        self.assertEqual(report["coff_symbol_records"], 2)
        self.assertEqual(report["exception_directory_bytes"], 12)
        self.assertIsNone(report["exception_directory_records"])
        with self.assertRaises(ValueError):
            self.path.write_bytes(image + bytes(8))
            inspect_portable(self.path)

    def test_exception_table_uses_machine_record_size(self):
        for cpu, expected in [(0x8664, 2), (0xAA64, 3)]:
            image = bytearray(pe(cpu))
            struct.pack_into("<I", image, 88 + 108, 4)
            struct.pack_into("<II", image, 328 + 12, 4096, 32)
            struct.pack_into("<I", image, 328 + 20, len(image))
            for rva, length, result in [
                (4104, 24, expected),
                (4105, 24, None),
                (4104, 23, None),
                (0, 0, 0),
            ]:
                with self.subTest(cpu=cpu, rva=rva, length=length):
                    struct.pack_into("<II", image, 88 + 112 + 24, rva, length)
                    self.path.write_bytes(image + bytes(32))
                    report = inspect_portable(self.path)["images"][0]
                    self.assertEqual(report["exception_directory_records"], result)

    def test_mach_start_encoding(self):
        for table, expected in [
            (b"", 0),
            (bytes(4), 0),
            (bytes([128, 1, 16, 0, 0]), 2),
            (b"\x80", None),
            (b"\x01", None),
            (b"\xff" * 9 + b"\x02\0", None),
            (b"\xff" * 9 + b"\x01\x01\0", None),
        ]:
            with self.subTest(table=table):
                header = struct.pack("<8I", 0xFEEDFACF, X86, 0, 2, 1, 16, 0, 0)
                command = struct.pack("<4I", 0x26, 16, 48, len(table))
                self.path.write_bytes(header + command + table)
                report = inspect_portable(self.path)["images"][0]
                self.assertEqual(report["function_starts_records"], expected)

    def test_mach_metadata_relative_to_slice(self):
        header = struct.pack("<8I", 0xFEEDFACF, ARM, 0, 2, 3, 192, 0, 0)
        segment = struct.pack("<II56xII", 0x19, 152, 1, 0)
        section = struct.pack("<16s24xQI12xI12x", b"__text", 8, 224, 0x80000000)
        symbols = struct.pack("<6I", 2, 24, 232, 1, 0, 0)
        starts = struct.pack("<4I", 0x26, 16, 248, 4)
        data = header + segment + section + symbols + starts + bytes(24) + bytes([128, 1, 16, 0])
        wrapper = struct.pack(">7I", 0xCAFEBABE, 1, ARM, 0, 512, len(data), 0).ljust(512, b"\0")
        self.path.write_bytes(wrapper + data)
        report = inspect_portable(self.path)["images"][0]
        self.assertEqual(report["code_sections"], [{"name": "__text", "file_bytes": 8}])
        self.assertEqual(report["symbol_records"], 1)
        self.assertEqual(report["function_starts_bytes"], 4)
        self.assertEqual(report["function_starts_records"], 2)
        for pos in [36, 96, 152, 196, 220]:
            broken = bytearray(data)
            struct.pack_into("<I", broken, pos, 1000)
            self.path.write_bytes(wrapper + broken + bytes(2048))
            with self.subTest(pos=pos), self.assertRaises(ValueError):
                inspect_portable(self.path)

    def test_analyze_mixed_headers(self):
        image = bytearray(pe(0x8664))
        struct.pack_into("<8s8xII12xI", image, 328, b".text", 8, len(image), 0x60000020)
        self.path.write_bytes(image + bytes(8))
        universal = self.path.with_name("universal")
        universal.write_bytes(fat())
        report = self.path.with_name("report.json")
        stdout = subprocess.check_output(
            [sys.executable, CLI, "analyze", self.path, universal, "--report", report]
        )
        self.assertIn(b"8 bytes", stdout)
        self.assertIn(b"aarch64", stdout)
        summary = json.loads(report.read_text(encoding="utf-8"))
        self.assertEqual(summary["elf_count"], 0)
        self.assertEqual(summary["errors"], [])
        windows, mac = summary["files"]
        self.assertEqual(windows["images"][0]["code_section_bytes"], 8)
        self.assertEqual([item["arch"] for item in mac["images"]], ["x86_64", "aarch64"])
        for entry in summary["files"]:
            self.assertEqual(entry["scanner"], "headers")
            self.assertNotIn("static_counts", entry)
            self.assertNotIn("path", entry)

        html = self.path.with_name("analysis.html")
        subprocess.check_call([sys.executable, CLI, "report", report, "-o", html])
        page = html.read_text(encoding="utf-8")
        self.assertIn("PE32+", page)
        self.assertEqual(page.count("<td>universal</td>"), 2)
        self.assertIn("<summary>8</summary>", page)
        self.assertIn("<td>.text</td><td>8</td>", page)
        self.assertNotIn("Machine instructions", page)

    def test_size_diff_cli(self):
        image = bytearray(pe(0x8664))
        for name, length in [("before", 64), ("after", 16)]:
            struct.pack_into("<8s8xII12xI", image, 328, b".text", length, len(image), 0x60000020)
            self.path.write_bytes(image + bytes(length))
            subprocess.check_output(
                [
                    sys.executable,
                    CLI,
                    "analyze",
                    self.path,
                    "--report",
                    self.path.with_name(name + ".json"),
                ]
            )
        output = self.path.with_name("diff.html")
        subprocess.check_output(
            [
                sys.executable,
                CLI,
                "report",
                "--size-diff",
                "before.json",
                "after.json",
                "-o",
                output,
            ],
            cwd=self.path.parent,
        )
        page = output.read_text(encoding="utf-8")
        self.assertIn("Size differences", page)
        self.assertIn("<td>64</td><td>16</td><td>-48</td>", page)
        self.assertEqual(page.count("<td>-48</td>"), 2)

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
        report = json.loads(result)
        self.assertTrue(all(image["code_sections"] for image in report["images"]))
        self.assertEqual(report["format"], "Mach-O" if sys.platform == "darwin" else "PE32+")

    @unittest.skipUnless(
        sys.platform == "linux"
        and shutil.which("size")
        and shutil.which("objdump")
        and platform.machine() == "x86_64",
        "Linux x86-64 binutils",
    )
    def test_elf_text_size_and_legacy_reuse(self):
        from tavu_core.analyze import analyze_one

        binary = Path(sys.executable).resolve()
        listing = subprocess.check_output(["size", "-A", "-d", binary], text=True)
        expected = next(
            int(line.split()[1]) for line in listing.splitlines() if line.startswith(".text ")
        )
        result = analyze_one(binary)
        self.assertEqual(result.pop("text_bytes"), expected)
        with patch("tavu_core.analyze.native_report", side_effect=AssertionError):
            reused = analyze_one(binary, {result["sha256"]: result})
        self.assertTrue(reused["reused"])
        self.assertEqual(reused["text_bytes"], expected)

    def test_elf_text_is_exact_and_unique(self):
        from tavu_core.elf import section_info

        line = "  [ 3] .text  PROGBITS  0000000000400500 000500 001aB0 00 AX 0 0 16\n"
        extra = line.replace(".text", ".text.startup")
        for listing, expected in [(extra, None), (line + extra, 0x1AB0), (line * 2, None)]:
            with patch("tavu_core.elf.subprocess.check_output", return_value=listing):
                self.assertEqual(section_info(self.path)[1], expected)
