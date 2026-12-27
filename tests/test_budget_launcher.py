import json
import shlex
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from tavu_core.chromium import budget_launcher


class LauncherTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "Tavu's build"
        self.output = self.root / "Test profile"

    def executable(self, path):
        program = self.root / "out/Tavu" / path
        program.parent.mkdir(parents=True)
        program.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n')
        program.chmod(0o700)
        return program

    @patch("sys.platform", "linux")
    def test_isolated_profile(self):
        self.executable("chrome")
        budget_launcher(self.root, self.output, False)
        launcher = self.output / "run"
        profile = self.output / "profile"
        state = profile / "Local State"
        mode = json.loads(state.read_text())["performance_tuning"]["high_efficiency_mode"]
        self.assertEqual(mode, {"state": 2, "aggressiveness": 1})
        argv = subprocess.check_output([launcher], text=True).splitlines()
        self.assertIn(f"--user-data-dir={profile.resolve()}", argv)
        self.assertIn("--enable-features=TavuTabBudget", argv)
        self.assertNotIn("--disable-features=TransientKeepAlivePolicy", argv)
        state.write_text("changed")
        with self.assertRaises(ValueError):
            budget_launcher(self.root, self.output, True)
        self.assertEqual(state.read_text(), "changed")
        state.unlink()
        self.assertNotEqual(subprocess.run([launcher], capture_output=True).returncode, 0)

    @patch("sys.platform", "darwin")
    def test_macos_app_and_release(self):
        with self.assertRaises(ValueError):
            budget_launcher(self.root, self.output, True)
        self.assertFalse(self.output.exists())
        self.executable("Chromium.app/Contents/MacOS/Chromium")
        budget_launcher(self.root, self.output, True)
        launcher = self.output / "Tavu Chromium.command"
        subprocess.run(["/bin/sh", "-n", launcher], check=True)
        cmd = shlex.split(launcher.read_text().splitlines()[-1])
        self.assertEqual(
            cmd[:6],
            [
                "exec",
                "/usr/bin/open",
                "-n",
                "-a",
                str(self.root / "out/Tavu/Chromium.app"),
                "--args",
            ],
        )
        self.assertIn("--disable-features=TransientKeepAlivePolicy", cmd)
        self.assertEqual(cmd[-1], "--user-data-dir=$root/profile")
