import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import bench_api


class ApiBenchmarkTests(unittest.TestCase):
    def test_control_uses_only_source_and_preserves_main_measurement(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            (out / "results.json").write_text("unchanged")
            for runtime in ("node", "bun"):
                bundle = out / f"batch-{runtime}"
                bundle.mkdir()
                (bundle / "report.json").write_text(
                    json.dumps(
                        dict(
                            tavu="test",
                            recommended="source+bun-smol",
                            runtime_flags=["--smol"],
                            settings={"MALLOC_ARENA_MAX": 2},
                        )
                    )
                )
            row = dict(ok=20, errors=0, seconds=5, pss_peak_kib=1024, rss_peak_kib=2048)
            with (
                patch("sys.argv", ["bench", tmp, "--source-only"]),
                patch.object(bench_api.subprocess, "check_output", return_value="test"),
                patch.object(bench_api.subprocess, "run"),
                patch.object(bench_api, "measure", return_value=row) as run,
                patch("builtins.print"),
            ):
                bench_api.main()
            self.assertEqual((out / "results.json").read_text(), "unchanged")
            self.assertEqual(run.call_count, 16)
            for call in run.call_args_list:
                command, route, _ = call.args
                self.assertEqual(route, "batch")
                runtime, script = command
                self.assertIn(
                    script, ["example/server.cjs", out / f"batch-{runtime}" / "optimized.cjs"]
                )
            data = json.loads((out / "source.json").read_text())
            self.assertEqual(data["bun+source"]["summary"]["ok"], 80)
            self.assertEqual(data["node"]["summary"]["rps"], 4)

    def test_latency_summary_distinguishes_trial_medians_from_maximum(self):
        base = dict(ok=20, errors=0, seconds=5, pss_peak_kib=1024, rss_peak_kib=2048)
        self.assertNotIn("median_trial_latency_us", bench_api.summarize([base]))
        rows = [
            dict(base, latency_us=dict(p50=1, p95=n, p99=n + 1, max=n + 5))
            for n in (10, 30, 50, 1000)
        ]
        result = bench_api.summarize(rows)
        self.assertEqual(result["median_trial_latency_us"]["p95"], 40)
        self.assertEqual(result["max_latency_us"], 1005)

    def test_cpu_uses_total_requests_and_process_ticks(self):
        with tempfile.TemporaryDirectory() as folder:
            proc = Path(folder)
            (proc / "stat").write_text("123 (a ) b) S 1 2 3 4 5 6 7 8 9 10 101 22 33 44")
            self.assertEqual(bench_api.cpu_ticks(proc), 123)
        row = dict(seconds=5, errors=0, pss_peak_kib=200, rss_peak_kib=400)
        rows = [dict(row, ok=10, cpu_seconds=1), dict(row, ok=90, cpu_seconds=2)]
        self.assertEqual(bench_api.summarize(rows)["cpu_us_per_request"], 30000)

    def test_pss_components_from_same_snapshot(self):
        with tempfile.TemporaryDirectory() as folder:
            proc = Path(folder)
            (proc / "smaps_rollup").write_text(
                "0123-4567 ---p [rollup]\nRss: 234 kB\nPss: 200 kB\nPss_Dirty: 3 kB\n"
                "Pss_Anon: 128 kB\nPss_File: 70 kB\nPss_Shmem: 1 kB\n"
            )
            self.assertEqual(
                bench_api.memory_sample(proc),
                {"Pss": 200, "Pss_Anon": 128, "Pss_File": 70, "Pss_Shmem": 1},
            )
