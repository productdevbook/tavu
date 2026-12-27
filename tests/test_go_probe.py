import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from tavu_core.optimize import build_variants, write_launcher
from tavu_core.source import source_copy

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(shutil.which("go"), "Go required")
class GoProbeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.load = Path(tmp.name) / "load"
        subprocess.run(
            ["go", "build", "-o", cls.load, ROOT / "scripts/api_load.go"], check=True, timeout=120
        )

    def test_bad_arguments(self):
        for args in [
            ["-n", "1", "-concurrency", "257"],
            ["-duration", "1s", "-boundaries"],
            ["-n", "1", "-concurrency", "0"],
        ]:
            result = subprocess.run([self.load, *args], capture_output=True, timeout=5)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(b"invalid route", result.stderr)

    def check_probe(self, runtime, script, route, expected):
        with tempfile.TemporaryDirectory() as work:
            env = dict(os.environ, TAVU_RUN_DIR=work)
            port = Path(work) / "port"
            command = [runtime, script] if script else [runtime]
            with subprocess.Popen(command, env=env) as server:
                try:
                    deadline = time.monotonic() + 5
                    while not port.exists() or not port.stat().st_size:
                        if time.monotonic() >= deadline or server.poll() is not None:
                            self.fail("Server failed to start")
                        time.sleep(0.01)
                    result = subprocess.check_output(
                        [
                            self.load,
                            "-route",
                            route,
                            "-boundaries",
                            "-n",
                            "17",
                            "-concurrency",
                            "2",
                        ],
                        env=env,
                        timeout=10,
                    )
                    self.assertEqual(result, f"boundaries {expected}\n{route} 17\n".encode())
                finally:
                    server.terminate()
                    try:
                        server.wait(timeout=2)
                    except subprocess.TimeoutExpired:
                        server.kill()

    def test_runtime_contracts(self):
        for runtime in ("node", "bun"):
            if not shutil.which(runtime):
                continue
            with self.subTest(runtime=runtime), tempfile.TemporaryDirectory() as tmp:
                server = ROOT / "example/server.cjs"
                rewritten, _ = source_copy(runtime, runtime, [str(server)], Path(tmp))
                self.check_probe(runtime, server, "batch", 11)
                self.check_probe(runtime, rewritten, "batch", 11)
                self.check_probe(runtime, ROOT / "example/products.cjs", "products", 8)
            with (
                self.subTest(runtime=runtime, route="cached products"),
                tempfile.TemporaryDirectory() as tmp,
            ):
                products = ROOT / "example/products.cjs"
                generated, details = source_copy(runtime, runtime, [str(products)], Path(tmp))
                self.assertEqual(details["rules"], ["static-table-json"])
                self.check_probe(runtime, generated, "products", 8)

    @patch.dict("os.environ", {"NODE_OPTIONS": ""})
    def test_low_memory_launchers(self):
        for runtime, name in (("node", "source+v8-small"), ("bun", "source+bun-smol")):
            if not shutil.which(runtime):
                continue
            with self.subTest(runtime=runtime), tempfile.TemporaryDirectory() as tmp:
                args = SimpleNamespace(no_source=False, no_combine=False)
                command = [runtime, str(ROOT / "example/products.cjs")]
                variants = build_variants(args, command, runtime, Path(tmp), {}, {}, [])
                selected = next(v for v in variants if v.name == name)
                launcher = Path(tmp) / "run"
                write_launcher(launcher, selected, ROOT)
                self.check_probe(launcher, None, "products", 8)
