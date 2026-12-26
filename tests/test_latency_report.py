import json
import unittest
from pathlib import Path

from scripts.check_latency import verify
from tavu_core.verify import validate_report

REPORTS = Path(__file__).resolve().parents[1] / "benchmarks"


class LatencyReportTests(unittest.TestCase):
    def test_archives(self):
        for name in ("latency", "products"):
            data = json.loads((REPORTS / f"{name}-namespace.json").read_text())
            result = verify(data)
            self.assertEqual(len(result["comparisons"]), 6)
            self.assertGreater(result["ok"], 0)

    def test_selection(self):
        data = json.loads((REPORTS / "products-selection.json").read_text())
        for runtime in ("node", "bun"):
            self.assertEqual(validate_report(data[runtime]), "release")

    def test_reject_inconsistent_reports(self):
        for issue in ("count", "order", "missing", "errors", "empty"):
            with self.subTest(issue=issue):
                data = json.loads((REPORTS / "latency-namespace.json").read_text())
                rows = data["trials"]["1"]["node"]
                if issue == "count":
                    data["summary"]["1"]["node"]["ok"] += 1
                elif issue == "order":
                    rows[0]["latency_us"]["p99"] = rows[0]["latency_us"]["max"] + 1
                elif issue == "missing":
                    rows.pop()
                elif issue == "errors":
                    rows[0]["errors"] = 1
                else:
                    rows[0]["ok"] = 0
                with self.assertRaises(ValueError):
                    verify(data)
