import copy
import unittest

from tavu_core.idle import ORDER, summarize


def cycle(end, idle):
    return dict(
        ok=100,
        seconds=2,
        cpu_seconds=1,
        idle_seconds=2.1,
        idle_cpu_seconds=0.01,
        start_pss_kib=1024,
        peak_pss_kib=8 * 1024,
        end_pss_kib=end * 1024,
        idle_pss_kib=[6 * 1024, idle * 1024],
    )


def fixture():
    return dict(
        runtime="node",
        count=100,
        cycles=2,
        idle=2,
        hashes={"products.cjs": "a" * 64, "optimized.cjs": "b" * 64, "load": "c" * 64},
        series=[dict(script=script, cycles=[cycle(7, 4), cycle(5, 6)]) for script in ORDER],
    )


class IdleReportTests(unittest.TestCase):
    def test_idle_growth_can_be_negative_release(self):
        data = fixture()
        data["series"][3]["cycles"] = [cycle(1, 3), cycle(2, 2)]
        base, after = summarize(data)["rows"]
        self.assertEqual(base["ok"], 400)
        self.assertEqual(base["idle_shift_mib"], [2, -1])
        self.assertEqual(base["released_mib"], -0.5)
        self.assertEqual(after["peak_mib"], 8)
        self.assertEqual(after["idle_mib"], 5)
        self.assertEqual(after["rps"], 50)
        self.assertEqual(after["active_cpu_us"], 10000)
        self.assertEqual(after["idle_cpu_ms"], 10)

    def test_match_same_cycle_in_reverse_order(self):
        data = fixture()
        data["series"][2]["cycles"][1].update(
            idle_pss_kib=[4096, 1024], seconds=1, peak_pss_kib=6144
        )
        summary = summarize(data)
        self.assertEqual(summary["pairs"], 4)
        self.assertEqual(summary["idle_wins"], 1)
        self.assertEqual(summary["joint_wins"], 1)
        self.assertEqual(summary["rows"][1]["idle_curve_mib"], [6, 4])
        data["series"][2]["cycles"][1]["cpu_seconds"] = 1.5
        self.assertEqual(summarize(data)["joint_wins"], 0)

    def test_reject_incomplete_or_different_load(self):
        for key, value in [
            ("ok", False),
            ("ok", 101),
            ("seconds", float("nan")),
            ("cpu_seconds", -1),
            ("idle_seconds", 1.9),
            ("idle_cpu_seconds", float("inf")),
            ("idle_pss_kib", [1]),
            ("idle_pss_kib", [1, 0]),
            ("peak_pss_kib", 100),
            ("end_pss_kib", -1),
        ]:
            with self.subTest(key=key):
                data = fixture()
                data["series"][1]["cycles"][0][key] = value
                with self.assertRaises(ValueError):
                    summarize(data)

    def test_reject_inconsistent_plan(self):
        data = fixture()
        for change in [
            lambda d: d["series"].pop(),
            lambda d: d["series"][0].update(script="other"),
            lambda d: d["series"][0]["cycles"].pop(),
            lambda d: d["hashes"].update(load="a" * 64),
            lambda d: d.update(cycles=True),
        ]:
            bad = copy.deepcopy(data)
            change(bad)
            with self.assertRaises(ValueError):
                summarize(bad)

    def test_candidate_flags_match_both_launches(self):
        for runtime, flag in [("node", "--optimize-for-size"), ("bun", "--smol")]:
            data = fixture()
            data.update(runtime=runtime, candidate_flag=flag)
            for index in (1, 2):
                data["series"][index]["flags"] = [flag]
            self.assertEqual(summarize(data)["candidate_flag"], flag)
            for index in range(4):
                bad = copy.deepcopy(data)
                bad["series"][index]["flags"] = [] if index in (1, 2) else [flag]
                with self.assertRaises(ValueError):
                    summarize(bad)
            data["runtime"] = "node" if runtime == "bun" else "bun"
            with self.assertRaises(ValueError):
                summarize(data)
