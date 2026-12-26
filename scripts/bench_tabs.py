#!/usr/bin/env python3
"""Compare two fresh Chromium profiles using local pages and a private DevTools pipe."""

import argparse
import contextlib
import http.server
import json
import math
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tavu_core.chromium import Chromium  # noqa: E402

PAGE = b"""<!doctype html><meta charset=utf-8><title>Test</title>
<h1>Local page</h1><p>Background activity</p>
<script>
const params = new URLSearchParams(location.search);
if (params.has('protect')) {
  const box = document.createElement('textarea');
  box.value = crypto.randomUUID();
  document.body.append(box);
}
const data = new Uint8Array(12 * 1024 * 1024);
for (let i=0; i<data.length; i+=4096) data[i] = i / 4096;
let v = 1;
setInterval(() => {
  for (let i=0; i<200000; i++) v = (Math.imul(v,1664525) + 1013904223)|0;
  data[(v>>>0)%data.length] = v;
}, 1000);
document.title = 'ready';
</script>"""


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(PAGE)))
        self.end_headers()
        self.wfile.write(PAGE)

    def log_message(self, *args):
        pass


class Browser(Chromium):
    def __init__(self, path, root, origin, enabled):
        self.buffer = b""
        self.seq = 0
        self.origin = origin
        self.mode = "tavu" if enabled else "baseline"
        extension = root / "extension"
        shutil.copytree(ROOT / "tabs", extension)
        manifest = json.loads((extension / "manifest.json").read_text())
        # Only the test copy has a pre-granted loopback host and a controller.
        manifest["host_permissions"] = ["http://127.0.0.1/*"]
        (extension / "manifest.json").write_text(json.dumps(manifest))
        (extension / "control.html").write_text("<!doctype html><title>Control</title>")
        super().__init__(
            path,
            root,
            [f"--load-extension={extension}", f"--disable-extensions-except={extension}"],
        )
        try:
            end = time.monotonic() + 15
            while True:
                infos = self.call("Target.getTargets")["targetInfos"]
                worker = next(
                    (
                        t
                        for t in infos
                        if t["type"] == "service_worker" and t["url"].endswith("/worker.js")
                    ),
                    None,
                )
                if worker:
                    break
                if time.monotonic() > end:
                    raise RuntimeError(f"No extension worker: {infos}")
                time.sleep(0.2)
            url = worker["url"].rsplit("/", 1)[0] + "/control.html"
            target = self.call("Target.createTarget", {"url": url})["targetId"]
            self.session = self.call(
                "Target.attachToTarget", {"targetId": target, "flatten": True}
            )["sessionId"]
            for _ in range(50):
                if (
                    self.js("!!globalThis.chrome?.tabs")
                    and self.js("document.readyState") == "complete"
                ):
                    break
                time.sleep(0.1)
            config = {"sites": [origin] if enabled else [], "keep": 6, "minutes": 1}
            self.js(f"chrome.storage.local.set({json.dumps(config)})")
        except Exception:
            self.close()
            print((root / "log").read_text()[-1200:], file=sys.stderr)
            raise

    def js(self, code):
        result = self.call(
            "Runtime.evaluate",
            dict(expression=code, awaitPromise=True, returnByValue=True),
            self.session,
        )
        if "exceptionDetails" in result:
            raise RuntimeError(result["exceptionDetails"])
        return result["result"].get("value")

    def add(self, first, amount):
        for i in range(first, first + amount):
            url = f"{self.origin}/?page={i}" + ("&protect" if i == 0 else "")
            self.js(f"chrome.tabs.create({{url:{json.dumps(url)},active:false}}).then(t=>t.id)")
            time.sleep(0.045)

        if first == 0:
            # Every document creates a new token. A reload cannot recreate the
            # original value even if the replacement form looks identical.
            for _ in range(60):
                self.token = self.js("""(async () => {
                  const saved = (await chrome.tabs.query({})).find(t => t.url?.includes('protect'));
                  if (!saved || saved.status !== "complete") return null;
                  const [r] = await chrome.scripting.executeScript({target:{tabId:saved.id},
                    func:()=>document.querySelector("textarea")?.value});
                  return r?.result;
                })()""")
                if self.token:
                    break
                time.sleep(0.1)
            else:
                raise ValueError("No initial form token")
            self.js(f"globalThis.expectedToken = {json.dumps(self.token)}")

    def snapshot(self):
        tabs = self.js("""(async () => {
          const tabs = (await chrome.tabs.query({})).filter(t=>t.url?.startsWith('http://127.0.0.1:'));
          const key = (await chrome.storage.session.get("scanCursor")).scanCursor;
          const cursor = !!key && Number.isInteger(key.id) && Number.isFinite(key.lastAccessed);
          return {cursor, tabs: tabs.length, discarded: tabs.filter(t=>t.discarded).length,
            loaded: tabs.filter(t=>!t.discarded && t.status==='complete').length,
            protected: tabs.some(t=>t.url.includes("protect") && !t.discarded)}
        })()""")
        return {**tabs, **self.resources()}

    def discarded_url(self):
        return self.js("""(async () => {
          const tabs = await chrome.tabs.query({discarded:true});
          return tabs.find(t => t.url?.startsWith("http://127.0.0.1:") &&
            !t.url.includes("protect"))?.url ?? null;
        })()""")

    def verify_reload(self, url):
        self.js(f"globalThis.returnUrl = {json.dumps(url)}")
        return self.js("""(async () => {
          const tabs = await chrome.tabs.query({});
          const saved = tabs.find(t => t.url?.includes('protect'));
          async function formIntact() {
            if (!saved || (await chrome.tabs.get(saved.id)).discarded) return false;
            const [r] = await chrome.scripting.executeScript({target:{tabId:saved.id},
              func:()=>document.querySelector("textarea")?.value});
            return !!globalThis.expectedToken && r.result === globalThis.expectedToken;
          }
          const before = await formIntact();
          if (!globalThis.returnUrl) return {form:before, reloaded:null, activation_ms:null};
          const target = tabs.find(t => t.url === globalThis.returnUrl);
          if (!target || target.active) throw Error("No matching background tab");
          const id = target.id;
          const cold = target.discarded;
          let started;
          const elapsed = await new Promise((resolve, reject) => {
            let checking = false, pending = false, finished = false;
            const timer = setTimeout(() => finish(null), 8000);
            function finish(value, error) {
              if (finished) return;
              finished = true;
              clearTimeout(timer);
              chrome.tabs.onUpdated.removeListener(onUpdated);
              chrome.tabs.onActivated.removeListener(onActivated);
              if (error) reject(error); else resolve(value);
            }
            async function check() {
              if (finished) return;
              if (checking) { pending = true; return; }
              checking = true;
              try {
                const tab = await chrome.tabs.get(id);
                if (!tab.active || tab.discarded || tab.status !== "complete" ||
                    tab.url !== target.url || tab.title !== "ready") return;
                const [r] = await chrome.scripting.executeScript({
                  target: {tabId:id}, args:[target.url],
                  func:expected => location.href === expected && document.readyState === "complete"
                    && document.visibilityState === "visible" && document.title === "ready"
                });
                if (r.result) finish(performance.now()-started);
              } catch (error) { finish(null,error); }
              finally {
                checking = false;
                if (pending) { pending = false; void check(); }
              }
            }
            function onUpdated(key) { if (key === id) void check(); }
            function onActivated(info) { if (info.tabId === id) void check(); }
            chrome.tabs.onUpdated.addListener(onUpdated);
            chrome.tabs.onActivated.addListener(onActivated);
            started = performance.now();
            chrome.tabs.update(id, {active:true}).then(check, error => finish(null,error));
          });
          const now = await chrome.tabs.get(id);
          const active = elapsed !== null && now.active && !now.discarded && now.url === target.url;
          return {form:before && await formIntact(), reloaded:cold ? active : null, active,
            activation_ms:elapsed === null ? null : Math.round(elapsed*1000)/1000};
        })()""")


