"""Static performance review, streamed one text section per worker."""

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from collections import Counter, deque
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path

from .backend import core_path
from .elf import architecture, elf_metadata, section_info
from .portable import inspect_portable
from .source import source_copy

CALL_COSTS = {}
for group, names in {
    "allocate": "malloc calloc realloc reallocarray aligned_alloc posix_memalign _Znwm _Znam",
    "release": "free _ZdlPv _ZdaPv _ZdlPvm _ZdaPvm",
    "copy": "memcpy memmove strdup strndup strcpy strncpy __memcpy_chk __memmove_chk",
    "io": "read write pread pwrite recv send fread fwrite",
    "sync": "pthread_mutex_lock pthread_cond_wait pthread_rwlock_rdlock pthread_rwlock_wrlock",
}.items():
    for name in names.split():
        CALL_COSTS[name.encode()] = group

X64_SAME = re.compile(rb"(r(?:[a-d]x|[sb]p|[sd]i|[89]|1[0-5])),\1$")
ARM_SAME = re.compile(rb"(x(?:[12]?\d|30)),\s*\1$")


def scan_lines(lines, arm):
    """Count static sites only. Backward edges are possible loops, not iteration counts."""
    counts = Counter()
    costs = Counter()
    recent = deque()
    nearby = Counter()
    previous_jump = None
    for line in lines:
        if b":" not in line:
            continue
        address, rest = line.split(b":", 1)
        if not address or address[0] != 32:
            previous_jump = None
            continue
        fields = rest.split(None, 1)
        if not fields:
            continue
        op = fields[0]
        if op == b"...":
            continue
        counts["instructions"] += 1
        if previous_jump:
            if address.strip() == previous_jump:
                counts["jump_to_next"] += 1
            previous_jump = None
        if op.startswith(b"nop"):
            counts["nop_sites"] += 1
            continue
        if op == b"mov" and len(fields) == 2:
            if (ARM_SAME if arm else X64_SAME).fullmatch(fields[1].strip()):
                counts["same_register_moves"] += 1
            continue
        call = op in (b"bl", b"blr") if arm else op in (b"call", b"callq")
        if call:
            counts["calls"] += 1
            if len(fields) > 1 and b"<" in fields[1]:
                label = fields[1].split(b"<", 1)[1].split(b">", 1)[0]
                # A stripped ELF often shows the *nearest* symbol plus a large
                # offset. Such labels do not identify a call to that function.
                if b"+" in label or b"-" in label:
                    continue
                cost = CALL_COSTS.get(label.split(b"@", 1)[0])
                if cost:
                    costs[cost] += 1
                    recent.append((int(address, 16), cost))
                    if len(recent) > 128:
                        recent.popleft()
            continue
        branch = (
            (op == b"b" or op.startswith((b"b.", b"tbz", b"tbnz", b"cbz", b"cbnz")))
            if arm
            else op.startswith(b"j")
        )
        if not branch or len(fields) < 2:
            continue
        counts["branches"] += 1
        operand = fields[1]
        if arm:
            operand = operand.rsplit(b",", 1)[-1].lstrip()
        token = operand.split(None, 1)[0].removeprefix(b"0x")
        try:
            dest = int(token, 16)
        except ValueError:
            continue
        if op in (b"jmp", b"b"):
            previous_jump = token
        source = int(address, 16)
        if dest < source:
            counts["back_edges"] += 1
            if 0 < source - dest <= 512:
                found = set()
                for addr, cost in reversed(recent):
                    if addr < dest:
                        break
                    found.add(cost)
                nearby.update(found)
    if not counts["instructions"]:
        raise ValueError("Could not disassemble machine code")
    return dict(
        static_counts=dict(counts),
        named_call_sites=dict(costs),
        short_backward_edges_with_calls=dict(nearby),
    )


def _scan_stream(stream, core, arch, right=None):
    if core:
        labels = [group + "=" + symbol.decode("ascii") for symbol, group in CALL_COSTS.items()]
        extra = () if right is None else (right.fileno(),)
        command = [core, "scan", arch] if not extra else [core, "scan-pair", arch, str(extra[0])]
        result = subprocess.run(
            [*command, *labels],
            pass_fds=extra,
            stdin=stream,
            stdout=subprocess.PIPE,
            check=True,
        )
        metrics = json.loads(result.stdout)
    else:
        metrics = scan_lines(stream, arch == "aarch64")
    return metrics


