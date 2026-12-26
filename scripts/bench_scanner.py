#!/usr/bin/env python3
"""Alternate both scanners over identical, uncached ELF inputs."""

import argparse
import json
import os
import statistics
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("files", nargs="+")
    a = parser.parse_args()
    if a.runs < 3 or a.out.exists():
        parser.error("Provide at least 3 trials and a new output file")
    samples = {"python": [], "native": []}
    original = None
    with tempfile.TemporaryDirectory() as work:
        for i in range(a.runs):
            for engine in list(samples)[:: 1 if i % 2 == 0 else -1]:
                path = Path(work) / f"{engine}-{i}.json"
                stats = path.with_suffix(".time")
                print(engine, i + 1, flush=True)
                subprocess.run(
                    [
                        "/usr/bin/time",
                        "-o",
                        stats,
                        "-f",
                        "%e %U %S %M",
                        ROOT / "tavu",
                        "analyze",
                        "--report",
                        path,
                        *a.files,
                    ],
                    env=dict(os.environ, TAVU_BACKEND=engine, LC_ALL="C"),
                    stdout=subprocess.DEVNULL,
                    check=True,
                )
                output = json.loads(path.read_text())
                for entry in output["files"]:
                    if entry.pop("scanner") != engine:
                        raise ValueError("Build the native scanner first")
                if original is None:
                    original = output
                if output != original:
                    raise ValueError("Static results differ")
                elapsed, user, system, peak = stats.read_text().split()
                samples[engine].append(
                    dict(
                        seconds=float(elapsed),
                        cpu_seconds=round(float(user) + float(system), 3),
                        peak_kib=int(peak),
                    )
                )
    medians = {
        k: {metric: statistics.median(r[metric] for r in rows) for metric in rows[0]}
        for k, rows in samples.items()
    }
    result = dict(
        runs=a.runs,
        identical=True,
        inputs=[
            dict(
                name=f["name"], sha256=f["sha256"], instructions=f["static_counts"]["instructions"]
            )
            for f in original["files"]
        ],
        medians=medians,
        samples=samples,
    )
    with a.out.open("x") as stream:
        json.dump(result, stream, indent=2)
    print(medians)


if __name__ == "__main__":
    main()
