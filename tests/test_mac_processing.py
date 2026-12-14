import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, call, patch

import requests

from scripts import test_macs


class RetryTests(unittest.TestCase):
    def test_final_failed_attempt_does_not_sleep(self):
        for error in (None, requests.exceptions.ConnectionError("offline")):
            with self.subTest(error=error):
                session = Mock()
                if error:
                    session.get.side_effect = error
                    expected_error = requests.exceptions.ConnectionError
                else:
                    session.get.return_value.status_code = 503
                    expected_error = requests.exceptions.HTTPError
                with patch.object(test_macs.time, "sleep") as sleep:
                    with self.assertRaises(expected_error):
                        test_macs._request_with_retry(session, "https://example.test", {})
                self.assertEqual(session.get.call_count, 3)
                self.assertEqual(sleep.call_args_list, [call(2), call(4)])


class ReuseResultTests(unittest.TestCase):
    def test_pool_reuses_results_and_copies_thumbnails_without_retesting(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            inputs = root / "inputs"
            inputs.mkdir()
            (inputs / "one.txt").write_text(
                "00:1A:79:00:00:01|https://example.test|7\n", encoding="utf-8"
            )
            (inputs / "two.txt").write_text(
                "00:1A:79:00:00:01|https://example.test|9\n"
                "00:1A:79:00:00:02|https://example.test|0\n", encoding="utf-8"
            )
            original = root / "first"
            (original / "thumbnails").mkdir(parents=True)
            thumbnail = "thumbnails/0123456789abcdef.jpg"
            (original / thumbnail).write_bytes(b"thumbnail")
            first = {
                "portal": "https://example.test", "mac": "00:1A:79:00:00:01",
                "runtime_days": 7, "working": True, "reason": "OK",
                "thumbnail": thumbnail, "channel_count": 5,
            }
            second = {
                "portal": "https://example.test", "mac": "00:1A:79:00:00:02",
                "runtime_days": 0, "working": False, "reason": "Timeout",
            }
            first_file = original / "all_results.json"
            first_file.write_text(json.dumps([first]), encoding="utf-8")
            second_file = root / "second.json"
            second_file.write_text(json.dumps([{**first, "runtime_days": 9}, second]), encoding="utf-8")
            output = root / "output"
            args = [
                "test_macs.py", str(inputs), "-o", str(output),
                "--reuse-results-file", str(second_file),
                "--reuse-results-file", str(first_file),
            ]
            with patch.object(sys, "argv", args), patch.object(test_macs, "test_mac") as test_mac:
                test_macs.main()
            test_mac.assert_not_called()
            self.assertEqual(json.loads((output / "all_results.json").read_text()), [first, second])
            self.assertEqual(json.loads((output / "working.json").read_text()), [first])
            self.assertEqual(json.loads((output / "pool.json").read_text()), [first])
            self.assertEqual((output / thumbnail).read_bytes(), b"thumbnail")

    def test_missing_result_fails_explicitly(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            result_file = Path(temporary_directory) / "all_results.json"
            result_file.write_text("[]", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Testergebnis fehlt"):
                test_macs.reuse_results(
                    [test_macs.MacEntry("https://example.test", "00:1A:79:00:00:01")],
                    [str(result_file)], temporary_directory,
                )


if __name__ == "__main__":
    unittest.main()
