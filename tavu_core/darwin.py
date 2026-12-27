"""Read macOS process accounting without a kernel extension or elevated access."""

import ctypes
import errno
import os
from functools import lru_cache


class Usage(ctypes.Structure):
    """Layout of rusage_info_v2 from the macOS sys/resource.h SDK header."""

    _fields_ = [("uuid", ctypes.c_uint8 * 16)] + [
        (field, ctypes.c_uint64)
        for field in (
            "user",
            "system",
            "idle_wakeups",
            "interrupts",
            "pageins",
            "wired",
            "resident",
            "footprint",
            "start",
            "exit",
            "child_user",
            "child_system",
            "child_idle_wakeups",
            "child_interrupts",
            "child_pageins",
            "child_elapsed",
            "disk_read",
            "disk_write",
        )
    ]


@lru_cache(maxsize=1)
def accounting():
    lib = ctypes.CDLL("/usr/lib/libproc.dylib", use_errno=True)
    lib.proc_pid_rusage.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.POINTER(Usage)]
    lib.proc_listchildpids.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_int]
    scale = (ctypes.c_uint32 * 2)()
    if lib.mach_timebase_info(scale) or not all(scale):
        raise ValueError("Could not read Mach clock frequency")
    return lib, scale[0] / scale[1] / 1e9


def children(lib, pid):
    capacity = 64
    while True:
        ids = (ctypes.c_int * capacity)()
        count = lib.proc_listchildpids(pid, ids, ctypes.sizeof(ids))
        if count < 0:
            error = ctypes.get_errno()
            if error == errno.ESRCH:
                return []
            raise OSError(error, os.strerror(error))
        if count < capacity:
            return ids[:count]
        capacity *= 2


def resources(root):
    lib, seconds_per_tick = accounting()
    pending = [root]
    seen = set()
    footprint = ticks = 0
    while pending:
        pid = pending.pop()
        if pid in seen or pid <= 0:
            continue
        usage = Usage()
        if lib.proc_pid_rusage(pid, 2, ctypes.byref(usage)):
            error = ctypes.get_errno()
            if pid != root and error == errno.ESRCH:
                continue
            raise OSError(error, os.strerror(error))
        seen.add(pid)
        footprint += usage.footprint
        ticks += usage.user + usage.system + usage.child_user + usage.child_system
        pending.extend(children(lib, pid))
    return dict(
        footprint_kib=footprint // 1024, processes=len(seen), cpu_seconds=ticks * seconds_per_tick
    )
