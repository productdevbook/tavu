import io
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from scripts import bench_tabs


class NoDiscardBrowser:
    version = "Chrome fixture"

    def __init__(self, _chrome, _profile, _origin, enabled):
        self.mode = "tavu" if enabled else "baseline"

    def add(self, _first, _amount):
        pass

    def snapshot(self):
        return dict(protected=True, tabs=1, discarded=0, anon_rss_kib=1)

    def verify_reload(self):
        return dict(form=True, reloaded=None)

    def close(self):
        pass


class ChromeTabTests(unittest.TestCase):
    @patch.object(bench_tabs, "Browser", NoDiscardBrowser)
    @patch.object(bench_tabs.time, "sleep")
    @patch("builtins.print")
    def test_require_real_discard_for_reactivation_check(self, _print, _sleep):
        args = SimpleNamespace(
            chrome=None, stages=1, interval=1, seconds=1, batch=1, require_discard=True
        )
        with self.assertRaisesRegex(ValueError, "No discarded tab"):
            bench_tabs.trial(args, 0, "http://127.0.0.1", io.StringIO())
        args.require_discard = False
        bench_tabs.trial(args, 0, "http://127.0.0.1", io.StringIO())
