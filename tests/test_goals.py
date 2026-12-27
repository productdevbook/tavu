import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from tavu_core.chromium import browser_search
from tavu_core.measure import medians_of
from tavu_core.optimize import Variant, combinations, confirm_choice, joint_choice, runtime_variants
from tavu_core.report import show_performance
from tavu_core.sustain import evaluate, validate_attempts
from tavu_core.verify import digest, validate_report, verify_bundle

ROOT = Path(__file__).resolve().parents[1]


def sample(time=100, memory=100, cpu=100):
    return dict(seconds=time, peak_kib=memory, cpu_seconds=cpu)


def case(*rows):
    return dict(release=[sample()] * 3, candidate=list(rows) if len(rows) == 3 else list(rows) * 3)


def choose(goal, *cases):
    return joint_choice(cases, [medians_of(c) for c in cases], "peak_kib", goal)


class GoalTests(unittest.TestCase):
    def test_per_input_limits(self):
        for goal, good, failures in [
            ("speed", sample(97, 105), [sample(98), sample(97, 106), sample(97, 105, 101)]),
            (
                "memory",
                sample(105, 97, 105),
                [sample(100, 98), sample(106, 97), sample(105, 97, 106)],
            ),
        ]:
            self.assertEqual(choose(goal, case(good))[0], "candidate")
            self.assertEqual(choose("both", case(good))[0], "release")
            for bad in failures:
                self.assertEqual(choose(goal, case(good), case(bad))[0], "release")

    def test_pairs_and_ranking(self):
        for goal, row in [("speed", sample(90, 105)), ("memory", sample(105, 90))]:
            rows = case(row, row, sample())
            self.assertEqual(choose(goal, rows)[0], "candidate")
            rows["release"] = [sample(90, 90), sample(), sample()]
            winner, evidence = choose(goal, rows)
            self.assertEqual(winner, "release")
            self.assertEqual(evidence["candidate"][0]["paired_wins"], 1)
        rows = dict(case(sample(80, 80)), fast=[sample(70, 96)] * 3, small=[sample(95, 70)] * 3)
        for goal, expected in [("both", "candidate"), ("speed", "fast"), ("memory", "small")]:
            self.assertEqual(choose(goal, rows)[0], expected)

    def test_confirmation_and_verification(self):
        rows = case(sample(85, 104))
        pick, evidence = choose("speed", rows)
        with patch(
            "tavu_core.optimize.verify_run",
            side_effect=[
                sample(),
                sample(90, 105),
                sample(90, 105),
                sample(),
                sample(),
                sample(90, 105),
            ],
        ):
            result = confirm_choice(
                SimpleNamespace(goal="speed", confirm_runs=3),
                Path("."),
                pick,
                [[]],
                [None],
                "peak_kib",
            )
        report = dict(
            goal="speed",
            samples=[rows],
            medians=[medians_of(rows)],
            runs=3,
            comparison=evidence,
            recommended=pick,
            runtime="node",
            workload="command",
            memory="peak_kib",
            verification=dict(extra_cases=0, stdout_sha256=[]),
            stdout_sha256=["abc"],
            confirmation=result,
        )
        self.assertEqual(validate_report(report), "candidate")
        self.assertNotIn("memory gain", show_performance(report))
        for goal in ("both", "memory", "unknown", None):
            with self.assertRaises(ValueError):
                validate_report(dict(report, goal=goal))

    def test_sustained_latency_guard(self):
        def row(ok, memory, p99=200):
            return dict(
                ok=ok,
                errors=0,
                seconds=2,
                observed_seconds=2.01,
                cpu_seconds=1,
                tree_pss_kib=memory,
                latency_us=dict(p50=20, p95=100, p99=p99, max=300),
            )

        for goal, ok, memory in [("speed", 135, 101), ("memory", 99, 90)]:
            for tail, winner in [(200, "candidate"), (201, "release")]:
                rows = dict(release=[row(100, 100)] * 3, candidate=[row(ok, memory, tail)] * 3)
                result = evaluate("candidate", [rows], 3, 2, True, True, goal)
                self.assertEqual(result["recommended"], winner)
                report = dict(
                    goal=goal,
                    comparison={
                        "candidate": [dict(passes=True, ratios=dict(seconds=1, tree_pss_kib=1))]
                    },
                    sustained=result,
                    sustain_policy=dict(
                        limit=1, cases=1, prior=[], duration=2, latency=True, latency_pairs=True
                    ),
                )
                self.assertEqual(validate_attempts(report, "candidate", 3), winner)

    def test_cli_and_manifest(self):
        with tempfile.TemporaryDirectory() as work:
            for goal in ("both", "memory", "speed"):
                out = Path(work) / goal
                args = [] if goal == "both" else ["--goal", goal]
                text = subprocess.check_output(
                    [
                        ROOT / "tavu",
                        "optimize",
                        *args,
                        "--no-bolt",
                        "--runs",
                        "3",
                        "-o",
                        out,
                        "--",
                        "/bin/true",
                    ],
                    text=True,
                )
                self.assertEqual("Goal ·" in text, bool(args))
                self.assertIn(f"({goal})", (out / "report.html").read_text())
                self.assertEqual(verify_bundle(out), "release")
                path = out / "report.json"
                report = json.loads(path.read_text())
                self.assertEqual(report.pop("goal"), goal)
                manifest = out / "manifest.json"
                index = json.loads(manifest.read_text())
                if goal == "both":
                    index.pop("goal")
                else:
                    report["goal"] = "both"
                path.write_text(json.dumps(report))
                index["files"]["report.json"] = digest(path)
                manifest.write_text(json.dumps(index))
                if goal == "both":
                    self.assertEqual(verify_bundle(out), "release")
                else:
                    with self.assertRaisesRegex(ValueError, "goal"):
                        verify_bundle(out)

    def test_chromium_speed(self):
        def measure(program, flags, *args):
            row = dict(
                seconds=80 if flags else 100,
                cpu_seconds=100,
                anon_rss_kib=100,
                processes=3,
                startup_seconds=1,
                switch_seconds=1,
            )
            return row, "Browser"

        opts = SimpleNamespace(
            goal="speed",
            tabs=3,
            sites=1,
            runs=3,
            settle=0,
            cases=None,
            verify_cases=None,
            tree_ms=None,
            stdin=None,
            timeout=1,
        )
        with (
            tempfile.TemporaryDirectory() as work,
            patch("tavu_core.chromium.measure_pages", side_effect=measure),
        ):
            out = Path(work) / "browser"
            browser_search(opts, Path("/bin/true"), out)
            self.assertEqual(verify_bundle(out), "workers6")

    @patch.dict(os.environ, {}, clear=True)
    def test_go_nominations(self):
        variants = [Variant(f"go-procs-{n}", [], {"GOMAXPROCS": n}) for n in (1, 2)]
        pilot = {
            "release": [sample()],
            "go-procs-1": [sample(90, 100)],
            "go-procs-2": [sample(100, 90)],
            "go-gc-50": [sample()],
            "go-gc-150": [sample()],
        }
        for goal, procs, gc in [("speed", 1, 150), ("memory", 2, 50)]:
            pairs = list(combinations(variants, pilot, "peak_kib", goal))
            self.assertEqual([v.env for v in pairs], [{"GOMAXPROCS": procs, "GOGC": gc}])

    def test_nominations(self):
        variants = [
            Variant("source", [], artifact=Path("script")),
            Variant("fast", [], {"X": 1}),
            Variant("small", [], {"X": 2}),
        ]
        pilot = dict(
            release=[sample()], source=[sample()], fast=[sample(80)], small=[sample(100, 80)]
        )
        for goal, name in [("speed", "fast"), ("memory", "small")]:
            pairs = list(combinations(variants, pilot, "peak_kib", goal))
            self.assertEqual([v.name for v in pairs], ["source+" + name])


