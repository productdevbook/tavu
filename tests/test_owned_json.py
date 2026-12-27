import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from tavu_core.source import source_copy

ROOT = Path(__file__).resolve().parents[1]
PROGRAM = """
function copy(input) {
  const values = []
  for (const v of input) {
    values.push({value: v})
  }
  const cloned = JSON.parse(JSON.stringify(values))
  return cloned
}
"""


class OwnedJsonTests(unittest.TestCase):
    def rewrite(self, runtime, program):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        source = Path(folder.name) / "before.cjs"
        source.write_text(program)
        result, details = source_copy(runtime, runtime, [str(source)], source.parent)
        return source, result, details

    def test_roundtrip(self):
        cases = (
            PROGRAM
            + """
const nested = {id: 42}
for (const v of [0, -0, 1, 0.125, -17, null, true, false, "text", NaN, Infinity,
                 -Infinity, undefined, Symbol(), () => 1, nested, [1,2], 1n]) {
  try {
    const row = copy([v])[0]
    console.log(JSON.stringify(row), Object.is(row.value,-0), row.value===nested)
  } catch (e) { console.log(e.name) }
}
console.log(JSON.stringify(copy([])))
console.log(JSON.stringify(copy([123, NaN, -0, true])))
"""
        )
        for runtime in ("node", "bun"):
            if not shutil.which(runtime):
                continue
            with self.subTest(runtime=runtime):
                src, dst, info = self.rewrite(runtime, cases)
                self.assertEqual(info["rules"], ["owned-json"])
                self.assertEqual(
                    subprocess.check_output([runtime, src]), subprocess.check_output([runtime, dst])
                )

    @unittest.skipUnless(shutil.which("node"), "Node required")
    def test_skip_observable_or_nonstandard_records(self):
        for old, new in [
            ("const values", "let values"),
            ("const cloned", "console.log(values); const cloned"),
            ("return cloned", "return [values,cloned]"),
            ("values.push", "other.push"),
            ("{value: v}", "{get value(){return v}}"),
            ("{value: v}", "{__proto__: v}"),
            ("{value: v}", "{[key]: v}"),
            ("{value: v}", "{...v}"),
            ("{value: v}", "{value: v, value: 1}"),
            ("{value: v}", "v"),
            ("{value: v}", "{toJSON: v}"),
            ("stringify(values)", "stringify(values, transform)"),
            ("stringify(values))", "stringify(values), revive)"),
            ("function copy(input)", "function copy(input, JSON)"),
            ("function copy(input)", "function copy(input, __tavuRecord)"),
            ("return cloned", "return eval('values')"),
            ("return cloned", "return [cloned, JSON.stringify]"),
        ]:
            with self.subTest(new=new):
                self.assertIn(old, PROGRAM)
                self.assertIsNone(self.rewrite("node", PROGRAM.replace(old, new))[1])

    @unittest.skipUnless(shutil.which("node"), "Node required")
    def test_fast_branch_and_fallback(self):
        # Count calls only in the test harness, after the source has been rewritten.
        _, dst, _ = self.rewrite("node", PROGRAM)
        with dst.open("a") as out:
            out.write("""
let calls = 0
const parse = JSON.parse
JSON.parse = (...args) => { calls++; return parse(...args) }
copy([null, true, 0, 42, "ok"])
console.log(calls)
copy([-0])
copy([undefined])
copy([NaN])
copy([{a: 1}])
console.log(calls)
""")
        self.assertEqual(subprocess.check_output(["node", dst]), b"0\n4\n")
