import contextlib
import io
import json
import shutil
import subprocess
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

    def discarded_url(self):
        return None

    def verify_reload(self, url):
        return dict(form=True, reloaded=None, activation_ms=None)

    def close(self):
        pass


class ActivationBrowser(NoDiscardBrowser):
    url = "http://127.0.0.1/?page=1"

    def discarded_url(self):
        return self.url if self.mode == "tavu" else None

    def verify_reload(self, url):
        if url != self.url:
            raise AssertionError("Mismatched activation URL")
        return dict(
            form=True,
            reloaded=True if self.mode == "tavu" else None,
            activation_ms=45.4,
            active=True,
        )


class ChromeTabTests(unittest.TestCase):
    def setUp(self):
        self.args = SimpleNamespace(
            chrome=None,
            first="baseline",
            stages=1,
            interval=1,
            seconds=1,
            batch=1,
            require_discard=True,
        )

    @patch.object(bench_tabs, "Browser", NoDiscardBrowser)
    @patch.object(bench_tabs.time, "sleep")
    @patch("builtins.print")
    def test_require_real_discard_for_reactivation_check(self, _print, _sleep):
        args = self.args
        with self.assertRaisesRegex(ValueError, "No discarded tab"):
            bench_tabs.trial(args, 0, "http://127.0.0.1", io.StringIO())
        args.require_discard = False
        bench_tabs.trial(args, 0, "http://127.0.0.1", io.StringIO())

    @patch.object(bench_tabs, "Browser", ActivationBrowser)
    @patch.object(bench_tabs.time, "sleep")
    def test_matched_url_and_reversed_order(self, _sleep):
        args = self.args
        for first, second in [("baseline", "tavu"), ("tavu", "baseline")]:
            args.first = first
            for number, modes in enumerate([[first, second], [second, first]]):
                out = io.StringIO()
                with contextlib.redirect_stdout(io.StringIO()):
                    bench_tabs.trial(args, number, "http://127.0.0.1", out)
                snapshot, *checks = map(json.loads, out.getvalue().splitlines())
                self.assertEqual(snapshot["started_first"], modes[0])
                self.assertEqual([x["check"] for x in checks], modes)
                self.assertEqual([x["activation_ms"] for x in checks], [45.4, 45.4])

    @patch.object(bench_tabs, "Browser", ActivationBrowser)
    @patch.object(bench_tabs.time, "sleep")
    @patch("builtins.print")
    def test_reject_invalid_activation(self, _print, _sleep):
        args = self.args
        base = dict(form=True, reloaded=None, activation_ms=25, active=True)
        for field in [
            dict(form=False),
            dict(active=False),
            dict(reloaded=True),
            dict(activation_ms=None),
            dict(activation_ms=float("nan")),
            dict(activation_ms=-1),
            dict(activation_ms=0),
            dict(activation_ms=True),
        ]:
            with (
                self.subTest(field=field),
                patch.object(ActivationBrowser, "verify_reload", return_value=dict(base, **field)),
                self.assertRaises(ValueError),
            ):
                bench_tabs.trial(args, 0, "http://127.0.0.1", io.StringIO())

    @unittest.skipUnless(shutil.which("node"), "JavaScript runtime required")
    def test_control_clock_uses_milliseconds_and_cleans_up(self):
        browser = object.__new__(bench_tabs.Browser)
        with patch.object(browser, "js") as js:
            browser.verify_reload("http://127.0.0.1/?page=1")
        setup = js.call_args_list[0].args[0]
        expression = js.call_args_list[1].args[0]
        program = (
            setup
            + ";"
            + """
        globalThis.expectedToken = "test";
        const state = {id: 42, discarded:true, active:false, url:globalThis.returnUrl};
        const listeners = new Set();
        const events = {
          addListener: fn=>listeners.add(fn),
          removeListener: fn=>listeners.delete(fn)
        };
        let clock = 103.875;
        globalThis.performance = {now:()=>clock};
        globalThis.chrome = {
          tabs: {
            query: async()=>[{id:1,url:"/?protect"}, {...state}],
            get: async id=>id===1 ? {discarded:false} : state,
            onUpdated: events, onActivated: events,
            update: async () => {
              if (listeners.size!==2) throw Error("missing listeners");
              clock += 17.625;
              Object.assign(state,{active:true, discarded:false, status:"complete", title:"ready"});
            }
          },
          scripting:{
            executeScript: async ({target})=>[{result:target.tabId===1?"test":true}]
          }
        };
        """
            + expression
            + """.then(row=>{
          if (listeners.size) throw Error("listeners not removed");
          console.log(JSON.stringify(row));
        })"""
        )
        result = json.loads(subprocess.check_output(["node", "-e", program], timeout=10))
        self.assertEqual(result, dict(active=True, reloaded=True, form=True, activation_ms=17.625))
