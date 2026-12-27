"""Measure Linux and macOS foreground programs. Optional PSS sampling includes living descendants."""

import contextlib
import hashlib
import json
import math
import os
import select
import signal
import statistics
import subprocess
import sys
import tempfile
import time

from .backend import core_path


def descendants(pid):
    """Traverse all threads: any one of them can spawn a child."""
    pending = [pid]
    seen = {pid}
    while pending:
        parent = pending.pop()
        try:
            tasks = os.listdir(f"/proc/{parent}/task")
        except (FileNotFoundError, ProcessLookupError):
            continue
        for tid in tasks:
            try:
                with open(f"/proc/{parent}/task/{tid}/children", "rb") as children:
                    ids = children.read().split()
            except (FileNotFoundError, ProcessLookupError):
                continue
            for value in ids:
                child = int(value)
                if child not in seen:
                    seen.add(child)
                    pending.append(child)
                    yield child


def process_pss(pid):
    try:
        with open(f"/proc/{pid}/smaps_rollup", "rb") as rollup:
            for line in rollup:
                if line.startswith(b"Pss:"):
                    return int(line.split()[1])
    except (FileNotFoundError, ProcessLookupError):
        # The process can exit between enumeration and reading smaps.
        pass
    return None


def tree_snapshot(pid, include_root=True):
    """Return proportional resident memory (KiB) and live, measured process count."""
    total, count = 0, 0
    children = list(descendants(pid))
    if include_root:
        children.append(pid)
    for child in children:
        pss = process_pss(child)
        if pss is not None:
            count += 1
            total += pss
    return total, count


def sample_deadline(previous, interval, finished):
    """Keep a fixed cadence unless one sample itself overruns the interval."""
    scheduled = previous + interval
    return scheduled if scheduled > finished else finished + interval


def measure(binary, args, timeout, *, tree_ms=None, env=None, stdin=None, diagnostics=False):
    darwin = sys.platform == "darwin"
    if darwin and tree_ms is not None:
        raise ValueError("Process-tree PSS requires Linux. Omit --tree-ms on macOS.")
    if tree_ms is not None and tree_ms < 1:
        raise ValueError("Sampling interval must be at least 1 ms")
    with (
        contextlib.ExitStack() as cleanup,
        tempfile.TemporaryFile() as output,
        tempfile.NamedTemporaryFile() as rss,
        tempfile.TemporaryFile() as errors,
    ):
        core = None if darwin else core_path("tavu-runner")
        wrapper = (
            [core, "measure", rss.name]
            if core
            else ["/usr/bin/time", "-f", "%M", "-o", rss.name, "--"]
        )
        if darwin:
            # BSD time lacks the GNU output options. wait4 supplies bytes on Darwin.
            wrapper = []
        start = time.monotonic()
        # Fork from a small native process. Direct Python wait4 can include
        # the Python interpreter's own pre-exec memory in the child's maximum RSS.
        with subprocess.Popen(
            [*wrapper, binary, *args],
            stdout=output,
            env=env,
            stderr=errors if diagnostics else None,
            stdin=subprocess.DEVNULL if stdin is None else stdin,
            start_new_session=True,
        ) as proc:
            poller = select.poll()
            event_wait = False
            if hasattr(os, "pidfd_open"):
                try:
                    descriptor = os.pidfd_open(proc.pid)
                    cleanup.callback(os.close, descriptor)
                    poller.register(descriptor, select.POLLIN)
                    event_wait = True
                except OSError:
                    pass
            next_sample = start
            sample_interval = tree_ms / 1000 if tree_ms else None
            peak_pss = None
            try:
                while True:
                    pid, status, usage = os.wait4(proc.pid, os.WNOHANG)
                    if pid:
                        proc.returncode = os.waitstatus_to_exitcode(status)
                        break
                    now = time.monotonic()
                    if now - start > timeout:
                        raise TimeoutError(f"{binary} timed out")
                    if tree_ms and now >= next_sample:
                        pss, count = tree_snapshot(proc.pid, include_root=False)
                        if count:
                            peak_pss = max(peak_pss or 0, pss)
                            next_sample = sample_deadline(
                                next_sample, sample_interval, time.monotonic()
                            )
                    deadline = min(start + timeout, next_sample) if tree_ms else start + timeout
                    delay = max(0.001, deadline - time.monotonic())
                    if event_wait:
                        poller.poll(math.ceil(min(60, delay) * 1000))
                    else:
                        time.sleep(min(0.003, delay))
            except BaseException:
                if proc.returncode is None:
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                raise
            elapsed = time.monotonic() - start
            if proc.returncode:
                if diagnostics:
                    errors.seek(max(0, errors.tell() - 1500))
                    tail = errors.read().decode("utf-8", "replace")
                    raise ValueError(f"Exit code {proc.returncode} · {tail.strip()}")
                raise subprocess.CalledProcessError(proc.returncode, proc.args)
        output.seek(0)
        cpu = usage.ru_utime + usage.ru_stime
        if core:
            peak, elapsed_ns, cpu_us = map(int, rss.read().split())
            elapsed = elapsed_ns / 1e9
            cpu = cpu_us / 1e6
        elif darwin:
            peak = usage.ru_maxrss // 1024
        else:
            peak = int(rss.read())
        sample = dict(
            seconds=elapsed,
            cpu_seconds=cpu,
            peak_kib=peak,
            stdout=hashlib.file_digest(output, "sha256").hexdigest(),
        )
        if diagnostics:
            errors.seek(0)
            sample["stderr"] = hashlib.file_digest(errors, "sha256").hexdigest()
        if tree_ms:
            if peak_pss is None:
                raise ValueError("Could not measure the process tree. Try a longer input.")
            sample["tree_pss_kib"] = peak_pss
        return sample


def run_sample(a, path, args, *, env=None):
    options = dict(
        tree_ms=getattr(a, "tree_ms", None), env=env, diagnostics=getattr(a, "diagnostics", False)
    )
    if getattr(a, "stdin", None) is not None:
        if not a.stdin.is_file():
            raise ValueError(f"Input must be a regular file · {a.stdin}")
        with a.stdin.open("rb") as stream:
            return measure(path, args, a.timeout, stdin=stream, **options)
    return measure(path, args, a.timeout, **options)


def medians_of(samples):
    return {
        n: {k: statistics.median(s[k] for s in rows) for k in rows[0]}
        for n, rows in samples.items()
    }


def measure_command(a):
    if a.report and (a.report.exists() or a.report.is_symlink()):
        raise ValueError(f"Report already exists · {a.report}")
    path = a.source.absolute()
    rows = []
    hashes = []
    for _ in range(a.runs):
        row = run_sample(a, path, a.arg)
        hashes.append(row.pop("stdout"))
        rows.append(row)
    report = dict(
        program=path.name,
        medians=medians_of({"run": rows})["run"],
        stdout_sha256=hashes,
        consistent=len(set(hashes)) == 1,
        tree_ms=a.tree_ms,
        samples=rows,
    )
    if a.report:
        with a.report.open("x", encoding="utf-8") as stream:
            json.dump(report, stream, indent=2)
    print(json.dumps(report, indent=2))
