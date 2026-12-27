"""Check the per-trial evidence and summarize a complete products latency experiment."""

import json
import math
from pathlib import Path
from statistics import median

from .idle import LOW_MEMORY


def check_group(rows, with_cpu):
    if not isinstance(rows, list) or len(rows) != 4:
        raise ValueError("Dört koşu gerekli")
    for r in rows:
        if with_cpu:
            cpu = r.get("cpu_seconds")
            if type(cpu) not in (int, float) or not math.isfinite(cpu) or cpu <= 0:
                raise ValueError("Geçersiz sunucu CPU süresi")
        elif "cpu_seconds" in r:
            raise ValueError("Eksik CPU ölçümü")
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
    summary = dict(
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

    if with_cpu:
        summary["cpu_us_per_request"] = round(sum(r["cpu_seconds"] for r in rows) * 1e6 / ok, 3)
        if summary["cpu_us_per_request"] <= 0:
            raise ValueError("CPU süresi ölçüm hassasiyetinin altında")
    return summary


def check_commands(data):
    names = data["trials"]["1"]
    variants = {runtime: runtime + " " + flag for runtime, flag in LOW_MEMORY.items()}
    stride = "node+stride " + LOW_MEMORY["node"] in names
    suffix = "+stride" if stride else "+source"
    combined = "node" + suffix + " " + LOW_MEMORY["node"] in names
    source = combined or "node+source" in names
    if source:
        variants = {
            r: r + suffix + (" " + flag if combined else "") for r, flag in LOW_MEMORY.items()
        }
    if "commands" not in data and not combined:
        return variants, False
    commands = data.get("commands")
    if (
        not isinstance(commands, dict)
        or not all(isinstance(v, list) and v for v in commands.values())
        or variants["node"] not in commands
    ):
        raise ValueError("Eksik komut bilgisi")
    original = "example/full.cjs" if stride else "example/products.cjs"
    target = commands[variants["node"]][-1] if source else original
    if not isinstance(target, str) or not target or (source and Path(target) == Path(original)):
        raise ValueError("Geçersiz dönüşüm yolu")
    expected = {r: [r, LOW_MEMORY[r], original] if stride else [r, original] for r in variants}
    for r, name in variants.items():
        flags = [LOW_MEMORY[r]] if combined or not source else []
        expected[name] = [r, *flags, target]
    if commands != expected:
        raise ValueError("Ölçülen komutlar adaylarla uyuşmuyor")
    return variants, True


def verify(data):
    groups = data["trials"]
    if set(groups) != {"1", "16", "64"} or set(data["summary"]) != set(groups):
        raise ValueError("Eksik yük düzeyi")
    variants, with_cpu = check_commands(data)
    expected = set(variants) | set(variants.values())
    comparisons = []
    for workers, entries in groups.items():
        if set(entries) != expected or set(data["summary"][workers]) != expected:
            raise ValueError("Komut listeleri farklı")
        results = {name: check_group(rows, with_cpu) for name, rows in entries.items()}
        if results != data["summary"][workers]:
            raise ValueError("Ham ölçümler kaydedilen özeti doğrulamıyor")
        for runtime, variant in variants.items():
            a, b = results[runtime], results[variant]
            wins = sum(
                y["ok"] / y["seconds"] > x["ok"] / x["seconds"]
                for x, y in zip(entries[runtime], entries[variant], strict=True)
            )
            cpu = {}
            if with_cpu:
                cpu["cpu_change_pct"] = round(
                    100 * (b["cpu_us_per_request"] / a["cpu_us_per_request"] - 1), 2
                )
            comparisons.append(
                dict(
                    **cpu,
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
        baseline="full-table" if "node+stride " + LOW_MEMORY["node"] in expected else "original",
        ok=sum(r["ok"] for group in data["summary"].values() for r in group.values()),
        comparisons=comparisons,
    )


def command(args):
    try:
        result = verify(json.loads(args.report.read_text()))
    except (AttributeError, KeyError, TypeError, ArithmeticError, IndexError) as error:
        raise ValueError("Eksik veya bozuk gecikme raporu") from error
    if args.json:
        print(json.dumps(result, indent=2))
        return
    if result["baseline"] == "full-table":
        print("Referans · Aynı çalıştırıcı ayarlarıyla tüm satırları tutan JSON önbelleği")
    print(f"Doğrulanan yanıt sayısı {result['ok']} · Değişimler yüzde olarak gösterilir")
    print("Eşzamanlı   İstek/sn   CPU/istek   Tepe PSS      p99   Hızlı tur   Aday")
    for row in result["comparisons"]:
        cpu = f"{row['cpu_change_pct']:+.2f}" if "cpu_change_pct" in row else "—"
        print(
            f"{row['concurrency']:>9} {row['rps_change_pct']:>10.2f} {cpu:>11} "
            f"{row['pss_change_pct']:>10.2f} {row['p99_change_pct']:>8.2f} "
            f"{row['faster_trials']:>9}/4   {row['variant']}"
        )


def add_latency(commands):
    p = commands.add_parser(
        "latency-report", help="Üç yük düzeyinde hız, bellek ve gecikmeyi karşılaştır"
    )
    p.add_argument("report", type=Path)
    p.add_argument("--json", action="store_true")
    p.set_defaults(handler=command)
