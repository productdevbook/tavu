import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tavu_core.bolt import bolt_path, hot_edges, merger_path, train_profile
from tavu_core.report import native_profile

ROOT = Path(__file__).resolve().parents[1]


class NativeProfileTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)

    def test_external_entries_only(self):
        data = self.work / "entries"
        data.write_text(
            "1 f 1 1 g 0 0 9\n1 f 2 1 g 0 0 3\n1 g 3 1 g 0 0 50\n1 f 4 1 g 2 0 100\n0 [unknown] 0 1 g 0 0 10\n1 f 0 1 <x> 0 0 1\n"
        )
        rows = hot_edges(data)
        self.assertEqual(rows, [dict(function="g", entries=12), dict(function="<x>", entries=1)])
        self.assertIn("&lt;x&gt;", native_profile(dict(inputs=1, hot_entries=rows)))

    def test_missing_merger_does_not_run_target(self):
        with patch("tavu_core.bolt.merger_path", return_value=None):
            with self.assertRaisesRegex(ValueError, "merge-fdata"):
                train_profile(Path("bolt"), Path("/bin/true"), self.work, lambda *_: self.fail(), 2)

    def test_profile_requires_fresh_data_for_each_input(self):
        def simulate(path, index):
            if index == 0:
                (self.work / "training.fdata").write_text("1 f 1 1 g 0 0 9\n")

        with (
            patch("tavu_core.bolt.merger_path", return_value="merge-fdata"),
            patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0)),
        ):
            with self.assertRaisesRegex(ValueError, "2. girdi"):
                train_profile(Path("bolt"), Path("/bin/true"), self.work, simulate, 2)

    def test_profile_excludes_holdout(self):
        try:
            bolt = bolt_path()
        except ValueError:
            self.skipTest("LLVM BOLT unavailable")
        if not merger_path(bolt):
            self.skipTest("merge-fdata unavailable")
        binary = self.work / "pixels"
        subprocess.run(
            [
                "gcc",
                "-O2",
                "-DEXTERNAL_PIXEL",
                "-Wl,--emit-relocs",
                ROOT / "example/heap.c",
                ROOT / "example/pixel.c",
                "-o",
                binary,
            ],
            check=True,
        )
        cases = self.work / "cases.json"
        cases.write_text('[["3"],["7"]]')
        out = self.work / "out"
        subprocess.run(
            [
                ROOT / "tavu",
                "optimize",
                "--runs",
                "3",
                "--cases",
                cases,
                "--verify-cases",
                ROOT / "example/pixel-verify.json",
                "-o",
                out,
                "--",
                binary,
            ],
            check=True,
            capture_output=True,
            timeout=60,
        )
        result = json.loads((out / "report.json").read_text())
        profile = result["analysis"]["profile"]
        self.assertEqual(profile["inputs"], 2)
        self.assertEqual(
            profile["hot_entries"][0], dict(function="pixel_difference", entries=10 * 192 * 1024)
        )
        self.assertEqual(result["verification"]["extra_cases"], 3)
        self.assertIn("profile", result["medians"][0])
        self.assertIn("pixel_difference", (out / "report.html").read_text())
        self.assertEqual(
            subprocess.check_output([out / "run", "12"]), subprocess.check_output([binary, "12"])
        )
