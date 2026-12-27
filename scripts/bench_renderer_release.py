#!/usr/bin/env python3
"""Isolate renderer retention after explicit discards in disposable Chromium profiles."""

import argparse
import http.server
import json
import statistics
import tempfile
import threading
import time
from pathlib import Path

from bench_tab_budget import (
    Chromium,
    Handler,
    build_identity,
    feature_flags,
    page_titles,
    resolve_command,
    restore,
    shutdown_histograms,
)


def discard(browser, urls):
    deadline = time.monotonic() + 10
    while True:
        targets = browser.call("Target.getTargets")["targetInfos"]
        worker = next(
            (
                t
                for t in targets
                if t["type"] == "service_worker" and t["url"].endswith("/tavu_probe.js")
            ),
            None,
        )
        if worker:
            break
        if time.monotonic() > deadline:
            raise TimeoutError("Test extension unavailable. Use a developer build of Chromium.")
        time.sleep(0.1)
    session = browser.call(
        "Target.attachToTarget",
        {
            "targetId": worker["targetId"],
            "flatten": True,
        },
    )["sessionId"]
    try:
        # Only the exact four fixture URLs in this fresh profile qualify.
        expression = (
            """(async urls => {
            const tabs = await chrome.tabs.query({active:false});
            const targets = tabs.filter(t => urls.includes(t.url));
            if (new Set(targets.map(t=>t.url)).size !== urls.length ||
                targets.length !== urls.length) throw Error("Unexpected tabs");
            return Promise.all(targets.map(async t => (await chrome.tabs.discard(t.id)).discarded));
        })("""
            + json.dumps(urls)
            + ")"
        )
        result = browser.call(
            "Runtime.evaluate",
            {
                "expression": expression,
                "returnByValue": True,
                "awaitPromise": True,
            },
            session,
        )
        if result["result"].get("value") != [True] * len(urls):
            raise ValueError(f"Explicit discard failed: {result}")
    finally:
        browser.call("Target.detachFromTarget", {"sessionId": session})


def snapshot(browser):
    info = browser.call("SystemInfo.getProcessInfo")["processInfo"]
    return dict(renderers=sum(p["type"] == "renderer" for p in info), **browser.resources())


def trial(program, port, release):
    flags = feature_flags(False, release)
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        ext = root / "probe"
        ext.mkdir()
        (ext / "manifest.json").write_text(
            json.dumps(
                {
                    "manifest_version": 3,
                    "name": "Tavu local discard test",
                    "version": "1",
                    "permissions": ["tabs"],
                    "background": {"service_worker": "tavu_probe.js"},
                }
            )
        )
        (ext / "tavu_probe.js").write_text("chrome.runtime.onInstalled.addListener(()=>{});")
        browser = Chromium(program, root, [*flags, f"--load-extension={ext}"])
        try:
            pages = {}
            expected = {}
            for i in range(4):
                url = f"http://site{i}.test:{port}/?{i}"
                key = browser.call("Target.createTarget", {"url": url, "background": True})[
                    "targetId"
                ]
                pages[key] = url
                expected[key] = f"ready-{301 + i}"
            deadline = time.monotonic() + 30
            while not (titles := page_titles(browser, expected)):
                if time.monotonic() > deadline:
                    raise TimeoutError("Fixture load timed out")
                time.sleep(0.05)
            time.sleep(4)
            before = snapshot(browser)
            discard(browser, list(pages.values()))
            samples = []
            for _ in range(5):
                time.sleep(1)
                samples.append(snapshot(browser))
            histograms = shutdown_histograms(browser)
            returns = [
                restore(browser, url, i, titles[key]) for i, (key, url) in enumerate(pages.items())
            ]
            metric = "footprint_kib" if "footprint_kib" in before else "anon_rss_kib"
            return dict(
                version=browser.version,
                flags=flags,
                memory=metric,
                before=before,
                samples=samples,
                final_median_kib=statistics.median(s[metric] for s in samples[-3:]),
                shutdown_histograms=histograms,
                returns=returns,
            )
        finally:
            browser.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("browser")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    program = resolve_command([args.browser])[0]
    identity = build_identity(program)
    args.output.mkdir()
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            for index, release in enumerate([False, True, True, False]):
                result = trial(program, server.server_port, release)
                if build_identity(program) != identity:
                    raise ValueError("Chromium build changed during measurement")
                result.update(identity)
                path = args.output / f"{index}-{'release' if release else 'default'}.json"
                path.write_text(json.dumps(result, indent=2) + "\n")
                print(path, result["final_median_kib"] / 1024, "MiB", flush=True)
        finally:
            server.shutdown()


if __name__ == "__main__":
    main()
