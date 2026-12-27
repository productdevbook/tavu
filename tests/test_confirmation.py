import os
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from tavu_core.measure import medians_of
from tavu_core.optimize import Variant, combinations, confirm_choice, confirm_ranked, joint_choice
from tavu_core.report import decision, show_performance
from tavu_core.verify import validate_report


def sample(time, memory):
    return dict(seconds=time, cpu_seconds=time, peak_kib=memory)


class ConfirmationTests(unittest.TestCase):
    def report(self, second):
        a = SimpleNamespace(confirm_runs=3)
        rows = [dict(release=[sample(10, 100)] * 3, candidate=[sample(5, 60)] * 3)]
        medians = [medians_of(r) for r in rows]
        _, evidence = joint_choice(rows, medians, "peak_kib")
        order = []

        def run(opts, path, args, reference):
            order.append(path.name)
            return sample(10, 100) if path.name == "run-release" else second

        with patch("tavu_core.optimize.verify_run", side_effect=run):
            confirm = confirm_choice(a, Path("."), "candidate", [[]], [None], "peak_kib")
        self.assertEqual(
            order,
            [
                "run-release",
                "run-candidate",
                "run-candidate",
                "run-release",
                "run-release",
                "run-candidate",
            ],
        )
        return dict(
            memory="peak_kib",
            runs=3,
            samples=rows,
            medians=medians,
            comparison=evidence,
            runtime="elf",
            workload="command",
            stdout_sha256=["a" * 64],
            verification=dict(extra_cases=0, stdout_sha256=[]),
            confirmation=confirm,
            recommended=confirm["recommended"],
        )

    def test_fresh_results_required(self):
        for row, winner in [
            (sample(8, 70), "candidate"),
            (sample(11, 70), "release"),
            (sample(7, 101), "release"),
        ]:
            report = self.report(row)
            self.assertEqual(validate_report(report), winner)
            self.assertIn("Confirmation", show_performance(report))
            html = decision(report, 0, "peak_kib")
            self.assertIn("Candidate", html)
            self.assertNotIn("p99_us", html)

    def test_reject_inconsistent_confirmation(self):
        for field, value in [
            ("runs", 4),
            ("recommended", "release"),
            ("memory", "tree_pss_kib"),
            ("samples", []),
            ("comparison", {}),
        ]:
            report = self.report(sample(8, 70))
            report["confirmation"][field] = value
            with self.assertRaises(ValueError):
                validate_report(report)
        report = self.report(sample(8, 70))
        rows = report["confirmation"]["samples"][0]
        rows["other"] = rows.pop("candidate")
        with self.assertRaises(ValueError):
            validate_report(report)

    def ranked_report(self):
        report = self.report(sample(11, 70))
        row = report["samples"][0]
        row["next"] = [sample(7, 80)] * 3
        report["medians"] = [medians_of(row)]
        _, report["comparison"] = joint_choice(report["samples"], report["medians"], "peak_kib")
        opts = SimpleNamespace(confirm_runs=3, confirm_limit=2)

        def run(opts, path, args, reference):
            return {
                "run-release": sample(10, 100),
                "run-candidate": sample(11, 70),
                "run-next": sample(7, 80),
            }[path.name]

        with patch("tavu_core.optimize.verify_run", side_effect=run):
            prior, final = confirm_ranked(
                opts, Path("."), ["candidate", "next"], [[]], [None], "peak_kib"
            )
        report.update(
            confirmation=final,
            confirm_policy=dict(prior=[prior], limit=2, runs=3),
            recommended="next",
        )
        return report

    def test_second_candidate_is_measured_independently(self):
        report = self.ranked_report()
        self.assertEqual(validate_report(report), "next")
        self.assertIn("Confirmation · 2/2", show_performance(report))
        report["confirmation"] = report["confirm_policy"]["prior"].pop()
        report["recommended"] = "release"
        with self.assertRaises(ValueError):
            validate_report(report)
        report["confirm_policy"]["limit"] = 1
        self.assertEqual(validate_report(report), "release")

    def test_reject_reordered_or_missing_attempts(self):
        report = self.ranked_report()
        policy = report["confirm_policy"]
        policy["prior"][0], report["confirmation"] = report["confirmation"], policy["prior"][0]
        with self.assertRaises(ValueError):
            validate_report(report)
        for key, value in [("limit", True), ("limit", 1), ("prior", []), ("runs", 7)]:
            report = self.ranked_report()
            report["confirm_policy"][key] = value
            with self.assertRaises(ValueError):
                validate_report(report)
        del report["confirmation"]
        with self.assertRaises(ValueError):
            validate_report(report)

    def test_stop_at_first_pass_and_abort_on_output_mismatch(self):
        opts = SimpleNamespace(confirm_limit=2)
        with patch(
            "tavu_core.optimize.confirm_choice", return_value={"recommended": "first"}
        ) as check:
            confirm_ranked(opts, Path("."), ["first", "second"], [], [], "peak_kib")
            self.assertEqual(check.call_count, 1)
        with patch(
            "tavu_core.optimize.confirm_choice", side_effect=ValueError("mismatch")
        ) as check:
            with self.assertRaises(ValueError):
                confirm_ranked(opts, Path("."), ["first", "second"], [], [], "peak_kib")
            self.assertEqual(check.call_count, 1)

    def test_go_pair_needs_headroom_on_every_case(self):
        variants = [Variant(f"go-procs-{n}", ["program"], {"GOMAXPROCS": n}) for n in [1, 2, 4]]
        pilot = {"release": [sample(10, 100)] * 2, "go-gc-50": [sample(10, 90)] * 2}
        for n in (1, 2, 4):
            pilot[f"go-procs-{n}"] = [sample(10 - n, 89)] * 2

        def pairs():
            return list(combinations(variants, pilot, "peak_kib"))

        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(
                [v.name for v in pairs()], ["go-procs-4+go-gc-150", "go-procs-2+go-gc-150"]
            )
            pilot["go-procs-4"][1] = sample(5, 91)
            self.assertEqual(pairs()[0].env, {"GOMAXPROCS": 2, "GOGC": 150})
            for key in ("GOGC", "GOMAXPROCS", "GOMEMLIMIT"):
                with patch.dict(os.environ, {key: "1"}):
                    self.assertEqual(pairs(), [])
            del pilot["go-gc-50"]
            self.assertEqual(pairs(), [])
