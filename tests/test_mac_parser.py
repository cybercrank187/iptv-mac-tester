import json
import subprocess
import sys
import tempfile
import unittest
from dataclasses import asdict
from pathlib import Path

from scripts.test_macs import parse_input


class MacParserTests(unittest.TestCase):
    def test_pipe_format_zero_pads_single_digit_octets(self):
        entries = parse_input(
            "0:1A:79:BD:46:32|https://example.test:8080|27"
        )

        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0].mac, "00:1A:79:BD:46:32")
        self.assertEqual(entries[0].runtime_days, 27)

    def test_simple_format_reads_portal_then_one_mac_per_line(self):
        entries = parse_input(
            "HTTPS://example.test:8080/\n"
            "0:1A:79:BD:46:32\n"
            "00:1A:79:B0:AE:59\n"
            "unused metadata"
        )

        self.assertEqual(len(entries), 2)
        self.assertEqual(
            [(entry.portal, entry.mac) for entry in entries],
            [
                ("HTTPS://example.test:8080", "00:1A:79:BD:46:32"),
                ("HTTPS://example.test:8080", "00:1A:79:B0:AE:59"),
            ],
        )

    def test_block_format_ignores_unused_fields(self):
        entries = parse_input(
            "Portal: http://example.test\n"
            "Port: 8080\n"
            "MAC: 0:1A:79:BD:46:32\n"
            "Laufzeit: 27 Tage\n"
            "Playlist: http://user:password@example.test/list.m3u\n"
            "Username: unused\n"
            "------\n"
            "additional unused fields\n"
        )

        self.assertEqual(len(entries), 1)
        self.assertEqual(
            asdict(entries[0]),
            {
                "portal": "http://example.test:8080",
                "mac": "00:1A:79:BD:46:32",
                "runtime_days": 27,
            },
        )


class MacCliTests(unittest.TestCase):
    def test_unparseable_input_writes_empty_result_files(self):
        script_path = Path(__file__).parents[1] / "scripts" / "test_macs.py"
        with tempfile.TemporaryDirectory() as temporary_directory:
            temporary_path = Path(temporary_directory)
            input_path = temporary_path / "input.txt"
            output_path = temporary_path / "output"
            input_path.write_text("This file has no MAC entries.", encoding="utf-8")

            result = subprocess.run(
                [sys.executable, str(script_path), str(input_path), "-o", str(output_path)],
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads((output_path / "all_results.json").read_text()), [])
            self.assertEqual(json.loads((output_path / "working.json").read_text()), [])


if __name__ == "__main__":
    unittest.main()
