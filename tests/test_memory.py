import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from tavu_core.memory import launcher

ROOT = Path(__file__).resolve().parents[1]


class MemoryTests(unittest.TestCase):
    def test_program_and_arguments_are_literal(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            program = directory / "tool's path; exit 42"
            shutil.copy("/usr/bin/printf", program)
            file = directory / "launch"
            file.write_text(launcher(program, {"MALLOC_ARENA_MAX": 2}))
            file.chmod(0o700)
            value = "test * $HOME ' with spaces"
            self.assertEqual(subprocess.check_output([file, "%s", value], text=True), value)

    def test_memory_search(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "output"
            data = Path(tmp) / "data"
            data.write_text("test data\n")
            proc = subprocess.run(
                [
                    ROOT / "tavu",
                    "memory",
                    "/usr/bin/cat",
                    "--runs",
                    "1",
                    "--stdin",
                    data,
                    "-o",
                    path,
                ],
                check=True,
                capture_output=True,
            )
            self.assertIn(b"recommended", proc.stdout)
            self.assertEqual(subprocess.check_output([path, data]), data.read_bytes())
            report = json.loads(path.with_suffix(".json").read_text())
            self.assertEqual(report["goal"], "peak_kib")
            self.assertEqual(len(report["medians"][0]), 5)
            self.assertEqual(report["kind"], "glibc-launcher")

    def test_no_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "existing"
            path.write_text("sentinel")
            proc = subprocess.run(
                [ROOT / "tavu", "memory", "/usr/bin/true", "-o", path], capture_output=True
            )
            self.assertEqual(proc.returncode, 1)
            self.assertEqual(path.read_text(), "sentinel")
