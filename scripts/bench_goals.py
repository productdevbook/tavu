"""Measure javap, Acorn and gofmt with independent correctness cases."""

import argparse
import json
import subprocess
from pathlib import Path


def workloads(acorn, root, small):
    java = ["java", "-m", "jdk.jdeps/com.sun.tools.javap.Main", "-c"]
    classes = [
        ["java.util.HashMap", "java.util.ArrayList", "java.util.TreeMap", "java.util.Arrays"],
        ["java.lang.String", "java.lang.Math", "java.math.BigInteger", "java.math.BigDecimal"],
    ]
    yield "javap", java, [["java.lang.Runnable"]] if small else classes, [["java.io.Closeable"]]
    node = ["node", acorn / "bin/acorn", "--ecma2023", "--module", "--compact"]
    files = ["bin/acorn"] if small else ["dist/acorn.mjs", "dist/acorn.js"]
    yield "acorn", node, [[str(acorn / f)] for f in files], [[str(acorn / "dist/bin.js")]]
    files = ["errors/join.go"] if small else ["net/http", "encoding/json"]
    check = "errors/wrap.go" if small else "go/types"
    src = root / "src"
    yield "gofmt", [root / "bin/gofmt"], [[str(src / f)] for f in files], [[str(src / check)]]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("acorn", type=Path)
    parser.add_argument("--small", action="store_true")
    parser.add_argument("--runs", type=int, default=7)
    args = parser.parse_args()
    args.out.mkdir()
    root = Path(subprocess.check_output(["go", "env", "GOROOT"], text=True).strip())
    runs = str(args.runs)
    for tool, command, cases, checks in workloads(args.acorn, root, args.small):
        timed = args.out / f"{tool}-cases.json"
        verify = args.out / f"{tool}-verify.json"
        timed.write_text(json.dumps(cases))
        verify.write_text(json.dumps(checks))
        for goal in ("both", "speed", "memory"):
            out = args.out / f"{tool}-{goal}"
            subprocess.run(
                [
                    "./tavu",
                    "optimize",
                    "--goal",
                    goal,
                    "--no-source",
                    "--no-bolt",
                    "--runs",
                    runs,
                    "--confirm-runs",
                    runs,
                    "--cases",
                    timed,
                    "--verify-cases",
                    verify,
                    "-o",
                    out,
                    "--",
                    *command,
                ],
                check=True,
            )
            subprocess.run(["./tavu", "verify", out], check=True)


if __name__ == "__main__":
    main()
