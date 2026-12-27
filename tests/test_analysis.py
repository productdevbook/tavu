import subprocess
import tempfile
import unittest
from pathlib import Path

from tavu_core.analyze import analyze_one, scan_lines
from tavu_core.source import python_copy, source_copy

ROOT = Path(__file__).resolve().parents[1]


class AnalysisTests(unittest.TestCase):
    def test_instruction_sites(self):
        rows = [
            b"  1000: mov eax,eax",
            b"  1002: mov rdx,rdx",
            b"  1005: call 2300 <malloc@plt>",
            b"  100a: call 2400 <memcpy@plt>",
            b"  100f: jne 1000 <f>",
            b"  1011: jmp 1013",
            b"  1013: ret",
        ]
        result = scan_lines(rows, False)
        counts = result["static_counts"]
        self.assertEqual(counts["instructions"], len(rows))
        self.assertEqual(counts["same_register_moves"], 1)
        self.assertEqual(counts["jump_to_next"], 1)
        self.assertEqual(result["short_backward_edges_with_calls"], {"allocate": 1, "copy": 1})

    def test_arm(self):
        result = scan_lines(
            [
                b"    1000: bl 0x2100 <memmove@plt>",
                b"    1004: cbnz x0, 0x1000 <func>",
                b"    1008: b 0x100c <func+4>",
                b"    100c: ret",
            ],
            True,
        )
        self.assertEqual(result["short_backward_edges_with_calls"], {"copy": 1})
        self.assertEqual(result["static_counts"]["jump_to_next"], 1)

    def test_non_executing(self):
        for suffix, code in [
            (".py", "raise RuntimeError('should not execute')"),
            (".cjs", "throw Error('should not execute')"),
        ]:
            with tempfile.TemporaryDirectory() as work:
                source = Path(work) / ("main" + suffix)
                source.write_text(code)
                result = analyze_one(str(source))
                self.assertEqual(result["source"]["lines"], [])

    def test_rewrites_multiple_inputs(self):
        for name, tool, kind in [("rows.cjs", "node", "node"), ("rows.py", "python3", "python")]:
            with tempfile.TemporaryDirectory() as work:
                source = ROOT / "example" / name
                before = source.read_bytes()
                candidate, info = source_copy(kind, tool, [str(source)], Path(work))
                self.assertEqual(len(info["lines"]), 1)
                self.assertEqual(before, source.read_bytes())
                for n in (0, 1, 2, 17, 1031, 4507):
                    outputs = [
                        subprocess.check_output([tool, path, str(n)])
                        for path in (source, candidate)
                    ]
                    self.assertEqual(*outputs)

    def test_rejects_aliasing(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            js = directory / "x.cjs"
            js.write_text("function f(n) {let a=[]; for (let i=0;i<n;++i) a=[...a,a]; return a}")
            self.assertIsNone(source_copy("node", "node", [str(js)], directory)[0])
            py = directory / "x.py"
            py.write_text("def f(n):\n a=[]\n for i in range(n):\n  a=a+[a]\n return a\n")
            self.assertFalse(python_copy(py, directory / "out.py")["lines"])

    def test_non_ascii(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "app.py"
            output = path.with_name("out.py")
            path.write_text("def f(n):\n item_α=[]\n for i in range(n):\n  item_α=item_α+[i]\n return item_α\n")
            self.assertEqual(python_copy(path, output)["lines"], [4])
            self.assertIn("item_α.append(i)", output.read_text())

    def test_concat_nested_array(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            script = folder / "concat.cjs"
            code = "function f(xs){let a=[]; for (const x of xs) a=a.concat([x]); return a}\nconsole.log(JSON.stringify(f([[1],2,[]])))"
            script.write_text(code.replace("[x]", "x"))
            self.assertIsNone(source_copy("node", "node", [str(script)], folder)[0])
            script.write_text(code)
            output, result = source_copy("node", "node", [str(script)], folder)
            self.assertEqual(result["rules"], ["array-concat-to-push"])
            self.assertEqual(subprocess.check_output(["node", output]), b"[[1],2,[]]\n")
