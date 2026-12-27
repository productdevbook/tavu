import json
import unittest

from scripts.check_findings import ROOT, passes, validate


class FindingTests(unittest.TestCase):
    def setUp(self):
        path = ROOT / "findings/tinydb"
        self.data = json.loads((path / "finding.json").read_text())
        self.args = (self.data["project"], self.data["commit"], (path / "fix.patch").read_text())

    def test_patch_and_pin(self):
        validate(self.data, *self.args)
        for args in ((*self.args[:2], None), (self.args[0], "0" * 40, self.args[2])):
            with self.assertRaises(ValueError):
                validate(self.data, *args)

    def test_bad_evidence(self):
        for row, key, value in [
            (self.data["after"][0], "seconds", float("nan")),
            (self.data["before"][2], "stdout", "1" * 64),
            (self.data["tests"], "after", "failed"),
            (self.data["evidence"], "checks", []),
            (self.data["evidence"]["hotspots"][0], "self_ms", -1),
            (self.data, "cause", " "),
            (self.data, "status", "rejected"),
        ]:
            with self.subTest(key=key):
                original = row[key]
                row[key] = value
                with self.assertRaises(ValueError):
                    validate(self.data, *self.args)
                row[key] = original

    def test_thresholds(self):
        base = [dict(seconds=100, peak_kib=100)] * 7
        for time, rss, wins, expected in [
            (97, 105, 5, True),
            (105, 97, 5, True),
            (97, 106, 7, False),
            (97, 100, 4, False),
            (98, 99, 7, False),
        ]:
            after = [dict(seconds=time, peak_kib=rss)] * wins + base[wins:]
            self.assertEqual(passes(base, after), expected)
