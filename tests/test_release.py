import json
import os
import subprocess
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import patch

from tavu_core.analyze import CALL_COSTS, scan_lines
from tavu_core.chromium import browser_search
from tavu_core.verify import validate_report, verify_bundle

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "tavu"


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.out = self.root / "out"

    def optimize(self, *args, ok=True):
        return subprocess.run(
            [CLI, "optimize", "--runs", "3", "--no-bolt", "-o", self.out, *args],
            cwd=self.root,
            capture_output=True,
            check=ok,
            timeout=30,
        )

    def test_file_round_trip_and_refuse_overwrite(self):
        data = self.root / "input"
        data.write_bytes(b"test data\0\xff")
        self.optimize("--output-file", "out.bin", "--", "cp", data, "{output}")
        self.assertEqual(verify_bundle(self.out), "release")
        target = self.root / "file with $ and spaces"
        cmd = [self.out / "run", target.name]
        subprocess.run(cmd, cwd=self.root, check=True)
        self.assertEqual(target.read_bytes(), data.read_bytes())
        target.write_text("already here")
        self.assertNotEqual(subprocess.run(cmd, cwd=self.root, capture_output=True).returncode, 0)
        self.assertEqual(target.read_text(), "already here")

    def test_file_mismatch_and_no_leakage(self):
        script = self.root / "copy.py"
        script.write_text(
            'import os,sys\nwith open(sys.argv[1],"xb") as f: f.write(b"different" if os.environ.get("PYTHONMALLOC")=="malloc" else b"same")\n'
        )
        env = os.environ.copy()
        env.pop("PYTHONMALLOC", None)
        with patch.dict(os.environ, env, clear=True):
            self.optimize("--output-file", "answer", "--", script, "{output}")
        data = json.loads((self.out / "report.json").read_text())
        self.assertIn("contents", data["rejected"]["python-malloc"])
        self.assertNotIn("warning", data["analysis"])
        self.assertFalse((self.root / "answer").exists())

    def test_missing_and_invalid_file(self):
        for args in [
            ("--output-file", "../invalid", "--", "true", "{output}"),
            ("--output-file", "out", "--", "true", "{output}"),
            ("--output-file", "out", "--", "true"),
            ("--output-file", "out", "--", "ln", "-s", "/etc/hosts", "{output}"),
            ("--", "true", "{output}"),
        ]:
            self.assertNotEqual(self.optimize(*args, ok=False).returncode, 0)
            self.assertFalse(self.out.exists())

    def test_integrity_without_execution(self):
        self.optimize("--", "echo", "hello")
        launcher = self.out / "run"
        launcher.write_text("#!/bin/sh\ntouch unexpected\n")
        with self.assertRaisesRegex(ValueError, "run"):
            verify_bundle(self.out)
        self.assertFalse((self.root / "unexpected").exists())

    def test_sample_recalculation(self):
        self.optimize("--", "echo", "test")
        data = json.loads((self.out / "report.json").read_text())
        validate_report(data)
        data["recommended"] = "unknown"
        with self.assertRaisesRegex(ValueError, "selection"):
            validate_report(data)
        data["medians"][0]["release"]["seconds"] += 1
        with self.assertRaisesRegex(ValueError, "Median"):
            validate_report(data)

    def test_failed_browser_candidate(self):
        a = Namespace(
            tabs=3,
            sites=1,
            settle=0,
            runs=3,
            cases=None,
            verify_cases=None,
            stdin=None,
            tree_ms=None,
            timeout=2,
        )

        def fake(program, flags, *args):
            if flags == ["--renderer-process-limit=6"]:
                raise ValueError("load failed")
            v = 90 if flags else 100
            return dict(
                seconds=v,
                cpu_seconds=v,
                anon_rss_kib=v,
                processes=3,
                startup_seconds=1,
                switch_seconds=0.1 if flags != ["--process-per-site"] else 0.9,
            ), "Browser"

        with patch("tavu_core.chromium.measure_pages", side_effect=fake):
            browser_search(a, Path("/bin/true"), self.out)
        self.assertEqual(verify_bundle(self.out), "workers10")
        self.assertIn("workers6", json.loads((self.out / "report.json").read_text())["rejected"])


