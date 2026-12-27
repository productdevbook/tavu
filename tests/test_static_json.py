import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from tavu_core.source import source_copy

ROOT = Path(__file__).resolve().parents[1]
PRODUCTS = (ROOT / "example/products.cjs").read_text()


def stand_alone(length=256, categories=128):
    # Different identifiers and grouping from the HTTP workload.
    return f"""
const catalog = Array.from({{length:{length}}}, (_, i) => ({{kind:i%{categories}, amount:i*5}}))
function lookup(input) {{
  const selected = input
  const matching = catalog.filter(x => x.kind === selected)
  const sum = matching.reduce((a,x) => a+x.amount,0)
  const payload = JSON.stringify({{matching,sum}})
  return payload
}}
for (const n of [-1, -0, '0', 0, null, NaN, 1, 0, 7, 190, Infinity]) console.log(lookup(n))
for (let i=0;i<130;i++) console.log(lookup(i))
"""


class StaticJsonTests(unittest.TestCase):
    def rewrite(self, runtime, code):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        source = Path(tmp.name) / "data.cjs"
        source.write_text(code)
        output, details = source_copy(runtime, runtime, [str(source)], source.parent)
        return source, output, details

    def test_numeric_keys_and_bounds(self):
        for runtime in ("node", "bun"):
            if not shutil.which(runtime):
                continue
            for code, expected in [
                (stand_alone(), 64),
                (stand_alone(2048, 1), 0),
                (stand_alone(100, 2), 2),
            ]:
                with self.subTest(runtime=runtime, expected=expected):
                    source, output, details = self.rewrite(runtime, code)
                    self.assertEqual(details["rules"], ["static-table-json"])
                    reference = subprocess.check_output([runtime, source])
                    with output.open("a") as stream:
                        stream.write("\nconsole.log(__tavuStaticJson.size)\n")
                    self.assertEqual(
                        subprocess.check_output([runtime, output]),
                        reference + f"{expected}\n".encode(),
                    )

    @unittest.skipUnless(shutil.which("node"), "Node.js required")
    def test_skip_external_state(self):
        for before, after in [
            ("length: 256", "length: count"),
            ("length: 256", "length: 8192"),
            ("id % 8", "Date.now()"),
            ("id % 8", "source[id]"),
            ("id % 8", "getId(id)"),
            ("=== category", "== category"),
            ("=== category", "=== user.category"),
            ("item.price, 0", "item.price, 1"),
            ("item.price, 0", "item.price + tax, 0"),
            ("{ items, total }", "{ items, total, req }"),
            ("{ items, total }", "{ items, total, user: req.url }"),
            ("const server =", "products[0].price = 99; const server ="),
            ("const server =", "const alias = products; const server ="),
            ("const server =", "const __tavuStaticJson = 42; const server ="),
            ("const server =", "const JSON = fake; const server ="),
            ("const server =", "Array.prototype.filter = fake; const server ="),
            ("res.end(body)", "res.end(body); console.log(items)"),
            ("res.end(body)", "res.end(body); store(total)"),
        ]:
            with self.subTest(change=after):
                self.assertIn(before, PRODUCTS)
                self.assertIsNone(self.rewrite("node", PRODUCTS.replace(before, after))[1])

    def test_stride_builds_only_matching_rows_and_reuses_strings(self):
        for runtime in ("node", "bun"):
            if not shutil.which(runtime):
                continue
            code = (
                stand_alone(257, 8).split("for (const n")[0]
                + """
const explosive = { valueOf() { throw Error("coerced") } }
for (const n of [-0, 0, 0, '0', 0n, 1.5, -2, Infinity, NaN, 8, undefined,
                 null, Symbol('x'), false, explosive, 7, 7]) console.log(lookup(n))
"""
            )
            with self.subTest(runtime=runtime):
                source, output, detail = self.rewrite(runtime, code)
                self.assertEqual(detail["strategy"], "stride")
                rewritten = output.read_text()
                self.assertNotIn("Array.from", rewritten)
                self.assertNotIn(".filter(", rewritten)
                self.assertEqual(rewritten.count("__tavuRows.push("), 1)
                output.write_text(
                    "let builds = 0;\n"
                    + rewritten.replace("__tavuRows.push(", "builds++, __tavuRows.push(")
                    + "\nconsole.log(builds, __tavuStaticJson.size)\n"
                )
                reference = subprocess.check_output([runtime, source])
                # 33 rows for group 0, 32 for group 7. Invalid keys build nothing.
                self.assertEqual(subprocess.check_output([runtime, output]), reference + b"65 2\n")

    @unittest.skipUnless(shutil.which("node"), "Node required")
    def test_stride_limits_and_fallback(self):
        for expr, expected in [
            ("i%64", True),
            ("i%1", True),
            ("i%65", False),
            ("i%0", False),
            ("(i+1)%8", False),
            ("i%(4+4)", False),
            ("i%8,kind:i%4", False),
        ]:
            with self.subTest(expr=expr):
                source, output, detail = self.rewrite(
                    "node", stand_alone(5, 8).replace("i%8", expr)
                )
                self.assertEqual(detail.get("strategy") == "stride", expected)
                self.assertEqual(
                    subprocess.check_output(["node", source]),
                    subprocess.check_output(["node", output]),
                )
        for reserved in ("__tavuRows", "__tavuKey"):
            _, output, detail = self.rewrite(
                "node", f"const {reserved} = 0;\n" + stand_alone(17, 8)
            )
            self.assertNotIn("strategy", detail)
            self.assertIn("Array.from", output.read_text())

    @unittest.skipUnless(shutil.which("node"), "Node required")
    def test_keep_table_control(self):
        source, output, _ = self.rewrite("node", stand_alone(33, 6))
        control = output.with_name("full.cjs")
        subprocess.check_output(
            ["node", ROOT / "tavu_core/js_rewrite.mjs", source, control, "--keep-table"]
        )
        self.assertIn("Array.from", control.read_text())
        self.assertIn("__tavuStaticJson", control.read_text())
        self.assertEqual(
            subprocess.check_output(["node", output]), subprocess.check_output(["node", control])
        )

    def test_paired_writer_matches_independent_copies_and_never_overwrites(self):
        for runtime in ("node", "bun"):
            if not shutil.which(runtime):
                continue
            with self.subTest(runtime=runtime), tempfile.TemporaryDirectory() as work:
                root = Path(work)
                source = root / "data.cjs"
                source.write_text(stand_alone(35, 7))
                original, detail = source_copy(
                    runtime, runtime, [str(source)], root, include_control=True
                )
                self.assertIs(detail["control"], True)
                control = root / "full-table.cjs"
                expected = root / "reference.cjs"
                subprocess.check_output(
                    [runtime, ROOT / "tavu_core/js_rewrite.mjs", source, expected, "--keep-table"]
                )
                self.assertEqual(control.read_bytes(), expected.read_bytes())
                fast = original.read_bytes()
                original.unlink()
                control.write_text("keep me")
                again, detail = source_copy(
                    runtime, runtime, [str(source)], root, include_control=True
                )
                self.assertEqual(fast, again.read_bytes())
                self.assertEqual(control.read_text(), "keep me")
                self.assertNotIn("control", detail)
                self.assertEqual(detail["control_error"], "EEXIST")
