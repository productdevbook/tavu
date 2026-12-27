"""Optional two-way GNU objdump pass for a single large x86-64 text section."""

import os
import re
import shutil
import subprocess
import tempfile


def _split_address(path, size, symbols, env):
    cmd = ["objdump", "-h", "-t" if symbols else "-T", "-j", ".text", path]
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env) as proc:
        best = middle = None
        for line in proc.stdout:
            header = re.match(rb"^\s*\d+\s+\.text\s+([0-9a-f]+)\s+([0-9a-f]+)\s", line)
            if header and int(header[1], 16) == size:
                middle = int(header[2], 16) + size // 2
            elif middle is not None and (
                symbol := re.match(rb"^([0-9a-f]{16}) .{6}F \.text\s", line)
            ):
                address = int(symbol[1], 16)
                if abs(address - middle) <= size // 6 and (
                    best is None or abs(address - middle) < abs(best - middle)
                ):
                    best = address
        return best if proc.wait() == 0 else None


def _join(left, right, address):
    # The first decoder must reach the same label naturally. Never splice at
    # an arbitrary x86 byte offset or reset the scanner's loop history.
    left.seek(max(0, left.tell() - 65536))
    start = left.tell()
    tail = left.read()
    right.seek(0)
    head = right.read(65536)
    prefix = b"\n%016x <" % address
    pos = tail.rfind(prefix)
    offset = head.find(b"\nDisassembly of section .text:\n\n")
    if pos < 0 or offset < 0:
        return False
    offset += len(b"\nDisassembly of section .text:\n")
    boundary = tail[pos + 1 :].split(b"\n", 2)
    if len(boundary) != 3 or not boundary[0].endswith(b">:") or not boundary[1].strip():
        return False
    if not head.startswith(b"\n" + boundary[0] + b"\n" + boundary[1] + b"\n", offset):
        return False
    left.seek(start + pos)
    left.truncate()
    right.seek(offset)
    shutil.copyfileobj(right, left, 1024 * 1024)
    left.seek(0)
    return True


def split_disassembly(cmd, size, symbols, output):
    env = dict(os.environ, LC_ALL="C")
    address = _split_address(cmd[-1], size, symbols, env)
    if address is None:
        return False
    # Overlap the two ranges so the boundary can be checked before scanning.
    with tempfile.TemporaryFile() as right:
        with subprocess.Popen(
            [*cmd[:-1], f"--stop-address={address + 32}", cmd[-1]],
            stdout=output,
            stderr=subprocess.DEVNULL,
            env=env,
        ) as first:
            second = subprocess.run(
                [*cmd[:-1], f"--start-address={address}", cmd[-1]],
                stdout=right,
                stderr=subprocess.DEVNULL,
                env=env,
            )
            if first.wait() or second.returncode:
                return False
        return _join(output, right, address)
