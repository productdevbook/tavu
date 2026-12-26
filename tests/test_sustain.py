import copy
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from tavu_core.measure import medians_of
from tavu_core.optimize import joint_choice
from tavu_core.report import sustained_section
from tavu_core.sustain import confirm, evaluate, normalized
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
