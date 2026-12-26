"""Binaryen backend. Treat modules as opaque data until a runner is supplied."""

import hashlib
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from .elf import ROOT
from .measure import medians_of, run_sample
from .optimize import EMPTY, joint_choice
from .search import load_cases, publish, report_path


def tool(name):
    local = ROOT / ".tools/usr/bin" / name
    binary = local if local.is_file() else shutil.which(name)
    if not binary:
        raise ValueError(f"{name} bulunamadı. binaryen ve wabt paketlerini kurun.")
    return binary


def validate(binary):
    with binary.open("rb") as stream:
        if stream.read(8) != b"\0asm\x01\0\0\0":
            raise ValueError("Standart bir WebAssembly modülü gerekli")
    subprocess.run([tool("wasm-validate"), binary], check=True)


def wasm_command(a):
    original = a.source.resolve()
    validate(original)
    target = (a.output or original.with_name(original.stem + ".tavu.wasm")).absolute()
    if target.exists() or target.is_symlink():
        raise ValueError(f"Çıktı zaten var — {target}")
    report = report_path(a, target)
    if a.runner:
        if a.runs < 3 or a.timeout <= 0:
            raise ValueError("En az üç tekrar ve pozitif zaman aşımı gerekli")
        a.runner = a.runner.absolute()
        if not a.runner.is_file() or not os.access(a.runner, os.X_OK):
            raise ValueError("Çalıştırılabilir --runner dosyası gerekli")
        cases = load_cases(a)
    elif a.cases or a.arg:
        raise ValueError("Girdi vermek için --runner kullanın")
    optimizer = tool("wasm-opt")
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        folder = Path(tmp)
        paths = {"release": original}
        seen = set()
        rejected = {}
        for level in ("O2", "O3", "Oz"):
            output = folder / f"{level}.wasm"
            subprocess.run([optimizer, original, "-" + level, "-o", output], check=True)
            validate(output)
            with output.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").digest()
            if digest not in seen:
                paths[level] = output
                seen.add(digest)

        sizes = {k: v.stat().st_size for k, v in paths.items()}
        samples = []
        if a.runner:
            refs = []
            for args in cases:
                row = run_sample(a, a.runner, [original, *args])
                refs.append((row["stdout"], row["stderr"]))
            samples = [{key: [] for key in paths} for _ in cases]
            for i in range(a.runs):
                for j, args in enumerate(cases):
                    order = list(paths)
                    offset = (i + j) % len(order)
                    for key in order[offset:] + order[:offset]:
                        try:
                            row = run_sample(a, a.runner, [paths[key], *args])
                            if (row.pop("stdout"), row.pop("stderr")) != refs[j]:
                                raise ValueError("Test çıktısı farklı")
                            samples[j][key].append(row)
                        except (OSError, ValueError, subprocess.SubprocessError) as error:
                            if key == "release":
                                raise
                            rejected[key] = str(error)
                            del paths[key]
                            for case in samples:
                                del case[key]
            medians = [medians_of(r) for r in samples]
            winner, evidence = joint_choice(samples, medians, "peak_kib")
            if any(out == EMPTY for out, _ in refs):
                winner = "release"
            summary = dict(
                runtime="wasm",
                recommended=winner,
                memory="peak_kib",
                medians=medians,
                comparison=evidence,
                sizes=sizes,
                runs=a.runs,
                rejected=rejected,
                stdout_sha256=[ref[0] for ref in refs],
            )
        else:
            winner = min(sizes, key=sizes.get)
            print("Modüller yapısal olarak doğrulandı. Çalıştırılmadan boyuta göre seçildi.")
            summary = dict(runtime="wasm", recommended=winner, sizes=sizes, goal="bytes")
        result = paths[winner]
        if winner == "release":
            result = folder / "release.wasm"
            shutil.copyfile(original, result)
        result.chmod(original.stat().st_mode & 0o777)
        publish(result, target, report, summary, samples)


def add_wasm(commands):
    p = commands.add_parser("wasm", help="Derlenmiş WebAssembly modüllerini optimize et")
    p.set_defaults(handler=wasm_command, diagnostics=True)
    p.add_argument("source", type=Path)
    p.add_argument("-o", "--output", type=Path)
    p.add_argument("--report", type=Path)
    p.add_argument("--runner", type=Path, help="Modül yolunu ilk argüman olarak alan istemci")
    p.add_argument("--cases", type=Path)
    p.add_argument("--arg", action="append", default=[])
    p.add_argument("--runs", type=int, default=7)
    p.add_argument("--timeout", type=int, default=120)
