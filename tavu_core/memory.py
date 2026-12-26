"""Measure glibc allocator settings and export an optional program-specific launcher."""

import os
import shlex
import subprocess
import tempfile
from pathlib import Path

from .elf import require_native, safe_mode
from .measure import run_sample
from .search import compare, load_cases, publish, report_path

PROFILES = {
    "release": {},
    "arenas": {"MALLOC_ARENA_MAX": 2},
    "trim": {"MALLOC_TRIM_THRESHOLD_": 131072, "MALLOC_TOP_PAD_": 65536},
    "mmap": {"MALLOC_MMAP_THRESHOLD_": 131072},
    "combined": {
        "MALLOC_ARENA_MAX": 2,
        "MALLOC_MMAP_THRESHOLD_": 131072,
        "MALLOC_TRIM_THRESHOLD_": 131072,
        "MALLOC_TOP_PAD_": 65536,
    },
}


def launcher(program, options):
    lines = ["#!/bin/sh", "# Tavu — glibc"]
    for key, value in options.items():
        lines.append(f"export {key}={value}")
    lines.append(f'exec {shlex.quote(str(program))} "$@"')
    return "\n".join(lines) + "\n"


def memory_command(a):
    program = a.source.absolute()
    dest = (a.output or program.with_name(program.name + ".ram")).absolute()
    if dest.exists() or dest.is_symlink():
        raise ValueError(f"Mevcut dosyanın üzerine yazılmadı — {dest}")
    require_native(program)
    safe_mode(program)
    info = subprocess.check_output(
        ["readelf", "-dW", program], env=dict(os.environ, LC_ALL="C"), text=True
    )
    if "[libc.so.6]" not in info or "glibc" not in (os.confstr("CS_GNU_LIBC_VERSION") or ""):
        raise ValueError("Bellek modu dinamik glibc kullanan programlar içindir")
    report = report_path(a, dest)
    cases = load_cases(a)
    refs = [run_sample(a, program, args)["stdout"] for args in cases]

    def checked(path, i):
        sample = run_sample(a, path, cases[i])
        if sample.pop("stdout") != refs[i]:
            raise ValueError(f"{i + 1}. girdide standart çıktı değişti")
        return sample

    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        paths = {}
        failures = {}
        for name, options in PROFILES.items():
            path = Path(tmp) / name
            path.write_text(launcher(program, options))
            path.chmod(0o700)
            try:
                for i in range(len(cases)):
                    checked(path, i)
            except (OSError, ValueError, subprocess.CalledProcessError) as error:
                if name == "release":
                    raise
                failures[name] = str(error)
            else:
                paths[name] = path

        winner, summary, samples = compare(a, paths, failures, refs, checked)
        summary.update(kind="glibc-launcher", settings=PROFILES[winner])
        publish(paths[winner], dest, report, summary, samples)