class RuntimeTests(unittest.TestCase):
    def names(self, kind, *args, goal="memory", **env):
        with (
            patch.dict(os.environ, env, clear=True),
            patch("tavu_core.optimize.go_sections", return_value={".go.buildinfo"}),
        ):
            return {v.name for v in runtime_variants(kind, [kind, *args], goal=goal)}

    def test_new_candidates_are_opt_in(self):
        for kind, name in [
            ("java", "tier-one"),
            ("node", "v8-serial"),
            ("bun", "bun-gc"),
            ("elf", "go-gc-150"),
        ]:
            self.assertNotIn(name, self.names(kind, goal="both"))
            for goal in ("speed", "memory"):
                self.assertIn(name, self.names(kind, goal=goal))

    def test_existing_settings(self):
        for key in ("JAVA_TOOL_OPTIONS", "JDK_JAVA_OPTIONS", "_JAVA_OPTIONS"):
            self.assertFalse(
                {"serial-gc", "client", "tier-one"}
                & self.names("java", **{key: '-XX:+UseG1GC "-XX:TieredStopAtLevel=3"'})
            )
        self.assertFalse({"serial-gc", "client"} & self.names("java", "-XX:-UseSerialGC"))
        self.assertFalse({"tier-one", "client"} & self.names("java", "-XX:-TieredCompilation"))
        self.assertFalse(
            {"v8-small", "v8-young", "v8-serial"}
            & self.names(
                "node",
                "--no-optimize-for-size",
                NODE_OPTIONS="--max_semi_space_size=8 --no-single-threaded-gc",
            )
        )
        self.assertNotIn("v8-serial", self.names("node", "--concurrent-sweeping"))
        for env in [dict(BUN_JSC_useConcurrentGC="true"), dict(BUN_OPTIONS="--smol")]:
            self.assertFalse({"bun-smol", "bun-gc"} & self.names("bun", **env))
        for env in [dict(GOGC="off"), dict(GOMEMLIMIT="1GiB")]:
            self.assertNotIn("go-gc-150", self.names("elf", **env))
