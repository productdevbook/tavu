"""Measure equal, verified HTTP bursts and idle intervals in the same server."""

import argparse
import hashlib
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path

from soak_api import sample

from tavu_core.idle import LOW_MEMORY, ORDER


def observe(server):
    if server.poll() is not None:
        raise RuntimeError("Server exited early")
    return sample(server.pid)


def run_series(root, runtime, script, count, cycles, idle, flags):
    with tempfile.TemporaryDirectory() as state:
        env = dict(os.environ, TAVU_RUN_DIR=state)
        port = Path(state) / "port"
        with subprocess.Popen([runtime, *flags, script], cwd=root, env=env) as server:
            try:
                deadline = time.monotonic() + 10
                while not port.exists() or not port.stat().st_size:
                    if time.monotonic() >= deadline or server.poll() is not None:
                        raise RuntimeError("Server failed to start")
                    time.sleep(0.01)
                client = [root / "load", "-route", "products", "-concurrency", "16"]
                warm = subprocess.check_output(
                    [*client, "-boundaries", "-n", "2048"], env=env, timeout=30
                )
                if warm != b"boundaries 8\nproducts 2048\n":
                    raise ValueError("Warm-up verification failed")
                rows = []
                for i in range(cycles):
                    cpu, initial = observe(server)
                    peak = initial
                    start = time.monotonic()
                    with subprocess.Popen(
                        [*client, "-n", str(count)], env=env, stdout=subprocess.PIPE
                    ) as load:
                        try:
                            while load.poll() is None:
                                if time.monotonic() - start > 120:
                                    raise TimeoutError("Client timed out")
                                peak = max(peak, observe(server)[1])
                                time.sleep(0.02)
                            result = load.stdout.read()
                        finally:
                            if load.poll() is None:
                                load.kill()
                        if load.returncode or result != f"products {count}\n".encode():
                            raise ValueError("Load response verification failed")
                    stop = time.monotonic()
                    active_cpu, last = observe(server)
                    history = []
                    for tick in range(1, idle + 1):
                        time.sleep(max(0, stop + tick - time.monotonic()))
                        end_cpu, pss = observe(server)
                        history.append(pss)
                    rows.append(
                        dict(
                            ok=count,
                            seconds=stop - start,
                            cpu_seconds=round(active_cpu - cpu, 4),
                            start_pss_kib=initial,
                            peak_pss_kib=max(peak, last),
                            end_pss_kib=last,
                            idle_seconds=time.monotonic() - stop,
                            idle_cpu_seconds=round(end_cpu - active_cpu, 4),
                            idle_pss_kib=history,
                        )
                    )
                    print(runtime, script, i + 1, rows[-1], flush=True)
                return dict(script=script, flags=flags, cycles=rows)
            finally:
                server.terminate()
                try:
                    server.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    server.kill()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("runtime", choices=("node", "bun"))
    parser.add_argument("--count", type=int, default=80000)
    parser.add_argument("--cycles", type=int, default=4)
    parser.add_argument("--idle", type=int, default=5)
    parser.add_argument(
        "--low-memory",
        action="store_true",
        help="Use the runtime's low-memory flag on the transformed copy only",
    )
    args = parser.parse_args()
    if args.count < 1 or args.cycles < 2 or args.idle < 1:
        parser.error("At least two cycles and positive load and idle durations are required")
    root = args.folder.resolve()
    with (root / f"idle-{args.runtime}.json").open("x") as output:
        hashes = {}
        for file in ("products.cjs", "optimized.cjs", "load"):
            with (root / file).open("rb") as stream:
                hashes[file] = hashlib.file_digest(stream, "sha256").hexdigest()
        report = dict(
            runtime=args.runtime,
            candidate_flag=LOW_MEMORY[args.runtime] if args.low_memory else None,
            version=subprocess.check_output([args.runtime, "--version"], text=True).strip(),
            cpus=sorted(os.sched_getaffinity(0)),
            hashes=hashes,
            count=args.count,
            idle=args.idle,
            cycles=args.cycles,
            series=[],
        )
        for script in ORDER:
            flags = (
                [report["candidate_flag"]] if args.low_memory and script == "optimized.cjs" else []
            )
            report["series"].append(
                run_series(root, args.runtime, script, args.count, args.cycles, args.idle, flags)
            )
        json.dump(report, output, indent=2)
        output.write("\n")


if __name__ == "__main__":
    main()
