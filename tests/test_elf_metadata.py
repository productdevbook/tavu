import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from tavu_core.elf import build_id, elf_metadata, section_info


class MetadataTests(unittest.TestCase):
    def test_keep_sections_and_notes_separate(self):
        sections = "  [ 3] .text PROGBITS 00400500 000500 001aB0 00 AX 0 0 16\n"
        listing = sections + "  [ 4] .fake Build ID: 12345678\nKey to Flags:\n"
        with patch(
            "tavu_core.elf._readelf", return_value=listing + sections + "Build ID: abcdef01"
        ) as read:
            names, size, identity, table = elf_metadata("demo")
        read.assert_called_once_with("demo", "-SWn")
        self.assertEqual((names, size, identity), ({".text", ".fake"}, 0x1AB0, "abcdef01"))
        self.assertNotIn("abcdef01", table)

    def test_unrecognized_footer_uses_separate_queries(self):
        with patch("tavu_core.elf._readelf", side_effect=["other format", "", "no notes"]) as read:
            self.assertEqual(elf_metadata("demo"), (set(), None, None, ""))
        self.assertEqual([c.args[1] for c in read.call_args_list], ["-SWn", "-SW", "-n"])

    @unittest.skipUnless(sys.platform == "linux" and shutil.which("readelf"), "Linux readelf")
    def test_matches_separate_queries(self):
        binary = Path(sys.executable).resolve()
        expected = (*section_info(binary), build_id(binary))
        with patch("tavu_core.elf.subprocess.check_output", wraps=subprocess.check_output) as run:
            self.assertEqual(elf_metadata(binary)[:3], expected)
        if "GNU readelf" in subprocess.check_output(["readelf", "--version"], text=True):
            self.assertEqual(run.call_count, 1)
