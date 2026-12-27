#!/usr/bin/env python3
"""Tavu — Aynı programı hız, bellek ve çıktı doğruluğu açısından karşılaştırır."""

import argparse
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from tavu_core import VERSION
from tavu_core.bolt import bolt_path, make_candidate, profile_flags, train_profile
from tavu_core.doctor import cmake_path
from tavu_core.elf import elf_sections as elf_sections
from tavu_core.elf import inspect_command, prepare_input, require_native
from tavu_core.measure import measure as measure
from tavu_core.measure import measure_command, medians_of, run_sample
from tavu_core.search import choose_cases as choose_cases
from tavu_core.search import compare, load_cases, publish, report_path


def choose(stats, goal):
    # Avoid switching builds on small differences or large regressions.
    base = stats["release"]
    eligible = [
        name
        for name, row in stats.items()
        if name != "release"
        and base[goal] > 0
        and row[goal] <= 0.97 * base[goal]
        and all(row[k] <= 1.05 * base[k] for k in base)
    ]
    return min(eligible, key=lambda n: stats[n][goal], default="release")


def auto_optimize(a, folder, original, source, names, extra, bolt, dest):
    cases = load_cases(a)
    report = report_path(a, dest)
    refs = [run_sample(a, original, args)["stdout"] for args in cases]

    def checked(path, i=0):
        sample = run_sample(a, path, cases[i])
        if sample.pop("stdout") != refs[i]:
            raise ValueError(f"{i + 1}. girdide standart çıktı değişti")
        return sample

    paths = {"release": original}
    failures = {}
    basic = ["--peepholes=all"]
    variants = {
        "bolt": basic,
        "inline": basic
        + ["--inline-small-functions", "--simplify-rodata-loads", "--frame-opt=all"],
    }
    errors = (OSError, ValueError, subprocess.CalledProcessError)
    info = None
    if ".rela.text" in names and not extra:
        try:
            flags, info = train_profile(bolt, source, folder, checked, len(cases))
            variants["profile"] = basic + flags
        except errors as error:
            failures["profile"] = str(error)
    for name, flags in variants.items():
        path = folder / name
        try:
            make_candidate(bolt, source, extra, flags, path, original)
            for i in range(len(cases)):
                checked(path, i)
            paths[name] = path
        except errors as error:
            failures[name] = str(error)

    winner, summary, samples = compare(a, paths, failures, refs, checked)
    if info:
        summary["analysis"] = {"profile": info}
    result = paths[winner]
    if winner == "release":
        result = folder / "original"
        shutil.copy(original, result)
    publish(result, dest, report, summary, samples)


def rewrite(a):
    original = a.source.resolve()
    dest = (a.output or original.with_name(original.name + ".tavu")).absolute()
    if dest.exists() or dest.is_symlink():
        raise ValueError(f"Mevcut dosyanın üzerine yazılmadı — {dest}")
    if a.auto or a.profile or a.bench or a.best:
        require_native(original)
    bolt = bolt_path()
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        folder = Path(tmp)
        source, names, extra = prepare_input(original, a.symbols, folder)
        if a.auto:
            return auto_optimize(a, folder, original, source, names, extra, bolt, dest)
        if a.profile and (".rela.text" not in names or extra):
            raise ValueError(
                "Profil modu .symtab ve .rela.text gerektirir. Statik mod kullanılabilir."
            )
        candidate = folder / "candidate"
        flags = ["--peepholes=all"]
        if a.profile or a.bench or a.best:
            reference = run_sample(a, original, a.arg)["stdout"]

            def checked(path):
                sample = run_sample(a, path, a.arg)
                if sample.pop("stdout") != reference:
                    raise ValueError("Standart çıktı değişti, aday kaydedilmedi")
                return sample

        if a.profile:
            flags.extend(profile_flags(bolt, source, folder, checked))
        print(make_candidate(bolt, source, extra, flags, candidate, original), end="")
        if a.profile or a.bench or a.best:
            checked(candidate)
            samples = {"release": [], "bolt": []}
            for i in range(a.runs):
                pair = [("release", original), ("bolt", candidate)]
                for name, path in pair[:: (-1 if i % 2 else 1)]:
                    samples[name].append(checked(path))
            stats = medians_of(samples)
            winner = choose(stats, a.goal)
            print(
                json.dumps(
                    dict(medians=stats, recommended=winner, stdout_sha256=reference), indent=2
                )
            )
        else:
            print("Aday çalıştırılmadı. Doğruluk ve performans ölçülmedi.")
        if a.best and winner == "release":
            copy = folder / "release"
            shutil.copy(original, copy)
            os.link(copy, dest)
            print(f"Özgün sürüm kopyalandı → {dest}")
        else:
            os.link(candidate, dest)
            print(f"BOLT adayı → {dest}")