def _stream_disassembly(cmd, core, arch):
    with subprocess.Popen(
        cmd, env=dict(os.environ, LC_ALL="C"), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
    ) as process:
        try:
            metrics = _scan_stream(process.stdout, core, arch)
        except BaseException:
            process.kill()
            raise
        if process.wait():
            raise ValueError("Machine code analysis did not finish")
    return metrics


def native_report(path, *, parallel=False):
    arch = architecture(path)
    names, text_bytes, identity, _ = elf_metadata(path)
    if ".text" not in names:
        raise ValueError("Missing .text section")
    arm = arch == "aarch64"
    if arm:
        tool = shutil.which("llvm-objdump-18") or shutil.which("llvm-objdump")
        if not tool:
            raise ValueError("ARM64 analysis requires llvm-objdump")
        cmd = [tool, "-d", "--no-show-raw-insn", "-j", ".text", path]
    else:
        cmd = ["objdump", "-d", "-w", "--no-show-raw-insn", "-M", "intel", "-j", ".text", path]
    core = core_path()
    metrics = None
    if parallel and core and not arm and text_bytes and 512 * 1024 <= text_bytes <= 16 * 1024**2:
        from .objdump import range_buffer, split_disassembly

        try:
            with range_buffer(text_bytes) as output, range_buffer(text_bytes) as right:
                if split_disassembly(cmd, text_bytes, ".symtab" in names, output, right):
                    metrics = _scan_stream(output, core, arch, right)
        except (OSError, subprocess.SubprocessError):
            # Temporary storage or range options may be unavailable.
            pass
    if metrics is None:
        metrics = _stream_disassembly(cmd, core, arch)
    return dict(
        format="ELF",
        scanner="native" if core else "python",
        arch=arch,
        build_id=identity,
        text_bytes=text_bytes,
        symbols=".symtab" in names,
        relocations=".rela.text" in names,
        **metrics,
    )


def _identify(name):
    path = Path(name)
    if not path.is_file():
        resolved = shutil.which(name)
        if not resolved:
            raise ValueError("File or command not found")
        path = Path(resolved)
    path = path.resolve()
    with path.open("rb") as stream:
        magic = stream.read(4)
        stream.seek(0)
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    result = dict(name=path.name, bytes=path.stat().st_size, sha256=digest)
    return path, magic, result


def analyze_one(name, previous=None, *, parallel=False):
    path, magic, result = _identify(name)
    return _inspect(path, magic, result, (previous or {}).get(result["sha256"]), parallel=parallel)


def _inspect(path, magic, result, cached, *, parallel=False):
    if magic == b"\x7fELF":
        if cached is not None:
            if isinstance(cached.get("static_counts"), dict) and cached.get("arch") == architecture(
                path
            ):
                if "text_bytes" not in cached:
                    result["text_bytes"] = section_info(path)[1]
                return {**cached, **result, "reused": True}
        result.update(native_report(path, parallel=parallel))
    elif path.suffix in (".py", ".js", ".cjs", ".mjs"):
        kind = "python" if path.suffix == ".py" else "node"
        if kind == "node" and not shutil.which("node") and shutil.which("bun"):
            kind = "bun"
        if path.stat().st_size > 4 * 1024**2:
            raise ValueError("Script analysis is limited to 4 MiB")
        with tempfile.TemporaryDirectory() as work:
            _, info = source_copy(kind, kind, [str(path)], Path(work))
        result.update(format=kind, source=info)
    elif portable := inspect_portable(path):
        images = portable["images"]
        for image in images:
            image["code_section_bytes"] = sum(s["file_bytes"] for s in image["code_sections"])
        result.update(
            format=portable["format"],
            arch=portable["arch"],
            scanner="headers",
            images=images,
        )
    else:
        raise ValueError("Recognized file types are ELF, Mach-O, PE32+, JS and Python")
    return result


ANALYSIS_ERRORS = (OSError, ValueError, SyntaxError, subprocess.SubprocessError)


