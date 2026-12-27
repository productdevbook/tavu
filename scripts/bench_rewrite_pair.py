"""Measure generating both product API candidates in one versus two processes."""

import argparse
import hashlib
import json
import resource
import subprocess
import tempfile
import time
from pathlib import Path
from statistics import median


def measure(runtime, script, source, single):
    with tempfile.TemporaryDirectory() as work:
        fast = Path(work) / "optimized.cjs"
        full = Path(work) / "full-table.cjs"
        commands = [[runtime, script, source, fast]]
        if single:
            commands[0].extend(["--with-control", full])
        else:
            commands.append([runtime, script, source, full, "--keep-table"])
        start = resource.getrusage(resource.RUSAGE_CHILDREN)
        then = time.perf_counter_ns()
        for cmd in commands:
            subprocess.run(cmd, check=True, capture_output=True, timeout=30)
        wall = (time.perf_counter_ns() - then) / 1e6
        end = resource.getrusage(resource.RUSAGE_CHILDREN)
        cpu = (end.ru_utime - start.ru_utime + end.ru_stime - start.ru_stime) * 1000
        return [fast.read_bytes(), full.read_bytes()], dict(
            wall_ms=round(wall, 3), cpu_ms=round(cpu, 3)
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--previous", type=Path, default=Path("tavu_core/js_rewrite.mjs"))
    args = parser.parse_args()
    source = Path("example/products.cjs")
    current = Path("tavu_core/js_rewrite.mjs")
    data = {}
    reference = None
    for runtime in ("node", "bun"):
        samples = {"separate": [], "single": []}
        for turn in range(11):
            for single in (True, False) if turn % 2 else (False, True):
                result, row = measure(runtime, current if single else args.previous, source, single)
                if reference is None:
                    reference = result
                if result != reference or result[0] == result[1]:
                    raise ValueError("Unexpected output")
                if turn:
                    samples["single" if single else "separate"].append(row)
        data[runtime] = dict(
            version=subprocess.check_output([runtime, "--version"], text=True).strip(),
            samples=samples,
            medians={
                k: {field: median(r[field] for r in rows) for field in ("wall_ms", "cpu_ms")}
                for k, rows in samples.items()
            },
        )
    data["hashes"] = {
        k: hashlib.sha256(v).hexdigest()
        for k, v in {
            "previous": args.previous.read_bytes(),
            "current": current.read_bytes(),
            "source": source.read_bytes(),
            "optimized": reference[0],
            "full": reference[1],
        }.items()
    }
    print(json.dumps(data, indent=2))


if __name__ == "__main__":
    main()
