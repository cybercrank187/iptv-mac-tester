import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, call, patch

import requests

from scripts import test_macs
from scripts.upload_progress import wait_with_progress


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


class ProgressTests(unittest.TestCase):
    def test_monitor_publishes_progress_until_process_exits(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            progress = Path(temporary_directory) / "progress.json"
            updates = iter([(0, None), (1, None), (2, 0)])
            process = Mock()

            def wait(timeout):
                tested, exit_code = next(updates)
                progress.write_text(json.dumps({"tested": tested, "total": 2}))
                if exit_code is None:
                    raise subprocess.TimeoutExpired("test", timeout)
                return exit_code

            process.wait.side_effect = wait
            publish = Mock()
            self.assertEqual(wait_with_progress(process, progress, publish), 0)
            self.assertEqual(
                [item.args[0]["tested"] for item in publish.call_args_list], [0, 1, 2]
            )

    def test_monitor_publishes_heartbeat_without_new_results(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            progress = Path(temporary_directory) / "progress.json"
            progress.write_text('{"tested": 1, "total": 2}')
            process = Mock()
            process.wait.side_effect = [subprocess.TimeoutExpired("test", 3), 0]
            publish = Mock()
            self.assertEqual(wait_with_progress(process, progress, publish), 0)
            self.assertEqual(publish.call_count, 2)

    def test_completed_entries_update_progress_file(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            input_path = root / "input.txt"
            input_path.write_text(
                "00:1A:79:00:00:01|https://example.test\n"
                "00:1A:79:00:00:02|https://example.test\n",
                encoding="utf-8",
            )
            output = root / "output"
            output.mkdir()
            progress = output / "progress.json"
            args = [
                "test_macs.py", str(input_path), "-o", str(output),
                "--progress-file", str(progress),
            ]

            def fake_test(entry, thumb_dir, intensive):
                return {
                    "portal": entry.portal, "mac": entry.mac,
                    "runtime_days": entry.runtime_days, "working": False, "reason": "Timeout",
                }

            with (
                patch.object(sys, "argv", args),
                patch.object(test_macs, "test_mac", side_effect=fake_test),
                patch.object(test_macs, "write_progress", wraps=test_macs.write_progress) as write,
            ):
                test_macs.main()
            self.assertEqual([call.args[1] for call in write.call_args_list], [0, 1, 2])
            self.assertEqual([call.args[2] for call in write.call_args_list], [2, 2, 2])
            result = json.loads(progress.read_text())
            self.assertEqual(result["tested"], 2)
            self.assertEqual(result["total"], 2)
            self.assertGreaterEqual(result["elapsedSeconds"], 0)
            self.assertFalse(progress.with_suffix(".json.tmp").exists())


if __name__ == "__main__":
    unittest.main()
