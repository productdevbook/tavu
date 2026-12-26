"""Measure runtime candidates for the products API at three concurrency levels."""

import argparse
import json
import subprocess
from pathlib import Path

from bench_api import measure, summarize


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--server", default="0-3")
    parser.add_argument("--client", default="4-7")
    args = parser.parse_args()
    args.latency = True
    commands = [["node"], ["node", "--optimize-for-size"], ["bun"], ["bun", "--smol"]]
    groups = {workers: {" ".join(cmd): [] for cmd in commands} for workers in (1, 16, 64)}
    data = {
        "versions": {
            r: subprocess.check_output([r, "--version"], text=True).strip() for r in ("node", "bun")
        },
        "server": args.server,
        "client": args.client,
        "trials": groups,
    }
    for turn in range(4):
        for index in range(3):
            args.concurrency = (1, 16, 64)[(turn + index) % 3]
            for i in [0, 1, 3, 2]:
                cmd = commands[(i + turn) % 4]
                row = measure([*cmd, "example/products.cjs"], "products", args)
                if row["errors"] or not row["ok"]:
                    raise ValueError(row)
                groups[args.concurrency][" ".join(cmd)].append(row)
                print(turn + 1, args.concurrency, *cmd, row, flush=True)
        data["summary"] = {
            n: {k: summarize(rows) for k, rows in entries.items()} for n, entries in groups.items()
        }
        (args.out / "latency.json").write_text(json.dumps(data, indent=2) + "\n")


if __name__ == "__main__":
    main()
