"""Measure runtime candidates for the products API at three concurrency levels."""

import argparse
import json
import subprocess
from pathlib import Path

if __package__:
    from .bench_api import measure, summarize
else:
    from bench_api import measure, summarize


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--server", default="0-3")
    parser.add_argument("--client", default="4-7")
    parser.add_argument(
        "--source", type=Path, help="Compare the generated products script to the original"
    )
    parser.add_argument("--low-memory", action="store_true")
    parser.add_argument(
        "--stride",
        action="store_true",
        help="Compare against the previous full-table cache with the same runtime flags",
    )
    parser.add_argument(
        "--factorial",
        choices=("node", "bun"),
        help="Cross source rewrite and runtime flag on one runtime",
    )
    args = parser.parse_args()
    if args.factorial and (not args.source or args.low_memory):
        parser.error("--factorial requires --source without --low-memory")
    if args.stride and not args.low_memory:
        parser.error("--stride requires --low-memory")
    if args.low_memory and not args.source:
        parser.error("--low-memory requires --source")
    args.latency = True
    commands = [["node"], ["node", "--optimize-for-size"], ["bun"], ["bun", "--smol"]]
    variants = {" ".join(cmd): [*cmd, "example/products.cjs"] for cmd in commands}
    if args.source:
        variants = {
            r + suffix: [r, str(path)]
            for r in ("node", "bun")
            for suffix, path in [("", "example/products.cjs"), ("+source", args.source)]
        }
    if args.low_memory:
        for runtime, flag in [("node", "--optimize-for-size"), ("bun", "--smol")]:
            variants.pop(runtime + "+source")
            suffix = "+stride " if args.stride else "+source "
            if args.stride:
                variants[runtime] = [runtime, flag, "example/full.cjs"]
            variants[runtime + suffix + flag] = [runtime, flag, str(args.source)]
    if args.factorial:
        runtime = args.factorial
        flag = "--smol" if runtime == "bun" else "--optimize-for-size"
        variants = {
            runtime + suffix + (" " + flag if enabled else ""): [
                runtime,
                *([flag] if enabled else []),
                str(path),
            ]
            for suffix, path in [("", "example/products.cjs"), ("+source", args.source)]
            for enabled in (False, True)
        }
    names = list(variants)
    groups = {workers: {name: [] for name in names} for workers in (1, 16, 64)}
    data = {
        "versions": {
            r: subprocess.check_output([r, "--version"], text=True).strip() for r in ("node", "bun")
        },
        "commands": variants,
        "server": args.server,
        "client": args.client,
        "trials": groups,
    }
    if args.factorial:
        data["factorial"] = args.factorial
    for turn in range(4):
        for index in range(3):
            args.concurrency = (1, 16, 64)[(turn + index) % 3]
            for i in [0, 1, 3, 2]:
                name = names[(i + turn) % 4]
                row = measure(variants[name], "products", args)
                if row["errors"] or not row["ok"]:
                    raise ValueError(row)
                groups[args.concurrency][name].append(row)
                print(turn + 1, args.concurrency, name, row, flush=True)
        data["summary"] = {
            n: {k: summarize(rows) for k, rows in entries.items()} for n, entries in groups.items()
        }
        (args.out / "latency.json").write_text(json.dumps(data, indent=2) + "\n")


if __name__ == "__main__":
    main()
