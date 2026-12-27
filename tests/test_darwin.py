import ctypes
import errno
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tavu_core import darwin
from tavu_core.chromium import peak_resources
from tavu_core.measure import measure
from tavu_core.optimize import resolve_command, runtime, runtime_variants
from tavu_core.verify import validate_report


class DarwinTests(unittest.TestCase):
    def test_accounting(self):
        class Library:
            def proc_pid_rusage(self, pid, version, pointer):
                if pid == 4:
                    ctypes.set_errno(errno.ESRCH)
                    return -1
                usage = ctypes.cast(pointer, ctypes.POINTER(darwin.Usage)).contents
                usage.footprint = pid * 1024
                usage.user, usage.system = 20, 10
                usage.child_user, usage.child_system = 7, 3
                return 0

            def proc_listchildpids(self, pid, ids, size):
                children = {1: [2, 4], 2: [3, 3]}.get(pid, [])
                ids[: len(children)] = children
                return len(children)

        with patch.object(darwin, "accounting", return_value=(Library(), 0.125)):
            sample = darwin.resources(1)
            self.assertEqual(sample, dict(footprint_kib=6, processes=3, cpu_seconds=15))
            with self.assertRaises(ProcessLookupError):
                darwin.resources(4)
        later = dict(sample, footprint_kib=4, cpu_seconds=17)
        self.assertEqual(peak_resources([sample, later]), dict(sample, cpu_seconds=17))

    @patch.object(sys, "platform", "darwin")
    def test_bundle_and_platform_options(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = Path(tmp) / "Google Chrome.app"
            exe = app / "Contents/MacOS/Google Chrome"
            exe.parent.mkdir(parents=True)
            exe.touch(mode=0o755)
            self.assertEqual(resolve_command([str(app)]), [exe])
            self.assertEqual(runtime(exe), "chromium")
            self.assertEqual(len(list(runtime_variants("command", [exe]))), 1)
            with self.assertRaisesRegex(ValueError, "Linux"):
                measure(exe, [], 2, tree_ms=1)

    def test_reports(self):
        folder = Path(__file__).resolve().parents[1] / "benchmarks/macos"
        for name, result in (("1-1", "release"), ("24-3", "workers6"), ("24-24", "release")):
            report = json.loads((folder / f"tabs-{name}.json").read_text())
            self.assertEqual(validate_report(report), result)
            with self.assertRaises(ValueError):
                validate_report(dict(report, platform="linux"))
            with self.assertRaises(ValueError):
                validate_report(dict(report, memory="anon_rss_kib"))

    @unittest.skipUnless(sys.platform == "darwin", "requires libproc")
    def test_real_process(self):
        import os

        self.assertGreater(darwin.resources(os.getpid())["footprint_kib"], 0)
