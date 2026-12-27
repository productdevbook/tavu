import os
import platform
import shutil
import subprocess
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from tavu_core.analyze import native_report
from tavu_core.elf import section_info
from tavu_core.objdump import _join, split_disassembly


class RangeTests(unittest.TestCase):
    def test_join_keeps_one_copy_of_boundary(self):
        boundary = b"0000000000001010 <next>:\n    1010:\tret\n"
        left = BytesIO()
        left.write(b"    100f:\tnop\n\n" + boundary + b"partial")
        right = BytesIO(b"demo\nDisassembly of section .text:\n\n" + boundary + b"rest")
        self.assertTrue(_join(left, right, 0x1010))
        self.assertEqual(left.read(), b"    100f:\tnop\n\n" + boundary + b"rest")

    def test_refuse_different_or_missing_boundary(self):
        boundary = b"0000000000001010 <next>:\n    1010:\tret\n"
        for other in (b"", boundary.replace(b"ret", b"nop"), boundary.replace(b"next", b"prev")):
            left = BytesIO(b"demo\n" + boundary)
            right = BytesIO(b"demo\nDisassembly of section .text:\n\n" + other)
            self.assertFalse(_join(left, right, 0x1010))

    def test_fallback_without_verified_split(self):
        with (
            patch("tavu_core.analyze.architecture", return_value="x86_64"),
            patch("tavu_core.analyze.elf_metadata", return_value=({".text"}, 1024**2, None, "")),
            patch("tavu_core.analyze.core_path", return_value="core"),
            patch("tavu_core.objdump.split_disassembly", return_value=False) as split,
            patch("tavu_core.analyze._stream_disassembly", return_value={"marker": True}) as stream,
        ):
            self.assertTrue(native_report("demo", parallel=True)["marker"])
            split.assert_called_once()
            stream.assert_called_once()

    @unittest.skipUnless(
        platform.machine() == "x86_64"
        and shutil.which("objdump")
        and shutil.which("gcc")
        and platform.system() == "Linux",
        "Linux x86-64 binutils",
    )
    def test_matches_complete_disassembly(self):
        with tempfile.TemporaryDirectory() as work:
            binary = Path(work) / "demo"
            source = b"""
                .text
                .global _start
                .type _start,@function
            _start:
                .fill 256,1,0x90
                .type middle,@function
            middle:
                .fill 255,1,0x90
                ret
            """
            subprocess.run(
                ["gcc", "-nostdlib", "-x", "assembler", "-", "-o", binary], input=source, check=True
            )
            cmd = [
                "objdump",
                "-d",
                "-w",
                "--no-show-raw-insn",
                "-M",
                "intel",
                "-j",
                ".text",
                binary,
            ]
            with tempfile.TemporaryFile() as output:
                size = section_info(binary)[1]
                if not split_disassembly(cmd, size, True, output):
                    self.fail("No verified boundary in test executable")
                self.assertEqual(
                    output.read(), subprocess.check_output(cmd, env=dict(os.environ, LC_ALL="C"))
                )
