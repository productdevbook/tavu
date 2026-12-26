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
        "chromium/v1": "Tavu 1.0 · Chrome ve 100 sekme",
        "node-v1": "Tavu 1.0 · Node.js dizi kopyalama",
        "scanner": "Tavu 1.0 · ELF tarama maliyeti",
        "archive": "Tavu 1.0 · JAR arşivi yazma",
        "chromium/hundred": "Kurulu Chrome · 100 sekme, 4 site",
        "chromium/hundred-repeat": "100 sekme · Paketle tekrar",
        "chromium/series/48-4": "Chrome · 48 sekme, 4 site",
        "chromium/series/24-3": "Chrome · 24 sekme, 3 site",
        "chromium/series/24-24": "Chrome · 24 sekme, 24 site",
        "chromium/stable": "Kurulu Chrome · 24 sekme, 3 site",
        "tabs-summary": "Sekme uzantısı · 40 dakika",
        "javap": "OpenJDK · javap",
        "javap-batch": "OpenJDK · 10 sınıflık gruplar",
        "pixels-stripped": "ELF · Sembol dosyası olmadan",
        "pixels-recovered": "ELF · Ayrı sembol dosyasıyla",
        "pixels-profile": "ELF · Birden fazla girdiden öğrenen sürüm",
        "pixels-combined": "ELF · Piksel karşılaştırma ve bellek ayarı",
        "pixels": "ELF · Piksel karşılaştırma, ilk deney",
        "sort-workers": "GNU sort · İş parçacığı sayısı",
        "histogram": "OpenMP · Renk histogramı",
        "node-verified": "Node.js · 11.000 ve 16.000 kayıt",
        "service": "Node.js · 3 yerel HTTP isteği",
        "sum-cjs": "Node.js · Sayıların toplamı",
        "node-scoped": "Node.js · Derlenmiş çalıştırıcı",
        "python": "Python · Liste oluşturma",
        "sum-py": "Python · Sayıların toplamı",
        "jar": "Java · Örnek JAR",
        "wasm": "WebAssembly · Örnek modül",
        "rows-node-profile": "Node.js · CPU profili",
        "rows-python-profile": "Python · CPU profili",
        "analysis": "Ortak işlemlerin taranması",
    }
    names.update(
        {
            "real/joint/" + k: "Linux · " + k
            for k in ("gzip", "sort", "mawk", "sed", "zstd", "bzip2")
        }
    )
    names.update(
        {
            "real/stripped/" + k: "Sembolsüz Linux · " + k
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
    (ROOT / "docs/sonuclar.html").write_text(html, encoding="utf-8")
    print(len(reports), "reports")


if __name__ == "__main__":
    main()
