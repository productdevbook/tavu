"""LLVM BOLT integration for supported ELF files."""

import mmap
import re
import shutil
import subprocess
from collections import Counter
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


def merger_path(bolt):
    if bolt and bolt.with_name("merge-fdata").is_file():
        return bolt.with_name("merge-fdata")
    return shutil.which("merge-fdata-18") or shutil.which("merge-fdata")


def hot_edges(data):
    """Count BOLT legacy branch records with a named destination at entry."""
    entries = Counter()
    with data.open("rb") as stream:
        for line in stream:
            fields = line.split()
            if len(fields) != 8 or fields[0] != b"1" or fields[3] != b"1" or fields[5] != b"0":
                continue
            if fields[1] == fields[4] or not fields[-1].isdigit():
                continue
            entries[fields[4].decode("utf-8", "replace")] += int(fields[-1])
    return [{"function": key, "entries": n} for key, n in entries.most_common(12) if n]


def profile_flags(bolt, source, folder, check):
    return train_profile(bolt, source, folder, lambda path, i: check(path), 1)[0]


def train_profile(bolt, source, folder, check, count):
    if runtime_scope(source, folder):
        raise ValueError("Node.js için çalışma zamanı profilini kullanın")
    instrumented = folder / "instrumented"
    data = folder / "training.fdata"
    if count < 1:
        raise ValueError("Profil için bir girdi gerekli")
    merger = merger_path(bolt)
    if count > 1 and not merger:
        raise ValueError("Birden fazla profili birleştirmek için merge-fdata gerekli")
    result = subprocess.run(
        [bolt, source, "--instrument", f"--instrumentation-file={data}", "-o", instrumented],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
    )
    if result.returncode:
        raise ValueError(f"BOLT profil oluşturamadı — {result.stdout[-500:]}")
    parts = []
    for i in range(count):
        check(instrumented, i)
        if not data.is_file() or not data.stat().st_size:
            raise ValueError(f"{i + 1}. girdi için profil verisi oluşmadı")
        if count > 1:
            parts.append(data.rename(folder / f"input-{i}.fdata"))
    if parts:
        with data.open("xb") as out:
            result = subprocess.run(
                [merger, *parts], stdout=out, stderr=subprocess.PIPE, text=True, errors="replace"
            )
        if result.returncode or not data.stat().st_size:
            raise ValueError(f"Profil birleştirilemedi — {result.stderr[-500:]}")
    info = dict(inputs=count, bytes=data.stat().st_size, hot_entries=hot_edges(data))
    return [
        f"--data={data}",
        "--reorder-blocks=ext-tsp",
        "--reorder-functions=hfsort+",
        "--split-functions",
        "--split-all-cold",
    ], info
