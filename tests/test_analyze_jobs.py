import argparse
import contextlib
import io
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from tavu_core.analyze import add_analyze


class AnalyzeJobsTests(unittest.TestCase):
    def setUp(self):
        self.parser = argparse.ArgumentParser()
        add_analyze(self.parser.add_subparsers())
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        for name, data in (("a", b"1"), ("b", b"2"), ("copy", b"1")):
            (self.root / name).write_bytes(b"\x7fELF" + data)

    def run_batch(self, jobs, files, fail=False, reuse=None):
        report = self.root / f"{jobs}.json"
        args = self.parser.parse_args(
            [
                "analyze",
                "--jobs",
                str(jobs),
                "--report",
                str(report),
                *(["--reuse", str(reuse)] if reuse else []),
                *[str(self.root / f) for f in files],
            ]
        )
        with (
            contextlib.redirect_stdout(io.StringIO()) as output,
            patch("tavu_core.analyze.architecture", return_value="x86_64"),
        ):
            if fail:
                with self.assertRaisesRegex(ValueError, "1 input"):
                    args.handler(args)
            else:
                args.handler(args)
        return output.getvalue(), json.loads(report.read_bytes())

    def test_overlap_preserves_input_order_and_reuse(self):
        files = ["a", "b", "copy", "missing", "b"]
        info = dict(format="ELF", arch="x86_64", text_bytes=1, static_counts={"instructions": 1})
        with patch("tavu_core.analyze.native_report", return_value=info):
            serial = self.run_batch(1, files, True)
        barrier = threading.Barrier(2, timeout=5)

        def scan(path, *, parallel):
            self.assertFalse(parallel)
            barrier.wait()
            return info

        with patch("tavu_core.analyze.native_report", side_effect=scan) as called:
            parallel = self.run_batch(4, files, True)
        self.assertEqual(serial, parallel)
        self.assertEqual(called.call_count, 2)
        self.assertEqual(
            [f.get("reused", False) for f in parallel[1]["files"]], [False, False, True, True]
        )

    def test_retry_after_failed_first_copy(self):
        info = dict(format="ELF", arch="x86_64", text_bytes=1, static_counts={"instructions": 1})
        with patch("tavu_core.analyze.native_report", side_effect=[ValueError("failed"), info]):
            _, report = self.run_batch(2, ["a", "copy"], True)
        self.assertEqual(report["files"][0]["name"], "copy")
        self.assertNotIn("reused", report["files"][0])

    def test_parallel_reuse_from_previous_report(self):
        info = dict(format="ELF", arch="x86_64", text_bytes=1, static_counts={"instructions": 1})
        with patch("tavu_core.analyze.native_report", return_value=info):
            self.run_batch(1, ["a", "b"])
        with patch("tavu_core.analyze.native_report") as scan:
            _, report = self.run_batch(2, ["b", "copy"], reuse=self.root / "1.json")
        scan.assert_not_called()
        self.assertEqual([f["name"] for f in report["files"]], ["b", "copy"])
        self.assertTrue(all(f["reused"] for f in report["files"]))

    def test_job_limits(self):
        for count in ("0", "-1", "33"):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                self.parser.parse_args(["analyze", "--jobs", count, "a"])
