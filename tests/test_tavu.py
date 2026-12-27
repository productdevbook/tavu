import subprocess
import tempfile
import unittest
from pathlib import Path

import tavu

ROOT = Path(tavu.__file__).parent


class TavuTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def test_choice(self):
        for cpu, ram, choice in [
            (80, 100, "bolt"),
            (98, 100, "release"),
            (70, 120, "release"),
            (110, 100, "release"),
        ]:
            data = dict(release=dict(cpu=100, ram=100), bolt=dict(cpu=cpu, ram=ram))
            self.assertEqual(tavu.choose(data, "cpu"), choice)

    def test_bad_input(self):
        path = self.folder / "example.exe"
        path.write_bytes(b"MZ" + bytes(128))
        with self.assertRaises(ValueError):
            tavu.elf_sections(path)

    def test_timeout(self):
        with self.assertRaises(TimeoutError):
            tavu.measure("/bin/sleep", ["3"], 0.03)

    def test_binary(self):
        binary = self.folder / "demo"
        subprocess.run(
            [
                "g++",
                "-O2",
                "-Wl,--emit-relocs",
                *sorted((ROOT / "example").glob("*.cpp")),
                "-o",
                binary,
            ],
            check=True,
        )
        before = binary.read_bytes()
        for mode in ("static", "profile"):
            result = self.folder / mode
            cmd = [ROOT / "tavu", binary, "-o", result]
            if mode == "profile":
                cmd.extend(["--profile", "--runs", "1"])
            subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL)
            self.assertNotEqual(before, result.read_bytes())
            self.assertEqual(before, binary.read_bytes())
            for seed in ["23", "812"]:
                self.assertEqual(
                    subprocess.check_output([binary, seed]), subprocess.check_output([result, seed])
                )
            self.assertNotEqual(subprocess.run(cmd, capture_output=True).returncode, 0)

    def test_stripped(self):
        src = self.folder / "demo.c"
        src.write_text('#include <stdio.h>\nint main(void) { puts("test"); }')
        binary = self.folder / "demo"
        debug = self.folder / "demo.debug"
        subprocess.run(["gcc", "-g", "-Wl,--build-id", src, "-o", binary], check=True)
        subprocess.run(["objcopy", "--only-keep-debug", binary, debug], check=True)
        subprocess.run(["strip", binary], check=True)
        before = binary.read_bytes()
        self.assertNotIn(".symtab", tavu.elf_sections(binary))
        merged, sections, flags = tavu.prepare_input(binary, None, self.folder)
        self.assertIn(".symtab", sections)
        self.assertNotEqual(merged, binary)
        self.assertFalse(flags)
        with self.assertRaisesRegex(ValueError, "Build ID"):
            tavu.prepare_input(binary, Path("/usr/bin/sort"), self.folder)
        debug.unlink()
        result = self.folder / "rewritten"
        subprocess.run([ROOT / "tavu", binary, "-o", result], check=True, stdout=subprocess.DEVNULL)
        self.assertEqual(subprocess.check_output([result]), b"test\n")
        self.assertEqual(binary.read_bytes(), before)

    def test_best(self):
        import argparse
        import shutil
        from unittest.mock import patch

        binary = self.folder / "sort"
        shutil.copy("/usr/bin/sort", binary)
        data = self.folder / "data"
        data.write_text("b\na\n")
        for winner in ("release", "bolt"):
            output = self.folder / winner
            args = argparse.Namespace(
                source=binary,
                output=output,
                symbols=None,
                auto=False,
                profile=False,
                bench=False,
                best=True,
                runs=1,
                arg=[str(data)],
                timeout=5,
                goal="cpu_seconds",
            )
            with patch("tavu.choose", return_value=winner), patch("builtins.print"):
                tavu.rewrite(args)
            self.assertEqual(binary.read_bytes() == output.read_bytes(), winner == "release")
            self.assertEqual(subprocess.check_output([output, data]), b"a\nb\n")

    def test_chromium_selector(self):
        patch = (ROOT / "chromium.patch").read_text()
        start = patch.index("+void MemorySaverModePolicy::TrimBackgroundTabs()")
        end = patch.index("\n+}", start) + 3
        method = "\n".join(line[1:] for line in patch[start:end].splitlines())
        source = (ROOT / "tests/selector.cpp").read_text().replace("// METHOD", method)
        binary = self.folder / "selector"
        subprocess.run(
            ["g++", "-std=c++20", "-Wall", "-Werror", "-x", "c++", "-", "-o", binary],
            input=source,
            text=True,
            check=True,
        )
        subprocess.run([binary], check=True)
