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


def median_deviation(values):
    """Return a robust spread estimate in the input unit."""
    center = median(values)
    return median(abs(value - center) for value in values)


def trend_per_hour(trials, key):
    """Least-squares PSS trend for comparable trials, converted from KiB/s to MiB/h."""
    if len(trials) < 2:
        return None
    center = sum(row["started"] for row in trials) / len(trials)
    offsets = [row["started"] - center for row in trials]
    denominator = sum(value * value for value in offsets)
    if denominator == 0:
        return None
    average = sum(row[key] for row in trials) / len(trials)
    slope = sum(x * (row[key] - average) for x, row in zip(offsets, trials)) / denominator
    return round(slope * 3600 / 1024, 2)


def validate_trial(row):
    block = row["block"]
    if type(block) is not int or block < 0 or row["argv"] not in VARIANTS:
        raise ValueError("Unknown command or block")
    duration = DURATIONS[block % len(DURATIONS)]
    route = "products" if row["argv"][-1] == "products.cjs" else "batch"
    if row["route"] != route or type(row["errors"]) is not int or row["errors"]:
        raise ValueError("Failed requests or inconsistent load type")
    for key in ("started", "ok", "start_pss_kib", "end_pss_kib", "peak_pss_kib"):
        if type(row[key]) is not int or row[key] <= 0:
            raise ValueError(f"Expected a positive integer · {key}")
    for key in ("seconds", "cpu_seconds"):
        if type(row[key]) not in (int, float) or not math.isfinite(row[key]) or row[key] <= 0:
            raise ValueError(f"Invalid duration · {key}")
    if not duration <= row["seconds"] <= duration + 6:
        raise ValueError("Inconsistent load duration")
    history = row["pss_kib"]
    if (
        not isinstance(history, list)
        or not history
        or any(type(v) is not int or v <= 0 for v in history)
    ):
        raise ValueError("Invalid PSS samples")
    if (
        history[0] != row["start_pss_kib"]
        or max(max(history), row["end_pss_kib"]) > row["peak_pss_kib"]
    ):
        raise ValueError("Inconsistent PSS values")


def summarize(log):
    blocks = defaultdict(dict)
    for line_no, line in enumerate(log, 1):
        try:
            row = json.loads(line)
            validate_trial(row)
            group = blocks[row["block"]]
            command = tuple(row["argv"])
            if command in group:
                raise ValueError("Duplicate command in the same block")
            group[command] = row
        except (KeyError, ValueError, TypeError, OverflowError) as error:
            raise ValueError(f"Line {line_no} · {error}") from error
    if not blocks:
        raise ValueError("No measurements")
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
            peaks = [t["peak_pss_kib"] for t in trials]
            deltas = [t["end_pss_kib"] - t["start_pss_kib"] for t in trials]
            rows.append(
                dict(
                    duration=duration,
                    argv=argv,
                    runs=len(trials),
                    ok=count,
                    rps=round(count / sum(t["seconds"] for t in trials), 2),
                    cpu_us=round(1e6 * sum(t["cpu_seconds"] for t in trials) / count, 2),
                    peak_pss_mib=round(median(peaks) / 1024, 2),
                    peak_pss_mad_mib=round(median_deviation(peaks) / 1024, 2),
                    delta_pss_mib=round(median(deltas) / 1024, 2),
                    delta_pss_mad_mib=round(median_deviation(deltas) / 1024, 2),
                    end_pss_trend_mib_per_hour=trend_per_hour(trials, "end_pss_kib"),
                )
            )
    return dict(
        blocks=len(blocks),
        complete_blocks=len(blocks) - len(incomplete),
        total_ok=sum(t["ok"] for group in blocks.values() for t in group.values()),
        compared_ok=sum(row["ok"] for row in rows),
        incomplete=incomplete,
        rows=rows,
    )


def command(a):
    with a.log.open(encoding="utf-8") as log:
        data = summarize(log)
    if a.json:
        print(json.dumps(data, indent=2))
        return
    print(
        f"Complete blocks {data['complete_blocks']}/{data['blocks']} · "
        f"Correct responses {data['total_ok']:,} · Compared {data['compared_ok']:,}"
    )
    for part in data["incomplete"]:
        print(
            f"Incomplete block {part['block']} · {len(part['missing'])} runs missing, block excluded"
        )
    print(
        "Time   Runs Requests/s CPU µs/request Peak PSS ±MAD   PSS change ±MAD  End PSS trend   Command"
    )
    for r in data["rows"]:
        trend = r["end_pss_trend_mib_per_hour"]
        trend_text = "-" if trend is None else f"{trend:+,.2f} MiB/h"
        print(
            f"{r['duration']:>3}s  {r['runs']:>4} {r['rps']:>10,.1f} {r['cpu_us']:>13,.2f}"
            f" {r['peak_pss_mib']:>7,.2f} ±{r['peak_pss_mad_mib']:<6,.2f}"
            f" {r['delta_pss_mib']:>+7,.2f} ±{r['delta_pss_mad_mib']:<6,.2f}"
            f" {trend_text:>17}   {' '.join(r['argv'])}"
        )


def add_soak(commands):
    p = commands.add_parser("soak-report", help="Summarize a JSONL soak test log")
    p.add_argument("log", type=Path)
    p.add_argument("--json", action="store_true")
    p.set_defaults(handler=command)
