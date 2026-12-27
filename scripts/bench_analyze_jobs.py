"""Time complete CLI runs and require identical console and JSON output."""

import json
import platform
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[1]


def main():
    files = sys.argv[1:] or ["python3", "as", "ld", "bash", "objdump", "gcc"]
    samples = {1: [], 2: []} if len(files) == 1 else {1: [], 2: [], 4: []}
    expected = None
    with tempfile.TemporaryDirectory() as work:
        report = Path(work) / "report.json"
        for i in range(-1, 6):
            order = list(samples)
            start_index = i % len(order)
            for jobs in order[start_index:] + order[:start_index]:
                cmd = [
                    sys.executable,
                    ROOT / "tavu.py",
                    "analyze",
                    "--jobs",
                    str(jobs),
                    "--report",
                    report,
                    *files,
                ]
                start = time.perf_counter_ns()
                stdout = subprocess.check_output(cmd)
                ms = (time.perf_counter_ns() - start) / 1e6
                output = (stdout, report.read_bytes())
                report.unlink()
                if expected is None:
                    expected = output
                if output != expected:
                    raise ValueError(f"Different output with {jobs} jobs in round {i}")
                if i >= 0:
                    samples[jobs].append(round(ms, 3))
    print(
        json.dumps(
            dict(
                arch=platform.machine(),
                files=files,
                inputs=[
                    {k: f[k] for k in ("name", "sha256", "scanner", "text_bytes")}
                    for f in json.loads(expected[1])["files"]
                ],
                median_ms={k: round(median(v), 3) for k, v in samples.items()},
                samples_ms=samples,
            ),
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
