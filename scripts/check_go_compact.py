"""Validate the local Go compact experiment and exercise both load clients."""

import argparse
import hashlib
import json
import os
import subprocess
import tempfile
import time
from collections import Counter
from pathlib import Path


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def check_http(folder, runtime):
    with tempfile.TemporaryDirectory() as state:
        env = dict(os.environ, TAVU_RUN_DIR=state)
        port = Path(state) / "port"
        with subprocess.Popen([runtime, "example/products.cjs"], env=env) as server:
            try:
                deadline = time.monotonic() + 10
                while not port.exists() or not port.stat().st_size:
                    if server.poll() is not None or time.monotonic() >= deadline:
                        raise ValueError("Server failed to start")
                    time.sleep(0.01)
                for client in ("original", "load-small"):
                    result = subprocess.check_output(
                        [
                            folder / client,
                            "-route",
                            "products",
                            "-boundaries",
                            "-n",
                            "16000",
                            "-concurrency",
                            "16",
                        ],
                        timeout=60,
                        env=env,
                    )
                    if result != b"boundaries 8\nproducts 16000\n":
                        raise ValueError("Response verification failed")
            finally:
                server.terminate()
                try:
                    server.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    server.kill()
    return dict(clients=2, requests_per_client=16000, boundaries_per_client=8)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    folder = parser.parse_args().folder.resolve()
    root = Path(subprocess.check_output(["go", "env", "GOROOT"], text=True).strip())
    tools = Path(subprocess.check_output(["go", "env", "GOTOOLDIR"], text=True).strip())
    stats = {}
    for path in sorted((folder / "stats").glob("*.json")):
        name = path.stem
        old = (root / "bin" if name in ("go", "gofmt") else tools) / name
        new = folder / "tools" / name
        if name == "api-load":
            old, new = folder / "compact", folder / "load-small"
        row = json.loads(path.read_text())
        if (
            row["original_bytes"] != old.stat().st_size
            or row["compact_bytes"] != new.stat().st_size
            or row["saved_bytes"] != old.stat().st_size - new.stat().st_size
            or not row["segments_checked"]
        ):
            raise ValueError(name)
        stats[name] = dict(row, original_sha256=digest(old), compact_sha256=digest(new))
    calls = Counter((folder / "tools-used").read_text().splitlines())
    if not all(calls[k] for k in ("asm", "compile", "link")):
        raise ValueError("Missing tool usage")
    if digest(folder / "original") != digest(folder / "compact") or digest(
        folder / "actual"
    ) != digest(folder / "expected"):
        raise ValueError("Output changed")
    report = dict(
        go=subprocess.check_output([root / "bin/go", "version"], text=True).strip(),
        tools_used=calls,
        files=stats,
        build_sha256=digest(folder / "original"),
        gofmt_sha256=digest(folder / "actual"),
        http={r: check_http(folder, r) for r in ("node", "bun")},
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
