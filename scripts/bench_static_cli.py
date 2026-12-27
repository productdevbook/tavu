"""Compare two Linux source checkouts and require byte-identical CLI output."""

import argparse
import json
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def compare(baseline, candidate, command, path, rounds, report, jobs=None):
    samples = {"before": [], "after": []}
    expected = None
    versions = [("before", baseline), ("after", candidate)]
    for i in range(-1, rounds):
        for version, cli in reversed(versions) if i % 2 else versions:
            cmd = [sys.executable, cli, command, path]
            if command == "analyze":
                cmd.extend(["--report", report])
                if jobs is not None:
                    cmd.extend(["--jobs", str(jobs)])
            start = time.perf_counter_ns()
            stdout = subprocess.check_output(cmd)
            elapsed = (time.perf_counter_ns() - start) / 1e6
            output = (stdout, report.read_bytes() if command == "analyze" else None)
            report.unlink(missing_ok=True)
            if expected is None:
                expected = output
            if expected != output:
                raise ValueError(f"{command} {path} output differs in round {i}")
            if i >= 0:
                samples[version].append(round(elapsed, 3))
    return dict(median_ms={k: statistics.median(v) for k, v in samples.items()}, samples_ms=samples)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path, help="Path to the previous tavu.py")
    parser.add_argument(
        "--jobs", type=int, choices=[1, 2], help="Run the single-ELF range benchmark"
    )
    args = parser.parse_args()
    candidate = Path(__file__).resolve().parents[1] / "tavu.py"
    cases = [
        ("inspect", "/usr/bin/true", 20),
        ("analyze", "/usr/bin/true", 20),
        ("analyze", "/usr/bin/python3", 6),
    ]
    if args.jobs is not None:
        cases = [("analyze", path, 8) for path in ("/usr/bin/python3", "/usr/bin/bash")]
    with tempfile.TemporaryDirectory() as work:
        report = Path(work) / "metrics.json"
        results = {
            f"{cmd} {path}": compare(args.baseline, candidate, cmd, path, n, report, args.jobs)
            for cmd, path, n in cases
        }
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
