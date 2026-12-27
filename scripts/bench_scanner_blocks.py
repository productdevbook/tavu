"""Compare scanner builds on Linux x86-64 using the running Python ELF."""

import argparse
import contextlib
import json
import os
import platform
import shutil
import subprocess as sp
import sys
import tempfile
import time
from pathlib import Path
from statistics import median


def measure(fn):
    start = time.perf_counter_ns()
    result = fn()
    return (time.perf_counter_ns() - start) / 1e6, result


def compare(names, fun):
    samples = {k: [] for k in names}
    expected = None
    for i in range(-1, 8):
        for j in range(len(names)):
            k = names[(i + j) % len(names)]
            elapsed, actual = measure(lambda: fun(k))
            if expected is None:
                expected = actual
            if expected != actual:
                raise ValueError(f"{k} output differs in round {i}")
            if i >= 0:
                samples[k].append(round(elapsed, 3))
    return dict(median_ms={k: median(v) for k, v in samples.items()}, samples_ms=samples)


ROOT = Path(__file__).resolve().parents[1]


def trials():
    out = dict(
        compiler=sp.check_output(["gcc", "--version"], text=True).splitlines()[0],
        arch=platform.machine(),
    )
    for name, path in [
        ("O2", "before.cpp"),
        ("Os", "before.cpp"),
        ("O3", "before.cpp"),
        ("candidate", "core.cpp"),
    ]:
        sp.run(
            [
                "g++",
                "-std=c++17",
                "-Wall",
                "-Wextra",
                "-Werror",
                "-s",
                "-O" + (name[-1] if name != "candidate" else "3"),
                path,
                "-o",
                name,
            ],
            check=True,
        )
    for opt in ["O2", "Os"]:
        sp.run(["gcc", "-std=c11", "-s", "-" + opt, "runner.c", "-o", "runner" + opt], check=True)
    out["sizes"] = {
        k: os.stat(k).st_size for k in ("O2", "Os", "O3", "candidate", "runnerO2", "runnerOs")
    }

    def runner(k):
        Path("metric").touch()
        for _ in range(100):
            sp.run(["./runner" + k, "measure", "metric", "/bin/true"], check=True)
            if len(Path("metric").read_text().split()) != 3:
                raise ValueError(k)
        return True

    out["runner_100"] = compare(["O2", "Os"], runner)
    obj = [
        "objdump",
        "-d",
        "-w",
        "--no-show-raw-insn",
        "-M",
        "intel",
        "-j",
        ".text",
        sys.executable,
    ]
    out["input"] = sys.version.split()[0]
    with open("asm", "wb") as stream:
        sp.run(obj, stdout=stream, check=True)

    def scan(k):
        with open("asm", "rb") as stream:
            return sp.check_output(
                ["./" + k, "scan", "x86_64", "allocate=malloc", "copy=memcpy"], stdin=stream
            )

    def pipe(k):
        with sp.Popen(obj, stdout=sp.PIPE) as p:
            result = sp.check_output(
                ["./" + k, "scan", "x86_64", "allocate=malloc", "copy=memcpy"], stdin=p.stdout
            )
            if p.wait():
                raise ValueError("objdump")
            return result

    out["result"] = json.loads(scan("O3"))
    if not out["result"]["static_counts"]["instructions"]:
        raise ValueError("Empty scan")
    out["replay"] = compare(["O2", "Os", "O3", "candidate"], scan)
    out["pipeline"] = compare(["O2", "Os", "O3", "candidate"], pipe)
    print(json.dumps(out))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path, help="Experimental core.cpp")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as work:
        shutil.copyfile(ROOT / "native/core.cpp", Path(work) / "before.cpp")
        shutil.copyfile(args.candidate, Path(work) / "core.cpp")
        shutil.copyfile(ROOT / "native/runner.c", Path(work) / "runner.c")
        with contextlib.chdir(work):
            trials()
