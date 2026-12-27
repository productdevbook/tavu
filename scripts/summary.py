#!/usr/bin/env python3
"""Regenerate the report snapshot from locally collected benchmark files."""

import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tavu_core.report import page  # noqa: E402

DATA = ROOT / "benchmarks"


def summarize_tabs():
    rows = [json.loads(row) for row in (DATA / "tabs.jsonl").read_text().splitlines()]
    result = []
    for trial in (1, 2):
        for stage in (1, 2, 3):
            values = [r for r in rows if r["trial"] == trial and r.get("stage") == stage]
            if [r["stage_seconds"] for r in values] != list(range(20, 401, 20)):
                raise ValueError("Incomplete tab trial")
            if not all(r[mode]["protected"] for r in values for mode in ("baseline", "tavu")):
                raise ValueError("Form tab discarded")

            def median(mode):
                return statistics.median(r[mode]["anon_rss_kib"] for r in values[-6:])

            result.append(
                dict(
                    trial=trial,
                    tabs=values[-1]["baseline"]["tabs"],
                    discarded=values[-1]["tavu"]["discarded"],
                    baseline_kib=median("baseline"),
                    extension_kib=median("tavu"),
                )
            )
    checks = [r for r in rows if "check" in r]
    if len(checks) != 4 or not all(
        r["form"] and (r["check"] == "baseline" or r["reloaded"] is True) for r in checks
    ):
        raise ValueError("Missing or failed reload checks")
    return dict(tab_stages=result, checks_passed=True)


def main():
    tabs = summarize_tabs()
    names = {
        "chromium/v1": "Tavu 1.0 · Chrome with 100 tabs",
        "node-v1": "Tavu 1.0 · Node.js array copying",
        "scanner": "Tavu 1.0 · ELF scanning cost",
        "archive": "Tavu 1.0 · Writing a JAR archive",
        "chromium/hundred": "Installed Chrome · 100 tabs, 4 sites",
        "chromium/hundred-repeat": "100 tabs · Repeat with the package",
        "chromium/series/48-4": "Chrome · 48 tabs, 4 sites",
        "chromium/series/24-3": "Chrome · 24 tabs, 3 sites",
        "chromium/series/24-24": "Chrome · 24 tabs, 24 sites",
        "chromium/stable": "Installed Chrome · 24 tabs, 3 sites",
        "tabs-summary": "Tab extension · 40 minutes",
        "javap": "OpenJDK · javap",
        "javap-batch": "OpenJDK · Groups of 10 classes",
        "pixels-stripped": "ELF · Without a symbol file",
        "pixels-recovered": "ELF · With a separate symbol file",
        "pixels-profile": "ELF · Training on multiple inputs",
        "pixels-combined": "ELF · Pixel comparison and memory tuning",
        "pixels": "ELF · Pixel comparison, first experiment",
        "sort-workers": "GNU sort · Thread count",
        "histogram": "OpenMP · Color histogram",
        "node-verified": "Node.js · 11,000 and 16,000 records",
        "service": "Node.js · 3 local HTTP requests",
        "sum-cjs": "Node.js · Sum of numbers",
        "node-scoped": "Node.js · Compiled launcher",
        "python": "Python · List construction",
        "sum-py": "Python · Sum of numbers",
        "jar": "Java · Sample JAR",
        "wasm": "WebAssembly · Sample module",
        "rows-node-profile": "Node.js · CPU profile",
        "rows-python-profile": "Python · CPU profile",
        "analysis": "Scanning for common operations",
    }
    names.update(
        {
            "real/joint/" + k: "Linux · " + k
            for k in ("gzip", "sort", "mawk", "sed", "zstd", "bzip2")
        }
    )
    names.update(
        {
            "real/stripped/" + k: "Stripped Linux · " + k
            for k in ("gzip", "sort", "mawk", "sed", "zstd", "bzip2")
        }
    )
    reports = [
        (
            title,
            tabs if stem == "tabs-summary" else json.loads((DATA / (stem + ".json")).read_text()),
        )
        for stem, title in names.items()
    ]
    html = page(reports)
    (DATA / "tabs-summary.json").write_text(json.dumps(tabs, indent=2) + "\n")
    (ROOT / "docs/results.html").write_text(html, encoding="utf-8")
    print(len(reports), "reports")


if __name__ == "__main__":
    main()
