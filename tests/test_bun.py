import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from tavu_core.analyze import analyze_one
from tavu_core.optimize import build_variants, runtime, runtime_variants
from tavu_core.source import source_copy

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "example/rows.cjs"


class BunTests(unittest.TestCase):
    def test_flags_are_runtime_specific(self):
        self.assertEqual(runtime(Path("bun")), "bun")
        for kind, args in [("bun", []), ("bun", ["--smol"]), ("node", [])]:
            candidates = list(runtime_variants(kind, [kind, *args, "app.cjs"]))
            self.assertEqual(candidates[0].name, "release")
            self.assertEqual(
                sum(v.name == "bun-smol" for v in candidates), int(kind == "bun" and not args)
            )
            if kind == "bun":
                self.assertFalse(any(v.name.startswith("v8-") for v in candidates))

    @unittest.skipUnless(shutil.which("bun"), "Bun required")
    def test_bun_only_analysis(self):
        with patch.dict("os.environ", {"PATH": str(Path(shutil.which("bun")).parent)}):
            result = analyze_one(SCRIPT)
            self.assertEqual(result["source"]["rules"], ["array-spread-to-push"])

    @unittest.skipUnless(shutil.which("bun"), "Bun required")
    def test_bun_run_and_combination(self):
        for prefix, combine in [([], False), (["run"], True)]:
            with tempfile.TemporaryDirectory() as work:
                args = SimpleNamespace(no_source=False, no_combine=not combine)
                command = ["bun", *prefix, str(SCRIPT), "128"]
                expected = subprocess.check_output(command)
                variants = build_variants(args, command, "bun", Path(work), {}, {}, [])
                sources = [v for v in variants if v.artifact]
                self.assertEqual(len(sources), 1 + int(combine))
                for v in sources:
                    self.assertEqual(subprocess.check_output(v.argv), expected)
                    self.assertEqual(v.argv[-1], "128")
                    self.assertEqual("run" in v.argv, bool(prefix))
                    self.assertEqual("--smol" in v.argv, v.name == "source+bun-smol")

    def test_no_guessing_after_unknown_flags(self):
        with tempfile.TemporaryDirectory() as work:
            for args in [["run"], ["run", "--watch", str(SCRIPT)], ["--eval", "1"]]:
                self.assertIsNone(source_copy("bun", "bun", args, Path(work))[0])

    @unittest.skipUnless(shutil.which("bun"), "Bun required")
    def test_profile(self):
        report = json.loads(
            subprocess.check_output([ROOT / "tavu", "profile", "--", "bun", SCRIPT, "6000"])
        )
        self.assertEqual(report["runtime"], "bun")
        self.assertTrue(report["hotspots"])
        self.assertEqual(report["source"]["rules"], ["array-spread-to-push"])


class CopySumTests(unittest.TestCase):
    def test_equivalent_on_both_runtimes(self):
        for kind in ("node", "bun"):
            if not shutil.which(kind):
                continue
            for update in ("[...values, (i * 13) % 97]", "values.concat([(i * 13) % 97])"):
                with self.subTest(kind=kind, update=update), tempfile.TemporaryDirectory() as work:
                    folder = Path(work)
                    original = folder / "input.cjs"
                    code = (ROOT / "example/copy-sum.cjs").read_text()
                    original.write_text(code.replace("[...values, (i * 13) % 97]", update))
                    output, details = source_copy(kind, kind, [str(original)], folder)
                    self.assertEqual(details["rules"], ["copy-sum"])
                    self.assertNotIn(".reduce", output.read_text())
                    for n in ("0", "1", "17", "412"):
                        self.assertEqual(
                            subprocess.check_output([kind, original, n]),
                            subprocess.check_output([kind, output, n]),
                        )

    @unittest.skipUnless(shutil.which("node"), "Node.js required")
    def test_skip_unsafe_fusion(self):
        code = (ROOT / "example/copy-sum.cjs").read_text()
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            original = folder / "input.cjs"
            for before, after in [
                ("let values", "const values"),
                ("a + b", "a - b"),
                ("i * 13", "f(i)"),
                ("i * 13", "values.length"),
                ("...values", "...other"),
                ("b, 0", "b, 1"),
                ("i * 13", "i++"),
                ("...values, (i * 13) % 97", "...values, i, i"),
            ]:
                with self.subTest(after=after):
                    original.write_text(code.replace(before, after))
                    self.assertIsNone(source_copy("node", "node", [str(original)], folder)[0])


class NodeMemoryTests(unittest.TestCase):
    def test_existing_v8_flag(self):
        for flag in ("--no-optimize-for-size", "--optimize_for_size", "--nooptimize_for_size"):
            with patch.dict("os.environ", {"NODE_OPTIONS": ""}):
                self.assertNotIn(
                    "v8-small",
                    [v.name for v in runtime_variants("node", ["node", flag, "app.cjs"])],
                )

            with patch.dict("os.environ", {"NODE_OPTIONS": flag}):
                self.assertNotIn(
                    "v8-small", [v.name for v in runtime_variants("node", ["node", "app.cjs"])]
                )

    @unittest.skipUnless(shutil.which("node"), "Node required")
    @patch.dict("os.environ", {"NODE_OPTIONS": ""})
    def test_products_combination(self):
        for script, combine, expected in [
            ("products", True, True),
            ("products", False, False),
            ("rows", True, False),
        ]:
            with tempfile.TemporaryDirectory() as work:
                args = SimpleNamespace(no_source=False, no_combine=not combine)
                command = ["node", str(ROOT / f"example/{script}.cjs"), "128"]
                variants = build_variants(args, command, "node", Path(work), {}, {}, [])
                combined = [v for v in variants if v.name == "source+v8-small"]
                self.assertEqual(len(combined), int(expected))
                if expected:
                    self.assertEqual(
                        combined[0].argv,
                        ["node", "--optimize-for-size", combined[0].artifact, "128"],
                    )

    def test_control_failure_keeps_stride(self):
        args = SimpleNamespace(no_source=False, no_combine=True)
        info = {"strategy": "stride", "rules": ["static-table-json"]}
        rejected = {}
        with patch(
            "tavu_core.optimize.source_copy",
            return_value=(Path("optimized.cjs"), dict(info, control_error="no control")),
        ):
            variants = build_variants(
                args, ["node", "products.cjs"], "node", Path("."), rejected, {}, []
            )
        self.assertEqual(rejected, {"source+full-table": "no control"})
        self.assertEqual([v.name for v in variants if v.artifact], ["source"])
