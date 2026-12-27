"""Optional two-way GNU objdump pass for a single large x86-64 text section."""

import os
import re
import subprocess
import tempfile
from contextlib import contextmanager

RANGE_CAPACITY = 32 * 1024**2


def _in_memory(size):
    return size <= 4 * 1024**2 and hasattr(os, "memfd_create") and hasattr(os, "MFD_ALLOW_SEALING")


@contextmanager
def range_buffer(size):
    """Each decoder gets a separate size-limited memory file or temporary file."""
    if not _in_memory(size):
        with tempfile.TemporaryFile(buffering=0) as output:
            yield output
        return

    import fcntl

    with os.fdopen(
        os.memfd_create("tavu-ranges", os.MFD_ALLOW_SEALING), "w+b", buffering=0
    ) as output:
        output.truncate(RANGE_CAPACITY)
        fcntl.fcntl(output, fcntl.F_ADD_SEALS, fcntl.F_SEAL_GROW)
        yield output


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


def _boundary(tail, head, address):
    # The first decoder must reach the same label naturally. Never splice at
    # an arbitrary x86 byte offset or reset the scanner's loop history.
    prefix = b"\n%016x <" % address
    pos = tail.rfind(prefix)
    offset = head.find(b"\nDisassembly of section .text:\n\n")
    if pos < 0 or offset < 0:
        return None
    offset += len(b"\nDisassembly of section .text:\n")
    boundary = tail[pos + 1 :].split(b"\n", 2)
    if len(boundary) != 3 or not boundary[0].endswith(b">:") or not boundary[1].strip():
        return None
    if not head.startswith(b"\n" + boundary[0] + b"\n" + boundary[1] + b"\n", offset):
        return None
    return pos, offset


def _prepare_ranges(output, right, address, limit=None):
    end = right.tell()
    left_end = output.tell()
    if limit is not None and max(left_end, end) >= limit:
        return False
    start = max(0, left_end - 65536)
    output.seek(start)
    tail = output.read(left_end - start)
    right.seek(0)
    head = right.read(min(end, 65536))
    boundary = _boundary(tail, head, address)
    if boundary is None:
        return False
    pos, offset = boundary
    # Keep both files in place. The native helper inherits their offsets.
    output.truncate(start + pos)
    right.truncate(end)
    right.seek(offset)
    output.seek(0)
    return True


def split_disassembly(cmd, size, symbols, output, right):
    env = dict(os.environ, LC_ALL="C")
    address = _split_address(cmd[-1], size, symbols, env)
    if address is None:
        return False
    # Overlap the two ranges so the boundary can be checked before scanning.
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
    limit = RANGE_CAPACITY if _in_memory(size) else None
    return _prepare_ranges(output, right, address, limit)
