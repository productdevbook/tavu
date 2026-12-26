"""Summarize complete rotating HTTP trials without executing the measured commands."""

import json
import math
from collections import defaultdict
from pathlib import Path
from statistics import median

DURATIONS = (30, 90, 180)
VARIANTS = [
    ["node", "server.cjs"],
    ["node", "optimized.cjs"],
    ["bun", "server.cjs"],
    ["bun", "optimized.cjs"],
    ["bun", "--smol", "optimized.cjs"],
    ["node", "products.cjs"],
    ["node", "--optimize-for-size", "products.cjs"],
    ["bun", "products.cjs"],
    ["bun", "--smol", "products.cjs"],
]


def validate_trial(row):
    block = row["block"]
    if type(block) is not int or block < 0 or row["argv"] not in VARIANTS:
        raise ValueError("Bilinmeyen komut veya blok")
    duration = DURATIONS[block % len(DURATIONS)]
    route = "products" if row["argv"][-1] == "products.cjs" else "batch"
    if row["route"] != route or type(row["errors"]) is not int or row["errors"]:
        raise ValueError("İstekler hatalı veya yük türü tutarsız")
    for key in ("started", "ok", "start_pss_kib", "end_pss_kib", "peak_pss_kib"):
        if type(row[key]) is not int or row[key] <= 0:
            raise ValueError(f"Pozitif tamsayı bekleniyor — {key}")
    for key in ("seconds", "cpu_seconds"):
        if type(row[key]) not in (int, float) or not math.isfinite(row[key]) or row[key] <= 0:
            raise ValueError(f"Geçersiz süre — {key}")
    if not duration <= row["seconds"] <= duration + 6:
        raise ValueError("Yük süresi tutarsız")
    history = row["pss_kib"]
    if (
        not isinstance(history, list)
        or not history
        or any(type(v) is not int or v <= 0 for v in history)
    ):
        raise ValueError("PSS örnekleri geçersiz")
    if (
        history[0] != row["start_pss_kib"]
        or max(max(history), row["end_pss_kib"]) > row["peak_pss_kib"]
    ):
        raise ValueError("PSS değerleri tutarsız")


def summarize(log):
    blocks = defaultdict(dict)
    for line_no, line in enumerate(log, 1):
        try:
            row = json.loads(line)
            validate_trial(row)
            group = blocks[row["block"]]
            command = tuple(row["argv"])
            if command in group:
                raise ValueError("Aynı blokta yinelenen komut")
            group[command] = row
        except (KeyError, ValueError, TypeError, OverflowError) as error:
            raise ValueError(f"Satır {line_no} — {error}") from error
    if not blocks:
        raise ValueError("Ölçüm kaydı yok")
    incomplete = []
    grouped = defaultdict(list)
    for block, group in sorted(blocks.items()):
        if len(group) != len(VARIANTS):
            incomplete.append(
                dict(block=block, missing=[v for v in VARIANTS if tuple(v) not in group])
            )
            continue
        grouped[DURATIONS[block % len(DURATIONS)]].append(group)
    rows = []
    for duration, groups in sorted(grouped.items()):
        for argv in VARIANTS:
            trials = [g[tuple(argv)] for g in groups]
            count = sum(t["ok"] for t in trials)
            rows.append(
                dict(
                    duration=duration,
                    argv=argv,
                    runs=len(trials),
                    ok=count,
                    rps=round(count / sum(t["seconds"] for t in trials), 2),
                    cpu_us=round(1e6 * sum(t["cpu_seconds"] for t in trials) / count, 2),
                    peak_pss_mib=round(median(t["peak_pss_kib"] for t in trials) / 1024, 2),
                    delta_pss_mib=round(
                        median(t["end_pss_kib"] - t["start_pss_kib"] for t in trials) / 1024, 2
                    ),
                )
            )
    return dict(blocks=len(blocks), incomplete=incomplete, rows=rows)


def command(a):
    with a.log.open(encoding="utf-8") as log:
        data = summarize(log)
    if a.json:
        print(json.dumps(data, indent=2))
        return
    for part in data["incomplete"]:
        print(
            f"Eksik blok {part['block']} · {len(part['missing'])} koşu eksik, blok değerlendirme dışında"
        )
    print("Süre   Tur  İstek/sn   CPU µs/istek   Tepe PSS    PSS farkı (MiB)  Komut")
    for r in data["rows"]:
        print(
            f"{r['duration']:>3}s  {r['runs']:>4} {r['rps']:>10.1f} {r['cpu_us']:>13.2f} {r['peak_pss_mib']:>10.2f} {r['delta_pss_mib']:>+12.2f}        {' '.join(r['argv'])}"
        )


def add_soak(commands):
    p = commands.add_parser("soak-report", help="Dayanıklılık deneyi JSONL kaydını özetle")
    p.add_argument("log", type=Path)
    p.add_argument("--json", action="store_true")
    p.set_defaults(handler=command)
