import os
import shutil
import subprocess
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from tavu_core.source import source_copy

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(shutil.which("node"), "Node.js required")
class ApiBoundaryTests(unittest.TestCase):
    def request(self, port, method, path):
        request = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method)
        try:
            with urllib.request.urlopen(request, timeout=2) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as error:
            return error.code, error.read()

    def check_server(self, script, cases):
        with tempfile.TemporaryDirectory() as state:
            env = dict(os.environ, TAVU_RUN_DIR=state)
            server = subprocess.Popen(
                ["node", script], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )
            try:
                port_file = Path(state) / "port"
                deadline = time.monotonic() + 3
                while not port_file.exists() or not port_file.stat().st_size:
                    if server.poll() is not None:
                        self.fail(f"server exited with {server.returncode}")
                    if time.monotonic() >= deadline:
                        self.fail("server startup timed out")
                    time.sleep(0.01)
                port = int(port_file.read_text())
                for method, path, status, *body in cases:
                    with self.subTest(script=Path(script).name, method=method, path=path):
                        self.assertEqual(self.request(port, method, path), (status, body[0] if body else b""))
            finally:
                server.terminate()
                try:
                    server.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait()

    def test_batch_boundaries_survive_source_rewrite(self):
        cases = [
            ("GET", path, 400)
            for path in ("/0", "/20001", "/1.5", "/", "/-1", "/01", "/0x10", "//1")
        ]
        cases.append(("GET", "/1", 200, b"0"))
        source = ROOT / "example/server.cjs"
        with tempfile.TemporaryDirectory() as work:
            optimized, details = source_copy("node", "node", [str(source)], Path(work))
            self.assertEqual(details["rules"], ["array-spread-to-push"])
            for script in (source, optimized):
                self.check_server(script, cases)

    def test_product_errors_include_method_and_strict_paths(self):
        cases = [
            ("GET", "/products/8", 404),
            ("GET", "/products/-1", 404),
            ("GET", "/products/x", 404),
            ("GET", "/products/", 404),
            ("GET", "/products/00", 404),
            ("GET", "/products/1?x=1", 404),
            ("GET", "/other/1", 404),
            ("POST", "/products/0", 404),
        ]
        self.check_server(ROOT / "example/products.cjs", cases)
