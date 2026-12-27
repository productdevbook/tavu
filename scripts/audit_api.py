"""Cross-check the Go client's totals on instrumented copies. Run after tune_api.sh."""

import argparse
import http.client
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path

START = "const server = http.createServer((req, res) => {"
COUNT = """
  if (req.url === "/__audit_count") {
    res.end(String(requests))
    return
  }
  requests++
"""


def get(port, path):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.request("GET", path)
        response = conn.getresponse()
        return response.status, response.read()
    finally:
        conn.close()


def check_responses(route, port):
    if route == "batch":
        cases = {
            f"/{n}": (200, str(sum(19 * i % 23 for i in range(n))).encode())
            for n in (1, 2, 23, 99, 512, 1199, 1271, 2048)
        }
        cases.update({path: (400, b"") for path in ("/0", "/-1", "/bad", "/20001")})
    else:
        cases = {"/products/8": (404, b""), "/": (404, b"")}
        for c in range(8):
            items = [dict(id=i, category=c, price=(37 * i + 19) % 10000) for i in range(c, 256, 8)]
            expected = dict(items=items, total=sum(p["price"] for p in items))
            cases[f"/products/{c}"] = (200, json.dumps(expected, separators=(",", ":")).encode())
    for path, expected in cases.items():
        if get(port, path) != expected:
            raise ValueError(f"Incorrect response for {path}")
    return len(cases)


def audit(out, route, runtime, original, bundle=None):
    command = [runtime]
    source = original
    env = os.environ.copy()
    if bundle:
        report = json.loads((bundle / "report.json").read_text())
        env.update({k: str(v) for k, v in report["settings"].items()})
        command.extend(report.get("runtime_flags", []))
        if report["recommended"].split("+")[0] == "source":
            full = "full-table" in report["recommended"].split("+")
            source = bundle / ("full-table.cjs" if full else "optimized.cjs")
    code = source.read_text()
    if code.count(START) != 1:
        raise ValueError("Unexpected server source")
    with tempfile.TemporaryDirectory() as state:
        env["TAVU_RUN_DIR"] = state
        copy = Path(state) / "audit.cjs"
        copy.write_text(code.replace(START, "let requests = 0\n" + START + COUNT))
        portfile = Path(state) / "port"
        with subprocess.Popen([*command, copy], env=env) as server:
            try:
                deadline = time.monotonic() + 5
                while not portfile.exists() or not portfile.stat().st_size:
                    if time.monotonic() > deadline or server.poll() is not None:
                        raise RuntimeError("Server startup failed")
                    time.sleep(0.01)
                port = int(portfile.read_text())
                result = json.loads(
                    subprocess.check_output(
                        [out / "load", "-route", route, "-duration", "2s"], env=env, timeout=12
                    )
                )
                status, body = get(port, "/__audit_count")
                if status != 200 or result["errors"] or int(body) != result["ok"]:
                    raise ValueError(f"Count mismatch: server={body!r}, client={result}")
                return dict(
                    client=result["ok"], server=int(body), cases=check_responses(route, port)
                )
            finally:
                server.terminate()
                try:
                    server.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    server.kill()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    out = parser.parse_args().out
    results = {}
    for route, script in [("products", "products"), ("batch", "server")]:
        original = Path("example") / (script + ".cjs")
        for runtime in ["node", "bun"]:
            bundle = out / f"{route}-{runtime}"
            for suffix, path in [("", None), ("+tavu", bundle)]:
                key = f"{route}-{runtime}{suffix}"
                results[key] = audit(out, route, runtime, original, path)
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
