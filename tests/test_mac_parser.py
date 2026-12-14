import unittest

from scripts.test_macs import parse_input


class MacParserTests(unittest.TestCase):
    def test_pipe_format_zero_pads_single_digit_octets(self):
        entries = parse_input(
            "0:1A:79:BD:46:32|https://example.test:8080|27"
        )

        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0].mac, "00:1A:79:BD:46:32")
        self.assertEqual(entries[0].runtime_days, 27)


if __name__ == "__main__":
    unittest.main()
