"""Language-aware CPU evidence, separate from timings used in comparisons."""

import argparse
import json
import pstats
import subprocess
import tempfile
from collections import Counter
from pathlib import Path
from urllib.parse import unquote, urlsplit

from .bolt import bolt_path, train_profile
from .elf import check_explicit_symbols, prepare_input
from .measure import run_sample
from .optimize import resolve_command, runtime
from .source import source_copy


def js_profile(folder):
    samples = Counter()
    for path in folder.glob("*.cpuprofile"):
        profile = json.loads(path.read_text())
        hits = Counter(profile.get("samples", []))
        for node in profile["nodes"]:
            frame = node["callFrame"]
            url = frame["url"]
            file = Path(unquote(urlsplit(url).path)).name if url.startswith("file:") else url
            key = (frame["functionName"] or "(anonymous)", file, frame["lineNumber"] + 1)
            samples[key] += hits[node["id"]]
    total = sum(samples.values())
    if not total:
        raise ValueError("JavaScript çalışma ortamı örnek üretmedi. Daha uzun bir girdi deneyin.")
    return [
        dict(
            function=key[0],
            file=key[1],
            line=key[2],
            samples=count,
            sample_percent=round(100 * count / total, 2),
        )
        for key, count in samples.most_common(12)
        if count
    ]


def python_profile(path):
    data = pstats.Stats(str(path))
    return [
        dict(
            function=name,
            file=Path(file).name,
            line=number,
            calls=value[1],
            self_ms=round(value[2] * 1000, 3),
            cumulative_ms=round(value[3] * 1000, 3),
        )
        for (file, number, name), value in sorted(data.stats.items(), key=lambda item: -item[1][2])[
            :12
        ]
    ]


def profile_command(a):
    argv = resolve_command(a.command)
    program, *args = argv
    kind = runtime(program)
    if a.timeout < 1:
        raise ValueError("Zaman aşımı pozitif olmalı")
    if a.report and (a.report.exists() or a.report.is_symlink()):
        raise ValueError(f"Rapor zaten var — {a.report}")
    if kind in ("python", "node", "bun") and (not args or args[0].startswith("-")):
        raise ValueError("Profil için betik yolunu çalıştırıcıdan hemen sonra verin.")
    if kind == "chromium" and not args:
        raise ValueError("Tarayıcı için optimize komutunu kullanın")
    if a.symbols and kind != "elf":
        raise ValueError("--symbols ELF programı gerektirir")
    check_explicit_symbols(program, a.symbols)
    reference = run_sample(a, program, args)
    details = {}
    if kind in ("python", "node", "bun"):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            if kind in ("node", "bun"):
                options = ["--cpu-prof", f"--cpu-prof-dir={folder}"]
            else:
                options = ["-m", "cProfile", "-o", str(folder / "run.prof")]
            comparison = run_sample(a, program, [*options, *args])
            if comparison["stdout"] != reference["stdout"]:
                raise ValueError("Ölçüm sırasında programın çıktısı değişti")
            details["hotspots"] = (
                js_profile(folder)
                if kind in ("node", "bun")
                else python_profile(folder / "run.prof")
            )
            try:
                _, details["source"] = source_copy(kind, program, args, folder)
            except (OSError, ValueError, SyntaxError, subprocess.SubprocessError) as error:
                details["source_error"] = str(error)
    if kind == "elf":
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            try:
                info = details["elf"] = {}
                source, sections, extra = prepare_input(program, a.symbols, folder, info)
                if extra or ".rela.text" not in sections:
                    raise ValueError("İşlev profili için semboller ve .rela.text gerekli")

                def check(path, index):
                    row = run_sample(a, path, args)
                    if any(row[key] != reference[key] for key in ("stdout", "stderr")):
                        raise ValueError("Profil çalıştırmasında çıktı değişti")

                _, details["native_profile"] = train_profile(bolt_path(), source, folder, check, 1)
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                details["profile_error"] = str(error)
    report = dict(runtime=kind, measured=reference, **details)
    if a.report:
        with a.report.open("x", encoding="utf-8") as file:
            json.dump(report, file, indent=2, ensure_ascii=False)
    print(json.dumps(report, indent=2, ensure_ascii=False))


def add_profile(commands):
    p = commands.add_parser(
        "profile", help="Çalışma maliyetini ve ELF/Node.js/Bun/Python işlevlerini ölç"
    )
    p.set_defaults(handler=profile_command, diagnostics=True)
    p.add_argument("--report", type=Path)
    p.add_argument("--timeout", type=int, default=120)
    p.add_argument("--stdin", type=Path)
    p.add_argument("--tree-ms", type=int)
    p.add_argument("--symbols", type=Path, help="Ayrı ELF sembol dosyası")
    p.add_argument("command", nargs=argparse.REMAINDER)
