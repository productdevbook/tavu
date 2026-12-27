import argparse
import unittest

import tavu


class StaticCommandTests(unittest.TestCase):
    def commands(self, selected):
        parser = argparse.ArgumentParser(prog="tavu")
        commands = parser.add_subparsers(required=True)
        tavu.register_commands(commands, selected)
        return commands.choices

    def test_static_command_help_and_arguments_match_full_parser(self):
        full = self.commands(None)
        for command, args in (("inspect", ["demo"]), ("analyze", ["--jobs", "2", "demo"])):
            with self.subTest(command=command):
                selected = self.commands(command)
                self.assertEqual(list(selected), [command])
                self.assertEqual(selected[command].format_help(), full[command].format_help())
                self.assertEqual(selected[command].parse_args(args), full[command].parse_args(args))

    def test_implicit_binary_and_wasm_still_have_all_commands(self):
        for name in ("demo", "demo.wasm", "--help"):
            commands = self.commands(name)
            self.assertTrue({"binary", "wasm", "inspect", "analyze"} <= commands.keys())
