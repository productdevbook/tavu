import json
import subprocess
import tempfile
import unittest
from pathlib import Path

import tavu

ROOT = Path(tavu.__file__).parent


class AutoTests(unittest.TestCase):
    def test_regression_per_input(self):
        def case(cpu, ram=100):
            return dict(release=dict(cpu=100, ram=100), bolt=dict(cpu=cpu, ram=ram))

        self.assertEqual(tavu.choose_cases([case(60), case(106)], "cpu"), "release")
        self.assertEqual(tavu.choose_cases([case(60), case(60, 106)], "cpu"), "release")
        self.assertEqual(tavu.choose_cases([case(80), case(104)], "cpu"), "bolt")
        self.assertEqual(tavu.choose_cases([case(97), case(98)], "cpu"), "release")

    def test_auto(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            data = folder / "numbers"
            data.write_text("21\n7\n19\n")
            cases = folder / "inputs.json"
            inputs = [["-n", str(data)], ["-r", str(data)]]
            cases.write_text(json.dumps(inputs))
            output = folder / "result"
            cmd = [
                ROOT / "tavu",
                "/usr/bin/sort",
                "--auto",
                "--cases",
                cases,
                "--runs",
                "2",
                "-o",
                output,
            ]
            subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL)
            report = json.loads((folder / "result.json").read_text())
            self.assertEqual(len(report["samples"]), 2)
            self.assertIn("inline", report["medians"][0])
            self.assertEqual(len(report["samples"][1]["bolt"]), 2)
            self.assertEqual(report["sizes"][report["recommended"]], output.stat().st_size)
            for args in inputs:
                self.assertEqual(
                    subprocess.check_output([output, *args]),
                    subprocess.check_output(["/usr/bin/sort", *args]),
                )
            output.unlink()
            self.assertNotEqual(subprocess.run(cmd, capture_output=True).returncode, 0)
            self.assertFalse(output.exists())

    def test_invalid_cases(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cases.json"
            from argparse import Namespace

            for bad in [[], [123], [["data", 1]], {}, [["\0"]]]:
                path.write_text(json.dumps(bad))
                with self.assertRaises(ValueError):
                    tavu.load_cases(Namespace(cases=path, arg=[]))
