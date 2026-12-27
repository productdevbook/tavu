import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from scripts.bench_tab_budget import feature_flags, shutdown_histograms
from scripts.summarize_tab_budget import summarize


class TabBudgetTests(unittest.TestCase):
    def test_feature_matrix(self):
        for enabled in (False, True):
            for release in (False, True):
                with self.subTest(enabled=enabled, release=release):
                    flags = feature_flags(enabled, release)
                    options = dict(flag.split("=", 1) for flag in flags)
                    self.assertEqual(len(options), len(flags))
                    off = set(options.get("--disable-features", "").split(",")) - {""}
                    self.assertEqual(
                        options.get("--enable-features"), "TavuTabBudget" if enabled else None
                    )
                    self.assertEqual("TavuTabBudget" in off, not enabled)
                    self.assertEqual("TransientKeepAlivePolicy" in off, release)

    def test_histograms_exclude_partial_matches(self):
        browser = Mock()
        name = "BrowserRenderProcessHost.FastShutdownIfPossible.DelayReason"
        bucket = dict(low=7, high=8, count=60)
        browser.call.return_value = {
            "histograms": [
                {"name": name, "buckets": [bucket]},
                {"name": name + ".Other", "buckets": [dict(low=0, high=1, count=1)]},
            ]
        }
        measurements = shutdown_histograms(browser)
        self.assertEqual(measurements[name], [bucket])
        self.assertEqual(measurements["Discarding.AttemptFastKillForDiscardResult"], [])

    def test_summarize_archives(self):
        path = Path(__file__).resolve().parents[1] / "benchmarks/macos"
        budget = summarize(path / "tab-budget")
        self.assertAlmostEqual(budget["memory_reduction_percent"], 0.049, places=3)
        self.assertEqual(budget["means"]["enable"]["reloaded"], 12)
        explicit = summarize(path / "renderer-release")
        self.assertAlmostEqual(explicit["memory_reduction_percent"], 29.538, places=3)
        self.assertEqual(explicit["means"]["release"]["renderers"], 7)
        self.assertGreater(
            explicit["means"]["release"]["return_ms"], explicit["means"]["default"]["return_ms"]
        )

    def test_incomplete_trial_set(self):
        with TemporaryDirectory() as work, self.assertRaisesRegex(ValueError, "four"):
            summarize(Path(work))
