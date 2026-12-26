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
