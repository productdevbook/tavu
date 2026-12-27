"""Measure a foreground service using a separate user-supplied, finite client."""

import hashlib
import json
import os
import signal
import subprocess
import tempfile
import time

from .measure import tree_snapshot


def terminate(proc):
    """Stop only a session launched here, including its non-detached workers."""
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    end = time.monotonic() + 2
    usage = None
    if proc.returncode is None:
        while True:
            pid, status, usage = os.wait4(proc.pid, os.WNOHANG)
            if pid:
                proc.returncode = os.waitstatus_to_exitcode(status)
                break
            if time.monotonic() >= end:
                break
            time.sleep(0.01)
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    if proc.returncode is None:
        _, status, usage = os.wait4(proc.pid, 0)
        proc.returncode = os.waitstatus_to_exitcode(status)
    return usage


def tail(stream):
    stream.seek(max(0, stream.tell() - 1000))
    return stream.read().decode("utf-8", errors="replace").strip()


def sample_deadline(previous, interval, finished):
    """Keep a fixed cadence unless one sample itself overruns the interval."""
    scheduled = previous + interval
    return scheduled if scheduled > finished else finished + interval


def measure_service(a, command, case, *, timed=False):
    with (
        tempfile.TemporaryDirectory() as state,
        tempfile.TemporaryFile() as logs,
        tempfile.TemporaryFile() as out,
        tempfile.TemporaryFile() as err,
    ):
        env = dict(os.environ, TAVU_RUN_DIR=state)
        deadline = time.monotonic() + a.timeout
        server = subprocess.Popen(
            command,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=logs,
            stderr=logs,
            start_new_session=True,
        )
        client = None
        peak = 0
        try:
            wake = time.monotonic() + a.warmup_ms / 1000
            sample_interval = a.tree_ms / 1000
            next_sample = time.monotonic()
            while True:
                now = time.monotonic()
                if server.poll() is not None:
                    raise ValueError(f"Sunucu erken kapandı ({server.returncode}) — {tail(logs)}")
                if now > deadline:
                    raise TimeoutError("Sunucu deneyi süre sınırını aştı")
                if now >= next_sample:
                    pss, _ = tree_snapshot(server.pid)
                    peak = max(peak, pss)
                    next_sample = sample_deadline(
                        next_sample, sample_interval, time.monotonic()
                    )
                if client is None and now >= wake:
                    start = time.monotonic()
                    client = subprocess.Popen(
                        [a.probe, *case],
                        stdin=subprocess.DEVNULL,
                        stdout=out,
                        stderr=err,
                        start_new_session=True,
                        env=dict(env, TAVU_PID=str(server.pid)),
                    )
                if client is not None and client.poll() is not None:
                    elapsed = time.monotonic() - start
                    if client.returncode:
                        raise ValueError(
                            f"Test istemcisi başarısız ({client.returncode}) — {tail(err)}"
                        )
                    peak = max(peak, tree_snapshot(server.pid)[0])
                    break
                time.sleep(0.003)
        finally:
            if client:
                terminate(client)
            usage = terminate(server)
        if not peak or not usage:
            raise ValueError("Sunucu ölçümü eksik")
        out.seek(0)
        err.seek(0)
        if timed:
            raw = out.read(4097)
            if len(raw) > 4096 or err.read(1):
                raise ValueError("Sürekli yük istemcisi yalnızca kısa bir JSON sonucu yazmalı")
            result = json.loads(raw)
            required = {"ok", "errors", "seconds"}
            if getattr(a, "sustain_latency", False):
                required.add("latency_us")
            if not isinstance(result, dict) or set(result) != required:
                raise ValueError("Beklenen istemci JSON alanları " + ", ".join(sorted(required)))
            return dict(
                **result,
                observed_seconds=elapsed,
                cpu_seconds=usage.ru_utime + usage.ru_stime,
                tree_pss_kib=peak,
            )
        return dict(
            seconds=elapsed,
            cpu_seconds=usage.ru_utime + usage.ru_stime,
            tree_pss_kib=peak,
            stdout=hashlib.file_digest(out, "sha256").hexdigest(),
            stderr=hashlib.file_digest(err, "sha256").hexdigest(),
        )
