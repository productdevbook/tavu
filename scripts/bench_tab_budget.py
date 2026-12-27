#!/usr/bin/env python3
"""Compare the desktop tab budget on and off in one patched Chromium binary."""

import argparse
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


def trial(program, port, enabled, seconds):
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        profile = root / "profile"
        profile.mkdir()
        state = profile / "Local State"
        pref = {"state": 2, "aggressiveness": 1}
        state.write_text(json.dumps({"performance_tuning": {"high_efficiency_mode": pref}}))
        flag = "enable" if enabled else "disable"
        browser = Chromium(program, root, [f"--{flag}-features=TavuTabBudget"])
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
    args = parser.parse_args()
    program = resolve_command([args.browser])[0]
    args.output.mkdir()
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            for index, enabled in enumerate(
                [False, True] if args.smoke else [False, True, True, False]
            ):
                result = trial(program, server.server_port, enabled, 1 if args.smoke else 705)
                result["smoke"] = args.smoke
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
