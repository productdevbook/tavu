"""LLVM BOLT integration for supported ELF files."""

import mmap
import re
import shutil
import subprocess
from pathlib import Path

from .elf import ROOT, architecture


def bolt_path():
    local = ROOT / ".tools/usr/lib/llvm-18/bin/llvm-bolt"
    if local.is_file():
        return local
    path = shutil.which("llvm-bolt-18") or shutil.which("llvm-bolt")
    if not path:
        raise ValueError("LLVM BOLT bulunamadı. Ubuntu 24.04 için bolt-18 kurun.")
    return Path(path).resolve()


def runtime_scope(source, folder):
    """Keep Node's embedded V8 builtins out of the rewriting pass."""
    with (
        source.open("rb") as stream,
        mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data,
    ):
        if data.find(b"node_module_register\0") < 0:
            return []
    symbols = folder / "tavu-node.symbols"
    if not symbols.exists():
        with (
            symbols.open("xb") as out,
            subprocess.Popen(
                ["nm", "-P", "--defined-only", source],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            ) as reader,
        ):
            for line in reader.stdout:
                parts = line.split()
                if len(parts) >= 2 and parts[1] == b"T" and parts[0].startswith(b"_ZN4node"):
                    out.write(parts[0] + b"\n")
        if reader.returncode or not symbols.stat().st_size:
            raise ValueError(
                "Node.js için açık işlev sembolleri gerekli. Komut optimizasyonunu deneyin."
            )
    if not symbols.stat().st_size:
        raise ValueError("Node.js işlev sembolleri bulunamadı")
    return [f"--funcs-file-no-regex={symbols}", "--thread-count=2"]


def make_candidate(bolt, source, extra, flags, candidate, original):
    # Avoid multi-megabyte padding on small binaries.
    alignment = ["--no-huge-pages"] if original.stat().st_size < 2**21 else []
    scope = runtime_scope(source, candidate.parent)
    log = subprocess.run(
        [bolt, source, *extra, *scope, *alignment, *flags, "-o", candidate],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
    )
    if log.returncode:
        raise ValueError(f"BOLT ({log.returncode}) — {log.stdout[-600:]}")
    if "BOLT: 0 out of " in log.stdout:
        raise ValueError("BOLT hiçbir işlevi değiştirmedi")
    if extra and not re.search(r"BOLT: [1-9]\d* out of \d+ functions were overwritten", log.stdout):
        raise ValueError("BOLT sembolsüz dosyada değiştirilen işlev bildirmedi")
    if not candidate.is_file() or not candidate.stat().st_size:
        raise ValueError("BOLT aday üretmedi")
    if architecture(candidate) != architecture(original):
        raise ValueError("Aday mimarisi özgün dosyadan farklı")
    candidate.chmod(original.stat().st_mode & 0o777)
    return log.stdout


def profile_flags(bolt, source, folder, check):
    if runtime_scope(source, folder):
        raise ValueError("Node.js için çalışma zamanı profilini kullanın")
    instrumented = folder / "instrumented"
    data = folder / "training.fdata"
    subprocess.run(
        [bolt, source, "--instrument", f"--instrumentation-file={data}", "-o", instrumented],
        check=True,
    )
    check(instrumented)
    if not data.is_file() or not data.stat().st_size:
        raise ValueError("Profil verisi oluşmadı")
    return [
        f"--data={data}",
        "--reorder-blocks=ext-tsp",
        "--reorder-functions=hfsort+",
        "--split-functions",
        "--split-all-cold",
    ]