def trial(args, number, origin, output):
    with tempfile.TemporaryDirectory() as tmp, contextlib.ExitStack() as stack:
        browsers = []
        tavu_first = (args.first == "tavu") != bool(number % 2)
        for enabled in (tavu_first, not tavu_first):
            profile = Path(tmp) / str(enabled)
            profile.mkdir()
            browser = Browser(args.chrome, profile, origin, enabled)
            stack.callback(browser.close)
            browsers.append(browser)
        print(f"Trial {number + 1}, {browsers[0].version}", flush=True)
        started = time.monotonic()
        for stage in range(args.stages):
            for browser in browsers:
                browser.add(stage * args.batch, args.batch)
            start = time.monotonic()
            for step in range(1, args.seconds // args.interval + 1):
                time.sleep(max(0, start + step * args.interval - time.monotonic()))
                row = {
                    "trial": number + 1,
                    "stage": stage + 1,
                    "started_first": browsers[0].mode,
                    "elapsed": round(time.monotonic() - started, 2),
                    "stage_seconds": step * args.interval,
                    "version": browsers[0].version,
                }
                for browser in browsers:
                    sample = browser.snapshot()
                    row[browser.mode] = sample
                    if not sample["protected"] or sample["tabs"] != (stage + 1) * args.batch:
                        raise ValueError(f"Tab visibility or form protection failed: {row}")
                print(json.dumps(row), file=output, flush=True)
                if step == 1 or step % 3 == 0 or step == args.seconds // args.interval:
                    print(
                        time.strftime("%T"),
                        "tabs",
                        row["baseline"]["tabs"],
                        "discarded",
                        row["tavu"]["discarded"],
                        "anon MiB",
                        *(round(row[m]["anon_rss_kib"] / 1024) for m in ("baseline", "tavu")),
                        flush=True,
                    )
        url = next(browser for browser in browsers if browser.mode == "tavu").discarded_url()
        for browser in browsers:
            status = browser.verify_reload(url)
            print(
                json.dumps({"trial": number + 1, "check": browser.mode, **status}),
                file=output,
                flush=True,
            )
            print(browser.mode, status, flush=True)
            if args.require_discard and browser.mode == "tavu" and status["reloaded"] is None:
                raise ValueError("No discarded tab to verify. Use more tabs or a longer stage.")
            elapsed = status["activation_ms"]
            if url and (
                not status["active"]
                or (status["reloaded"] is True) != (browser.mode == "tavu")
                or type(elapsed) not in (int, float)
                or not math.isfinite(elapsed)
                or elapsed <= 0
            ):
                raise ValueError(f"Unmatched activation: {status}")
            if not status["form"] or status["reloaded"] is False:
                raise ValueError("Reactivation failed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chrome", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--seconds", type=int, default=400, help="Seconds per stage")
    parser.add_argument("--stages", type=int, default=3)
    parser.add_argument("--batch", type=int, default=12)
    parser.add_argument("--trials", type=int, default=2)
    parser.add_argument(
        "--first",
        choices=["baseline", "tavu"],
        default="baseline",
        help="Profile launched first in trial 1. Every subsequent trial reverses the order.",
    )
    parser.add_argument("--interval", type=int, default=20)
    parser.add_argument(
        "--require-discard", action="store_true", help="Fail if no Tavu tab was reactivated"
    )
    args = parser.parse_args()
    args.chrome = args.chrome.resolve()
    if min(args.interval, args.trials, args.batch, args.stages) < 1 or args.seconds < args.interval:
        parser.error("Use positive settings and at least one sample per stage")
    with (
        args.out.open("x") as output,
        http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server,
    ):
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            for number in range(args.trials):
                trial(args, number, f"http://127.0.0.1:{server.server_port}", output)
        finally:
            server.shutdown()


if __name__ == "__main__":
    main()
