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
        with self.assertRaisesRegex(ValueError, "örneği"):
            peak_resources([])
