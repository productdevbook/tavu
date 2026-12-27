import copy
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from tavu_core.measure import medians_of
from tavu_core.optimize import joint_choice
from tavu_core.report import sustained_section
from tavu_core.sustain import (
    confirm,
    evaluate,
    normalized,
    shortlist,
    try_candidates,
    validate_attempts,
)
from tavu_core.verify import validate_report


def row(ok=100, pss=100, cpu=1):
    return dict(
        ok=ok, errors=0, seconds=2.01, observed_seconds=2.02, cpu_seconds=cpu, tree_pss_kib=pss
    )


def case(candidate):
    return dict(release=[row() for _ in range(3)], source=[candidate.copy() for _ in range(3)])


class SustainTests(unittest.TestCase):
    def test_require_lower_memory_speed_and_cpu_per_request(self):
        for candidate, expected in [
            (row(200, 70, 1.5), "source"),
            (row(200, 101), "release"),
            (row(101, 60), "release"),
            (row(200, 70, 2.1), "release"),
        ]:
            with self.subTest(candidate=candidate):
                result = evaluate("source", [case(candidate)], 3, 2)
                self.assertEqual(result["recommended"], expected)
                self.assertIn("CPU", sustained_section(result, 3))

    def test_all_cases_and_paired_wins(self):
        good = case(row(200, 80))
        other = case(row(200, 80))
        other["source"][0]["tree_pss_kib"] = 101
        other["source"][1]["ok"] = 90
        self.assertEqual(evaluate("source", [good, other], 3, 2)["recommended"], "release")

    def test_bad_client_report(self):
        for key, value in [
            ("seconds", float("nan")),
            ("seconds", 3),
            ("observed_seconds", 1),
            ("ok", True),
            ("errors", 1),
            ("errors", False),
            ("ok", 0),
            ("cpu_seconds", 0),
        ]:
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                normalized(dict(row(), **{key: value}), 2)

    @patch("tavu_core.sustain.measure_service")
    def test_client_failure_keeps_original(self, measure):
        measure.side_effect = [row(), ValueError("<bad>")]
        result = confirm(SimpleNamespace(runs=3, sustain_seconds=2), Path("."), "source", [[]])
        self.assertEqual(result["recommended"], "release")
        self.assertEqual(result["failed"], "source")
        self.assertIn("&lt;bad&gt;", sustained_section(result, 3))

    def test_offline_verification(self):
        samples = [case(row(200, 80))]
        for name, rows in samples[0].items():
            for record in rows:
                if name == "source":
                    record["seconds"] = 1.0
        medians = [medians_of(samples[0])]
        first, evidence = joint_choice(samples, medians, "tree_pss_kib")
        self.assertEqual(first, "source")
        report = dict(
            runs=3,
            samples=samples,
            medians=medians,
            comparison=evidence,
            runtime="bun",
            workload="service",
            memory="tree_pss_kib",
            stdout_sha256=["abc"],
            verification=dict(extra_cases=0, stdout_sha256=[]),
            recommended="release",
            sustained=evaluate("source", [case(row(200, 110))], 3, 2),
        )
        self.assertEqual(validate_report(report), "release")
        bad = copy.deepcopy(report)
        bad["sustained"]["medians"][0]["source"]["tree_pss_kib"] = 10
        with self.assertRaises(ValueError):
            validate_report(bad)
        report["recommended"] = "source"
        with self.assertRaises(ValueError):
            validate_report(report)

    def test_sustained_retry_order(self):
        fixed = case(row(120, 60))
        fixed["second"] = [dict(row(110, 80), seconds=1.5) for _ in range(3)]
        fixed["reject"] = [dict(row(210, 120), seconds=0.01) for _ in range(3)]
        for r in fixed["source"]:
            r["seconds"] = 1.0
        pick, evidence = joint_choice([fixed], [medians_of(fixed)], "tree_pss_kib")
        self.assertEqual(shortlist(evidence, "tree_pss_kib"), ["source", "second"])
        first = evaluate("source", [case(row(250, 110))], 3, 2)
        second = case(row(200, 70))
        second["second"] = second.pop("source")
        last = evaluate("second", [second], 3, 2)
        policy = dict(prior=[first], limit=2, cases=1, duration=2)
        report = dict(comparison=evidence, sustained=last, sustain_policy=policy)
        self.assertEqual(validate_attempts(report, pick, 3), "second")
        for change in [
            dict(limit=1),
            dict(prior=[]),
            dict(duration=1),
            dict(cases=2),
            dict(prior=[evaluate("source", [case(row(200, 50))], 3, 2)]),
        ]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate_attempts(dict(report, sustain_policy=dict(policy, **change)), pick, 3)

    @patch("tavu_core.sustain.confirm")
    def test_stop_at_baseline_failure_or_first_success(self, confirm_mock):
        opts = SimpleNamespace(sustain_limit=3)
        for final in [dict(failed="release", recommended="release"), dict(recommended="second")]:
            confirm_mock.side_effect = [dict(recommended="release"), final]
            attempts = try_candidates(opts, Path("."), ["first", "second", "third"], [[]])
            self.assertEqual(len(attempts), 2)
        opts.sustain_limit = None
        confirm_mock.side_effect = [dict(recommended="release")]
        self.assertEqual(len(try_candidates(opts, Path("."), ["first", "second"], [[]])), 1)

    def test_long_tail_can_veto_throughput_win(self):
        for p95, p99, expected in [
            (100, 200, "source"),
            (101, 200, "release"),
            (90, 201, "release"),
        ]:
            with self.subTest(p95=p95, p99=p99):
                samples = case(row(200, 70))
                for key, rows in samples.items():
                    for record in rows:
                        record["latency_us"] = dict(
                            p50=20,
                            p95=100 if key == "release" else p95,
                            p99=200 if key == "release" else p99,
                            max=1000,
                        )
                result = evaluate("source", [samples], 3, 2, True)
                self.assertEqual(result["recommended"], expected)
                html = sustained_section(result, 3)
                self.assertIn("p95 (µs)", html)
                self.assertEqual("latency increased" in html, expected == "release")
                report = dict(
                    sustained=result,
                    sustain_policy=dict(prior=[], limit=1, cases=1, duration=2, latency=True),
                    comparison={
                        "source": [dict(passes=True, ratios=dict(seconds=0.5, tree_pss_kib=0.8))]
                    },
                )
                self.assertEqual(validate_attempts(report, "source", 3), expected)
                result["medians"][0]["source"]["p95_us"] = 1
                with self.assertRaises(ValueError):
                    validate_attempts(report, "source", 3)

    def test_paired_tail_latency_requires_two_thirds(self):
        samples = dict(release=[], source=[])
        for bad in (True, True, False, False, False):
            samples["release"].append(
                dict(row(), latency_us=dict(p50=20, p95=100, p99=200, max=1000))
            )
            samples["source"].append(
                dict(
                    row(200, 70),
                    latency_us=dict(
                        p50=20,
                        p95=101 if bad else 90,
                        p99=201 if bad else 190,
                        max=1000,
                    ),
                )
            )
        old = evaluate("source", [samples], 5, 2, True)
        self.assertEqual(old["recommended"], "source")
        result = evaluate("source", [samples], 5, 2, True, True)
        self.assertEqual(result["recommended"], "release")
        self.assertEqual(
            result["comparison"]["source"][0]["latency_paired_wins"],
            {"p95_us": 3, "p99_us": 3},
        )
        html = sustained_section(result, 5)
        self.assertIn("p95 paired runs 3/5", html)
        self.assertIn("p99 paired runs 3/5", html)
        report = dict(
            sustained=result,
            sustain_policy=dict(
                prior=[],
                limit=1,
                cases=1,
                duration=2,
                latency=True,
                latency_pairs=True,
            ),
            comparison={
                "source": [dict(passes=True, ratios=dict(seconds=0.5, tree_pss_kib=0.8))]
            },
        )
        self.assertEqual(validate_attempts(report, "source", 5), "release")
        result["comparison"]["source"][0]["latency_paired_wins"]["p99_us"] = 4
        with self.assertRaises(ValueError):
            validate_attempts(report, "source", 5)

    def test_malformed_latency_refused(self):
        for values in [
            None,
            {},
            dict(p50=0, p95=10, p99=10, max=20),
            dict(p50=True, p95=10, p99=10, max=20),
            dict(p50=5, p95=10, p99=9, max=20),
            dict(p50=5, p95=10, p99=10, max=3_000_000),
        ]:
            with self.subTest(values=values), self.assertRaises(ValueError):
                normalized(dict(row(), latency_us=values), 2, True)
