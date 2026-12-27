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

    def __init__(self, _chrome, _profile, _origin, mode, _process_per_site):
        self.mode = mode

    def add(self, _first, _amount, _percent):
        pass

    def snapshot(self):
        return dict(protected=True, tabs=1, discarded=0, anon_rss_kib=1)

    def alarm_counts(self):
        return []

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
            protected_percent=None,
            require_inspection=False,
            process_per_site=False,
            scan_control=False,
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
        globalThis.tokens = new Map([[1,"test"]]);
        globalThis.expectedForms = 1;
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

    def test_renderer_sample_tracks_replacements_without_exporting_process_ids(self):
        browser = object.__new__(bench_tabs.Browser)
        browser.initial_renderers = None

        def processes(*ids):
            return {
                "processInfo": [{"id": 50, "type": "browser"}]
                + [{"id": pid, "type": "renderer"} for pid in ids]
            }

        with (
            patch.object(browser, "call", side_effect=[processes(61, 62), processes(62, 63)]),
            patch.object(
                bench_tabs.Path,
                "read_text",
                side_effect=[
                    "VmRSS: 500 kB\nRssAnon: 100 kB",
                    "RssAnon: 200 kB",
                    FileNotFoundError(),
                    "RssAnon: 300 kB",
                ],
            ) as read_status,
        ):
            first = browser.renderer_sample()
            second = browser.renderer_sample()
        self.assertEqual(read_status.call_count, 4)
        self.assertEqual(
            first,
            dict(
                renderers=2, renderer_anon_kib=300, measured_renderers=2, initial_renderers_gone=0
            ),
        )
        self.assertEqual(
            second,
            dict(
                renderers=2, renderer_anon_kib=300, measured_renderers=1, initial_renderers_gone=1
            ),
        )

    def test_exact_form_percentages_across_stages(self):
        for percent, counts in [
            (None, [1, 1, 1, 1]),
            (0, [0, 0, 0, 0]),
            (25, [1, 3, 6, 9]),
            (50, [1, 6, 12, 18]),
            (100, [1, 12, 24, 36]),
        ]:
            with self.subTest(percent=percent):
                self.assertEqual(
                    [bench_tabs.protected_count(i, percent) for i in [1, 12, 24, 36]], counts
                )
                self.assertEqual(bench_tabs.protected_count(0, percent), 0)

    def test_alarm_counts_and_limits(self):
        valid = dict(attempts=12, inspected=11, discarded=4)
        bench_tabs.validate_alarms([valid], "tavu", True)
        bench_tabs.validate_alarms([], "baseline", True)
        for alarms in [
            [],
            [dict(attempts=0, inspected=0, discarded=0)],
            [dict(valid, attempts=13)],
            [dict(valid, discarded=5)],
            [dict(valid, inspected=13)],
            [dict(valid, discarded=-1)],
            [dict(valid, inspected=True)],
            [dict(valid, extra="not allowed")],
        ]:
            with self.subTest(alarms=alarms), self.assertRaises(ValueError):
                bench_tabs.validate_alarms(alarms, "tavu", True)
        with self.assertRaises(ValueError):
            bench_tabs.validate_alarms([valid], "baseline", False)

    @patch.object(bench_tabs, "Browser", ActivationBrowser)
    @patch.object(bench_tabs.time, "sleep")
    def test_scan_profile_uses_same_activation_and_rejects_discarded_controls(self, _sleep):
        self.args.scan_control = True
        out = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()):
            bench_tabs.trial(self.args, 0, "http://127.0.0.1", out)
        sample, *checks = map(json.loads, out.getvalue().splitlines())
        self.assertEqual([x["check"] for x in checks], ["baseline", "scan", "tavu"])
        self.assertEqual(sample["scan"]["discarded"], 0)
        self.assertIsNone(checks[1]["reloaded"])
        with (
            contextlib.redirect_stdout(io.StringIO()),
            patch.object(ActivationBrowser, "snapshot", return_value={"discarded": 1}),
            self.assertRaisesRegex(ValueError, "discarded control"),
        ):
            bench_tabs.trial(self.args, 0, "http://127.0.0.1", io.StringIO())

    def test_scan_budget_and_counts(self):
        valid = dict(attempts=8, inspected=8, discarded=0, would_discard=4)
        bench_tabs.validate_alarms([valid], "scan", True)
        for alarms in [
            [],
            [dict(valid, discarded=1)],
            [dict(valid, would_discard=5)],
            [dict(valid, inspected=3)],
            [dict(valid, would_discard=True)],
        ]:
            with self.subTest(alarms=alarms), self.assertRaises(ValueError):
                bench_tabs.validate_alarms(alarms, "scan", True)
        with self.assertRaises(ValueError):
            bench_tabs.validate_alarms([valid], "tavu", True)

    @unittest.skipUnless(shutil.which("node"), "JavaScript runtime required")
    def test_simulation_visits_four_eligible_pages_without_discard(self):
        folder = bench_tabs.ROOT / "tabs"
        worker = bench_tabs.instrument_worker((folder / "worker.js").read_text(), scan_only=True)
        self.assertNotIn("chrome.tabs.discard", worker)
        js = (
            """
        const ignore={addListener(){}}
        const origin="http://127.0.0.1:8000";
        const tabs=Array.from({length:24},(_,id)=>({
            id,url:origin+"/page",lastAccessed:id,status:"complete", autoDiscardable:true
        }))
        globalThis.chrome={
          storage:{
            onChanged:ignore,
            local:{get:async()=>({sites:[origin]})},
            session:{get:async()=>({}),set:async()=>{}}
          },
          alarms:{onAlarm:ignore},
          runtime:{
            onInstalled:ignore,onStartup:ignore,
            sendMessage:async msg=>console.log(JSON.stringify(msg.alarmCounts))
          },
          permissions:{onRemoved:ignore,contains:async()=>true},
          tabs:{query:async()=>tabs, get:async id=>tabs[id]},
          scripting:{executeScript:async ({target})=>[{result:target.tabId%2===1}]}
        }
        """
            + worker
            + "\nawait trim()"
        )
        counts = json.loads(
            subprocess.check_output(
                ["node", "--input-type=module", "-e", js], cwd=folder, timeout=10
            )
        )
        self.assertEqual(counts, dict(attempts=8, inspected=8, discarded=0, would_discard=4))

    def test_worker_mismatch_fails_loudly(self):
        with self.assertRaisesRegex(ValueError, "Unexpected test worker"):
            bench_tabs.instrument_worker("const changed = true")

    @unittest.skipUnless(shutil.which("node"), "JavaScript runtime required")
    def test_worker_measures_calls_instead_of_candidate_count(self):
        folder = bench_tabs.ROOT / "tabs"
        source = (folder / "worker.js").read_text()
        self.assertNotIn("alarmCounts", source)
        worker = bench_tabs.instrument_worker(source)
        js = (
            """
        const ignore={addListener(){}}
        const origin="http://127.0.0.1:8000";
        let onAlarm, calls=0;
        globalThis.chrome={
          storage:{
            onChanged:ignore,
            local:{get:async()=>({sites:[origin]})},
            session:{get:async()=>({}),set:async()=>{}}
          },
          alarms:{onAlarm:{addListener:fn=>{onAlarm=fn}}},
          runtime:{
            onInstalled:ignore,onStartup:ignore,
            sendMessage:async msg=>console.log(JSON.stringify(msg.alarmCounts))
          },
          permissions:{onRemoved:ignore,contains:async()=>true},
          tabs:{query:async()=>Array.from({length:100},(_,id)=>({
            id,url:origin+"/page",lastAccessed:id,status:"complete", autoDiscardable:true
          }))},
          scripting:{executeScript:async()=>{
            if (++calls===1) throw Error("tab closed")
            return [{result:false}]
          }}
        }
        """
            + worker
            + """
        onAlarm({name:"tavu.trim"})
        """
        )
        counts = json.loads(
            subprocess.check_output(
                ["node", "--input-type=module", "-e", js], cwd=folder, timeout=10
            )
        )
        self.assertEqual(counts, dict(attempts=12, inspected=11, discarded=0))

    @unittest.skipUnless(shutil.which("node"), "JavaScript runtime required")
    def test_second_protected_page_is_also_verified(self):
        browser = object.__new__(bench_tabs.Browser)
        with patch.object(browser, "js") as js:
            browser.verify_reload(None)
        setup, expression = [call.args[0] for call in js.call_args_list]
        program = (
            setup
            + ";"
            + """
        globalThis.tokens = new Map([[1,"first"],[2,"second"]]);
        globalThis.expectedForms = 2;
        let lost = false, changed = false;
        globalThis.chrome = {
          tabs: {query:async()=>[], get:async id=>({discarded:lost && id===2})},
          scripting: {executeScript:async ({target})=>[{
            result: target.tabId===1 ? "first" : changed ? "different" : "second"
          }]}
        };
        const check = () => """
            + expression
            + """;
        const ok = await check();
        lost = true;
        const discarded = await check();
        lost = false;
        changed = true;
        const modified = await check();
        console.log(JSON.stringify([ok.form,discarded.form,modified.form]))
        """
        )
        result = json.loads(
            subprocess.check_output(["node", "--input-type=module", "-e", program], timeout=10)
        )
        self.assertEqual(result, [True, False, False])
