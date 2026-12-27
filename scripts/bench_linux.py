#!/usr/bin/env python3
"""Repeatable tests on local Linux command-line tools using generated data."""

import argparse
import json
import os
import random
import subprocess
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def jobs(data):
    file = str(data)
    return {
        "gzip": [["-1cn", file], ["-6cn", file]],
        "sort": [["--parallel=1", "-n", file], ["--parallel=1", "-r", file]],
        "mawk": [
            ["{counts[$1 % 173]++} END{print counts[42]}", file],
            ["{sum += $1 % 89} END{print sum}", file],
        ],
        "sed": [["-n", "/123/p", file], ["s/[0-9][0-9]$/x/", file]],
        "zstd": [["-q", "-T1", "-c", "-3", file], ["-q", "-T1", "-c", "-8", file]],
        "bzip2": [["-1c", file], ["-6c", file]],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--lines", type=int, default=1000000)
    parser.add_argument("--runs", type=int, default=7)
    parser.add_argument("--only", choices=jobs(""), nargs="+")
    parser.add_argument("--cpu", type=int)
    parser.add_argument("--joint", action="store_true", help="Require both time and memory gains")
    args = parser.parse_args()
    if args.lines < 1 or args.runs < 1:
        parser.error("positive --lines and --runs required")
    if args.cpu is not None:
        os.sched_setaffinity(0, {args.cpu})
    args.out.mkdir(parents=True, exist_ok=False)
    env = dict(os.environ, LC_ALL="C")
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        data = work / "numbers.txt"
        rng = random.Random(12)
        with data.open("w") as out:
            for _ in range(args.lines):
                print(rng.randrange(10**8), file=out)
        inputs = work / "cases.json"
        summary = {"lines": args.lines, "runs": args.runs, "cpu": args.cpu, "jobs": {}}
        for name, cases in jobs(data).items():
            if args.only and name not in args.only:
                continue
            start = time.monotonic()
            print(time.strftime("%T"), name, flush=True)
            inputs.write_text(json.dumps(cases))
            report = args.out / (name + ".json")
            binary = Path("/usr/bin") / name
            result = work / name
            cmd = [
                ROOT / "tavu",
                binary,
                "--auto",
                "--cases",
                inputs,
                "--report",
                report,
                "--runs",
                str(args.runs),
                "-o",
                result,
            ]
            if args.joint:
                cmd = [
                    ROOT / "tavu",
                    "optimize",
                    "--cases",
                    inputs,
                    "--runs",
                    str(args.runs),
                    "-o",
                    result,
                    "--",
                    binary,
                ]
            proc = subprocess.run(cmd, env=env, capture_output=True, text=True, check=False)
            row = dict(seconds=round(time.monotonic() - start, 2), status=proc.returncode)
            if proc.returncode:
                row["error"] = proc.stderr[-500:]
            else:
                if args.joint:
                    report.write_text((result / "report.json").read_text())
                    result = result / "run"
                record = json.loads(report.read_text())
                row["recommended"] = record["recommended"]
                row["rejected"] = list(record["rejected"])
                # Verify the selected binary at its final path with an unseen input.
                holdout = work / "check.txt"
                holdout.write_text("0\n42\n0\n1234567\n98\n")
                for case in cases:
                    argv = [*case[:-1], str(holdout)]
                    expected = subprocess.check_output([binary, *argv], env=env, timeout=30)
                    actual = subprocess.check_output([result, *argv], env=env, timeout=30)
                    if actual != expected:
                        raise ValueError(f"{name}: verification failed")
                row["verification"] = "passed"
            print(row, flush=True)
            summary["jobs"][name] = row
            (args.out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")


if __name__ == "__main__":
    main()
