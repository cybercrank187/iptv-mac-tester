import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

import requests
from azure.core.exceptions import ResourceModifiedError, ResourceNotFoundError

from scripts import cleanup_thumbnails
from scripts import process_thumbnail_request
from scripts import test_macs
from scripts.upload_progress import wait_with_progress


class ThumbnailCleanupTests(unittest.TestCase):
    def test_only_old_test_images_are_deleted(self):
        now = datetime(2026, 12, 14, tzinfo=timezone.utc)
        old = now - timedelta(minutes=10)
        prefix = "thumbnails/" + "a" * 32 + "/"
        container = Mock()
        container.list_blobs.return_value = [
            SimpleNamespace(name=prefix + "0123456789abcdef.jpg", last_modified=old),
            SimpleNamespace(name=prefix + "fedcba9876543210.jpg", last_modified=old + timedelta(seconds=1)),
            SimpleNamespace(name=prefix + "other.json", last_modified=old - timedelta(days=1)),
        ]

        self.assertEqual(cleanup_thumbnails.cleanup_thumbnails(container, now), 1)
        container.list_blobs.assert_called_once_with(name_starts_with="thumbnails/")
        container.delete_blob.assert_called_once_with(
            prefix + "0123456789abcdef.jpg", if_unmodified_since=old,
        )

    def test_image_deleted_or_changed_during_cleanup_is_skipped(self):
        now = datetime(2026, 12, 14, tzinfo=timezone.utc)
        container = Mock()
        container.list_blobs.return_value = [
            SimpleNamespace(
                name=f"thumbnails/{'a' * 32}/{number:016x}.jpg",
                last_modified=now - timedelta(minutes=20),
            )
            for number in range(3)
        ]
        container.delete_blob.side_effect = [
            ResourceNotFoundError("already deleted"),
            ResourceModifiedError("changed"),
            None,
        ]

        self.assertEqual(cleanup_thumbnails.cleanup_thumbnails(container, now), 1)
        self.assertEqual(container.delete_blob.call_count, 3)

    def test_storage_errors_are_not_silently_ignored(self):
        now = datetime(2026, 12, 14, tzinfo=timezone.utc)
        container = Mock()
        container.list_blobs.return_value = [
            SimpleNamespace(
                name=f"thumbnails/{'a' * 32}/0123456789abcdef.jpg",
                last_modified=now - timedelta(minutes=20),
            )
        ]
        container.delete_blob.side_effect = OSError("storage unavailable")
        with self.assertRaises(OSError):
            cleanup_thumbnails.cleanup_thumbnails(container, now)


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


