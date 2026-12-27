import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from tavu_core.elf import debug_crc, debug_link, prepare_input

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "tavu"


class LinkTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.binary = self.work / "demo"
        self.symbols = self.work / "release.sym"
        source = self.work / "demo.c"
        source.write_text(
            '#include <stdio.h>\nint main(void){puts("test");fclose(fopen("started","w"));}'
        )
        subprocess.run(
            ["gcc", "-g", "-Wl,--build-id,--emit-relocs", source, "-o", self.binary], check=True
        )
        subprocess.run(["objcopy", "--only-keep-debug", self.binary, self.symbols], check=True)
        subprocess.run(["strip", self.binary], check=True)
        subprocess.run(["objcopy", f"--add-gnu-debuglink={self.symbols}", self.binary], check=True)

    def inspect(self):
        return json.loads(subprocess.check_output([CLI, "inspect", self.binary], cwd=self.work))

    def test_find_custom_basename_and_recover(self):
        self.assertEqual(debug_link(self.binary), (self.symbols.name, debug_crc(self.symbols)))
        folder = self.work / ".debug"
        folder.mkdir()
        target = self.symbols.rename(folder / self.symbols.name)
        status = self.inspect()
        self.assertTrue(status["debug_crc_checked"])
        self.assertFalse(status["relocations"])
        self.assertTrue(status["debug_relocations"])
        self.assertEqual(status["debug_file"], str(target))
        self.assertFalse((self.work / "started").exists())
        before = self.binary.read_bytes()
        restored, names, extra = prepare_input(self.binary, None, self.work)
        self.assertNotEqual(restored, self.binary)
        self.assertTrue({".symtab", ".rela.text"} <= names)
        self.assertFalse(extra)
        self.assertEqual(before, self.binary.read_bytes())

    def test_bad_crc_before_execution(self):
        with self.symbols.open("ab") as stream:
            stream.write(b"changed")
        self.assertIsNone(self.inspect()["debug_file"])
        for command in ["optimize", "profile"]:
            result = subprocess.run(
                [CLI, command, "--symbols", self.symbols, "--", self.binary],
                cwd=self.work,
                capture_output=True,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(b"CRC32", result.stderr)
            self.assertFalse((self.work / "started").exists())

    def test_explicit_and_automatic_profile(self):
        for explicit in (False, True):
            args = []
            if explicit:
                target = self.symbols.rename(self.work / "elsewhere")
                args = ["--symbols", target]
                self.assertIsNone(self.inspect()["debug_file"])
            result = subprocess.check_output(
                [CLI, "profile", *args, "--", self.binary], cwd=self.work
            )
            report = json.loads(result)
            self.assertEqual(report["elf"]["symbols"], "external")
            self.assertIn("native_profile", report)

    def test_path_in_record_rejected(self):
        record = self.binary.read_bytes()
        self.assertIn(b"release.sym", record)
        self.binary.write_bytes(record.replace(b"release.sym", b"../test.sym"))
        self.assertIsNone(debug_link(self.binary))
        with self.assertRaisesRegex(ValueError, "debuglink"):
            prepare_input(self.binary, None, self.work)
