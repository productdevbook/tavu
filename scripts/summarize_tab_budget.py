#!/usr/bin/env python3
"""Compare four ordered runs of a single Chromium tab experiment."""

import argparse
import json
import math
import re
import statistics
from pathlib import Path


def validate_returns(run, expected, totals):
    rows = run.get("returns")
    if not isinstance(rows, list) or len(rows) != expected:
        raise ValueError("Number of returned tabs disagrees with experiment")
    for row in rows:
        seconds = row.get("seconds") if isinstance(row, dict) else None
        if type(seconds) not in (int, float) or not math.isfinite(seconds) or seconds <= 0:
            raise ValueError("Invalid tab return duration")
        if type(row.get("discarded")) is not bool or type(row.get("reloaded")) is not bool:
            raise ValueError("Invalid tab return state")
    if totals:
        for field in ("discarded", "reloaded"):
            if type(run.get(field)) is not int or run[field] != sum(row[field] for row in rows):
                raise ValueError("Reported return totals disagree with raw returns")
    return rows


def summarize(directory):
    paths = sorted(directory.glob("[0-3]-*.json"))
    if len(paths) != 4 or [p.name[0] for p in paths] != list("0123"):
        raise ValueError("Expected exactly four completed trials numbered 0 to 3")
    runs = [json.loads(p.read_text()) for p in paths]
    if len({(r["version"], r["memory"]) for r in runs}) != 1:
        raise ValueError("Browser version and memory metric must match")
    if runs[0]["memory"] not in {"footprint_kib", "anon_rss_kib"}:
        raise ValueError("Unsupported memory metric")
    identity = {}
    for field, label in (("binary_sha256", "binary"), ("framework_sha256", "framework")):
        hashes = [run.get(field) for run in runs]
        if all(field not in run for run in runs):
            identity[field] = None
        elif not all(
            isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) for value in hashes
        ):
            raise ValueError(f"Every trial must record a valid Chromium {label} SHA-256")
        elif len(set(hashes)) != 1:
            raise ValueError(f"Chromium {label} SHA-256 differs across trials")
        else:
            identity[field] = hashes[0]
    if identity["framework_sha256"] and not identity["binary_sha256"]:
        raise ValueError("Missing Chromium binary SHA-256")
    explicit = "before" in runs[0]
    renderer_policies = set()
    arms = []
    measurements = []
    for path, run in zip(paths, runs, strict=True):
        if run.get("smoke") or ("before" in run) != explicit:
            raise ValueError("Smoke tests and mixed experiments cannot be compared")
        flags = run.get("flags", [])
        disabled = {
            name
            for f in flags
            if f.startswith("--disable-features=")
            for name in f.split("=")[1].split(",")
        }
        release = "TransientKeepAlivePolicy" in disabled
        rows = run["samples"]
        metric = run["memory"]
        idle_cpu = None
        if explicit:
            arm = "release" if release else "default"
            if "TavuTabBudget" not in disabled or len(rows) != 5:
                raise ValueError("Invalid explicit discard experiment")
            final = rows[-3:]
        else:
            arm = run["requested"]
            renderer_policies.add(release)
            # Original archives predate flag recording.
            if "flags" in run and (
                ("--enable-features=TavuTabBudget" in flags) != (arm == "enable")
                or ("TavuTabBudget" in disabled) != (arm == "disable")
            ):
                raise ValueError("Tab budget flags disagree with the trial label")
            elapsed = [row.get("elapsed") if isinstance(row, dict) else None for row in rows]
            if not elapsed or not all(
                type(value) in (int, float) and math.isfinite(value) and value >= 0
                for value in elapsed
            ) or any(after <= before for before, after in zip(elapsed, elapsed[1:])):
                raise ValueError("Invalid sample timeline")
            if elapsed[-1] < 705:
                raise ValueError("Incomplete observation window")
            cpu = [rows[0].get("cpu_seconds"), rows[-1].get("cpu_seconds")]
            if not all(
                type(value) in (int, float) and math.isfinite(value) and value >= 0
                for value in cpu
            ) or cpu[1] < cpu[0]:
                raise ValueError("Invalid cumulative CPU measurement")
            idle_cpu = cpu[1] - cpu[0]
            final = [row for row in rows if row["elapsed"] >= 675]
            if final[-1]["elapsed"] - final[0]["elapsed"] < 20:
                raise ValueError("Final memory window is too short")
        processes = rows[-1].get("processes") if isinstance(rows[-1], dict) else None
        if type(processes) is not int or processes <= 0:
            raise ValueError("Invalid browser process count")
        renderers = None
        if explicit:
            renderers = rows[-1].get("renderers")
            if type(renderers) is not int or not 0 <= renderers <= processes:
                raise ValueError("Invalid renderer process count")
        if path.stem[2:] != arm:
            raise ValueError("Trial label disagrees with experiment")
        returns = validate_returns(run, 4 if explicit else 12, totals=not explicit)
        if explicit and not all(row["discarded"] and row["reloaded"] for row in returns):
            raise ValueError("Explicit discard trial did not discard and reload every tab")
        memory_samples = [row.get(metric) if isinstance(row, dict) else None for row in final]
        reported_memory = run.get("final_median_kib")
        if not all(
            type(value) in (int, float) and math.isfinite(value) and value > 0
            for value in [*memory_samples, reported_memory]
        ):
            raise ValueError("Invalid memory measurement")
        memory = statistics.median(memory_samples)
        if memory != reported_memory:
            raise ValueError("Reported memory disagrees with raw samples")
        return_groups = {
            discarded: [
                row["seconds"] * 1000
                for row in returns
                if row["discarded"] is discarded
            ]
            for discarded in (False, True)
        }
        discarded_return = (
            statistics.median(return_groups[True]) if return_groups[True] else None
        )
        retained_return = (
            statistics.median(return_groups[False]) if return_groups[False] else None
        )
        values = dict(
            memory_mib=memory / 1024,
            processes=processes,
            return_ms=statistics.median(row["seconds"] for row in returns) * 1000,
            discarded_return_ms=discarded_return,
            retained_return_ms=retained_return,
            discard_return_delta_ms=(
                discarded_return - retained_return
                if discarded_return is not None and retained_return is not None
                else None
            ),
            discarded=sum(row["discarded"] for row in returns),
            reloaded=sum(row["reloaded"] for row in returns),
        )
        if explicit:
            values["renderers"] = renderers
        else:
            values["idle_cpu_seconds"] = idle_cpu
        arms.append(arm)
        measurements.append(values)
    control, treatment = ("default", "release") if explicit else ("disable", "enable")
    if arms not in (
        [control, treatment, treatment, control],
        [treatment, control, control, treatment],
    ):
        raise ValueError("Expected two counterbalanced pairs")
    if len(renderer_policies) > 1:
        raise ValueError("Renderer policy differs across tab budget trials")
    def average(arm, key):
        present = [
            m[key]
            for a, m in zip(arms, measurements, strict=True)
            if a == arm and m[key] is not None
        ]
        return statistics.mean(present) if present else None

    means = {
        arm: {key: average(arm, key) for key in measurements[0]}
        for arm in (control, treatment)
    }
    return dict(
        version=runs[0]["version"],
        **identity,
        memory=runs[0]["memory"],
        order=arms,
        flags=[r.get("flags") for r in runs],
        trials=measurements,
        means=means,
        memory_reduction_percent=100
        * (1 - means[treatment]["memory_mib"] / means[control]["memory_mib"]),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    print(json.dumps(summarize(parser.parse_args().directory), indent=2))
