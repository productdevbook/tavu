import json
import statistics
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from scripts.bench_tab_budget import build_identity, feature_flags, shutdown_histograms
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
        released = summarize(path / "tab-budget-release")
        self.assertAlmostEqual(released["memory_reduction_percent"], 32.163, places=3)
        self.assertEqual(released["means"]["enable"]["reloaded"], 6)
        self.assertEqual(released["means"]["disable"]["reloaded"], 0)
        self.assertIsNone(released["means"]["disable"]["discarded_return_ms"])
        self.assertAlmostEqual(
            released["means"]["enable"]["discarded_return_ms"], 92.104, places=3
        )
        self.assertAlmostEqual(
            released["means"]["enable"]["retained_return_ms"], 105.749, places=3
        )
        self.assertAlmostEqual(
            released["means"]["enable"]["discard_return_delta_ms"], -13.645, places=3
        )
        self.assertGreater(
            released["means"]["enable"]["idle_cpu_seconds"],
            released["means"]["disable"]["idle_cpu_seconds"],
        )
        explicit = summarize(path / "renderer-release")
        self.assertAlmostEqual(explicit["memory_reduction_percent"], 29.538, places=3)
        self.assertEqual(explicit["means"]["release"]["renderers"], 7)
        self.assertGreater(
            explicit["means"]["release"]["return_ms"], explicit["means"]["default"]["return_ms"]
        )

    def test_return_records_must_be_consistent(self):
        source = Path(__file__).resolve().parents[1] / "benchmarks/macos/tab-budget-release"
        for kind, message in (
            ("total", "totals"),
            ("duration", "duration"),
            ("state", "state"),
        ):
            with self.subTest(kind=kind), TemporaryDirectory() as work:
                target = Path(work)
                for path in source.glob("[0-3]-*.json"):
                    (target / path.name).write_text(path.read_text())
                changed = next(target.glob("0-*.json"))
                row = json.loads(changed.read_text())
                if kind == "total":
                    row["discarded"] += 1
                elif kind == "duration":
                    row["returns"][0]["seconds"] = float("nan")
                else:
                    row["returns"][0]["discarded"] = 1
                changed.write_text(json.dumps(row))
                with self.assertRaisesRegex(ValueError, message):
                    summarize(target)

    def test_memory_metric_must_be_supported(self):
        source = Path(__file__).resolve().parents[1] / "benchmarks/macos/tab-budget-release"
        with TemporaryDirectory() as temporary:
            target = Path(temporary)
            for path in source.glob("*.json"):
                changed = target / path.name
                row = json.loads(path.read_text())
                row["memory"] = "cpu_seconds"
                final = [
                    sample["cpu_seconds"]
                    for sample in row["samples"]
                    if sample["elapsed"] >= 675
                ]
                row["final_median_kib"] = statistics.median(final)
                changed.write_text(json.dumps(row))
            with self.assertRaisesRegex(ValueError, "memory metric"):
                summarize(target)

    def test_final_memory_window_must_cover_twenty_seconds(self):
        source = Path(__file__).resolve().parents[1] / "benchmarks/macos/tab-budget-release"
        with TemporaryDirectory() as work:
            target = Path(work)
            for path in source.glob("[0-3]-*.json"):
                (target / path.name).write_text(path.read_text())
            changed = next(target.glob("0-*.json"))
            row = json.loads(changed.read_text())
            metric = row["memory"]
            row["samples"] = [sample for sample in row["samples"] if sample["elapsed"] >= 695]
            final = [sample[metric] for sample in row["samples"] if sample["elapsed"] >= 675]
            row["final_median_kib"] = statistics.median(final)
            changed.write_text(json.dumps(row))
            with self.assertRaisesRegex(ValueError, "window"):
                summarize(target)

    def test_automatic_sample_timeline_must_increase(self):
        source = Path(__file__).resolve().parents[1] / "benchmarks/macos/tab-budget-release"
        for kind in ("equal", "backward", "infinite", "boolean"):
            with self.subTest(kind=kind), TemporaryDirectory() as work:
                target = Path(work)
                for path in source.glob("[0-3]-*.json"):
                    (target / path.name).write_text(path.read_text())
                changed = next(target.glob("0-*.json"))
                row = json.loads(changed.read_text())
                first = row["samples"][0]["elapsed"]
                row["samples"][1]["elapsed"] = {
                    "equal": first,
                    "backward": first - 1,
                    "infinite": float("inf"),
                    "boolean": True,
                }[kind]
                changed.write_text(json.dumps(row))
                with self.assertRaisesRegex(ValueError, "timeline"):
                    summarize(target)

    def test_process_counts_must_be_consistent(self):
        source = Path(__file__).resolve().parents[1] / "benchmarks/macos/renderer-release"
        for kind in ("process-boolean", "process-negative", "renderer-over", "renderer-negative"):
            with self.subTest(kind=kind), TemporaryDirectory() as work:
                target = Path(work)
                for path in source.glob("[0-3]-*.json"):
                    (target / path.name).write_text(path.read_text())
                changed = next(target.glob("0-*.json"))
                row = json.loads(changed.read_text())
                last = row["samples"][-1]
                if kind == "process-boolean":
                    last["processes"] = True
                elif kind == "process-negative":
                    last["processes"] = -1
                elif kind == "renderer-over":
                    last["renderers"] = last["processes"] + 1
                else:
                    last["renderers"] = -1
                changed.write_text(json.dumps(row))
                with self.assertRaisesRegex(ValueError, "process count"):
                    summarize(target)

    def test_cpu_counter_must_be_finite_and_monotonic(self):
        source = Path(__file__).resolve().parents[1] / "benchmarks/macos/tab-budget-release"
        for kind in ("backward", "infinite", "boolean"):
            with self.subTest(kind=kind), TemporaryDirectory() as work:
                target = Path(work)
                for path in source.glob("[0-3]-*.json"):
                    (target / path.name).write_text(path.read_text())
                changed = next(target.glob("0-*.json"))
                row = json.loads(changed.read_text())
                first = row["samples"][0]["cpu_seconds"]
                row["samples"][-1]["cpu_seconds"] = {
                    "backward": first - 1,
                    "infinite": float("inf"),
                    "boolean": True,
                }[kind]
                changed.write_text(json.dumps(row))
                with self.assertRaisesRegex(ValueError, "CPU"):
                    summarize(target)

    def test_memory_samples_must_be_positive_and_finite(self):
        source = Path(__file__).resolve().parents[1] / "benchmarks/macos/tab-budget-release"
        for value in (-1, float("inf")):
            with self.subTest(value=value), TemporaryDirectory() as work:
                target = Path(work)
                for path in source.glob("[0-3]-*.json"):
                    (target / path.name).write_text(path.read_text())
                changed = next(target.glob("0-*.json"))
                row = json.loads(changed.read_text())
                metric = row["memory"]
                for sample in row["samples"]:
                    if sample["elapsed"] >= 675:
                        sample[metric] = value
                row["final_median_kib"] = value
                changed.write_text(json.dumps(row))
                with self.assertRaisesRegex(ValueError, "Invalid memory"):
                    summarize(target)

    def test_explicit_trials_must_discard_and_reload_every_tab(self):
        source = Path(__file__).resolve().parents[1] / "benchmarks/macos/renderer-release"
        for field in ("discarded", "reloaded"):
            with self.subTest(field=field), TemporaryDirectory() as work:
                target = Path(work)
                for path in source.glob("[0-3]-*.json"):
                    (target / path.name).write_text(path.read_text())
                changed = next(target.glob("0-*.json"))
                row = json.loads(changed.read_text())
                row["returns"][0][field] = False
                changed.write_text(json.dumps(row))
                with self.assertRaisesRegex(ValueError, "Explicit discard"):
                    summarize(target)

    def test_binary_identity_must_match_when_present(self):
        source = Path(__file__).resolve().parents[1] / "benchmarks/macos/renderer-release"
        with TemporaryDirectory() as work:
            target = Path(work)
            for path in source.glob("[0-3]-*.json"):
                row = json.loads(path.read_text())
                row["binary_sha256"] = "a" * 64
                (target / path.name).write_text(json.dumps(row))
            self.assertEqual(summarize(target)["binary_sha256"], "a" * 64)
            changed = next(target.glob("3-*.json"))
            row = json.loads(changed.read_text())
            row["binary_sha256"] = "b" * 64
            changed.write_text(json.dumps(row))
            with self.assertRaisesRegex(ValueError, "differs"):
                summarize(target)

    def test_binary_identity_rejects_mixed_or_invalid_records(self):
        source = Path(__file__).resolve().parents[1] / "benchmarks/macos/renderer-release"
        with TemporaryDirectory() as work:
            target = Path(work)
            for path in source.glob("[0-3]-*.json"):
                row = json.loads(path.read_text())
                row["binary_sha256"] = "a" * 64
                (target / path.name).write_text(json.dumps(row))
            first = next(target.glob("0-*.json"))
            row = json.loads(first.read_text())
            row.pop("binary_sha256")
            first.write_text(json.dumps(row))
            with self.assertRaisesRegex(ValueError, "Every trial"):
                summarize(target)

    def test_incomplete_trial_set(self):
        with TemporaryDirectory() as work, self.assertRaisesRegex(ValueError, "four"):
            summarize(Path(work))

    def test_mac_engine_can_change_without_changing_launcher(self):
        with TemporaryDirectory() as work:
            contents = Path(work) / "Chromium.app/Contents"
            launcher = contents / "MacOS/Chromium"
            engine = (
                contents
                / "Frameworks/Chromium Framework.framework/Versions/Current/Chromium Framework"
            )
            launcher.parent.mkdir(parents=True)
            launcher.write_bytes(b"shim")
            with self.assertRaisesRegex(ValueError, "framework"):
                build_identity(launcher)
            engine.parent.mkdir(parents=True)
            engine.write_bytes(b"first build")
            first = build_identity(launcher)
            engine.write_bytes(b"second build")
            second = build_identity(launcher)
            self.assertEqual(first["binary_sha256"], second["binary_sha256"])
            self.assertNotEqual(first["framework_sha256"], second["framework_sha256"])
            target = Path(work)
            source = Path(__file__).resolve().parents[1] / "benchmarks/macos/renderer-release"
            for path in source.glob("[0-3]-*.json"):
                row = json.loads(path.read_text())
                row.update(first if path.name.startswith("0-") else second)
                (target / path.name).write_text(json.dumps(row))
            with self.assertRaisesRegex(ValueError, "framework SHA-256 differs"):
                summarize(target)
