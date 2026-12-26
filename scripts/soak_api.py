"""Time-limited, rotating HTTP trials on a frozen set of local inputs."""

import argparse
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path


def sample(pid):
    proc = Path("/proc") / str(pid)
    fields = (proc / "stat").read_text().rsplit(")", 1)[1].split()
    cpu = sum(map(int, fields[11:13])) / os.sysconf("SC_CLK_TCK")
    pss = next(
        int(line.split()[1])
        for line in (proc / "smaps_rollup").read_text().splitlines()
        if line.startswith("Pss:")
    )
    return cpu, pss


def trial(root, command, route, seconds):
    with tempfile.TemporaryDirectory() as state:
        env = dict(os.environ, TAVU_RUN_DIR=state)
        port = Path(state) / "port"
        with subprocess.Popen(command, cwd=root, env=env) as server:
            try:
                deadline = time.monotonic() + 5
                while not port.exists() or not port.stat().st_size:
                    if time.monotonic() > deadline or server.poll() is not None:
                        raise RuntimeError("Server startup failed")
                    time.sleep(0.02)

                def load(duration):
                    return [root / "load", "-route", route, "-duration", f"{duration}s"]

                warm = json.loads(subprocess.check_output(load(2), env=env, timeout=10))
                if warm["errors"] or not warm["ok"]:
                    raise ValueError(warm)
                start, initial = sample(server.pid)
                history = [initial]
                with subprocess.Popen(load(seconds), env=env, stdout=subprocess.PIPE) as client:
                    while client.poll() is None:
                        history.append(sample(server.pid)[1])
                        time.sleep(0.25)
                    if client.returncode:
                        raise RuntimeError("Load client failed")
                    result = json.load(client.stdout)
                end, last = sample(server.pid)
                history.append(last)
                if result["errors"] or not result["ok"]:
                    raise ValueError(result)
                return dict(
                    **result,
                    cpu_seconds=round(end - start, 3),
                    start_pss_kib=initial,
                    end_pss_kib=last,
                    peak_pss_kib=max(history),
                    pss_kib=history[::20],
                )
            finally:
                server.terminate()
                try:
                    server.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    server.kill()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument(
        "--until", required=True, type=int, help="Unix time at which the experiment ends"
    )
    args = parser.parse_args()
    root = args.folder.resolve()
    variants = [
        ["node", "server.cjs"],
        ["node", "optimized.cjs"],
        ["bun", "server.cjs"],
        ["bun", "optimized.cjs"],
        ["bun", "--smol", "optimized.cjs"],
        ["node", "products.cjs"],
        ["node", "--optimize-for-size", "products.cjs"],
        ["bun", "products.cjs"],
        ["bun", "--smol", "products.cjs"],
    ]
    with (root / "trials.jsonl").open("x") as log:
        block = 0
        while True:
            duration = [30, 90, 180][block % 3]
            for i in range(len(variants)):
                if time.time() + duration + 20 >= args.until:
                    return
                command = variants[(i + block * 4) % len(variants)]
                route = "products" if command[-1] == "products.cjs" else "batch"
                start = int(time.time())
                row = trial(root, command, route, duration)
                print(
                    json.dumps(dict(block=block, started=start, argv=command, route=route, **row)),
                    file=log,
                    flush=True,
                )
            block += 1


if __name__ == "__main__":
    main()
