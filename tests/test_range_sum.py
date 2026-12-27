import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tavu_core.source import source_copy


class RangeSumTests(unittest.TestCase):
    def rewrite(self, code):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        source = Path(tmp.name) / "input.py"
        source.write_text(code, encoding="utf-8")
        output, details = source_copy("python", sys.executable, [str(source)], source.parent)
        return source, output, details

    def test_equivalent_ranges(self):
        for kind in ("list", "tuple"):
            for args in ("0", "23", "-2, 8", "4,-13,-3", "-9,90,7", "2,2,1"):
                with self.subTest(kind=kind, args=args):
                    source, output, details = self.rewrite(
                        f"def example_α(): return sum({kind}(range({args})))\nprint(example_α())\n"
                    )
                    self.assertEqual(details["rules"], ["sum-range"])
                    self.assertIn(f"sum(range({args}))", output.read_text())
                    self.assertEqual(
                        subprocess.check_output([sys.executable, source]),
                        subprocess.check_output([sys.executable, output]),
                    )

    def test_streams_one_to_three_argument_comprehensions(self):
        for args in ("11", "-4, 17", "31, -8, -3"):
            with self.subTest(args=args):
                source, output, details = self.rewrite(
                    f"def total(): return sum([i * 3 + 1 for i in range({args})])\nprint(total())\n"
                )
                self.assertEqual(details["rules"], ["stream-sum"])
                self.assertIn(f"sum((i * 3 + 1 for i in range({args})))", output.read_text())
                self.assertEqual(
                    subprocess.check_output([sys.executable, source]),
                    subprocess.check_output([sys.executable, output]),
                )

    def test_streams_materialized_generator_expressions(self):
        for kind in ("list", "tuple"):
            for args in ("11", "-4, 17", "31, -8, -3"):
                with self.subTest(kind=kind, args=args):
                    source, output, details = self.rewrite(
                        f"def total(): return sum({kind}(i * 3 + 1 for i in range({args})))\n"
                        "print(total())\n"
                    )
                    self.assertEqual(details["rules"], ["stream-sum"])
                    self.assertIn(f"sum((i * 3 + 1 for i in range({args})))", output.read_text())
                    self.assertEqual(
                        subprocess.check_output([sys.executable, source]),
                        subprocess.check_output([sys.executable, output]),
                    )
        for kind in ("list", "tuple"):
            with self.subTest(shadowed=kind):
                self.assertIsNone(
                    self.rewrite(
                        f"{kind} = lambda values: values\n"
                        f"def total(n): return sum({kind}(i for i in range(n)))\n"
                    )[1]
                )

    def test_comprehension_rejects_bad_range_arity(self):
        for expr in ("range(stop=4)", "range()", "range(1, 2, 3, 4)"):
            with self.subTest(expr=expr):
                self.assertIsNone(
                    self.rewrite(f"def f(): return sum([i for i in {expr}])\n")[1]
                )

    def test_shadowing_and_unsupported_ranges(self):
        for prefix in (
            "list = tuple",
            "async def range(n): pass",
            "class sum: pass",
            "from math import sin as list",
            "def other(range): pass",
            "try: pass\nexcept Exception as list: pass",
            "match 3:\n case range: pass",
            "import builtins\nbuiltins.list = tuple",
        ):
            with self.subTest(prefix=prefix):
                self.assertIsNone(
                    self.rewrite(prefix + "\ndef f(n): return sum(list(range(n)))\n")[1]
                )
        for expr in (
            "list(range(next(x)))",
            "list(x)",
            "list(range(*x))",
            "tuple(range(x+1))",
            "list(range(x)), 5",
            "sorted(range(x))",
            "list(i for i in range(x) if i)",
            "list(i for i in range(x) for j in range(2))",
        ):
            with self.subTest(expr=expr):
                self.assertIsNone(self.rewrite(f"def f(x): return sum({expr})\n")[1])

    def test_shadowing_is_specific_to_container(self):
        _, out, details = self.rewrite("list = 4\ndef f(x): return sum(tuple(range(x)))\n")
        self.assertIn("return sum(range(x))", out.read_text())
        self.assertEqual(details["rules"], ["sum-range"])
