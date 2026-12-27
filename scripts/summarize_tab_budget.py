#!/usr/bin/env python3
"""Compare four ordered runs of a single Chromium tab experiment."""

import argparse
import json
import re
import statistics
from pathlib import Path


def summarize(directory):
    paths = sorted(directory.glob("[0-3]-*.json"))
    if len(paths) != 4 or [p.name[0] for p in paths] != list("0123"):
        raise ValueError("Expected exactly four completed trials numbered 0 to 3")
    runs = [json.loads(p.read_text()) for p in paths]
    if len({(r["version"], r["memory"]) for r in runs}) != 1:
        raise ValueError("Browser version and memory metric must match")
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
            if rows[-1]["elapsed"] < 705:
                raise ValueError("Incomplete observation window")
            final = [row for row in rows if row["elapsed"] >= 675]
        if path.stem[2:] != arm or len(run["returns"]) != (4 if explicit else 12):
            raise ValueError("Trial label or number of tabs disagrees with experiment")
        memory = statistics.median(row[metric] for row in final)
        if memory != run["final_median_kib"]:
            raise ValueError("Reported memory disagrees with raw samples")
        return_groups = {
            discarded: [
                row["seconds"] * 1000
                for row in run["returns"]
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
            processes=rows[-1]["processes"],
            return_ms=statistics.median(r["seconds"] for r in run["returns"]) * 1000,
            discarded_return_ms=discarded_return,
            retained_return_ms=retained_return,
            discard_return_delta_ms=(
                discarded_return - retained_return
                if discarded_return is not None and retained_return is not None
                else None
            ),
            discarded=sum(r["discarded"] for r in run["returns"]),
            reloaded=sum(r["reloaded"] for r in run["returns"]),
        )
        if explicit:
            values["renderers"] = rows[-1]["renderers"]
        else:
            values["idle_cpu_seconds"] = rows[-1]["cpu_seconds"] - rows[0]["cpu_seconds"]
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
