#!/usr/bin/env python3
"""Compare the desktop tab budget on and off in one patched Chromium binary."""

import argparse
import hashlib
import http.server
import json
import statistics
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tavu_core.chromium import Chromium, Handler, page_titles
from tavu_core.optimize import resolve_command


def build_identity(program):
    """Include Chromium's engine when the executable is an app bundle shim."""
    program = Path(program).resolve()
    files = {"binary_sha256": program}
    contents = program.parent.parent
    if program.parent.name == "MacOS" and contents.name == "Contents":
        name = f"{contents.parent.stem} Framework"
        framework = contents / "Frameworks" / f"{name}.framework" / "Versions/Current" / name
        if not framework.is_file():
            raise ValueError(f"Missing browser framework: {framework}")
        files["framework_sha256"] = framework
    identity = {}
    for key, path in files.items():
        with path.open("rb") as stream:
            identity[key] = hashlib.file_digest(stream, "sha256").hexdigest()
    return identity


class TrackingHandler(Handler):
    def do_GET(self):
        if self.path.startswith("/?") and self.path[2:].isdigit():
            self.server.requests.append((time.monotonic(), int(self.path[2:])))
        super().do_GET()


def feature_flags(enabled, release_renderers):
    disabled = [] if enabled else ["TavuTabBudget"]
    if release_renderers:
        disabled.append("TransientKeepAlivePolicy")
    flags = ["--enable-features=TavuTabBudget"] if enabled else []
    if disabled:
        flags.append("--disable-features=" + ",".join(disabled))
    return flags


def shutdown_histograms(browser):
    names = (
        "BrowserRenderProcessHost.FastShutdownIfPossible.DelayReason",
        "Discarding.AttemptFastKillForDiscardResult",
        "Discarding.DiscardTabOutcome",
    )
    return {
        name: [
            bucket
            for hist in browser.call("Browser.getHistograms", {"query": name})["histograms"]
            if hist["name"] == name
            for bucket in hist["buckets"]
        ]
        for name in names
    }


def restore(browser, url, index, original):
    def lookup():
        targets = browser.call("Target.getTargets")["targetInfos"]
        return next(t for t in targets if t["type"] == "page" and t["url"] == url)

    start = time.monotonic()
    browser.call("Target.activateTarget", {"targetId": lookup()["targetId"]})
    while True:
        target = lookup()
        if target["title"].startswith(f"ready-{301 + index}/"):
            break
        if time.monotonic() - start > 20:
            raise TimeoutError("Tab did not return")
        time.sleep(0.05)
    session = browser.call(
        "Target.attachToTarget", {"targetId": target["targetId"], "flatten": True}
    )["sessionId"]
    try:
        result = browser.call(
            "Runtime.evaluate",
            {
                "expression": """new Promise(resolve => requestAnimationFrame(() =>
                   requestAnimationFrame(() => resolve([document.wasDiscarded,
                     document.title, document.visibilityState, location.href,
                     document.querySelector("main")?.childElementCount,
                     window.data?.[4096], window.data?.length]))))""",
                "returnByValue": True,
                "awaitPromise": True,
            },
            session,
        )["result"].get("value")
        if not result or result[2:] != ["visible", url, 300, index + 1, 8 * 1024 * 1024]:
            raise ValueError(f"Tab {index} failed content verification")
        return {
            "seconds": time.monotonic() - start,
            "discarded": result[0],
            "reloaded": result[1] != original,
        }
    finally:
        browser.call("Target.detachFromTarget", {"sessionId": session})


def trial(program, server, enabled, seconds, release_renderers=False):
    port = server.server_port
    server.requests = []
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        profile = root / "profile"
        profile.mkdir()
        state = profile / "Local State"
        pref = {"state": 2, "aggressiveness": 1}
        state.write_text(json.dumps({"performance_tuning": {"high_efficiency_mode": pref}}))
        flag = "enable" if enabled else "disable"
        flags = feature_flags(enabled, release_renderers)
        browser = Chromium(program, root, flags)
        try:
            pages = {}
            expected = {}
            for i in range(12):
                url = f"http://site{i}.test:{port}/?{i}"
                target = browser.call("Target.createTarget", {"url": url, "background": True})
                key = target["targetId"]
                pages[key] = url
                expected[key] = f"ready-{301 + i}"
            deadline = time.monotonic() + 60
            while not (titles := page_titles(browser, expected)):
                if time.monotonic() > deadline:
                    raise TimeoutError("Fixture load timed out")
                time.sleep(0.05)
            samples = []
            start = time.monotonic()
            while True:
                elapsed = time.monotonic() - start
                samples.append({"elapsed": elapsed, **browser.resources()})
                if elapsed >= seconds:
                    break
                time.sleep(min(5, seconds - elapsed))
            histograms = shutdown_histograms(browser)
            activation = time.monotonic()
            returns = [
                restore(browser, url, i, titles[key]) for i, (key, url) in enumerate(pages.items())
            ]
        finally:
            browser.close()
        if (
            json.loads(state.read_text())["performance_tuning"]["high_efficiency_mode"]["state"]
            != 2
        ):
            raise ValueError("Memory Saver preference was not preserved")
        metric = "footprint_kib" if sys.platform == "darwin" else "anon_rss_kib"
        return dict(
            version=browser.version,
            requested=flag,
            flags=flags,
            shutdown_histograms=histograms,
            requests=[
                dict(
                    tab=tab,
                    elapsed=timestamp - start,
                    phase=(
                        "load"
                        if timestamp < start
                        else "idle"
                        if timestamp < activation
                        else "return"
                    ),
                )
                for timestamp, tab in sorted(server.requests)
            ],
            samples=samples,
            memory=metric,
            final_median_kib=statistics.median(
                row[metric] for row in samples if row["elapsed"] >= seconds - 30
            ),
            returns=returns,
            discarded=sum(item["discarded"] for item in returns),
            reloaded=sum(item["reloaded"] for item in returns),
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("browser")
    parser.add_argument("output", type=Path)
    parser.add_argument("--smoke", action="store_true", help="Only check the harness and pages")
    parser.add_argument(
        "--release-renderers",
        action="store_true",
        help="Disable TransientKeepAlivePolicy in both arms of the comparison",
    )
    args = parser.parse_args()
    program = resolve_command([args.browser])[0]
    identity = build_identity(program)
    args.output.mkdir()
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), TrackingHandler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            first = args.release_renderers
            order = [first, not first]
            if not args.smoke:
                order += order[::-1]
            for index, enabled in enumerate(order):
                result = trial(
                    program, server, enabled, 1 if args.smoke else 705, args.release_renderers
                )
                result["smoke"] = args.smoke
                if build_identity(program) != identity:
                    raise ValueError("Chromium build changed during measurement")
                result.update(identity)
                path = args.output / f"{index}-{result['requested']}.json"
                path.write_text(json.dumps(result, indent=2) + "\n")
                print(
                    path,
                    result["discarded"],
                    "discarded,",
                    result["reloaded"],
                    "reloaded",
                    flush=True,
                )
        finally:
            server.shutdown()


if __name__ == "__main__":
    main()
