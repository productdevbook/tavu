"""Check the per-trial evidence and summarize a complete products latency experiment."""

import json
import math
from pathlib import Path
from statistics import median

from .idle import LOW_MEMORY


def check_group(rows, with_cpu):
    if not isinstance(rows, list) or len(rows) != 4:
        raise ValueError("Four runs are required")
    for r in rows:
        if with_cpu:
            cpu = r.get("cpu_seconds")
            if type(cpu) not in (int, float) or not math.isfinite(cpu) or cpu <= 0:
                raise ValueError("Invalid server CPU time")
        elif "cpu_seconds" in r:
            raise ValueError("Missing CPU measurement")
        for field in ("ok", "pss_peak_kib", "rss_peak_kib"):
            if type(r[field]) is not int or r[field] <= 0:
                raise ValueError(f"Invalid measurement · {field}")
        if type(r["errors"]) is not int or r["errors"] != 0:
            raise ValueError("Response verification failed")
        if type(r["seconds"]) not in (int, float) or not 5 <= r["seconds"] <= 10.5:
            raise ValueError("Invalid duration")
        values = [r["latency_us"][k] for k in ("p50", "p95", "p99", "max")]
        if (
            any(type(v) is not int or v <= 0 for v in values)
            or sorted(values) != values
            or values[-1] > math.ceil(r["seconds"] * 1e6)
        ):
            raise ValueError("Inconsistent latency")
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
            raise ValueError("CPU time below measurement resolution")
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
        raise ValueError("Missing command information")
    original = "example/full.cjs" if stride else "example/products.cjs"
    target = commands[variants["node"]][-1] if source else original
    if not isinstance(target, str) or not target or (source and Path(target) == Path(original)):
        raise ValueError("Invalid rewrite path")
    expected = {r: [r, LOW_MEMORY[r], original] if stride else [r, original] for r in variants}
    for r, name in variants.items():
        flags = [LOW_MEMORY[r]] if combined or not source else []
        expected[name] = [r, *flags, target]
    if commands != expected:
        raise ValueError("Measured commands do not match candidates")
    return variants, True


PSS_FIELDS = ("Pss_Anon", "Pss_File", "Pss_Shmem")


def factorial_pairs(data):
    runtime = data["factorial"]
    if runtime not in LOW_MEMORY:
        raise ValueError("Unknown runtime")
    flag = LOW_MEMORY[runtime]
    flagged = f"{runtime} {flag}"
    source = runtime + "+source"
    both = f"{source} {flag}"
    commands = data["commands"]
    if (
        not isinstance(commands, dict)
        or not isinstance(commands.get(source), list)
        or len(commands[source]) != 2
    ):
        raise ValueError("Missing rewrite command")
    original = "example/products.cjs"
    target = commands[source][1]
    if not isinstance(target, str) or not target or Path(target) == Path(original):
        raise ValueError("Invalid rewrite path")
    if commands != {
        runtime: [runtime, original],
        flagged: [runtime, flag, original],
        source: [runtime, target],
        both: [runtime, flag, target],
    }:
        raise ValueError("The four experimental commands are inconsistent")
    return [(runtime, flagged), (runtime, source), (runtime, both), (source, both), (flagged, both)]


def check_breakdown(rows):
    for row in rows:
        parts = row.get("pss_breakdown_kib")
        if (
            not isinstance(parts, dict)
            or set(parts) != set(PSS_FIELDS)
            or any(type(value) is not int or value < 0 for value in parts.values())
        ):
            raise ValueError("Invalid PSS component")
        # smaps_rollup truncates the total and the three components separately.
        if not 0 <= row["pss_peak_kib"] - sum(parts.values()) <= 2:
            raise ValueError("Peak PSS and components disagree")


def peak_changes(before, after):
    pairs = list(zip(before, after, strict=True))
    return dict(
        lower_pss_trials=sum(b["pss_peak_kib"] < a["pss_peak_kib"] for a, b in pairs),
        median_paired_delta_kib={
            field: median(
                b["pss_breakdown_kib"][field] - a["pss_breakdown_kib"][field] for a, b in pairs
            )
            for field in PSS_FIELDS
        },
    )


def verify(data):
    groups = data["trials"]
    if set(groups) != {"1", "16", "64"} or set(data["summary"]) != set(groups):
        raise ValueError("Missing load level")
    matrix = "factorial" in data
    if matrix:
        pairs = factorial_pairs(data)
        with_cpu = True
    else:
        variants, with_cpu = check_commands(data)
        pairs = list(variants.items())
    expected = {name for pair in pairs for name in pair}
    comparisons = []
    for workers, entries in groups.items():
        if set(entries) != expected or set(data["summary"][workers]) != expected:
            raise ValueError("Command lists differ")
        results = {name: check_group(rows, with_cpu) for name, rows in entries.items()}
        if results != data["summary"][workers]:
            raise ValueError("Raw measurements do not support the saved summary")
        if matrix:
            for rows in entries.values():
                check_breakdown(rows)
        for reference, variant in pairs:
            a, b = results[reference], results[variant]
            wins = sum(
                y["ok"] / y["seconds"] > x["ok"] / x["seconds"]
                for x, y in zip(entries[reference], entries[variant], strict=True)
            )
            extra = {}
            if matrix:
                extra = peak_changes(entries[reference], entries[variant])
                extra["reference"] = reference
            if with_cpu:
                extra["cpu_change_pct"] = round(
                    100 * (b["cpu_us_per_request"] / a["cpu_us_per_request"] - 1), 2
                )
            comparisons.append(
                dict(
                    **extra,
                    concurrency=int(workers),
                    runtime=data["factorial"] if matrix else reference,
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
        baseline="factorial"
        if matrix
        else ("full-table" if "node+stride " + LOW_MEMORY["node"] in expected else "original"),
        ok=sum(r["ok"] for group in data["summary"].values() for r in group.values()),
        comparisons=comparisons,
    )


def command(args):
    try:
        result = verify(json.loads(args.report.read_text()))
    except (AttributeError, KeyError, TypeError, ArithmeticError, IndexError) as error:
        raise ValueError("Missing or corrupt latency report") from error
    if args.json:
        print(json.dumps(result, indent=2))
        return
    if result["baseline"] == "full-table":
        print("Reference · Full-table JSON cache with the same runtime settings")
    print(f"Verified responses {result['ok']:,} · Changes are percentages")
    matrix = result["baseline"] == "factorial"
    label = "PSS fell    Reference → Candidate" if matrix else "Candidate"
    print(f"Concurrency Requests/s CPU/request Peak PSS      p99 Faster runs   {label}")
    for row in result["comparisons"]:
        label = row["variant"]
        if matrix:
            label = f"{row['lower_pss_trials']:>7}/4   {row['reference']} → {label}"
        cpu = f"{row['cpu_change_pct']:+.2f}" if "cpu_change_pct" in row else "-"
        print(
            f"{row['concurrency']:>9} {row['rps_change_pct']:>10.2f} {cpu:>11} "
            f"{row['pss_change_pct']:>10.2f} {row['p99_change_pct']:>8.2f} "
            f"{row['faster_trials']:>9}/4   {label}"
        )


def add_latency(commands):
    p = commands.add_parser(
        "latency-report", help="Compare speed, memory and latency at three load levels"
    )
    p.add_argument("report", type=Path)
    p.add_argument("--json", action="store_true")
    p.set_defaults(handler=command)