def optimize(a):
    if a.binary.is_absolute() or ".." in a.binary.parts:
        raise ValueError("Çalıştırılabilir dosya yolu derleme dizinine göre olmalı")
    root = a.out.resolve()
    root.mkdir(parents=True, exist_ok=False)
    profiles = root / "profiles"
    profiles.mkdir()
    if any(c.isspace() for c in str(root)):
        raise ValueError("GCC profil yolu boşluk içeremez")

    def build(name, flags):
        folder = root / name
        subprocess.run(
            [
                cmake_path(),
                "-S",
                a.source,
                "-B",
                folder,
                "-DCMAKE_C_COMPILER=gcc",
                "-DCMAKE_CXX_COMPILER=g++",
                "-DCMAKE_BUILD_TYPE=Release",
                *[f"-DCMAKE_{lang}_FLAGS_RELEASE={flags} -DNDEBUG" for lang in ("C", "CXX")],
            ],
            check=True,
        )
        subprocess.run(
            [cmake_path(), "--build", folder, "--target", a.target, "--parallel", str(a.jobs)],
            check=True,
        )
        binary = folder / a.binary
        if not binary.is_file():
            raise FileNotFoundError(binary)
        return binary

    release = build("release", "-O3")
    reference = run_sample(a, release, a.arg)["stdout"]

    def checked(binary):
        sample = run_sample(a, binary, a.arg)
        if sample.pop("stdout") != reference:
            raise ValueError(f"{binary} standart çıktısı farklı, seçim iptal edildi")
        return sample

    training = build("pgo", f"-O3 -fprofile-generate={profiles} -fprofile-update=atomic")
    checked(training)
    if not any(profiles.rglob("*.gcda")):
        raise ValueError("GCC profil üretmedi")
    optimized = build("pgo", f"-O3 -flto=auto -fprofile-use={profiles} -Werror=missing-profile")
    compact = build("compact", "-Os -flto=auto")
    binaries = dict(release=release, pgo=optimized, compact=compact)
    for binary in binaries.values():
        checked(binary)
    samples = {name: [] for name in binaries}
    order = list(binaries)
    rng = random.Random(42)
    for _ in range(a.runs):
        rng.shuffle(order)
        for name in order:
            samples[name].append(checked(binaries[name]))
    medians = medians_of(samples)
    winner = choose(medians, a.goal)
    report = dict(
        goal=a.goal,
        winner=winner,
        medians=medians,
        samples=samples,
        stdout_sha256=reference,
        executable=str(binaries[winner]),
    )
    (root / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    (root / "best").symlink_to(binaries[winner].relative_to(root))
    print(json.dumps(medians, indent=2), f"\nSeçilen sürüm {winner} → {root / 'best'}")


def chromium(a):
    src = a.source.resolve()
    patch = Path(__file__).with_name("chromium.patch").resolve()
    git = ["git", "-C", src, "apply"]
    if a.action == "undo":
        subprocess.run([*git, "--reverse", patch], check=True)
        return
    if subprocess.run([*git, "--reverse", "--check", patch], stderr=subprocess.DEVNULL).returncode:
        subprocess.run([*git, "--check", patch], check=True)
        if a.action != "check":
            subprocess.run([*git, patch], check=True)
    if a.action == "build":
        out = "out/Tavu"
        subprocess.run(
            ["gn", "gen", out, "--args=is_debug=false is_component_build=false symbol_level=0"],
            cwd=src,
            check=True,
        )
        subprocess.run(["autoninja", "-C", out, "-j", str(a.jobs), "chrome"], cwd=src, check=True)
        print(src / out / "chrome")


def positive(s):
    if int(s) < 1:
        raise argparse.ArgumentTypeError("Pozitif sayı gerekli")
    return int(s)


def add_inspect(commands):
    inspect = commands.add_parser(
        "inspect", help="ELF, PE32+ ve Mach-O başlıklarını çalıştırmadan incele"
    )
    inspect.set_defaults(handler=inspect_command)
    inspect.add_argument("source", type=Path)


def register_commands(commands, selected):
    # Static inspection doesn't need to load the optimizer or its CLI parsers.
    if selected == "inspect":
        add_inspect(commands)
        return

    from tavu_core.analyze import add_analyze

    if selected == "analyze":
        add_analyze(commands)
        return

    from tavu_core.compact import add_compact
    from tavu_core.compare import add_compare
    from tavu_core.doctor import add_doctor
    from tavu_core.idle import add_idle
    from tavu_core.latency import add_latency
    from tavu_core.memory import memory_command
    from tavu_core.optimize import add_optimize
    from tavu_core.profile import add_profile
    from tavu_core.report import add_report
    from tavu_core.soak import add_soak
    from tavu_core.verify import add_verify
    from tavu_core.wasm import add_wasm

    add_doctor(commands)
    add_verify(commands)
    add_soak(commands)
    add_idle(commands)
    add_latency(commands)
    add_optimize(commands)
    add_analyze(commands)
    add_report(commands)
    add_profile(commands)
    add_wasm(commands)
    add_compact(commands)
    add_compare(commands)
    add_inspect(commands)
    for name, handler in (
        ("binary", rewrite),
        ("tune", optimize),
        ("chromium", chromium),
        ("measure", measure_command),
        ("memory", memory_command),
    ):
        p = commands.add_parser(
            name,
            help={
                "binary": "ELF makine kodunu yeniden düzenle",
                "tune": "GCC/CMake projesini profille ve derle",
                "chromium": "Chromium kaynak yamasını yönet",
                "measure": "Tek programın süresini ve belleğini ölç",
                "memory": "glibc bellek ayarlarını dene",
            }[name],
        )
        p.set_defaults(handler=handler)
        p.add_argument("source", type=Path)
        if name in ("tune", "chromium"):
            p.add_argument("--jobs", type=positive, default=2)
        if name == "chromium":
            p.add_argument("action", choices=["check", "apply", "build", "undo"])
        else:
            if name == "memory":
                p.add_argument("-o", "--output", type=Path)
                p.add_argument("--cases", type=Path)
                p.add_argument("--report", type=Path)
            elif name == "measure":
                p.add_argument("--report", type=Path)
            elif name == "binary":
                p.add_argument("-o", "--output", type=Path)
                p.add_argument("--symbols", type=Path, help="Eşleşen .debug dosyası")
                p.add_argument(
                    "--auto", action="store_true", help="Farklı adayları çalıştır, ölç ve seç"
                )
                p.add_argument("--cases", type=Path, help="--auto için JSON girdi listesi")
                p.add_argument("--report", type=Path, help="--auto ölçüm raporunun yolu")
                p.add_argument("--best", action="store_true", help="Ölç ve önerilen sürümü yaz")
                p.add_argument("--bench", action="store_true", help="Programları çalıştır ve ölç")
                p.add_argument(
                    "--profile", action="store_true", help="Çalıştır, profil çıkar ve ölç"
                )
            else:
                p.add_argument("target")
                p.add_argument("binary", type=Path)
                p.add_argument("--out", type=Path, default=Path("tavu-out"))
            p.add_argument("--arg", action="append", default=[])
            p.add_argument("--stdin", type=Path, help="Her koşuda baştan okunacak dosya")
            p.add_argument(
                "--tree-ms", type=positive, help="Süreç ağacı PSS örnekleme aralığı (ms)"
            )
            p.add_argument("--runs", type=positive, default=1 if name == "measure" else 7)
            p.add_argument("--timeout", type=positive, default=120)
            if name != "measure":
                p.add_argument(
                    "--goal",
                    choices=["seconds", "cpu_seconds", "peak_kib", "tree_pss_kib"],
                    default="peak_kib" if name == "memory" else "cpu_seconds",
                )


def main():
    # Keep bundled shared libraries out of the programs being measured.
    if getattr(sys, "frozen", False):
        old = os.environ.pop("LD_LIBRARY_PATH_ORIG", None)
        if old is not None:
            os.environ["LD_LIBRARY_PATH"] = old
        else:
            os.environ.pop("LD_LIBRARY_PATH", None)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=f"Tavu {VERSION}")
    commands = parser.add_subparsers(required=True)
    args = sys.argv[1:]
    register_commands(commands, args[0] if args else None)
    if args and args[0] not in (*commands.choices, "-h", "--help", "--version"):
        args.insert(0, "wasm" if args[0].endswith(".wasm") else "binary")
    a = parser.parse_args(args)
    if getattr(a, "goal", None) == "tree_pss_kib" and not a.tree_ms:
        a.tree_ms = 25
    if a.handler is rewrite:
        if (a.tree_ms or a.stdin) and not (a.auto or a.best or a.bench or a.profile):
            parser.error("Girdi ve PSS ölçümü için bir çalıştırma modu gerekli")
        if (a.cases or a.report) and not a.auto:
            parser.error("--cases ve --report için --auto gerekli")
        if a.auto and (a.best or a.profile or a.bench):
            parser.error("--auto zaten ölçüm, uygun dosyalarda profil ve seçim içerir")
    try:
        a.handler(a)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Hata — {error}\n")


if __name__ == "__main__":
    main()
