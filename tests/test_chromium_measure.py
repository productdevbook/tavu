import unittest

from tavu_core.chromium import peak_resources


class ChromiumMeasureTests(unittest.TestCase):
    def test_settle_window_keeps_resource_peaks(self):
        samples = [
            dict(anon_rss_kib=100, processes=8, cpu_seconds=1.0),
            dict(anon_rss_kib=140, processes=7, cpu_seconds=1.5),
            dict(anon_rss_kib=120, processes=9, cpu_seconds=1.4),
        ]
        self.assertEqual(
            peak_resources(samples),
            dict(anon_rss_kib=140, processes=9, cpu_seconds=1.5),
        )

    def test_resource_peak_requires_a_sample(self):
        with self.assertRaisesRegex(ValueError, "samples"):
            peak_resources([])

    def test_slow_switch_blocks_otherwise_faster_browser(self):
        from tavu_core.measure import medians_of
        from tavu_core.optimize import joint_choice

        base = dict(seconds=1, anon_rss_kib=10000, cpu_seconds=1, switch_seconds=0.03)
        candidate = dict(base, seconds=0.8, anon_rss_kib=6000, switch_seconds=0.9)
        rows = {"release": [base] * 3, "per-site": [candidate] * 3}
        for delay, expected in [(0.9, "release"), (0.03, "per-site")]:
            candidate["switch_seconds"] = delay
            winner, _ = joint_choice([rows], [medians_of(rows)], "anon_rss_kib")
            self.assertEqual(winner, expected)

    def test_reloaded_tab_has_new_identity(self):
        from unittest.mock import Mock

        from tavu_core.chromium import page_titles

        browser = Mock()
        tab = dict(targetId="target", title="ready-301/123/first")
        browser.call.return_value = {"targetInfos": [tab]}
        expected = {"target": "ready-301"}
        first = page_titles(browser, expected)
        tab["title"] = "ready-301/234/second"
        self.assertNotEqual(first, page_titles(browser, expected))
        tab["title"] = "ready-3010/234/second"
        self.assertIsNone(page_titles(browser, expected))

    def test_browser_archives_and_rejection(self):
        import json
        from copy import deepcopy
        from pathlib import Path

        from tavu_core.verify import validate_report

        folder = Path(__file__).resolve().parents[1] / "benchmarks/chromium/switch"
        for sites, winner in [(24, "release"), (3, "workers6")]:
            data = json.loads((folder / f"24-{sites}.json").read_text())
            self.assertEqual(validate_report(data), winner)
            for change in [
                lambda d: d.update(flags=["--unrecognized"]),
                lambda d: d.update(switch_check=None),
                lambda d: d["samples"][0]["release"][0].update(switch_seconds=0),
                lambda d: d["samples"][0]["workers6"][1].pop("startup_seconds"),
                lambda d: d["samples"][0]["workers6"][0].update(startup_seconds=1000),
            ]:
                bad = deepcopy(data)
                change(bad)
                with self.assertRaises(ValueError):
                    validate_report(bad)