@unittest.skipUnless(
    (ROOT / "dist/tavu-core").is_file(), "Run python3 scripts/native.py to test native helpers"
)
class NativeTests(unittest.TestCase):
    def test_scanner_parity(self):
        labels = [group + "=" + symbol.decode("ascii") for symbol, group in CALL_COSTS.items()]
        for arch, rows in [
            (
                "x86_64",
                [
                    "mov rax,rax",
                    "mov eax,eax",
                    "call 1234 <malloc@plt>",
                    "call 4567 <memmove+0x40>",
                    "callq 1134 <memcpy>",
                    "jne 1000",
                    "jmp 1007",
                    "nop",
                    "ret",
                ],
            ),
            (
                "aarch64",
                [
                    "mov x30, x30",
                    "mov w1, w1",
                    "bl 0x1234 <malloc>",
                    "blr x9",
                    "cbnz x3, 0x1000",
                    "b 0x1006",
                    "ret",
                ],
            ),
        ]:
            data = "".join(f"  {0x1000 + i:x}: {op}\n" for i, op in enumerate(rows)).encode()
            expected = scan_lines(data.splitlines(), arch == "aarch64")
            got = subprocess.check_output(
                [ROOT / "dist/tavu-core", "scan", arch, *labels], input=data
            )
            self.assertEqual(json.loads(got), expected)

    def test_pair_preserves_call_history_and_skips_second_header(self):
        from tavu_core.analyze import _scan_stream

        first = b"  1000: call 2000 <malloc>\n  1005: nop\n"
        second = b"\n0000000000001006 <next>:\n  1006: jne 1000\n  1008: ret"
        expected = scan_lines((first + second).splitlines(), False)
        self.assertEqual(expected["short_backward_edges_with_calls"], {"allocate": 1})
        with (
            tempfile.TemporaryFile(buffering=0) as left,
            tempfile.TemporaryFile(buffering=0) as right,
        ):
            left.write(first)
            left.seek(0)
            right.write(b"  0000: nop\n")
            offset = right.tell()
            right.write(second)
            right.seek(offset)
            got = _scan_stream(left, ROOT / "dist/tavu-core", "x86_64", right)
        self.assertEqual(got, expected)

    def test_pair_handles_block_edges_and_unterminated_lines(self):
        from tavu_core.analyze import _scan_stream

        for size in (65535, 65536, 65537, 3 * 65536 + 7):
            with (
                self.subTest(size=size),
                tempfile.TemporaryFile(buffering=0) as left,
                tempfile.TemporaryFile(buffering=0) as right,
            ):
                first = b"  1000: call 2000 <malloc>".ljust(size, b" ")
                second = b"  1005: jne 1000".ljust(size, b" ") + b"\n  100a: ret"
                left.write(first)
                left.seek(0)
                right.write(second)
                right.seek(0)
                got = _scan_stream(left, ROOT / "dist/tavu-core", "x86_64", right)
                self.assertEqual(got, scan_lines([first, *second.splitlines()], False))

    def test_reject_invalid_pair_descriptor(self):
        for fd in ("0", "1", "2", "-1", "3junk", "999999999999999"):
            result = subprocess.run(
                [ROOT / "dist/tavu-core", "scan-pair", "x86_64", fd],
                input=b"  1000: ret\n",
                capture_output=True,
            )
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, b"")

    def test_native_scanner_input_blocks(self):
        for size in (65535, 65536, 65537, 3 * 65536 + 7):
            with self.subTest(size=size):
                first = b"  1000: call 2000 <malloc>"
                data = first.ljust(size, b" ") + b"\n\n  1005: jne 1000\n  1007: ret"
                got = subprocess.check_output(
                    [ROOT / "dist/tavu-core", "scan", "x86_64", "allocate=malloc"], input=data
                )
                self.assertEqual(json.loads(got), scan_lines(data.splitlines(), False))

    def test_native_scanner_token_boundaries(self):
        for sep in (b" ", b"\t", b"\r", b"\v", b"\f", b" \t "):
            with self.subTest(separator=sep):
                lines = [
                    b"  1000:" + sep + b"call" + sep + b"1200 <malloc>" + sep,
                    b"  1005:" + sep + b"mov" + sep + b"rax,rax" + sep,
                    b"  1008:" + sep + b"jne" + sep + b"1000 <loop>" + sep,
                    b"  100a:" + sep + b"ret",
                    b"  100b:" + sep,
                ]
                got = subprocess.check_output(
                    [ROOT / "dist/tavu-core", "scan", "x86_64", "allocate=malloc"],
                    input=b"\n".join(lines),
                )
                self.assertEqual(json.loads(got), scan_lines(lines, False))

    def test_runner_separates_output_and_metrics(self):
        with tempfile.NamedTemporaryFile() as temp:
            cmd = [ROOT / "dist/tavu-runner", "measure", temp.name]
            self.assertEqual(subprocess.check_output([*cmd, "/bin/echo", "ok"]), b"ok\n")
            peak, elapsed, cpu = map(int, temp.read().split())
            self.assertTrue(peak > 0 and elapsed > 0 and cpu >= 0)
            self.assertEqual(subprocess.run([*cmd, "/bin/sh", "-c", "exit 42"]).returncode, 42)
