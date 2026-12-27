import json
import unittest
from pathlib import Path

from scripts.check_latency import verify
from tavu_core.report import decision, missed_gain
from tavu_core.verify import validate_report

REPORTS = Path(__file__).resolve().parents[1] / "benchmarks"


class LatencyReportTests(unittest.TestCase):
    def test_archives(self):
        for name in ("latency", "products", "products-low"):
            data = json.loads((REPORTS / f"{name}-namespace.json").read_text())
            result = verify(data)
            self.assertEqual(len(result["comparisons"]), 6)
            self.assertGreater(result["ok"], 0)

    def test_stride_archives(self):
        for suffix, baseline in [("namespace", "original"), ("paired", "full-table")]:
            data = json.loads((REPORTS / f"products-stride-{suffix}.json").read_text())
            self.assertEqual(verify(data)["baseline"], baseline)
        reports = json.loads((REPORTS / "products-stride-selection.json").read_text())
        for runtime in ("node", "bun"):
            report = reports[runtime]
            self.assertEqual(validate_report(report), "release")
            self.assertEqual(report["analysis"]["source"]["strategy"], "stride")
            self.assertIn("source+full-table", report["comparison"])

    def test_matrix_archives(self):
        for runtime in ("node", "bun"):
            data = json.loads((REPORTS / f"products-matrix-{runtime}.json").read_text())
            result = verify(data)
            self.assertEqual(result["baseline"], "factorial")
            self.assertEqual(len(result["comparisons"]), 15)
            self.assertEqual({row["runtime"] for row in result["comparisons"]}, {runtime})
            self.assertEqual(
                result["ok"],
                sum(
                    trial["ok"]
                    for group in data["trials"].values()
                    for rows in group.values()
                    for trial in rows
                ),
            )

    def test_selection(self):
        data = json.loads((REPORTS / "products-selection.json").read_text())
        for runtime in ("node", "bun"):
            self.assertEqual(validate_report(data[runtime]), "release")

    def test_threshold_explanation(self):
        data = json.loads((REPORTS / "products-low-selection.json").read_text())
        for runtime in ("node", "bun"):
            self.assertEqual(validate_report(data[runtime]), "release")
        self.assertIn("bellek kazancı %2,996", decision(data["node"], 0, "tree_pss_kib"))
        self.assertIn("%3 altında", missed_gain("süre", 0.97000001))
        self.assertIn("arttı", missed_gain("bellek", 1.01))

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


class LatencyMeasurementTests(unittest.TestCase):
    def generate(self, options):
        import tempfile
        from unittest.mock import patch

        from scripts import bench_latency

        def measure(command, route, args):
            self.assertEqual(route, "products")
            self.assertTrue(args.latency)
            row = dict(
                seconds=5,
                ok=200,
                errors=0,
                pss_peak_kib=1024,
                rss_peak_kib=2048,
                cpu_seconds=1 if len(command) == 3 else 2,
                latency_us=dict(p50=1, p95=2, p99=3, max=4),
            )

            if args.factorial:
                saved = 100 if len(command) == 3 else 0
                row.update(
                    pss_peak_kib=1024 - saved,
                    pss_breakdown_kib={"Pss_Anon": 900 - saved, "Pss_File": 123, "Pss_Shmem": 0},
                )
            return row

        with (
            tempfile.TemporaryDirectory() as work,
            patch("sys.argv", ["bench", work, *options]),
            patch.object(bench_latency.subprocess, "check_output", return_value="test"),
            patch.object(bench_latency, "measure", side_effect=measure) as run,
            patch("builtins.print"),
        ):
            bench_latency.main()
            self.assertEqual(run.call_count, 48)
            return json.loads((Path(work) / "latency.json").read_text())

    def test_plans(self):
        for options in [[], ["--source", "copy.cjs"], ["--source", "copy.cjs", "--low-memory"]]:
            result = verify(self.generate(options))
            self.assertEqual(result["ok"], 9600)
            for row in result["comparisons"]:
                self.assertEqual(row["cpu_change_pct"], 0 if len(options) == 2 else -50)

    def test_stride_compares_identical_runtime_flags(self):
        data = self.generate(["--source", "optimized.cjs", "--low-memory", "--stride"])
        result = verify(data)
        self.assertEqual(result["baseline"], "full-table")
        self.assertTrue(all(c["cpu_change_pct"] == 0 for c in result["comparisons"]))
        data["commands"]["bun"].pop(1)
        with self.assertRaises(ValueError):
            verify(data)

    def test_corrupt_command_or_cpu(self):
        from copy import deepcopy

        data = self.generate(["--source", "optimized.cjs", "--low-memory"])
        for change in [
            lambda d: d.pop("commands"),
            lambda d: d["commands"]["node"].insert(1, "--optimize-for-size"),
            lambda d: d["commands"]["bun+source --smol"].pop(1),
            lambda d: d["trials"]["16"]["node"][0].pop("cpu_seconds"),
            lambda d: d["trials"]["1"]["bun"][0].update(cpu_seconds=float("inf")),
            lambda d: d["summary"]["64"]["node"].update(cpu_us_per_request=5),
        ]:
            bad = deepcopy(data)
            change(bad)
            with self.assertRaises(ValueError):
                verify(bad)

    def test_matrix_has_five_comparisons_per_load(self):
        for runtime, flag in [("node", "--optimize-for-size"), ("bun", "--smol")]:
            data = self.generate(["--source", "copy.cjs", "--factorial", runtime])
            result = verify(data)
            self.assertEqual(result["baseline"], "factorial")
            self.assertEqual(result["ok"], 9600)
            self.assertEqual(len(result["comparisons"]), 15)
            for row in result["comparisons"]:
                self.assertEqual(row["runtime"], runtime)
                adds_flag = flag in row["variant"] and flag not in row["reference"]
                self.assertEqual(row["cpu_change_pct"], -50 if adds_flag else 0)
                self.assertEqual(row["lower_pss_trials"], 4 if adds_flag else 0)
                self.assertEqual(
                    row["median_paired_delta_kib"]["Pss_Anon"], -100 if adds_flag else 0
                )
                self.assertEqual(row["median_paired_delta_kib"]["Pss_File"], 0)

    def test_matrix_rejects_mismatched_labels_or_memory(self):
        from copy import deepcopy

        data = self.generate(["--source", "copy.cjs", "--factorial", "bun"])
        for change in [
            lambda d: d.update(factorial="node"),
            lambda d: d["commands"]["bun --smol"].pop(1),
            lambda d: d["commands"]["bun+source --smol"].__setitem__(-1, "other.cjs"),
            lambda d: d["commands"].update(extra=["bun"]),
            lambda d: d["trials"]["64"]["bun"][0].pop("pss_breakdown_kib"),
            lambda d: d["trials"]["1"]["bun"][1]["pss_breakdown_kib"].update(Pss_File=120),
            lambda d: d["trials"]["16"]["bun"][2]["pss_breakdown_kib"].update(Pss_Shmem=-1),
            lambda d: d["trials"]["16"]["bun"][3]["pss_breakdown_kib"].update(Pss_Shmem=False),
        ]:
            bad = deepcopy(data)
            change(bad)
            with self.assertRaises(ValueError):
                verify(bad)
