#!/usr/bin/env python3
"""Exercise the local example server. Every response is checked independently."""
from http.client import HTTPConnection
import os
from pathlib import Path
import sys
import time

port = Path(os.environ["TAVU_RUN_DIR"]) / "port"
for _ in range(300):
    if port.is_file() and port.stat().st_size:
        break
    time.sleep(.01)
size = int(sys.argv[1]) if len(sys.argv) > 1 else 12000
conn = HTTPConnection("127.0.0.1", int(port.read_text()), timeout=20)
for n in [size, size - 5, size // 2]:
    conn.request("GET", f"/{n}")
    response = conn.getresponse()
    total = int(response.read())
    if response.status != 200 or total != sum(i * 19 % 23 for i in range(n)):
        raise ValueError("unexpected response")
    print(n, total)
conn.close()
