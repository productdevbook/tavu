#!/usr/bin/env python3
"""Compare two fresh Chromium profiles using local pages and a private DevTools pipe."""

import argparse
import contextlib
import http.server
import json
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

    def verify_reload(self):
        return self.js("""(async () => {
          const tabs = await chrome.tabs.query({});
          const saved = tabs.find(t => t.url?.includes('protect'));
          const before = await chrome.scripting.executeScript({target:{tabId:saved.id},
            func:()=>document.querySelector("textarea")?.value});
          const cold = tabs.find(t=>t.discarded);
          if (!cold) return {form:before[0].result === globalThis.expectedToken, reloaded:null};
          await chrome.tabs.update(cold.id, {active:true});
          for (let i=0;i<60;i++) {
            await new Promise(resolve=>setTimeout(resolve,100));
            const now = await chrome.tabs.get(cold.id);
            if (!now.discarded && now.status==='complete' && now.title==='ready')
              return {form:before[0].result === globalThis.expectedToken, reloaded:true};
          }
          return {form:before[0].result === globalThis.expectedToken, reloaded:false};
        })()""")


def trial(args, number, origin, output):
    with tempfile.TemporaryDirectory() as tmp, contextlib.ExitStack() as stack:
        browsers = []
        for enabled in [False, True] if number % 2 == 0 else [True, False]:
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
        for browser in browsers:
            status = browser.verify_reload()
            print(
                json.dumps({"trial": number + 1, "check": browser.mode, **status}),
                file=output,
                flush=True,
            )
            print(browser.mode, status, flush=True)
            if args.require_discard and browser.mode == "tavu" and status["reloaded"] is None:
                raise ValueError("No discarded tab to verify. Use more tabs or a longer stage.")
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
