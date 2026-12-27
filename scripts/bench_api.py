"""Run from the repo root after scripts/tune_api.sh OUT on Linux."""

import argparse
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path
from statistics import median


def cpu_ticks(proc):
    fields = (proc / "stat").read_text().rsplit(")", 1)[1].split()
    return int(fields[11]) + int(fields[12])


def memory_sample(proc):
    fields = {}
    for line in (proc / "smaps_rollup").read_text().splitlines():
        key, _, value = line.partition(":")
        if key in {"Pss", "Pss_Anon", "Pss_File", "Pss_Shmem"}:
            fields[key] = int(value.split()[0])
    return fields


def measure(command, route, args):
    with tempfile.TemporaryDirectory() as state:
        env = dict(os.environ, TAVU_RUN_DIR=state)
        client = ["taskset", "-c", args.client, args.out / "load", "-route", route]
        if args.concurrency != 16:
            client.extend(["-concurrency", str(args.concurrency)])
        if args.latency:
            client.append("-latency")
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
                peak = {}
                start_cpu = cpu_ticks(proc)
                with subprocess.Popen(
                    [*client, "-duration", "5s"], env=env, stdout=subprocess.PIPE
                ) as load:
                    while load.poll() is None:
                        sample = memory_sample(proc)
                        if sample["Pss"] > peak.get("Pss", 0):
                            peak = sample
                        time.sleep(0.04)
                    if load.returncode or not peak:
                        raise RuntimeError("Incomplete load or missing memory measurement")
                    result = json.load(load.stdout)
                result["cpu_seconds"] = (cpu_ticks(proc) - start_cpu) / os.sysconf("SC_CLK_TCK")
                hwm = next(
                    line
                    for line in (proc / "status").read_text().splitlines()
                    if line.startswith("VmHWM:")
                )
                if getattr(args, "factorial", None):
                    result["pss_breakdown_kib"] = {
                        k: peak[k] for k in ("Pss_Anon", "Pss_File", "Pss_Shmem")
                    }
                return dict(**result, pss_peak_kib=peak["Pss"], rss_peak_kib=int(hwm.split()[1]))
            finally:
                server.terminate()
                try:
                    server.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    server.kill()


def summarize(rows):
    ok = sum(r["ok"] for r in rows)
    summary = dict(
        ok=ok,
        errors=sum(r["errors"] for r in rows),
        rps=round(ok / sum(r["seconds"] for r in rows), 1),
        median_peak_pss_mib=round(median(r["pss_peak_kib"] for r in rows) / 1024, 2),
        max_rss_mib=round(max(r["rss_peak_kib"] for r in rows) / 1024, 2),
    )

    if ok and all("cpu_seconds" in row for row in rows):
        summary["cpu_us_per_request"] = round(sum(r["cpu_seconds"] for r in rows) * 1e6 / ok, 3)
    if all("latency_us" in row for row in rows):
        summary["median_trial_latency_us"] = {
            key: median(row["latency_us"][key] for row in rows) for key in ("p50", "p95", "p99")
        }
        summary["max_latency_us"] = max(row["latency_us"]["max"] for row in rows)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument(
        "--latency", action="store_true", help="Collect client latency percentiles per trial"
    )
    parser.add_argument("--concurrency", type=int, default=16)
    parser.add_argument("--server", default="0,1,2,6,7,8")
    parser.add_argument("--client", default="3,4,5,9,10,11")
    parser.add_argument(
        "--source-only",
        action="store_true",
        help="Compare batch source changes without runtime flags or allocator settings",
    )
    args = parser.parse_args()
    if not 1 <= args.concurrency <= 256:
        parser.error("--concurrency must be 1..256")
    data = dict(
        server_cpus=args.server,
        client_cpus=args.client,
        concurrency=args.concurrency,
        latency=args.latency,
        warmup_seconds=1,
        trial_seconds=5,
        routes={},
    )
    for runtime in ["node", "bun"]:
        data[runtime] = subprocess.check_output([runtime, "--version"], text=True).strip()
    routes = (
        [("batch", "server")]
        if args.source_only
        else [("products", "products"), ("batch", "server")]
    )
    for route, script in routes:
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
            entries[runtime] = dict(trials=[])
            if args.source_only:
                if selected["recommended"].split("+")[0] != "source":
                    raise ValueError(f"No selected source for {runtime}")
                commands[runtime + "+source"] = [runtime, bundle / "optimized.cjs"]
                entries[runtime + "+source"] = dict(trials=[])
                continue
            commands[runtime + "+tavu"] = [bundle / "run"]
            entries[runtime + "+tavu"] = dict(
                trials=[],
                runtime=selected["runtime"],
                recommended=selected["recommended"],
                settings=selected["settings"],
                runtime_flags=selected.get("runtime_flags", []),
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
        filename = "source.json" if args.source_only else "results.json"
        (args.out / filename).write_text(
            json.dumps(entries if args.source_only else data, indent=2) + "\n"
        )


if __name__ == "__main__":
    main()
