"""One command for repeatable foreground jobs in different runtimes."""

import argparse
import difflib
import hashlib
import json
import math
import mmap
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from . import VERSION
from .backend import core_path
from .bolt import bolt_path, make_candidate, train_profile
from .elf import check_explicit_symbols, prepare_input, safe_mode, sections_of
from .goals import GOALS, goal_metrics
from .idle import LOW_MEMORY
from .measure import medians_of, run_sample
from .memory import PROFILES
from .report import write_report
from .search import load_cases
from .service import measure_service
from .source import JS_RUNTIMES, script_offset, source_copy
from .sustain import shortlist, try_candidates
from .verify import seal, verify_bundle

ERRORS = (OSError, ValueError, subprocess.SubprocessError, SyntaxError)
EMPTY = hashlib.sha256(b"").hexdigest()


@dataclass
class Variant:
    name: str
    argv: list
    env: dict | None = None
    artifact: Path | None = None


def runtime(program):
    name = program.name.lower()
    if name in ("node", "nodejs"):
        return "node"
    if re.fullmatch(r"python(?:3(?:\.\d+)?)?", name):
        return "python"
    if name in ("java", "ruby", "bun"):
        return name
    if name in ("google chrome", "google chrome for testing", "google chrome canary", "chrome", "google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
        return "chromium"
    with program.open("rb") as stream:
        return "elf" if stream.read(4) == b"\x7fELF" else "command"


def openmp_limits(program):
    """Detect linked runtimes and tools that read the OpenMP limit directly."""
    if {"OMP_NUM_THREADS", "OMP_THREAD_LIMIT"} & os.environ.keys():
        return []
    cpus = len(os.sched_getaffinity(0))
    if cpus < 2:
        return []
    try:
        table = subprocess.check_output(
            ["readelf", "-dW", program],
            stderr=subprocess.DEVNULL,
            timeout=5,
            env=dict(os.environ, LC_ALL="C"),
        )
    except ERRORS:
        table = b""
    limits = {1, 2, cpus // 2}
    if not re.search(rb"\(NEEDED\).*\[lib(?:gomp|omp|iomp5)\.so(?:\.[0-9]+)*\]", table):
        # Also recognize tools that query available workers without linking libgomp.
        try:
            with (
                Path(program).open("rb") as stream,
                mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data,
            ):
                if data.find(b"OMP_NUM_THREADS\0") < 0:
                    return []
        except ERRORS:
            return []
        limits.add(4)
    return sorted(n for n in limits if 0 < n < cpus)


def go_sections(program):
    """Recognize Go runtime metadata without invoking the target or Go tooling."""
    try:
        sections = sections_of(Path(program))
    except ERRORS:
        return set()
    if ".go.buildinfo" in sections and {".gopclntab", ".data.rel.ro.gopclntab"} & sections:
        return sections
    return set()


def go_variants(argv, goal="both"):
    if "GOMAXPROCS" not in os.environ:
        cpus = len(os.sched_getaffinity(0))
        for n in (1, 2, 4):
            if n < cpus:
                yield Variant(f"go-procs-{n}", argv, {"GOMAXPROCS": n})
    if not {"GOGC", "GOMEMLIMIT"} & os.environ.keys():
        yield Variant("go-gc-50", argv, {"GOGC": 50})
        if goal != "both":
            yield Variant("go-gc-150", argv, {"GOGC": 150})


def runtime_options(kind, args):
    keys = {
        "java": ("JAVA_TOOL_OPTIONS", "JDK_JAVA_OPTIONS", "_JAVA_OPTIONS"),
        "node": ("NODE_OPTIONS",),
        "bun": ("BUN_OPTIONS", "BUN_FLAGS", "NODE_OPTIONS"),
    }
    options = list(args)
    for key in keys[kind]:
        try:
            options.extend(shlex.split(os.environ.get(key, "")))
        except ValueError:
            return None
    if kind == "node" and any(
        arg.startswith(
            ("--env-file", "--experimental-config-file", "--experimental-default-config-file")
        )
        for arg in options
    ):
        return None
    if kind == "java":
        if any(arg.startswith(("@", "-XX:Flags=", "-XX:VMOptionsFile=")) for arg in options):
            return None
        return {
            arg.partition("=")[0].replace("-XX:+", "-XX:").replace("-XX:-", "-XX:")
            for arg in options
        }
    return {
        re.sub("^--no-?", "--", arg.strip("\"'").partition("=")[0].replace("_", "-"))
        for arg in options
    }


def runtime_flags(kind, argv, goal, case_args):
    program, *args = argv
    options = runtime_options(kind, [*args, *case_args])
    if options is None:
        return
    if kind == "java":
        gc = any(re.fullmatch(r"-XX:Use\w+GC", arg) for arg in options)
        tiered = options & {
            "-XX:TieredStopAtLevel",
            "-XX:TieredCompilation",
            "-Xint",
            "-Xcomp",
            "-XX:CompilationMode",
        }
        serial = "-XX:+UseSerialGC"
        level = "-XX:TieredStopAtLevel=1"
        if not gc:
            yield Variant("serial-gc", [program, serial, *args])
            if not tiered:
                yield Variant("client", [program, level, serial, *args])
        if goal != "both" and not tiered:
            yield Variant("tier-one", [program, level, *args])
    elif kind == "node":
        if LOW_MEMORY["node"] not in options:
            yield Variant("v8-small", [program, LOW_MEMORY["node"], *args])
        if not options & {"--max-semi-space-size", "--min-semi-space-size", "--max-heap-size"}:
            yield Variant("v8-young", [program, "--max-semi-space-size=4", *args])
        if goal != "both" and not any(
            key.startswith(("--single-threaded", "--parallel-", "--concurrent-")) for key in options
        ):
            yield Variant("v8-serial", [program, "--single-threaded-gc", *args])
    elif (
        not any(key.startswith("BUN_JSC_") for key in os.environ)
        and "BUN_SMOL" not in os.environ
        and LOW_MEMORY["bun"] not in options
    ):
        yield Variant("bun-smol", [program, LOW_MEMORY["bun"], *args])
        if goal != "both":
            yield Variant("bun-gc", argv, {"BUN_JSC_useConcurrentGC": "false"})


def runtime_variants(kind, argv, *, analysis=None, goal="both", case_args=()):
    yield Variant("release", argv)
    program = argv[0]
    if kind == "elf":
        sections = go_sections(program)
        if sections:
            if analysis is not None:
                analysis["go"] = {"dynamic": ".dynamic" in sections}
            yield from go_variants(argv, goal)
            if ".dynamic" not in sections:
                return
        for n in openmp_limits(program):
            yield Variant(f"omp-{n}", argv, {"OMP_NUM_THREADS": n})
    if kind in ("java", "node", "bun"):
        yield from runtime_flags(kind, argv, goal, case_args)
    if kind == "python" and "PYTHONMALLOC" not in os.environ:
        yield Variant("python-malloc", argv, {"PYTHONMALLOC": "malloc"})
    if sys.platform == "darwin":
        return
    for name in ("arenas", "trim", "combined"):
        if not PROFILES[name].keys() & os.environ.keys():
            yield Variant(name, argv, PROFILES[name])


def build_variants(a, argv, kind, work, rejected, analysis, training, case_args=()):
    variants = list(
        runtime_variants(
            kind, argv, analysis=analysis, goal=getattr(a, "goal", "both"), case_args=case_args
        )
    )
    program, *args = argv
    if not a.no_source and kind in ("python", *JS_RUNTIMES):
        try:
            path, info = source_copy(kind, program, args, work, include_control=True)
            analysis["source"] = info

            def add_source(name, artifact):
                rewritten = argv.copy()
                rewritten[1 + script_offset(kind, args)] = artifact
                variants.append(Variant(name, rewritten, artifact=artifact))
                if kind != "bun" and not (kind == "node" and "static-table-json" in info["rules"]):
                    return
                if not a.no_combine and memory_base:
                    variants.append(
                        Variant(
                            name + "+" + memory_base.name,
                            [program, LOW_MEMORY[kind], *rewritten[1:]],
                            artifact=artifact,
                        )
                    )

            if path:
                memory_base = next(
                    (v for v in variants if v.name in ("bun-smol", "v8-small")), None
                )
                add_source("source", path)
                if info.get("strategy") == "stride":
                    # Retain the previous cache as a competitor under identical runtime flags.
                    if info.get("control") is True:
                        add_source("source+full-table", path.with_stem("full-table"))
                    else:
                        rejected["source+full-table"] = info.get(
                            "control_error", "Missing control copy"
                        )
        except ERRORS as error:
            rejected["source"] = str(error)
    if kind == "elf" and not a.no_bolt:
        try:
            bolt = bolt_path()
            elf_info = analysis["elf"] = {}
            source, sections, extra = prepare_input(program, a.symbols, work, elf_info)
            inlining = ["--inline-small-functions", "--simplify-rodata-loads", "--frame-opt=all"]
            passes = [("bolt", []), ("inline", inlining)]
            if ".rela.text" in sections and not extra:
                passes.append(("inline32", [*inlining, "--inline-small-functions-bytes=32"]))
                if not a.no_profile and not a.probe:

                    def check(path, index):
                        case, reference = training[index]
                        verify_run(a, path, [*args, *case], reference, direct=True)

                    try:
                        flags, info = train_profile(bolt, source, work, check, len(training))
                        analysis["profile"] = info
                        passes.append(
                            ("profile", [*flags, *inlining, "--inline-small-functions-bytes=32"])
                        )
                    except ERRORS as error:
                        rejected["profile"] = str(error)
            for name, flags in passes:
                artifact = work / (name + ".bin")
                try:
                    log = make_candidate(
                        bolt, source, extra, ["--peepholes=all", *flags], artifact, program
                    )
                    overwritten = re.search(
                        r"BOLT: (\d+) out of (\d+) functions were overwritten", log
                    )
                    if overwritten:
                        elf_info.setdefault("rewrites", {})[name] = dict(
                            changed=int(overwritten[1]), total=int(overwritten[2])
                        )
                    variants.append(Variant(name, [artifact, *args], artifact=artifact))
                except ERRORS as error:
                    rejected[name] = str(error)
        except ERRORS as error:
            rejected["bolt"] = str(error)
    return variants


def write_launcher(path, variant, cwd, output_file=None):
    lines = ["#!/bin/sh", "set -eu"]
    if variant.artifact:
        lines.append('root=$(CDPATH= cd -P -- "$(dirname -- "$0")" && pwd)')
    if output_file:
        lines.extend(
            [
                'dest=${1:?"Pass the output file path as the first argument"}',
                "shift",
                'case "$dest" in /*) ;; *) dest="$PWD/$dest" ;; esac',
                'if [ -e "$dest" ] || [ -L "$dest" ]; then echo "Output path already exists" >&2; exit 1; fi',
            ]
        )
    lines.append("cd " + shlex.quote(str(cwd)))
    for key, value in (variant.env or {}).items():
        lines.append("export " + key + "=" + shlex.quote(str(value)))
    args = [
        '"$root/' + arg.name + '"' if arg == variant.artifact else shlex.quote(str(arg))
        for arg in variant.argv
    ]
    if output_file:
        args[variant.argv.index("{output}")] = '"$dest"'
    lines.append("exec " + " ".join(args) + ' "$@"')
    with path.open("x", encoding="utf-8") as out:
        out.write("\n".join(lines) + "\n")
    path.chmod(0o700)


def joint_choice(samples, medians, memory, goal="both"):
    policy = GOALS[goal]
    paired = goal_metrics(goal, memory)
    evidence = {}
    for name in medians[0]:
        if name == "release":
            continue
        evidence[name] = []
        for runs, stats in zip(samples, medians):
            base, row = stats["release"], stats[name]
            metrics = ("seconds", memory, "cpu_seconds")
            if "switch_seconds" in base:
                metrics += ("switch_seconds",)
            if any(base[k] <= 0 for k in metrics):
                evidence[name].append({"passes": False, "reason": "zero-baseline"})
                continue
            ratio = {k: row[k] / base[k] for k in metrics}
            wins = sum(
                all(r[key] < b[key] for key in paired) for b, r in zip(runs["release"], runs[name])
            )
            passed = (
                ratio["seconds"] <= policy.time_limit
                and ratio[memory] <= policy.memory_limit
                and ratio["cpu_seconds"] <= policy.cpu_limit
                and ratio.get("switch_seconds", 1) <= 1.0
                and wins >= math.ceil(len(runs[name]) * 2 / 3)
            )
            evidence[name].append(dict(passes=passed, ratios=ratio, paired_wins=wins))
    ranked = shortlist(evidence, memory, goal)
    return (ranked[0] if ranked else "release"), evidence


def workload(a, path, args, *, direct=False):
    """Fingerprint one run. A file-producing job gets a fresh output directory."""
    if a.probe:
        result = measure_service(a, [path], args)
    elif getattr(a, "output_file", None):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / a.output_file
            call = (
                [str(output) if v == "{output}" else v for v in args] if direct else [output, *args]
            )
            result = run_sample(a, path, call)
            if output.is_symlink() or not output.is_file():
                raise ValueError("Program did not create the expected regular output file")
            with output.open("rb") as stream:
                fingerprint = hashlib.file_digest(stream, "sha256").hexdigest()
            return result, (result.pop("stdout"), result.pop("stderr"), fingerprint)
    else:
        result = run_sample(a, path, args)
    return result, (result.pop("stdout"), result.pop("stderr"))


def verify_run(a, path, args, reference, *, direct=False):
    result, observed = workload(a, path, args, direct=direct)
    if observed[:2] != reference[:2]:
        raise ValueError("Standard output or standard error changed")
    if observed[2:] != reference[2:]:
        raise ValueError("Generated file contents changed")
    return result


def combinations(variants, pilot, memory, goal="both"):
    """Nominate combinations from pilot data. Only fresh measurements can select a winner."""
    base = pilot["release"]
    metrics = ("seconds", memory)
    if any(row[key] <= 0 for row in base for key in metrics):
        return

    def ratio(variant, key):
        return max(
            row[key] / original[key]
            for row, original in zip(pilot[variant.name], base, strict=True)
        )

    settings = [v for v in variants if v.env and not v.artifact and v.name in pilot]
    if not settings:
        return
    primary = goal_metrics(goal, memory)[0]
    gc = 50 if goal == "memory" else 150
    probe = 50 if goal == "both" else gc
    if f"go-gc-{probe}" in pilot and not {"GOGC", "GOMEMLIMIT", "GOMAXPROCS"} & os.environ.keys():
        eligible = [
            v
            for v in settings
            if v.name.startswith("go-procs-")
            and (ratio(v, memory) <= 0.90 if goal == "both" else ratio(v, primary) <= 0.97)
        ]
        for v in sorted(eligible, key=lambda v: ratio(v, primary))[:2]:
            yield Variant(v.name + f"+go-gc-{gc}", v.argv, {**v.env, "GOGC": gc})
    for code in variants:
        if not code.artifact or code.env or "+" in code.name or code.name not in pilot:
            continue
        # A first run is noisy. Use it to prioritize settings, never to accept a winner.
        target = primary
        if goal == "both":
            target = "seconds" if ratio(code, memory) <= 0.97 else memory
        setting = min(settings, key=lambda v: ratio(v, target))
        if ratio(setting, target) <= 0.97:
            yield Variant(code.name + "+" + setting.name, code.argv, setting.env, code.artifact)


def search(a, variants, cases, refs, rejected, work, checks, analysis):
    entries = {}
    pilot = {}

    def prepare(variant):
        launcher = work / ("run-" + variant.name)
        write_launcher(launcher, variant, Path.cwd(), getattr(a, "output_file", None))
        try:
            measurements = []
            for i, (args, reference) in enumerate(checks):
                sample = verify_run(a, launcher, args, reference)
                if i < len(cases):
                    measurements.append(sample)
            pilot[variant.name] = measurements
            entries[variant.name] = launcher
        except ERRORS as error:
            if variant.name == "release":
                raise
            rejected[variant.name] = str(error)

    for variant in variants:
        prepare(variant)
    if not a.no_combine:
        pairs = list(
            combinations(
                variants,
                pilot,
                "tree_pss_kib" if a.tree_ms else "peak_kib",
                getattr(a, "goal", "both"),
            )
        )
        if pairs:
            analysis["combinations"] = {
                "names": [pair.name for pair in pairs],
                "pilot": pilot.copy(),
            }
        for pair in pairs:
            variants.append(pair)
            prepare(pair)
    samples = [{key: [] for key in entries} for _ in cases]
    for run in range(a.runs):
        print(
            f"Run {run + 1}/{a.runs} · Versions tested {len(entries)} · Inputs {len(cases)}",
            file=sys.stderr,
            flush=True,
        )
        for i, args in enumerate(cases):
            names = list(entries)
            start = (i + run) % len(names)
            for name in names[start:] + names[:start]:
                try:
                    samples[i][name].append(verify_run(a, entries[name], args, refs[i]))
                except ERRORS as error:
                    if name == "release":
                        raise
                    rejected[name] = str(error)
                    del entries[name]
                    for case in samples:
                        del case[name]
    return samples


def confirm_choice(a, work, candidate, cases, refs, memory):
    """Repeat the head-to-head comparison, reversing the order on alternate runs."""
    names = ["release", candidate]
    samples = [{key: [] for key in names} for _ in cases]
    for run in range(a.confirm_runs):
        for i, args in enumerate(cases):
            for key in names[:: (-1 if (run + i) % 2 else 1)]:
                row = verify_run(a, work / ("run-" + key), args, refs[i])
                samples[i][key].append(row)
    medians = [medians_of(rows) for rows in samples]
    winner, evidence = joint_choice(samples, medians, memory, getattr(a, "goal", "both"))
    return dict(
        runs=a.confirm_runs,
        memory=memory,
        samples=samples,
        medians=medians,
        comparison=evidence,
        recommended=winner,
    )


def confirm_ranked(a, work, ranked, cases, refs, memory):
    attempts = []
    for candidate in ranked[: a.confirm_limit or 1]:
        result = confirm_choice(a, work, candidate, cases, refs, memory)
        attempts.append(result)
        if result["recommended"] != "release":
            break
    return attempts


def resolve_command(command):
    argv = command[1:] if command[:1] == ["--"] else command
    if not argv:
        raise ValueError("A command is required. Try tavu optimize -- node app.js")
    script = Path(argv[0])
    interpreters = {
        ".js": ["node"],
        ".mjs": ["node"],
        ".cjs": ["node"],
        ".py": ["python3"],
        ".jar": ["java", "-jar"],
    }
    if script.suffix in interpreters and script.is_file():
        argv = [*interpreters[script.suffix], str(script.absolute()), *argv[1:]]
    if sys.platform == "darwin" and script.suffix == ".app" and script.stem.lower() in (
        "google chrome", "google chrome for testing", "google chrome canary", "chromium"
    ):
        argv = [str(script / "Contents" / "MacOS" / script.stem), *argv[1:]]
    path = shutil.which(argv[0])
    if not path and Path(argv[0]).is_file() and os.access(argv[0], os.X_OK):
        path = argv[0]
    if not path:
        raise ValueError(f"Program not found · {argv[0]}")
    program = Path(path).absolute()
    safe_mode(program)
    return [program, *argv[1:]]


def command(a):
    argv = resolve_command(a.command)
    if getattr(a, "goal", None):
        print(f"Goal · {GOALS[a.goal].label} ({a.goal})")
    else:
        a.goal = "both"
    program = argv[0]
    if a.runs < 3 or a.timeout < 1:
        raise ValueError("At least three runs and a positive timeout are required")
    if sys.platform == "darwin" and (a.probe or a.tree_ms is not None):
        raise ValueError("Service probes and --tree-ms require Linux process-tree PSS.")
    if a.probe:
        a.probe = a.probe.absolute()
        if not a.probe.is_file() or not os.access(a.probe, os.X_OK):
            raise ValueError("Test client must be executable")
        if a.stdin or not 0 <= a.warmup_ms < a.timeout * 1000:
            raise ValueError(
                "Server tests cannot use --stdin. The wait must be shorter than the timeout."
            )
        if a.tree_ms is None:
            a.tree_ms = 25
    if a.tree_ms is not None and a.tree_ms < 1:
        raise ValueError("Sampling interval must be at least 1 ms")
    if a.sustain_latency and not a.sustain_seconds:
        raise ValueError("--sustain-latency requires --sustain-seconds")
    if a.sustain_limit is not None and (not a.sustain_seconds or a.sustain_limit < 1):
        raise ValueError("--sustain-limit requires --sustain-seconds and a positive candidate limit")
    if a.sustain_cases and not a.sustain_seconds:
        raise ValueError("--sustain-cases requires --sustain-seconds")
    if a.sustain_seconds is not None and (
        not a.probe or a.sustain_seconds < 1 or a.sustain_seconds + a.warmup_ms / 1000 >= a.timeout
    ):
        raise ValueError("Sustained load requires --probe and a positive duration shorter than the timeout")
    sustained = (
        load_cases(argparse.Namespace(cases=a.sustain_cases, arg=[])) if a.sustain_cases else [[]]
    )
    kind = runtime(program)
    if a.confirm_limit is not None and (a.confirm_runs is None or a.confirm_limit < 1):
        raise ValueError("--confirm-limit requires --confirm-runs and a positive candidate limit")
    if a.confirm_runs is not None and (a.confirm_runs < 3 or a.probe or kind == "chromium"):
        raise ValueError("--confirm-runs requires at least three runs for ordinary commands")
    if a.output_file is not None:
        if (
            not a.output_file
            or Path(a.output_file).name != a.output_file
            or a.output_file in (".", "..")
        ):
            raise ValueError("--output-file requires a filename without a directory")
        if argv.count("{output}") != 1 or a.probe or kind == "chromium":
            raise ValueError(
                "File tests require exactly one {output} argument. Servers and browsers are unsupported."
            )
    elif "{output}" in argv:
        raise ValueError("{output} requires --output-file")
    if a.symbols and (kind != "elf" or a.no_bolt):
        raise ValueError("--symbols requires an ELF program with BOLT enabled")
    check_explicit_symbols(program, a.symbols)
    target = a.out.absolute()
    if target.exists() or target.is_symlink():
        raise ValueError(f"Choose a new output directory · {target}")
    if kind == "chromium" and not a.probe:
        if len(argv) != 1:
            raise ValueError(
                "For local browser tests supply only the program path. Put --tabs and --sites before --."
            )
        from .chromium import browser_search

        return browser_search(a, program, target)
    cases = load_cases(a)
    extra = load_cases(argparse.Namespace(cases=a.verify_cases, arg=[])) if a.verify_cases else []
    if any(item in cases for item in extra):
        raise ValueError("Verification inputs must be separate from measured inputs")
    if any("{output}" in args for args in cases + extra):
        raise ValueError("{output} must be a fixed command argument")
    refs = []
    for args in cases + extra:
        if a.probe:
            row = measure_service(a, argv, args)
            ref = (row["stdout"], row["stderr"])
        else:
            _, ref = workload(a, program, [*argv[1:], *args], direct=True)
        refs.append(ref)
    checks = list(zip(cases + extra, refs, strict=True))
    rejected = {}
    analysis = {}
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        work = Path(temp)
        case_args = [] if a.probe else [arg for args in cases + extra for arg in args]
        variants = build_variants(
            a, argv, kind, work, rejected, analysis, checks[: len(cases)], case_args
        )
        samples = search(a, variants, cases, refs, rejected, work, checks, analysis)
        medians = [medians_of(rows) for rows in samples]
        memory = "tree_pss_kib" if a.tree_ms else "peak_kib"
        winner, evidence = joint_choice(samples, medians, memory, a.goal)
        if any(ref[0] == EMPTY and (len(ref) == 2 or ref[2] == EMPTY) for ref in refs):
            analysis["warning"] = "Output is empty. Could not verify functional equivalence."
            winner = "release"
        confirmation = None
        if a.confirm_runs and winner != "release":
            attempts = confirm_ranked(
                a, work, shortlist(evidence, memory, a.goal), cases, refs, memory
            )
            confirmation = attempts[-1]
            winner = confirmation["recommended"]
            if winner == "release":
                analysis["warning"] = "The gain did not hold up in confirmation runs. Kept the original."
        sustained_result = None
        if a.sustain_seconds and winner != "release":
            sustained_result = try_candidates(
                a, work, shortlist(evidence, memory, a.goal), sustained
            )
            winner = sustained_result[-1]["recommended"]
            if winner == "release":
                analysis["warning"] = "Sustained load verification failed. Kept the original."
        selected = next(v for v in variants if v.name == winner)
        report = dict(
            runtime=kind,
            goal=a.goal,
            tavu=VERSION,
            measurement="service"
            if a.probe
            else "wait4"
            if sys.platform == "darwin" or core_path("tavu-runner")
            else "gnu-time",
            recommended=winner,
            memory=memory,
            runs=a.runs,
            workload="service" if a.probe else "command",
            analysis=analysis,
            medians=medians,
            comparison=evidence,
            rejected=rejected,
            samples=samples,
            stdout_sha256=[ref[0] for ref in refs[: len(cases)]],
            verification=dict(
                extra_cases=len(extra), stdout_sha256=[ref[0] for ref in refs[len(cases) :]]
            ),
        )
        if confirmation:
            report["confirmation"] = confirmation
            report["confirm_policy"] = dict(
                limit=a.confirm_limit or 1, runs=a.confirm_runs, prior=attempts[:-1]
            )
        if sustained_result:
            report["sustained"] = sustained_result[-1]
            report["sustain_policy"] = dict(
                limit=a.sustain_limit or 1,
                latency=a.sustain_latency,
                latency_pairs=a.sustain_latency,
                duration=a.sustain_seconds,
                cases=len(sustained),
                prior=sustained_result[:-1],
            )
        if a.output_file:
            report["workload"] = "file"
            report["file_sha256"] = [r[2] for r in refs[: len(cases)]]
            report["verification"]["file_sha256"] = [r[2] for r in refs[len(cases) :]]
        bundle = work / "bundle"
        bundle.mkdir(mode=0o700)
        if selected.artifact:
            shutil.copy(selected.artifact, bundle / selected.artifact.name)
        if selected.name.partition("+")[0] == "source":
            original = Path(argv[1 + script_offset(kind, argv[1:])])
            patch = difflib.diff_bytes(
                difflib.unified_diff,
                original.read_bytes().splitlines(True),
                selected.artifact.read_bytes().splitlines(True),
                fromfile=os.fsencode(original.name),
                tofile=os.fsencode(selected.artifact.name),
            )
            (bundle / "change.diff").write_bytes(b"".join(patch))
        report["settings"] = {key: value for key, value in (selected.env or {}).items()}
        if len(selected.argv) > len(argv):
            report["runtime_flags"] = selected.argv[1 : 1 + len(selected.argv) - len(argv)]
        write_launcher(bundle / "run", selected, Path.cwd(), a.output_file)
        for args, reference in checks:
            verify_run(a, bundle / "run", args, reference)
        (bundle / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
        write_report(bundle / "report.html", [(program.name, report)])
        seal(bundle, a.goal)
        verify_bundle(bundle)
        bundle.rename(target)
    if winner == "release":
        message = "No candidate met both time and memory criteria. Kept the original."
        if a.goal != "both":
            message = "No candidate met the goal. Kept the original."
        print(analysis.get("warning", message))
    elif winner.partition("+")[0] == "source":
        print(f"Source diff → {target / 'change.diff'}")
    print(f"{kind} · {winner} → {target / 'run'}")
    for index, row in enumerate(medians):
        base, pick = row["release"], row[winner]
        print(
            f"Input {index + 1} · {base['seconds'] * 1000:,.1f} → {pick['seconds'] * 1000:,.1f} ms"
            f" · {base[memory] / 1024:,.1f} → {pick[memory] / 1024:,.1f} MiB"
        )
    print(f"Report → {target / 'report.html'}")


def add_optimize(commands):
    p = commands.add_parser("optimize", help="Improve command speed and memory use together")
    p.set_defaults(handler=command, diagnostics=True, arg=[])
    p.add_argument("--goal", choices=GOALS, help="Selection goal (default both)")
    p.add_argument("-o", "--out", type=Path, default=Path("tavu-result"))
    p.add_argument("--cases", type=Path, help="JSON argument arrays to append to the command")
    p.add_argument(
        "--verify-cases", type=Path, help="Separate JSON inputs for correctness checks only"
    )
    p.add_argument("--runs", type=int, default=7)
    p.add_argument(
        "--confirm-limit", type=int, help="Maximum candidates to retest (default 1)"
    )
    p.add_argument("--confirm-runs", type=int, help="Compare the initial selection with the original again")
    p.add_argument("--timeout", type=int, default=120)
    p.add_argument("--tree-ms", type=int)
    p.add_argument("--stdin", type=Path)
    p.add_argument("--output-file", help="Temporary output filename to substitute for {output} in the command")
    p.add_argument(
        "--sustain-seconds", type=int, help="Verify the initial selection under fixed-duration client load"
    )
    p.add_argument(
        "--sustain-cases", type=Path, help="JSON argument arrays for the fixed-duration client"
    )
    p.add_argument(
        "--sustain-limit",
        type=int,
        help="Maximum candidates to verify after the first stage (default 1)",
    )
    p.add_argument(
        "--sustain-latency",
        action="store_true",
        help="Reject a candidate if p95 or p99 request latency rises",
    )
    p.add_argument("--probe", type=Path, help="Test client to run while the server is running")
    p.add_argument("--warmup-ms", type=int, default=500, help="Wait before starting the test client")
    p.add_argument("--tabs", type=int, default=18, help="Number of local Chromium tabs")
    p.add_argument("--sites", type=int, default=3, help="Number of local Chromium sites")
    p.add_argument("--settle", type=int, default=3, help="Wait after loading (seconds)")
    p.add_argument(
        "--no-source", action="store_true", help="Skip changes to a source copy"
    )
    p.add_argument(
        "--no-combine", action="store_true", help="Disable combined code and runtime trials"
    )
    p.add_argument(
        "--no-profile", action="store_true", help="Skip runtime profiling for ELF"
    )
    p.add_argument("--symbols", type=Path, help="Separate ELF symbol file")
    p.add_argument("--no-bolt", action="store_true", help="Skip ELF rewriting")
    p.add_argument("command", nargs=argparse.REMAINDER, help="-- PROGRAM ARG ...")
