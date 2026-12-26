"""Run from the repo root after scripts/tune_api.sh OUT on Linux."""

import argparse
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path
from statistics import median


def measure(command, route, args):
    with tempfile.TemporaryDirectory() as state:
        env = dict(os.environ, TAVU_RUN_DIR=state)
        client = ["taskset", "-c", args.client, args.out / "load", "-route", route]
        with subprocess.Popen(["taskset", "-c", args.server, *command], env=env) as server:
            try:
                deadline = time.monotonic() + 5
                while (
                    not (Path(state) / "port").exists() or not (Path(state) / "port").stat().st_size
                ):
                    if server.poll() is not None or time.monotonic() >= deadline:
                        raise RuntimeError("Server startup failed")
                    time.sleep(0.01)
                warm = subprocess.check_output([*client, "-duration", "1s"], env=env)
                if json.loads(warm)["errors"]:
                    raise RuntimeError(warm)
                proc = Path("/proc") / str(server.pid)
                peak = 0
                with subprocess.Popen(
                    [*client, "-duration", "5s"], env=env, stdout=subprocess.PIPE
                ) as load:
                    while load.poll() is None:
                        for line in (proc / "smaps_rollup").read_text().splitlines():
                            if line.startswith("Pss:"):
                                peak = max(peak, int(line.split()[1]))
                        time.sleep(0.04)
                    if load.returncode or not peak:
                        raise RuntimeError("Incomplete load or missing memory measurement")
                    result = json.load(load.stdout)
                hwm = next(
                    line
                    for line in (proc / "status").read_text().splitlines()
                    if line.startswith("VmHWM:")
                )
                return dict(**result, pss_peak_kib=peak, rss_peak_kib=int(hwm.split()[1]))
            finally:
                server.terminate()
                try:
                    server.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    server.kill()


def summarize(rows):
    ok = sum(r["ok"] for r in rows)
    return dict(
        ok=ok,
        errors=sum(r["errors"] for r in rows),
        rps=round(ok / sum(r["seconds"] for r in rows), 1),
        median_peak_pss_mib=round(median(r["pss_peak_kib"] for r in rows) / 1024, 2),
        max_rss_mib=round(max(r["rss_peak_kib"] for r in rows) / 1024, 2),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--server", default="0,1,2,6,7,8")
    parser.add_argument("--client", default="3,4,5,9,10,11")
    args = parser.parse_args()
    data = dict(
        server_cpus=args.server,
        client_cpus=args.client,
        concurrency=16,
        warmup_seconds=1,
        trial_seconds=5,
        routes={},
    )
    for runtime in ["node", "bun"]:
        data[runtime] = subprocess.check_output([runtime, "--version"], text=True).strip()
    for route, script in [("products", "products"), ("batch", "server")]:
        commands = {}
        entries = data["routes"][route] = {}
        for runtime in ["node", "bun"]:
            bundle = args.out / f"{route}-{runtime}"
            subprocess.run(
                [os.environ.get("TAVU", "dist/tavu-linux"), "verify", bundle], check=True
            )
            selected = json.loads((bundle / "report.json").read_text())
            data["tavu"] = selected["tavu"]
            commands[runtime] = [runtime, f"example/{script}.cjs"]
            commands[runtime + "+tavu"] = [bundle / "run"]
            entries[runtime] = dict(trials=[])
            entries[runtime + "+tavu"] = dict(
                trials=[],
                runtime=selected["runtime"],
                recommended=selected["recommended"],
                settings=selected["settings"],
                comparison=selected["comparison"],
                tuning_medians=selected["medians"][0],
            )
        names = list(commands)
        # Each variant takes each position once and follows every other variant once.
        for shift in range(4):
            for i in [0, 1, 3, 2]:
                name = names[(i + shift) % 4]
                trial = measure(commands[name], route, args)
                entries[name]["trials"].append(trial)
                print(route, shift + 1, name, trial, flush=True)
        for name, entry in entries.items():
            entry["summary"] = summarize(entry["trials"])
            print(route, name, entry["summary"], flush=True)
        (args.out / "results.json").write_text(json.dumps(data, indent=2) + "\n")


if __name__ == "__main__":
    main()
