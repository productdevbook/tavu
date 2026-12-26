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
