import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tavu_core.optimize import go_sections, runtime_variants
from tavu_core.report import name


class GoRuntimeTests(unittest.TestCase):
    def variants(self, sections, cpus=8, **environment):
        analysis = {}
        argv = [Path("/example/program"), "--mode", "format"]
        with (
            patch("tavu_core.optimize.sections_of", return_value=sections),
            patch("tavu_core.optimize.openmp_limits", return_value=[]),
            patch("os.sched_getaffinity", return_value=set(range(cpus))),
            patch.dict(os.environ, environment, clear=True),
        ):
            variants = list(runtime_variants("elf", argv, analysis=analysis))
        self.assertTrue(all(v.argv == argv for v in variants))
        self.assertEqual(variants[0].name, "release")
        self.assertIsNone(variants[0].env)
        return {v.name: v.env for v in variants[1:]}, analysis

    def test_static_go(self):
        opts, analysis = self.variants({".go.buildinfo", ".gopclntab"})
        self.assertEqual(analysis, {"go": {"dynamic": False}})
        self.assertEqual(
            opts,
            {
                "go-procs-1": {"GOMAXPROCS": 1},
                "go-procs-2": {"GOMAXPROCS": 2},
                "go-procs-4": {"GOMAXPROCS": 4},
                "go-gc-50": {"GOGC": 50},
            },
        )
        self.assertIn("GOMAXPROCS=2", name("go-procs-2"))
        self.assertIn("GOGC=50", name("go-gc-50"))

    def test_dynamic_keeps_other_candidates(self):
        opts, analysis = self.variants(
            {".go.buildinfo", ".data.rel.ro.gopclntab", ".dynamic"}, cpus=2
        )
        self.assertTrue(analysis["go"]["dynamic"])
        self.assertIn("arenas", opts)
        self.assertIn("go-procs-1", opts)
        self.assertNotIn("go-procs-2", opts)

    def test_skip_missing_metadata(self):
        for sections in [{".go.buildinfo"}, {".gopclntab"}, {".text"}]:
            opts, analysis = self.variants(sections)
            self.assertEqual(analysis, {})
            self.assertFalse(any(k.startswith("go-") for k in opts))
        with patch("tavu_core.optimize.sections_of", side_effect=FileNotFoundError):
            self.assertFalse(go_sections("unknown"))

    def test_respect_existing_limits(self):
        sections = {".go.buildinfo", ".gopclntab"}
        for env in [dict(GOGC="off"), dict(GOMEMLIMIT="1GiB")]:
            opts, _ = self.variants(sections, **env)
            self.assertNotIn("go-gc-50", opts)
        for kwargs in [dict(cpus=1), dict(GOMAXPROCS="3")]:
            opts, _ = self.variants(sections, **kwargs)
            self.assertEqual(opts, {"go-gc-50": {"GOGC": 50}})

    @unittest.skipUnless(shutil.which("go") and shutil.which("readelf"), "Go and binutils needed")
    def test_renamed_program(self):
        root = Path(subprocess.check_output(["go", "env", "GOROOT"], text=True).strip())
        with tempfile.TemporaryDirectory() as work:
            program = Path(work) / "renamed"
            shutil.copyfile(root / "bin/gofmt", program)
            self.assertIn(".go.buildinfo", go_sections(program))
