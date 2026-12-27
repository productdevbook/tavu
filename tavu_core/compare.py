"""Reproducible A/B check of two executables with identical inputs."""

import hashlib
import json
import shutil
import sys
from pathlib import Path

from .elf import safe_mode
from .measure import medians_of, run_sample
from .optimize import EMPTY, joint_choice, verify_run
from .search import load_cases


def identify(path):
    with path.open("rb") as stream:
        return dict(
            name=path.name,
            bytes=path.stat().st_size,
            sha256=hashlib.file_digest(stream, "sha256").hexdigest(),
        )


def comparison(a):
    if a.report and (a.report.exists() or a.report.is_symlink()):
        raise ValueError(f"Report already exists · {a.report}")
    if a.runs < 3 or a.timeout < 1:
        raise ValueError("At least three runs and a positive timeout are required")
    cases = load_cases(a)
    programs = {}
    for key in ("release", "candidate"):
        cmd = getattr(a, key)
        program = shutil.which(cmd)
        if not program:
            raise ValueError(f"Program not found · {cmd}")
        programs[key] = Path(program).absolute()
        safe_mode(programs[key])
    ids = {k: identify(path) for k, path in programs.items()}
    refs = []
    for case in cases:
        row = run_sample(a, programs["release"], case)
        refs.append((row["stdout"], row["stderr"]))
        verify_run(a, programs["candidate"], case, refs[-1])
    samples = [{key: [] for key in programs} for _ in cases]
    for run in range(a.runs):
        for i, case in enumerate(cases):
            for name in list(programs)[:: (-1 if (run + i) % 2 else 1)]:
                samples[i][name].append(verify_run(a, programs[name], case, refs[i]))
        print(f"Run {run + 1}/{a.runs}", file=sys.stderr, flush=True)
    medians = [medians_of(rows) for rows in samples]
    memory = "tree_pss_kib" if a.tree_ms else "peak_kib"
    winner, evidence = joint_choice(samples, medians, memory)
    if any(out == EMPTY for out, _ in refs):
        winner = "release"
        print("Standard output is empty. Could not verify candidate behavior.", file=sys.stderr)
    report = dict(
        recommended=winner,
        memory=memory,
        runs=a.runs,
        executables=ids,
        medians=medians,
        comparison=evidence,
        stdout_sha256=[ref[0] for ref in refs],
    )
    if a.report:
        with a.report.open("x", encoding="utf-8") as file:
            json.dump(dict(report, samples=samples), file, indent=2)
    print(json.dumps(report, indent=2))


def add_compare(commands):
    p = commands.add_parser(
        "compare", help="Compare output, time and memory for two programs"
    )
    p.set_defaults(handler=comparison, diagnostics=True, probe=None)
    p.add_argument("release")
    p.add_argument("candidate")
    p.add_argument("--cases", type=Path)
    p.add_argument("--arg", action="append", default=[])
    p.add_argument("--report", type=Path)
    p.add_argument("--runs", type=int, default=7)
    p.add_argument("--timeout", type=int, default=120)
    p.add_argument("--tree-ms", type=int)
    p.add_argument("--stdin", type=Path)
