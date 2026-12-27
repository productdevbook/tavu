#!/usr/bin/env python3
"""Build a test ARM64 ELF, rewrite it, then verify both programs under QEMU."""

import argparse
import hashlib
import json
import random
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / ".tools"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--stripped", action="store_true", help="Split symbols before rewriting")
    opts = parser.parse_args()
    if opts.count < 4:
        parser.error("--count must be at least four")
    local = TOOLS / "usr/bin/qemu-aarch64-static"
    if local.is_file():
        emu = local
        lib = TOOLS / "usr/aarch64-linux-gnu"
        compiler = [
            "clang-18",
            "--target=aarch64-linux-gnu",
            f"--sysroot={TOOLS}",
            f"--gcc-toolchain={TOOLS / 'usr'}",
            f"--ld-path={TOOLS / 'usr/lib/llvm-18/bin/ld.lld'}",
        ]
    else:
        lib = Path("/usr/aarch64-linux-gnu")
        emu = shutil.which("qemu-aarch64-static") or shutil.which("qemu-aarch64")
        if not emu:
            parser.error("qemu-user or qemu-user-static required")
        compiler = ["aarch64-linux-gnu-gcc"]
    with tempfile.TemporaryDirectory() as work:
        original = Path(work) / "original"
        candidate = Path(work) / "candidate"
        subprocess.run(
            [
                *compiler,
                "-O2",
                "-Wl,--emit-relocs,--build-id",
                ROOT / "example/arm64.c",
                "-o",
                original,
            ],
            check=True,
        )
        if opts.stripped:
            objcopy = (
                shutil.which("llvm-objcopy-18")
                or shutil.which("llvm-objcopy")
                or shutil.which("aarch64-linux-gnu-objcopy")
            )
            if not objcopy:
                parser.error("objcopy with ARM64 support is required")
            symbols = Path(work) / "release.sym"
            subprocess.run([objcopy, "--only-keep-debug", original, symbols], check=True)
            subprocess.run([objcopy, "--strip-all", original], check=True)
            subprocess.run([objcopy, f"--add-gnu-debuglink={symbols}", original], check=True)
            status = json.loads(subprocess.check_output([ROOT / "tavu", "inspect", original]))
            if (
                status["symbols"]
                or status["relocations"]
                or not status["debug_relocations"]
                or not status["debug_crc_checked"]
            ):
                raise ValueError("unexpected stripped input")
        subprocess.run(
            [ROOT / "tavu", original, "-o", candidate], check=True, stdout=subprocess.DEVNULL
        )
        if original.read_bytes() == candidate.read_bytes():
            raise ValueError("unchanged binary")
        rng = random.Random(901)
        inputs = [0, 1, 42, 2**32 - 1] + [rng.getrandbits(32) for _ in range(opts.count - 4)]
        digest = hashlib.sha256()
        for seed in inputs:
            args = [emu, "-L", lib]
            expected, actual = [
                subprocess.check_output([*args, path, str(seed)], timeout=15)
                for path in (original, candidate)
            ]
            if actual != expected:
                raise ValueError(f"mismatch for {seed}")
            digest.update(actual)
        print(
            json.dumps(
                dict(
                    architecture="aarch64",
                    runner="qemu-user",
                    split_symbols=opts.stripped,
                    matched=len(inputs),
                    stdout_sha256=digest.hexdigest(),
                    original_bytes=original.stat().st_size,
                    candidate_bytes=candidate.stat().st_size,
                ),
                indent=2,
            )
        )


if __name__ == "__main__":
    main()
