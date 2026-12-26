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
        self.assertIn("5/9, gereken en az 6", output)
        self.assertNotIn("<img>", output)
        self.assertIn("&lt;img&gt;", output)
        self.assertIn("Özgün sürüm korundu", output)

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
        self.assertNotIn("Makine komutu", html)
