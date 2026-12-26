import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from tavu_core.measure import medians_of
from tavu_core.optimize import joint_choice

ROOT = Path(__file__).resolve().parents[1]


def make_workload(duration, peak, cpu):
    return dict(seconds=duration, peak_kib=peak, cpu_seconds=cpu)


class OptimizeTests(unittest.TestCase):
    def test_both_required(self):
        original = [make_workload(1, 100, 1)] * 3
        better = make_workload(0.9, 90, 0.98)
        for candidate, expected in [
            ([better] * 3, "new"),
            ([make_workload(0.9, 99, 0.9)] * 3, "release"),
            ([make_workload(0.99, 70, 0.9)] * 3, "release"),
            ([make_workload(0.5, 70, 1.1)] * 3, "release"),
            ([make_workload(0.8, 100, 1), make_workload(1, 90, 1), better], "release"),
        ]:
            rows = dict(release=original, new=candidate)
            self.assertEqual(joint_choice([rows], [medians_of(rows)], "peak_kib")[0], expected)

    def test_command_diagnostics(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            p = subprocess.run(
                [
                    ROOT / "tavu",
                    "optimize",
                    "-o",
                    out,
                    "--",
                    "python3",
                    "-c",
                    "raise RuntimeError('test-error')",
                ],
                capture_output=True,
            )
            self.assertNotEqual(p.returncode, 0)
            self.assertIn(b"test-error", p.stderr)
            self.assertFalse(out.exists())

    def test_shell_metacharacters(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "test dir"
            arg = "he's at $HOME; echo hello"
            subprocess.run(
                [
                    ROOT / "tavu",
                    "optimize",
                    "-o",
                    out,
                    "--no-bolt",
                    "--runs",
                    "3",
                    "--",
                    "/usr/bin/printf",
                    "%s",
                    arg,
                ],
                check=True,
                capture_output=True,
            )
            self.assertEqual(subprocess.check_output([out / "run"], text=True), arg)

    def test_no_output_reverts(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            subprocess.run(
                [
                    ROOT / "tavu",
                    "optimize",
                    "-o",
                    out,
                    "--no-bolt",
                    "--runs",
                    "3",
                    "--",
                    "/usr/bin/true",
                ],
                capture_output=True,
                check=True,
            )
            report = json.loads((out / "report.json").read_text())
            self.assertEqual(report["recommended"], "release")
            self.assertIn("warning", report["analysis"])

    def test_service_client_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            p = subprocess.run(
                [
                    ROOT / "tavu",
                    "optimize",
                    "-o",
                    out,
                    "--probe",
                    "/bin/false",
                    "--warmup-ms",
                    "80",
                    "--",
                    "/bin/sleep",
                    "60",
                ],
                capture_output=True,
                timeout=8,
            )
            self.assertIn("istemcisi", p.stderr.decode())
            self.assertFalse(out.exists())

    def test_extra_cases_reject_different_output_without_timing_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = root / "out"
            script = root / "demo.py"
            script.write_text(
                "import sys, os\nprint('changed' if sys.argv[1] == '1' and os.environ.get('PYTHONMALLOC') == 'malloc' else 'ok')\n"
            )
            checks = root / "checks.json"
            checks.write_text('[["1"]]')
            cases = root / "cases.json"
            cases.write_text('[["0"]]')
            import os

            env = os.environ.copy()
            env.pop("PYTHONMALLOC", None)
            subprocess.run(
                [
                    ROOT / "tavu",
                    "optimize",
                    "--runs",
                    "3",
                    "--cases",
                    cases,
                    "--verify-cases",
                    checks,
                    "-o",
                    out,
                    "--",
                    script,
                ],
                env=env,
                check=True,
                capture_output=True,
            )
            result = json.loads((out / "report.json").read_text())
            self.assertIn("python-malloc", result["rejected"])
            self.assertEqual(len(result["samples"]), 1)
            self.assertEqual(result["verification"]["extra_cases"], 1)
            self.assertEqual(subprocess.check_output([out / "run", "1"]), b"ok\n")

    def test_openmp_detection(self):
        from unittest.mock import patch

        from tavu_core.optimize import openmp_limits

        with (
            patch.dict("os.environ", {}, clear=True),
            patch("shutil.which", return_value="/usr/bin/readelf"),
            patch("os.sched_getaffinity", return_value=set(range(12))),
            patch(
                "subprocess.check_output", return_value=b"(NEEDED) Shared library: [libgomp.so.1]"
            ) as read,
        ):
            self.assertEqual(openmp_limits("app"), [1, 2, 6])
            with patch.dict("os.environ", {"OMP_NUM_THREADS": "3"}):
                self.assertEqual(openmp_limits("app"), [])
            read.return_value = b"(NEEDED) Shared library: [libc.so.6]"
            self.assertEqual(openmp_limits("app"), [])

    def test_browser_arguments_do_not_start_personal_profile(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            chrome = folder / "chrome"
            chrome.write_text("#!/bin/sh\ntouch started\n")
            chrome.chmod(0o700)
            proc = subprocess.run(
                [ROOT / "tavu", "optimize", "--", chrome, "https://example.test"],
                cwd=folder,
                capture_output=True,
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertFalse((folder / "started").exists())
            self.assertIn(b"--tabs", proc.stderr)
