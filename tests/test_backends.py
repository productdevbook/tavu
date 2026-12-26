import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from tavu_core.analyze import scan_lines
from tavu_core.source import source_copy

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "tavu"


class BackendTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def test_move_and_copy_counters(self):
        metrics = scan_lines(
            [
                b"  1000: call 5000 <malloc@@Base+0x1010>",
                b"  1005: call 5100 <malloc@plt>",
                b"  100a: mov ebx,ebx",
            ],
            False,
        )
        self.assertEqual(metrics["named_call_sites"], {"allocate": 1})
        self.assertNotIn("same_register_moves", metrics["static_counts"])

    def test_reduce_copy(self):
        for kind, tool, name in [("python", "python3", "sum.py"), ("node", "node", "sum.cjs")]:
            source = ROOT / "example" / name
            result, info = source_copy(kind, tool, [str(source)], self.folder)
            self.assertEqual(info["rules"], ["stream-sum"])
            for n in ["-3", "0", "1", "37", "1923", "100003"]:
                self.assertEqual(
                    subprocess.check_output([tool, source, n]),
                    subprocess.check_output([tool, result, n]),
                )

    def test_non_numeric_reduce_not_changed(self):
        for example in [
            "return values.reduce((a,b) => a+b)",
            "return values.reduce((a,b) => a-b, 0)",
        ]:
            src = self.folder / "src.cjs"
            code = (ROOT / "example/sum.cjs").read_text()
            src.write_text(code.replace("return values.reduce((a,b) => a+b, 0)", example))
            result, _ = source_copy("node", "node", [str(src)], self.folder)
            self.assertIsNone(result)

    def test_compare_different_output(self):
        report = self.folder / "result"
        command = [CLI, "compare", "echo", "true", "--arg", "hi", "--report", report]
        proc = subprocess.run(command, capture_output=True)
        self.assertEqual(proc.returncode, 1)
        self.assertFalse(report.exists())

    def test_cases_without_attached_command(self):
        result = subprocess.run([CLI, "optimize"], capture_output=True)
        self.assertEqual(result.returncode, 1)
        self.assertNotIn(b"Traceback", result.stderr)

    def test_wasm(self):
        path = ROOT / ".tools/usr/bin/wat2wasm"
        if not path.exists():
            if not (shutil.which("wat2wasm") and shutil.which("wasm-opt")):
                self.skipTest("wabt and binaryen required")
            path = shutil.which("wat2wasm")
        src = self.folder / "example.wat"
        src.write_text(
            '(module (func (export "aggregate") (param i32) (result i32) local.get 0 i32.const 0 i32.add))'
        )
        wasm = src.with_suffix(".wasm")
        subprocess.run([path, src, "-o", wasm], check=True)
        out = self.folder / "candidate.wasm"
        subprocess.run([CLI, wasm, "-o", out], check=True, stdout=subprocess.DEVNULL)
        self.assertLessEqual(out.stat().st_size, wasm.stat().st_size)
        self.assertEqual(
            subprocess.check_output([ROOT / "example/wasm-runner.cjs", out, "7"]), b"7\n"
        )

    def test_profile(self):
        result = subprocess.check_output([CLI, "profile", "--", ROOT / "example/rows.py", "1200"])
        report = json.loads(result)
        self.assertTrue(any(row["function"] == "collect" for row in report["hotspots"]))
        self.assertEqual(report["source"]["lines"], [7])
