import json
import tempfile
import unittest
from pathlib import Path

from tavu_core.report import page, write_report

ROOT = Path(__file__).resolve().parents[1]


class ReportTests(unittest.TestCase):
    def test_paired_rule(self):
        data = json.loads((ROOT / "benchmarks/chromium/series/24-24.json").read_text())
        output = page([("<img>", data)])
        self.assertIn("5/9, at least 6 required", output)
        self.assertNotIn("<img>", output)
        self.assertIn("&lt;img&gt;", output)
        self.assertIn("Kept the original", output)

    def test_invalid_input_never_overwrites(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "report.html"
            with self.assertRaises(ValueError):
                write_report(path, [("x", {})])
            self.assertFalse(path.exists())
            path.write_text("original")
            with self.assertRaises(FileExistsError):
                write_report(path, [])
            self.assertEqual(path.read_text(), "original")

    def test_profile_and_script(self):
        data = json.loads((ROOT / "benchmarks/rows-python-profile.json").read_text())
        data["hotspots"][0]["function"] = "<script>"
        only_script = {
            "files": [
                {
                    "name": "test.cjs",
                    "format": "node",
                    "source": {"lines": [10], "rules": ["array-concat-to-push"]},
                }
            ],
            "files_with_possible_loop_calls": {},
        }
        html = page([("profile", data), ("script", only_script)])
        self.assertIn("&lt;script&gt;", html)
        self.assertNotIn("<script>", html)
        self.assertIn("test.cjs", html)
        self.assertNotIn("Machine instructions", html)

    def test_portable_and_elf(self):
        data = {
            "files_with_possible_loop_calls": {},
            "files": [
                {
                    "name": "demo",
                    "format": "ELF",
                    "arch": "x86_64",
                    "static_counts": {"instructions": 42},
                    "short_backward_edges_with_calls": {},
                },
                {
                    "name": "<sample>",
                    "format": "Mach-O",
                    "images": [
                        {
                            "arch": "<arm>",
                            "code_section_bytes": 1024,
                            "symbol_records": 0,
                            "function_starts_records": None,
                        }
                    ],
                },
                {
                    "name": "demo.exe",
                    "format": "PE32+",
                    "images": [
                        {
                            "arch": "x86_64",
                            "code_section_bytes": 2048,
                            "coff_symbol_records": 3,
                            "exception_directory_records": 12,
                        }
                    ],
                },
            ],
        }
        html = page([("analysis", data)])
        self.assertIn("Machine instructions", html)
        self.assertIn("&lt;sample&gt;", html)
        self.assertIn("&lt;arm&gt;", html)
        self.assertIn("<td>1,024</td><td>0</td><td>-</td><td>-</td>", html)
        self.assertIn("<td>2,048</td><td>3</td><td>-</td><td>12</td>", html)

    def test_section_sizes_are_escaped_and_sorted_without_changing_input(self):
        sections = [
            {"name": "<stub>", "file_bytes": 4},
            {"name": "__text", "file_bytes": 1200},
        ]
        image = {"arch": "aarch64", "code_section_bytes": 1204, "code_sections": sections}
        data = {
            "files_with_possible_loop_calls": {},
            "files": [
                {"name": "demo", "format": "Mach-O", "images": [image]},
            ],
        }
        html = page([("analysis", data)])
        self.assertIn("<details><summary>1,204</summary>", html)
        self.assertNotIn("<stub>", html)
        self.assertLess(html.index("__text"), html.index("&lt;stub&gt;"))
        self.assertEqual(sections[0]["name"], "<stub>")
        image["code_sections"] = []
        self.assertNotIn("<details>", page([("analysis", data)]))

    def test_size_comparison(self):
        def sample(size, arches):
            return {
                "files_with_possible_loop_calls": {},
                "files": [
                    {
                        "name": "<demo>",
                        "format": "Mach-O",
                        "bytes": size,
                        "images": [{"arch": arch, "code_section_bytes": n} for arch, n in arches],
                    }
                ],
            }

        old = sample(4000, [("x86_64", 100), ("arm", 500)])
        new = sample(3000, [("arm", 512), ("other", 0)])
        inputs = [("<old>", old), ("new", new)]
        self.assertNotIn("Size differences", page(inputs))
        html = page(inputs, compare_sizes=True)
        self.assertIn("&lt;old&gt;", html)
        self.assertNotIn("<demo>", html)
        self.assertIn("<td>File</td><td>4,000</td><td>3,000</td><td>-1,000</td>", html)
        self.assertIn("<td>Code · arm</td><td>500</td><td>512</td><td>+12</td>", html)
        self.assertIn("<td>100</td><td>-</td><td>Removed</td>", html)
        self.assertIn("<td>-</td><td>0</td><td>Added</td>", html)

    def test_size_comparison_rejects_partial_or_ambiguous_reports(self):
        entry = {"name": "demo", "format": "ELF", "bytes": 10}
        with tempfile.TemporaryDirectory() as work:
            output = Path(work) / "out.html"
            for bad in [
                {"files": [entry, entry]},
                {"files": [entry], "errors": [{}]},
                {"files": [dict(entry, bytes=-1)]},
                {"files": []},
                {},
            ]:
                with self.assertRaises(ValueError):
                    write_report(output, [("a", bad), ("b", bad)], compare_sizes=True)
                self.assertFalse(output.exists())
            with self.assertRaisesRegex(ValueError, "size-diff"):
                write_report(output, [("a", {})], compare_sizes=True)

    def test_size_diff_preserves_legacy_elf_reports(self):
        entry = dict(
            name="runner",
            format="ELF",
            arch="x86_64",
            bytes=4096,
            static_counts={"instructions": 100},
            short_backward_edges_with_calls={},
        )

        def render(a, b):
            return page(
                [
                    (title, dict(files=[item], files_with_possible_loop_calls={}))
                    for title, item in [("old", a), ("new", b)]
                ],
                compare_sizes=True,
            )

        new = dict(entry, text_bytes=256)
        html = render(dict(entry, text_bytes=300), new)
        self.assertIn("<td>.text · x86_64</td><td>300</td><td>256</td><td>-44</td>", html)
        self.assertIn("<td>File</td><td>4,096</td><td>4,096</td><td>0</td>", html)
        for legacy in [render(entry, new), render(new, entry)]:
            self.assertNotIn(".text · x86_64", legacy)
            self.assertNotIn("Removed", legacy)
            self.assertNotIn("Added", legacy)
