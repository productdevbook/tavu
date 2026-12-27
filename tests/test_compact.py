import shutil
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tavu_core.compact import check_segments, compact, layout

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(all(shutil.which(x) for x in ("cc", "readelf", "strip")), "binutils + cc")
class CompactTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.program = self.root / "example"
        self.output = self.root / "smaller"
        subprocess.run(
            ["cc", "-g", "-x", "c", "-", "-o", self.program],
            input=b'#include <stdio.h>\nint main(void){puts("test");return 0;}',
            check=True,
        )

    def test_cli_retains_original_and_output(self):
        original = self.program.read_bytes()
        subprocess.run(
            [ROOT / "tavu", "compact", self.program, "-o", self.output],
            check=True,
            capture_output=True,
        )
        self.assertEqual(self.program.read_bytes(), original)
        self.assertLess(self.output.stat().st_size, len(original))
        self.assertEqual(subprocess.check_output([self.output]), b"test\n")
        with self.assertRaises(ValueError):
            compact(self.output, self.root / "again")

    def test_appended_data_and_privileged_files(self):
        self.program.chmod(0o4755)
        with self.assertRaisesRegex(ValueError, "setuid"):
            compact(self.program, self.output)
        self.program.chmod(0o755)
        with self.program.open("ab") as stream:
            stream.write(b"attached resources")
        with self.assertRaisesRegex(ValueError, "at the end"):
            compact(self.program, self.output)
        self.assertFalse(self.output.exists())

    def test_never_overwrite(self):
        for target in [self.program, self.output]:
            if target == self.output:
                target.symlink_to(self.root / "missing")
            with self.assertRaisesRegex(ValueError, "already"):
                compact(self.program, target)
        self.assertTrue(self.output.is_symlink())

    def test_detect_changed_loader_data(self):
        original = self.program.read_bytes()
        _, _, _, ranges = layout(self.program)
        for offset in (24, 64, ranges[-1][1] - 1):
            with self.subTest(offset=offset):
                data = bytearray(original)
                data[offset] ^= 1
                self.output.write_bytes(data)
                with self.assertRaises(ValueError):
                    check_segments(self.program, self.output)

    def test_invalid_load_size(self):
        data = bytearray(self.program.read_bytes())
        phoff = struct.unpack_from("<Q", data, 32)[0]
        struct.pack_into("<Q", data, phoff + 32, len(data) + 1)
        self.program.write_bytes(data)
        with self.assertRaises(ValueError):
            layout(self.program)

    def test_failed_validation_does_not_publish(self):
        with patch("tavu_core.compact.check_segments", side_effect=ValueError("bad")):
            with self.assertRaisesRegex(ValueError, "bad"):
                compact(self.program, self.output)
        self.assertEqual(list(self.root.iterdir()), [self.program])
