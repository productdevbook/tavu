"""Offline summaries for repeated, fixed-count load bursts on persistent servers."""

import json
import math
import re
from pathlib import Path
from statistics import median

LOW_MEMORY = {"node": "--optimize-for-size", "bun": "--smol"}
ORDER = ("products.cjs", "optimized.cjs", "optimized.cjs", "products.cjs")


def positive(value):
    return type(value) is int and value > 0


def check_cycle(row, count, idle):
    if not positive(row["ok"]) or row["ok"] != count:
        raise ValueError("Inconsistent request count")
    for field in ("seconds", "cpu_seconds", "idle_seconds", "idle_cpu_seconds"):
        value = row[field]
        if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
            raise ValueError("Invalid duration")
    if row["seconds"] <= 0 or not idle <= row["idle_seconds"] <= idle + 1:
        raise ValueError("Inconsistent measurement interval")
    history = row["idle_pss_kib"]
    if not isinstance(history, list) or len(history) != idle or not all(map(positive, history)):
        raise ValueError("Missing idle samples")
    active = [row[k] for k in ("start_pss_kib", "end_pss_kib", "peak_pss_kib")]
    if not all(map(positive, active)) or max(active) != active[-1]:
        raise ValueError("Inconsistent memory under load")


def summarize(report):
    count, cycles, idle = (report[k] for k in ("count", "cycles", "idle"))
    if (
        report["runtime"] not in ("node", "bun")
        or not all(map(positive, (count, cycles, idle)))
        or cycles < 2
        or not isinstance(report["series"], list)
        or len(report["series"]) != len(ORDER)
    ):
        raise ValueError("Invalid experiment settings")
    hashes = report["hashes"]
    if (
        set(hashes) != set(ORDER) | {"load"}
        or len(set(hashes.values())) != 3
        or not all(re.fullmatch("[0-9a-f]{64}", v) for v in hashes.values())
    ):
        raise ValueError("Missing or duplicate file digest")
    flag = report.get("candidate_flag")
    if flag is not None and flag != LOW_MEMORY[report["runtime"]]:
        raise ValueError("Runtime and memory setting disagree")
    groups = {key: [] for key in ORDER}
    for entry, expected in zip(report["series"], ORDER, strict=True):
        expected_flags = [flag] if flag and expected == "optimized.cjs" else []
        if entry.get("flags", []) != expected_flags:
            raise ValueError("Trial command does not match the expected setting")
        rows = entry["cycles"]
        if entry["script"] != expected or not isinstance(rows, list) or len(rows) != cycles:
            raise ValueError("Inconsistent server order or cycle count")
        for row in rows:
            check_cycle(row, count, idle)
        groups[expected].append(rows)
    results = []
    for script, series in groups.items():
        rows = [row for run in series for row in run]
        total = count * len(rows)
        final = [row["idle_pss_kib"][-1] for row in rows]
        shifts = [run[-1]["idle_pss_kib"][-1] - run[0]["idle_pss_kib"][-1] for run in series]
        results.append(
            dict(
                script=script,
                ok=total,
                rps=round(total / sum(row["seconds"] for row in rows), 2),
                active_cpu_us=round(1e6 * sum(row["cpu_seconds"] for row in rows) / total, 2),
                idle_cpu_ms=round(1000 * median(row["idle_cpu_seconds"] for row in rows), 2),
                peak_mib=round(median(row["peak_pss_kib"] for row in rows) / 1024, 2),
                end_mib=round(median(row["end_pss_kib"] for row in rows) / 1024, 2),
                idle_mib=round(median(final) / 1024, 2),
                idle_curve_mib=[
                    round(median(row["idle_pss_kib"][i] for row in rows) / 1024, 2)
                    for i in range(idle)
                ],
                released_mib=round(
                    median(row["end_pss_kib"] - v for row, v in zip(rows, final, strict=True))
                    / 1024,
                    2,
                )
                or 0.0,
                idle_shift_mib=[round(value / 1024, 2) or 0.0 for value in shifts],
            )
        )
    # Match like-numbered cycles in each consecutive pair of server launches.
    baseline, candidate = groups.values()
    pairs = [
        (before, after)
        for left, right in zip(baseline, candidate, strict=True)
        for before, after in zip(left, right, strict=True)
    ]
    return dict(
        runtime=report["runtime"],
        candidate_flag=flag,
        cycles=cycles,
        idle=idle,
        rows=results,
        pairs=len(pairs),
        idle_wins=sum(b["idle_pss_kib"][-1] < a["idle_pss_kib"][-1] for a, b in pairs),
        joint_wins=sum(
            b["idle_pss_kib"][-1] < a["idle_pss_kib"][-1]
            and b["peak_pss_kib"] < a["peak_pss_kib"]
            and b["seconds"] < a["seconds"]
            and b["cpu_seconds"] <= a["cpu_seconds"]
            for a, b in pairs
        ),
    )


def command(args):
    try:
        summary = summarize(json.loads(args.report.read_text()))
    except (AttributeError, KeyError, TypeError, ArithmeticError) as error:
        raise ValueError("Missing or corrupt idle report") from error
    if args.json:
        print(json.dumps(summary, indent=2))
        return
    print(
        f"{summary['runtime']} · {summary['cycles']} cycles per server · {summary['idle']} s idle"
    )
    if summary["candidate_flag"]:
        print(f"Candidate setting · {summary['candidate_flag']}")
    print("Requests/s CPU µs/request Peak PSS    Load end   Idle PSS   Drop (MiB)   Script")
    for row in summary["rows"]:
        print(
            f"{row['rps']:>8,.1f} {row['active_cpu_us']:>14,.2f} {row['peak_mib']:>10,.2f} "
            f"{row['end_mib']:>10,.2f} {row['idle_mib']:>11,.2f} {row['released_mib']:>13,.2f}  {row['script']}"
        )

    print(
        f"Lower idle PSS {summary['idle_wins']}/{summary['pairs']} · "
        f"Time, peak PSS, idle PSS and CPU together {summary['joint_wins']}/{summary['pairs']}"
    )


def add_idle(commands):
    p = commands.add_parser(
        "idle-report", help="Compare repeated load and idle memory measurements"
    )
    p.add_argument("report", type=Path)
    p.add_argument("--json", action="store_true")
    p.set_defaults(handler=command)
