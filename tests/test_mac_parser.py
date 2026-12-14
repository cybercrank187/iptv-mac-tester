import json
import subprocess
import sys
import tempfile
import unittest
from dataclasses import asdict
from pathlib import Path

from scripts.test_macs import describe_input_format, describe_input_structure, parse_input


class MacParserTests(unittest.TestCase):
    def test_structure_reports_relationships_without_input_values(self):
        text = (
            "Kunde Geheimname\n"
            "Portal: https://private.example/path?password=secret\n"
            "MAC: 02:11:22:33:44:55\n"
            "Playlist: https://private.example/playlist.m3u\n"
            "MAC: 02:11:22:33:44:55 https://other.example\n"
        )
        structure = describe_input_structure(text)
        self.assertEqual(structure, {
            "lines": [
                {"line": 2, "events": ["portal", "url1@host1"]},
                {"line": 3, "events": ["mac", "mac1"]},
                {"line": 4, "events": ["playlist", "url2@host1"]},
                {"line": 5, "events": ["mac", "mac1", "url3@host2"]},
            ],
            "omitted_lines": 0,
        })
        for value in ("Geheimname", "private.example", "secret", "02:11:22:33:44:55"):
            self.assertNotIn(value, json.dumps(structure))

    def test_structure_reports_truncated_lines(self):
        structure = describe_input_structure("\n".join(
            "https://example.test" for _ in range(201)
        ))
        self.assertEqual(len(structure["lines"]), 200)
        self.assertEqual(structure["omitted_lines"], 1)

    def test_format_diagnosis_contains_counts_only(self):
        text = (
            "Portal: https://private.example/path\n"
            "Support: https://help.example\n"
            "MAC: 02:11:22:33:44:55\n"
        )
        self.assertEqual(describe_input_format(text), {
            "macs": 1, "urls": 2, "distinct_urls": 2, "labeled_portals": 1, "lines": 3,
        })

    def test_extracts_url_and_multiple_macs_from_free_text(self):
        entries = parse_input(
            "Hallo! Die Adresse ist (https://example.test:8080/stalker). "
            "Deine MAC lautet 00-1a-79-bd-46-32; "
            "das zweite Geraet hat 0:1A:79:B0:AE:59. Viele Gruesse!"
        )

        self.assertEqual(
            [(entry.portal, entry.mac) for entry in entries],
            [
                ("https://example.test:8080/stalker", "00:1A:79:BD:46:32"),
                ("https://example.test:8080/stalker", "00:1A:79:B0:AE:59"),
            ],
        )

    def test_free_text_allows_mac_before_repeated_url_and_pipe_character(self):
        entries = parse_input(
            "MAC 00:1A:79:BD:46:32 | "
            "hier https://example.test/ und nochmals https://example.test."
        )
        self.assertEqual([(entry.portal, entry.mac) for entry in entries], [
            ("https://example.test", "00:1A:79:BD:46:32")
        ])

    def test_pipe_in_prose_does_not_make_following_words_part_of_portal(self):
        entries = parse_input("00:1A:79:BD:46:32 | Adresse https://example.test.")
        self.assertEqual(entries[0].portal, "https://example.test")

    def test_labeled_https_portal_does_not_gain_http_port(self):
        entries = parse_input("Portal: https://example.test.\nMAC: 00:1A:79:BD:46:32")
        self.assertEqual(entries[0].portal, "https://example.test")

    def test_separate_block_port_precedes_url_path(self):
        entries = parse_input(
            "Portal: http://example.test/stalker\n"
            "Port: 8080\n"
            "MAC: 00:1A:79:BD:46:32"
        )
        self.assertEqual(entries[0].portal, "http://example.test:8080/stalker")

    def test_free_text_does_not_guess_between_different_urls(self):
        self.assertEqual(
            parse_input(
                "Portal https://example.test und Hilfe https://support.test. "
                "MAC 00:1A:79:BD:46:32"
            ),
            [],
        )

    def test_prefers_explicit_portal_label_when_other_links_are_present(self):
        entries = parse_input(
            "Hallo! Portal URL: https://example.test. "
            "Hilfe: https://support.test. MAC 00:1A:79:BD:46:32"
        )
        self.assertEqual([(entry.portal, entry.mac) for entry in entries], [
            ("https://example.test", "00:1A:79:BD:46:32")
        ])

    def test_block_with_multiple_macs_does_not_drop_the_second(self):
        entries = parse_input(
            "Portal: https://example.test\n"
            "Port: 8080\n"
            "MAC: 00:1A:79:BD:46:32\n"
            "MAC: 00-1A-79-B0-AE-59\n"
        )
        self.assertEqual([(entry.portal, entry.mac) for entry in entries], [
            ("https://example.test:8080", "00:1A:79:BD:46:32"),
            ("https://example.test:8080", "00:1A:79:B0:AE:59"),
        ])

    def test_multiple_labeled_sections_ignore_playlist_links_and_embedded_macs(self):
        entries = parse_input(
            "Portal: https://first.example/stalker\n\n"
            "MAC: 02:11:22:33:44:55\n\n"
            "Playlist: https://cdn.example/list?mac=02:11:22:33:44:55\n"
            "https://help.example\n\n"
            "Portal URL: https://second.example/stalker\n"
            "Port: 8080\n"
            "mac = 02:11:22:33:44:66\n"
            "https://cdn.example/another\n"
            "Portal: https://second.example/stalker\n"
            "MAC: 02:11:22:33:44:77\n"
        )
        self.assertEqual([(entry.portal, entry.mac) for entry in entries], [
            ("https://first.example/stalker", "02:11:22:33:44:55"),
            ("https://second.example:8080/stalker", "02:11:22:33:44:66"),
            ("https://second.example/stalker", "02:11:22:33:44:77"),
        ])

    def test_multiple_sections_do_not_guess_unlabeled_or_preceding_mac(self):
        self.assertEqual(parse_input(
            "MAC: 02:11:22:33:44:55\n"
            "Portal: https://first.example\nMAC: 02:11:22:33:44:66\n"
            "Portal: https://second.example\nMAC: 02:11:22:33:44:77\n"
        ), [])
        self.assertEqual(parse_input(
            "Portal: https://first.example\nMAC: 02:11:22:33:44:55\n"
            "Portal: https://second.example\nGeraet 02:11:22:33:44:66\n"
        ), [])

    def test_invalid_mac_embedded_in_longer_token_is_not_extracted(self):
        self.assertEqual(
            parse_input("https://example.test X00:1A:79:BD:46:32Z"), []
        )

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
    def test_unparseable_input_reports_format_without_revealing_data(self):
        script_path = Path(__file__).parents[1] / "scripts" / "test_macs.py"
        with tempfile.TemporaryDirectory() as temporary_directory:
            temporary_path = Path(temporary_directory)
            input_path = temporary_path / "input.txt"
            input_path.write_text(
                "https://private.example/path und https://help.example "
                "MAC 02:11:22:33:44:55",
                encoding="utf-8",
            )
            result = subprocess.run(
                [sys.executable, str(script_path), str(input_path), "-o", str(temporary_path / "output")],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('"macs": 1', result.stdout)
            self.assertIn('"distinct_urls": 2', result.stdout)
            self.assertNotIn("private.example", result.stdout)
            self.assertNotIn("02:11:22:33:44:55", result.stdout)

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