def _ordered_reports(files, previous, jobs):
    """Bound outstanding work and publish ELF cache entries in input order."""
    if jobs == 1 or len(files) == 1:
        for name in files:
            try:
                result = analyze_one(name, previous, parallel=jobs > 1)
            except ANALYSIS_ERRORS as error:
                yield name, error
            else:
                if result["format"] == "ELF":
                    previous[result["sha256"]] = result
                yield name, result
        return

    pending = deque()
    active = set()

    def finish():
        name, digest, future = pending.popleft()
        active.discard(digest)
        try:
            result = future.result()
        except ANALYSIS_ERRORS as error:
            return name, error
        if result["format"] == "ELF":
            previous[result["sha256"]] = result
        return name, result

    with ThreadPoolExecutor(max_workers=jobs) as pool:
        for name in files:
            try:
                path, magic, result = _identify(name)
            except ANALYSIS_ERRORS as error:
                future = Future()
                future.set_exception(error)
                digest = None
            else:
                digest = result["sha256"] if magic == b"\x7fELF" else None
                # Wait for the first copy to populate the cache. Retry after a failure.
                while digest in active:
                    yield finish()
                if digest is not None:
                    active.add(digest)
                future = pool.submit(_inspect, path, magic, result, previous.get(digest))
            pending.append((name, digest, future))
            # Keep one extra batch ready when a slow first file delays ordered output.
            if len(pending) >= 2 * jobs:
                yield finish()
        while pending:
            yield finish()


def analyze_command(a):
    if a.report and (a.report.exists() or a.report.is_symlink()):
        raise ValueError("Report file already exists")
    reports = []
    failed = []
    previous = {}
    if a.reuse:
        stored = json.loads(a.reuse.read_text(encoding="utf-8"))
        if not isinstance(stored, dict) or not isinstance(stored.get("files"), list):
            raise ValueError("Invalid previous analysis report")
        for entry in stored["files"]:
            if (
                isinstance(entry, dict)
                and entry.get("format") == "ELF"
                and isinstance(entry.get("sha256"), str)
                and isinstance(entry.get("static_counts"), dict)
                and all(isinstance(value, int) for value in entry["static_counts"].values())
                and entry["static_counts"].get("instructions", 0) > 0
            ):
                previous[entry["sha256"]] = entry
    for name, result in _ordered_reports(a.files, previous, a.jobs):
        if isinstance(result, Exception):
            failed.append(dict(name=name, error=str(result)))
            print(f"{name} · error · {result}", flush=True)
            continue
        reports.append(result)
        if result["format"] == "ELF":
            counts = result["static_counts"]
            if result.get("reused"):
                print("Previous measurement · ", end="")
            print(
                f"{name} · {result['arch']} · {counts['instructions']:,} instructions · "
                f"{counts.get('calls', 0):,} call sites · "
                f"{counts.get('jump_to_next', 0):,} jumps to the next instruction",
                flush=True,
            )
        elif result.get("scanner") == "headers":
            for image in result["images"]:
                print(
                    f"{name} · {result['format']} · {image['arch']} · "
                    f"{image['code_section_bytes']:,} bytes in code sections",
                    flush=True,
                )
        else:
            print(f"{name} · {result['format']} · {result['source'].get('lines', [])}", flush=True)
    total = sum(r["format"] == "ELF" for r in reports)
    groups = Counter(
        group for r in reports for group in r.get("short_backward_edges_with_calls", {})
    )
    summary = dict(
        elf_count=total, files_with_possible_loop_calls=dict(groups), files=reports, errors=failed
    )
    if total:
        for group, description in [
            ("copy", "copying"),
            ("allocate", "memory allocation"),
            ("io", "input/output"),
            ("sync", "locking"),
        ]:
            print(f"Possible short loops with {description} · {groups[group]}/{total} files")
    print("Static findings do not establish execution frequency or prove a defect.")
    if a.report:
        with a.report.open("x", encoding="utf-8") as file:
            json.dump(summary, file, ensure_ascii=False, indent=2)
    if failed:
        raise ValueError(f"Failed to analyze {len(failed)} input{'s' if len(failed) != 1 else ''}")


def add_analyze(commands):
    p = commands.add_parser("analyze", help="Scan for common costs without running files")
    p.add_argument("files", nargs="+")
    p.add_argument("--report", type=Path)
    p.add_argument("--reuse", type=Path, help="Reuse the previous report for identical ELF files")
    p.add_argument(
        "--jobs",
        type=int,
        choices=range(1, 33),
        metavar="N",
        default=1,
        help="Concurrent jobs (1–32, default 1). Up to 2 jobs for one large x86-64 ELF.",
    )
    p.set_defaults(handler=analyze_command)
