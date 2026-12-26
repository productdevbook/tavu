import json
import unittest

from tavu_core.soak import DURATIONS, VARIANTS, summarize


def trial(block, argv):
    return dict(
        block=block,
        argv=argv,
        started=10,
        ok=300,
        errors=0,
        seconds=DURATIONS[block % 3],
        cpu_seconds=3,
        start_pss_kib=2048,
        end_pss_kib=1024,
        peak_pss_kib=3072,
        pss_kib=[2048, 3072],
        route="batch" if argv[-1] != "products.cjs" else "products",
    )


def lines(block):
    return [json.dumps(trial(block, argv)) for argv in VARIANTS]


class SoakTests(unittest.TestCase):
    def test_partial_not_compared(self):
        result = summarize(lines(0) + lines(1)[:-1])
        self.assertEqual(len(result["rows"]), len(VARIANTS))
        self.assertEqual(result["incomplete"], [dict(block=1, missing=[VARIANTS[-1]])])
        self.assertEqual(result["rows"][0]["rps"], 10)
        self.assertEqual(result["rows"][0]["cpu_us"], 10000)
        self.assertEqual(result["rows"][0]["delta_pss_mib"], -1)

    def test_group_only_equal_durations(self):
        rows = summarize(lines(0) + lines(1) + lines(2) + lines(3))["rows"]
        self.assertEqual(len(rows), 3 * len(VARIANTS))
        self.assertEqual(rows[0]["runs"], 2)
        self.assertEqual(rows[0]["ok"], 600)
        self.assertEqual(rows[-1]["duration"], 180)
        self.assertEqual(rows[-1]["runs"], 1)

    def test_reject_corruption(self):
        for key, value in [
            ("seconds", float("nan")),
            ("errors", 1),
            ("ok", False),
            ("peak_pss_kib", 100),
            ("pss_kib", []),
            ("argv", ["cat"]),
            ("route", "products"),
        ]:
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "Satır 1"):
                summarize([json.dumps(dict(trial(0, VARIANTS[0]), **{key: value}))])
        with self.assertRaisesRegex(ValueError, "yinelenen"):
            summarize(lines(0) * 2)
        with self.assertRaisesRegex(ValueError, "Satır 2"):
            summarize([lines(0)[0], "{"])
