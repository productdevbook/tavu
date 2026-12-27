import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from tavu_core.optimize import Variant, combinations, openmp_limits, search, write_launcher


def row(t, m):
    return {"seconds": t, "cpu_seconds": t, "peak_kib": m}


class PairTests(unittest.TestCase):
    def setUp(self):
        self.code = Variant("inline32", [Path("new.bin")], artifact=Path("new.bin"))
        self.variants = [
            Variant("release", [Path("original")]),
            self.code,
            Variant("trim", [Path("original")], {"MALLOC_TRIM_THRESHOLD_": 131072}),
        ]
        self.pilot = {
            "release": [row(1, 100), row(2, 200)],
            "inline32": [row(0.7, 100), row(1.6, 200)],
            "trim": [row(1, 70), row(2, 130)],
        }

    def pairs(self):
        return list(combinations(self.variants, self.pilot, "peak_kib"))

    def test_require_every_input(self):
        self.assertEqual(self.pairs()[0].name, "inline32+trim")
        self.pilot["trim"][1] = row(1, 200)
        self.assertEqual(self.pairs(), [])
        del self.pilot["trim"]
        self.assertEqual(self.pairs(), [])

    def test_zero_and_failed_candidate(self):
        self.pilot["release"][1] = row(2, 0)
        self.assertEqual(self.pairs(), [])
        del self.pilot["inline32"]
        self.pilot["release"][1] = row(2, 200)
        self.assertEqual(self.pairs(), [])

    def test_code_saves_memory(self):
        self.pilot["inline32"] = [row(1, 72), row(2, 118)]
        self.pilot["trim"] = [row(0.81, 100), row(1.7, 200)]
        self.assertEqual(len(self.pairs()), 1)

    def test_relocated_launcher(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "bundle"
            path.mkdir()
            artifact = path / "new.bin"
            artifact.write_text('#!/bin/sh\necho "$MALLOC_TRIM_THRESHOLD_ $1"\n')
            artifact.chmod(0o700)
            write_launcher(path / "run", self.pairs()[0], Path.cwd())
            moved = path.rename(Path(temp) / "new dir")
            self.assertEqual(subprocess.check_output([moved / "run", "test"]), b"131072 test\n")

    def test_extra_case_can_exclude_pair(self):
        with tempfile.TemporaryDirectory() as temp:

            def check(a, path, args, ref):
                if "+" in path.name and args == ["holdout"]:
                    raise ValueError("output mismatch")
                return self.pilot[path.name[4:].partition("+")[0]][0]

            rejected = {}
            analysis = {}
            opts = SimpleNamespace(no_combine=False, tree_ms=None, runs=3)
            with patch("tavu_core.optimize.verify_run", side_effect=check):
                samples = search(
                    opts,
                    self.variants,
                    [[]],
                    [None],
                    rejected,
                    Path(temp),
                    [([], None), (["holdout"], None)],
                    analysis,
                )
            self.assertIn("inline32+trim", rejected)
            self.assertNotIn("inline32+trim", samples[0])
            self.assertEqual(len(samples[0]["release"]), 3)
            self.assertEqual(len(analysis["combinations"]["pilot"]["release"]), 1)

    def test_indirect_thread_setting(self):
        with (
            tempfile.TemporaryDirectory() as temp,
            patch.dict(os.environ, {}, clear=True),
            patch("os.sched_getaffinity", return_value=set(range(12))),
            patch("subprocess.check_output", return_value=b""),
        ):
            binary = Path(temp) / "program"
            binary.write_bytes(b"OMP_NUM_THREADS_OTHER\0")
            self.assertEqual(openmp_limits(binary), [])
            binary.write_bytes(b"OMP_NUM_THREADS\0")
            self.assertEqual(openmp_limits(binary), [1, 2, 4, 6])
            os.environ["OMP_THREAD_LIMIT"] = "2"
            self.assertEqual(openmp_limits(binary), [])