class StreamOnlyTests(unittest.TestCase):
    def test_stream_only_mode_resolves_link_without_capturing_thumbnail(self):
        class Response:
            def __init__(self, value):
                self.value = value

            def json(self):
                return self.value

        session = Mock()
        session.headers = {}
        responses = [
            Response({"js": {"token": "token"}}),
            Response({"js": {"id": 1}}),
            Response({"js": {"data": [{"cmd": "channel-command"}]}}),
            Response({"js": {"cmd": "ffmpeg https://stream.example/live"}}),
        ]
        with (
            patch.object(test_macs.requests, "Session", return_value=session),
            patch.object(test_macs, "_request_with_retry", side_effect=responses) as request,
            patch.object(test_macs, "capture_thumbnail") as capture,
        ):
            result = test_macs.test_mac(
                test_macs.MacEntry("https://portal.example", "00:1A:79:00:00:01"),
                stream_only=True,
            )

        self.assertTrue(result["working"])
        self.assertNotIn("thumbnail", result)
        self.assertIn("Stream-Link bestaetigt", result["reason"])
        self.assertEqual(request.call_count, 4)
        capture.assert_not_called()

    def test_no_thumbnails_option_uses_stream_only_validation(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            input_path = root / "input.txt"
            input_path.write_text(
                "https://portal.example\n00:1A:79:00:00:01\n",
                encoding="utf-8",
            )
            result = {
                "portal": "https://portal.example",
                "mac": "00:1A:79:00:00:01",
                "runtime_days": 0,
                "working": True,
                "reason": "stream link",
                "channel_count": 1,
            }
            args = [
                "test_macs.py", str(input_path), "-o", str(root / "output"),
                "--no-thumbnails",
            ]
            with (
                patch.object(sys, "argv", args),
                patch.object(test_macs, "test_mac", return_value=result) as test_mac,
            ):
                test_macs.main()

            test_mac.assert_called_once_with(
                test_macs.MacEntry("https://portal.example", "00:1A:79:00:00:01"),
                None,
                False,
                True,
            )


@unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg not installed")
class BlackThumbnailTests(unittest.TestCase):
    def test_black_and_dark_images_and_threshold(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            image = Path(temporary_directory) / "image.ppm"
            for name, dark_pixels, dark_rgb, expected in (
                ("black", 10000, 0, True),
                ("at threshold", 9800, 0, True),
                ("below threshold", 9700, 0, False),
                ("dark gray", 10000, 32, False),
            ):
                with self.subTest(name=name):
                    image.write_bytes(
                        b"P6\n100 100\n255\n"
                        + bytes([dark_rgb] * 3) * dark_pixels
                        + bytes([255] * 3) * (10000 - dark_pixels)
                    )
                    self.assertEqual(test_macs.thumbnail_is_black(str(image)), expected)

    def test_corrupt_image_fails_closed(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            image = Path(temporary_directory) / "broken.jpg"
            image.write_bytes(b"not an image")
            with self.assertRaisesRegex(ValueError, "Schwarzbildpruefung fehlgeschlagen"):
                test_macs.thumbnail_is_black(str(image))

    def test_jpeg_images_are_checked(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            for color, expected in (("black", True), ("0x202020", False)):
                with self.subTest(color=color):
                    image = Path(temporary_directory) / f"{color}.jpg"
                    subprocess.run(
                        [
                            "ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
                            "-i", f"color=c={color}:s=100x100", "-frames:v", "1",
                            "-threads", "1", str(image),
                        ],
                        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                    )
                    self.assertEqual(test_macs.thumbnail_is_black(str(image)), expected)

    def test_black_image_is_rejected_and_another_channel_is_tried(self):
        class Response:
            def __init__(self, value):
                self.value = value

            def json(self):
                return self.value

        real_run = subprocess.run
        captured = []

        def fake_run(cmd, **kwargs):
            if "-vf" in cmd:
                return real_run(cmd, **kwargs)
            captured.append(cmd[cmd.index("-i") + 1])
            pixel = 0 if len(captured) == 1 else 80
            Path(cmd[-1]).write_bytes(b"P6\n100 100\n255\n" + bytes([pixel] * 3) * 10000)
            return SimpleNamespace(returncode=0, stderr=b"")

        session = Mock()
        session.headers = {}
        responses = [
            Response({"js": {"token": "token"}}),
            Response({"js": {"id": 1}}),
            Response({"js": {"data": [{"cmd": "intro"}, {"cmd": "black"}, {"cmd": "picture"}]}}),
            Response({"js": {"cmd": "https://stream.example/black"}}),
            Response({"js": {"cmd": "https://stream.example/picture"}}),
        ]
        with tempfile.TemporaryDirectory() as temporary_directory:
            with (
                patch.object(test_macs.requests, "Session", return_value=session),
                patch.object(test_macs, "_request_with_retry", side_effect=responses),
                patch.object(test_macs.subprocess, "run", side_effect=fake_run),
            ):
                result = test_macs.test_mac(
                    test_macs.MacEntry("https://portal.example", "00:1A:79:00:00:01"),
                    temporary_directory,
                )

        self.assertTrue(result["working"])
        self.assertEqual(captured, ["https://stream.example/black", "https://stream.example/picture"])


class ThumbnailRequestTests(unittest.TestCase):
    def test_requested_thumbnail_is_removed_after_delivery_window(self):
        upload_id = "a" * 32
        initial_payload = {
            "status": "complete",
            "thumbnailTestStatus": "processing",
            "working": [{
                "mac": "00:1A:79:00:00:01",
                "portal": "https://portal.example",
                "runtime_days": 7,
            }],
        }
        status_blob = Mock()
        status_blob.download_blob.return_value.readall.return_value = json.dumps(initial_payload).encode()
        submissions = Mock()
        submissions.get_blob_client.return_value = status_blob
        service = Mock()
        service.get_container_client.return_value = submissions

        def fake_test_mac(entry, thumb_dir):
            image = Path(thumb_dir) / "0123456789abcdef.jpg"
            image.write_bytes(b"jpeg")
            return {"thumbnail": "thumbnails/0123456789abcdef.jpg"}

        with (
            patch.dict("os.environ", {"AZURE_STORAGE_CONNECTION_STRING": "test"}),
            patch.object(process_thumbnail_request.BlobServiceClient, "from_connection_string", return_value=service),
            patch.object(process_thumbnail_request, "test_mac", side_effect=fake_test_mac),
            patch.object(process_thumbnail_request.time, "sleep") as sleep,
        ):
            process_thumbnail_request.process_thumbnail_request(upload_id)

        submissions.upload_blob.assert_called_once_with(
            name=f"thumbnails/{upload_id}/0123456789abcdef.jpg",
            data=b"jpeg",
            overwrite=True,
        )
        final_payload = json.loads(status_blob.upload_blob.call_args.args[0])
        self.assertEqual(final_payload["thumbnailTestStatus"], "complete")
        self.assertTrue(final_payload["working"][0]["thumbnailAvailable"])
        sleep.assert_called_once_with(process_thumbnail_request.THUMBNAIL_DELIVERY_SECONDS)
        submissions.delete_blob.assert_called_once_with(
            f"thumbnails/{upload_id}/0123456789abcdef.jpg"
        )

    def test_discard_mode_removes_image_after_stream_test(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            input_path = root / "input.txt"
            input_path.write_text(
                "https://portal.example\n00:1A:79:00:00:01\n",
                encoding="utf-8",
            )
            locations = []

            def fake_test(entry, thumb_dir, intensive):
                image = Path(thumb_dir) / "0123456789abcdef.jpg"
                image.write_bytes(b"jpeg")
                locations.append(image)
                return {
                    "portal": entry.portal, "mac": entry.mac,
                    "runtime_days": entry.runtime_days, "working": True,
                    "reason": "stream confirmed", "thumbnail": f"thumbnails/{image.name}",
                }

            args = [
                "test_macs.py", str(input_path), "-o", str(root / "output"),
                "--discard-thumbnails",
            ]
            with patch.object(sys, "argv", args), patch.object(test_macs, "test_mac", side_effect=fake_test):
                test_macs.main()

            self.assertEqual(len(locations), 1)
            self.assertFalse(locations[0].exists())
            output = json.loads((root / "output" / "working.json").read_text())
            self.assertTrue(output[0]["working"])
            self.assertNotIn("thumbnail", output[0])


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
