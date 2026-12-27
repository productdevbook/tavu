import json
import statistics
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tavu_core.measure import measure
from tavu_core.service import sample_deadline

ROOT = Path(__file__).resolve().parents[1]


class ProcessTests(unittest.TestCase):
    def test_service_sampling_cadence_excludes_read_cost(self):
        self.assertAlmostEqual(sample_deadline(10, 0.025, 10.006), 10.025)
        self.assertAlmostEqual(sample_deadline(10, 0.025, 10.030), 10.055)

    def test_tree_proportional(self):
        # The same 32 MiB should be counted once after fork. A second private
        # allocation in the child should add 32 MiB to the peak tree PSS.
        program = """
import os, sys, time
shared = bytearray(32 * 1024**2)
pid = os.fork()
if not pid:
    private = bytearray(int(sys.argv[1]) * 1024**2)
    time.sleep(.25)
    os._exit(0)
os.waitpid(pid, 0)
"""
        shared, private = [
            statistics.median(
                measure(sys.executable, ["-c", program, size], 10, tree_ms=10)["tree_pss_kib"]
                for _ in range(3)
            )
            for size in ("0", "32")
        ]
        self.assertGreater(shared, 30 * 1024)
        self.assertLess(shared, 56 * 1024)
        self.assertAlmostEqual(private - shared, 32 * 1024, delta=4 * 1024)

    def test_stdin(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp) / "data file"
            data.write_text("a\nb\n")
            command = [ROOT / "tavu", "measure", "/usr/bin/cat", "--stdin", data, "--runs", "3"]
            result = json.loads(subprocess.check_output(command))
            self.assertTrue(result["consistent"])
            self.assertEqual(len(result["samples"]), 3)
            import hashlib

            self.assertEqual(
                result["stdout_sha256"][0], hashlib.sha256(data.read_bytes()).hexdigest()
            )

    def test_failed_program(self):
        with self.assertRaises(subprocess.CalledProcessError):
            measure("/usr/bin/false", [], 10, tree_ms=10)
