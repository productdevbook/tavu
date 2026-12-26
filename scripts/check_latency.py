"""Check the per-trial evidence and summarize a complete products latency experiment."""

import argparse
import json
import math
from pathlib import Path
from statistics import median


def check_group(rows):
    if not isinstance(rows, list) or len(rows) != 4:
        raise ValueError("Dört koşu gerekli")
    for r in rows:
        for field in ("ok", "pss_peak_kib", "rss_peak_kib"):
            if type(r[field]) is not int or r[field] <= 0:
                raise ValueError(f"Geçersiz ölçüm — {field}")
        if type(r["errors"]) is not int or r["errors"] != 0:
            raise ValueError("Yanıt doğrulaması başarısız")
        if type(r["seconds"]) not in (int, float) or not 5 <= r["seconds"] <= 10.5:
            raise ValueError("Geçersiz süre")
        values = [r["latency_us"][k] for k in ("p50", "p95", "p99", "max")]
        if (
            any(type(v) is not int or v <= 0 for v in values)
            or sorted(values) != values
            or values[-1] > math.ceil(r["seconds"] * 1e6)
        ):
            raise ValueError("Tutarsız gecikme")
    ok = sum(r["ok"] for r in rows)
    return dict(
        ok=ok,
        errors=0,
        rps=round(ok / sum(r["seconds"] for r in rows), 1),
        median_peak_pss_mib=round(median(r["pss_peak_kib"] / 1024 for r in rows), 2),
        max_rss_mib=round(max(r["rss_peak_kib"] for r in rows) / 1024, 2),
        median_trial_latency_us={
            k: median(r["latency_us"][k] for r in rows) for k in ("p50", "p95", "p99")
        },
        max_latency_us=max(r["latency_us"]["max"] for r in rows),
    )


def verify(data):
    groups = data["trials"]
    if set(groups) != {"1", "16", "64"} or set(data["summary"]) != set(groups):
        raise ValueError("Eksik yük düzeyi")
    variants = {"node": "node --optimize-for-size", "bun": "bun --smol"}
    if "node+source" in groups["1"]:
        variants = {r: r + "+source" for r in variants}
    expected = set(variants) | set(variants.values())
    comparisons = []
    for workers, entries in groups.items():
        if set(entries) != expected or set(data["summary"][workers]) != expected:
            raise ValueError("Komut listeleri farklı")
        results = {name: check_group(rows) for name, rows in entries.items()}
        if results != data["summary"][workers]:
            raise ValueError("Ham ölçümler kaydedilen özeti doğrulamıyor")
        for runtime, variant in variants.items():
            a, b = results[runtime], results[variant]
            wins = sum(
                y["ok"] / y["seconds"] > x["ok"] / x["seconds"]
                for x, y in zip(entries[runtime], entries[variant], strict=True)
            )
            comparisons.append(
                dict(
                    concurrency=int(workers),
                    runtime=runtime,
                    variant=variant,
                    faster_trials=wins,
                    rps_change_pct=round(100 * (b["rps"] / a["rps"] - 1), 2),
                    pss_change_pct=round(
                        100 * (b["median_peak_pss_mib"] / a["median_peak_pss_mib"] - 1), 2
                    ),
                    p99_change_pct=round(
                        100
                        * (
                            b["median_trial_latency_us"]["p99"]
                            / a["median_trial_latency_us"]["p99"]
                            - 1
                        ),
                        2,
                    ),
                )
            )
    return dict(
        ok=sum(r["ok"] for group in data["summary"].values() for r in group.values()),
        comparisons=comparisons,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    try:
        result = verify(json.loads(args.report.read_text()))
    except (OSError, ValueError, TypeError, KeyError, ArithmeticError) as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
