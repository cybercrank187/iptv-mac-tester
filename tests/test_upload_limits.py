import importlib.util
import json
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit

import azure.functions as func


ROOT = Path(__file__).parents[1]
spec = importlib.util.spec_from_file_location("function_app", ROOT / "function-app" / "function_app.py")
function_app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(function_app)
upload = function_app.upload.build().get_user_function()
thumbnail_test_route = function_app.thumbnail_test.build().get_user_function()
thumbnail_route = function_app.thumbnail.build().get_user_function()


class UploadLimitTests(unittest.TestCase):
    def submit(self, body, dispatch_accepted=True):
        request = func.HttpRequest(
            method="POST",
            url="/api/upload",
            headers={"Content-Type": "text/plain; charset=utf-8"},
            body=body,
        )
        with (
            patch.object(function_app, "is_rate_limited", return_value=(False, 0)),
            patch.dict("os.environ", {
                "STORAGE_ACCOUNT_NAME": "test",
                "AZURE_STORAGE_CONNECTION_STRING": "test",
            }),
            patch.object(function_app.BlobServiceClient, "from_connection_string") as client,
            patch.object(function_app, "start_upload_processing", return_value=dispatch_accepted),
        ):
            response = upload(request)
            return response, client

    def test_limit_is_consistent_with_deployment_configuration(self):
        host = json.loads((ROOT / "function-app" / "host.json").read_text())
        template = json.loads((ROOT / "infra" / "main.json").read_text())
        site = next(resource for resource in template["resources"] if resource["type"] == "Microsoft.Web/sites")
        settings = {item["name"]: item["value"] for item in site["properties"]["siteConfig"]["appSettings"]}
        self.assertEqual(function_app.MAX_UPLOAD_BYTES, 1048576)
        self.assertEqual(host["extensions"]["http"]["maxRequestBodySize"], 1048576)
        self.assertEqual(settings["MAX_UPLOAD_BYTES"], "1048576")
        lifecycle = next(
            resource for resource in template["resources"]
            if resource["type"] == "Microsoft.Storage/storageAccounts/managementPolicies"
        )
        prefixes = lifecycle["properties"]["policy"]["rules"][0]["definition"]["filters"]["prefixMatch"]
        self.assertIn("incoming/incoming/", prefixes)
        self.assertIn("submissions/", prefixes)

    def test_large_utf8_text_at_byte_limit_is_uploaded(self):
        prefix = "MAC 00-1A-79-BD-46-32\n".encode()
        body = prefix + "ä".encode() * ((1048576 - len(prefix)) // 2)
        body += b"x" * (1048576 - len(body))
        response, client = self.submit(body)
        self.assertEqual(response.status_code, 201)
        client.return_value.get_container_client.return_value.upload_blob.assert_called_once()

    def test_text_over_byte_limit_is_rejected(self):
        body = b"00:1A:79:BD:46:32\n" + b"x" * 1048576
        response, client = self.submit(body)
        self.assertEqual(response.status_code, 413)
        client.assert_not_called()

    def test_100_macs_accepted_and_101_rejected(self):
        body = b"00:1A:79:BD:46:32\n" * 100
        response, _ = self.submit(body)
        self.assertEqual(response.status_code, 201)
        response, client = self.submit(body + b"00-1A-79-BD-46-33\n")
        self.assertEqual(response.status_code, 400)
        self.assertIn("100 MAC-Adressen", response.get_body().decode())
        client.assert_not_called()

    def test_stored_upload_reports_dispatch_acceptance_or_failure(self):
        body = b"00:1A:79:BD:46:32\n"
        for accepted in (True, False):
            with self.subTest(accepted=accepted):
                response, client = self.submit(body, dispatch_accepted=accepted)
                self.assertEqual(response.status_code, 201)
                result = json.loads(response.get_body())
                self.assertIs(result["dispatchAccepted"], accepted)
                self.assertEqual(len(result["uploadId"]), 32)
                client.return_value.get_container_client.return_value.upload_blob.assert_called_once()

    def test_failed_storage_does_not_dispatch(self):
        request = func.HttpRequest(
            method="POST", url="/api/upload",
            headers={"Content-Type": "text/plain"},
            body=b"00:1A:79:BD:46:32\n",
        )
        with (
            patch.object(function_app, "is_rate_limited", return_value=(False, 0)),
            patch.dict("os.environ", {
                "STORAGE_ACCOUNT_NAME": "test",
                "AZURE_STORAGE_CONNECTION_STRING": "test",
            }),
            patch.object(function_app.BlobServiceClient, "from_connection_string", side_effect=OSError),
            patch.object(function_app, "start_upload_processing") as dispatch,
        ):
            response = upload(request)
        self.assertEqual(response.status_code, 502)
        dispatch.assert_not_called()


class DispatchTests(unittest.TestCase):
    def test_dispatch_only_sends_branch_and_authentication(self):
        for status in (200, 204):
            with (
                self.subTest(status=status),
                patch.dict("os.environ", {"GITHUB_DISPATCH_TOKEN": "test-token"}),
                patch.object(function_app, "urlopen") as urlopen,
            ):
                urlopen.return_value.__enter__.return_value.status = status
                self.assertTrue(function_app.start_upload_processing())
                request = urlopen.call_args.args[0]
                self.assertEqual(json.loads(request.data), {"ref": "main"})
                self.assertEqual(request.method, "POST")
                self.assertTrue(request.full_url.endswith("/process-azure-uploads.yml/dispatches"))
                self.assertEqual(request.get_header("Authorization"), "Bearer test-token")
                self.assertEqual(urlopen.call_args.kwargs["timeout"], 10)

    def test_thumbnail_dispatch_includes_upload_id(self):
        with (
            patch.dict("os.environ", {"GITHUB_DISPATCH_TOKEN": "test-token"}),
            patch.object(function_app, "urlopen") as urlopen,
        ):
            urlopen.return_value.__enter__.return_value.status = 204
            self.assertTrue(function_app.start_thumbnail_processing("a" * 32))
        request = urlopen.call_args.args[0]
        self.assertEqual(json.loads(request.data), {
            "ref": "main",
            "inputs": {"thumbnail_upload_id": "a" * 32},
        })

    def test_missing_token_and_dispatch_errors_are_reported(self):
        with patch.dict("os.environ", {"GITHUB_DISPATCH_TOKEN": ""}):
            self.assertFalse(function_app.start_upload_processing())


class ThumbnailRouteTests(unittest.TestCase):
    def request(self, method, url):
        return func.HttpRequest(
            method=method,
            url=url,
            headers={"Origin": "https://cybercrank187.github.io"},
            params={key: values[0] for key, values in parse_qs(urlsplit(url).query).items()},
            body=b"",
        )

    def test_post_starts_image_job_for_completed_upload(self):
        upload_id = "a" * 32
        payload = {
            "status": "complete",
            "working": [{"mac": "00:1A:79:00:00:01", "portal": "https://portal.example"}],
        }
        status_blob = Mock()
        status_blob.download_blob.return_value.readall.return_value = json.dumps(payload).encode()
        submissions = Mock()
        submissions.get_blob_client.return_value = status_blob
        with (
            patch.dict("os.environ", {"AZURE_STORAGE_CONNECTION_STRING": "test"}),
            patch.object(function_app.BlobServiceClient, "from_connection_string") as client,
            patch.object(function_app, "start_thumbnail_processing", return_value=True) as dispatch,
        ):
            client.return_value.get_container_client.return_value = submissions
            response = thumbnail_test_route(
                self.request("POST", f"/api/thumbnail-test?id={upload_id}")
            )

        self.assertEqual(response.status_code, 202)
        dispatch.assert_called_once_with(upload_id)
        saved = json.loads(status_blob.upload_blob.call_args.args[0])
        self.assertEqual(saved["thumbnailTestStatus"], "processing")
        self.assertFalse(saved["working"][0]["thumbnailAvailable"])

    def test_thumbnail_route_deletes_image_after_reading_it(self):
        upload_id = "a" * 32
        thumbnail_name = "thumbnails/0123456789abcdef.jpg"
        payload = {
            "status": "complete",
            "thumbnailTestStatus": "complete",
            "working": [{"thumbnail": thumbnail_name, "thumbnailAvailable": True}],
        }
        submissions = Mock()
        status_response = Mock()
        status_response.readall.return_value = json.dumps(payload).encode()
        submissions.download_blob.return_value = status_response
        image_blob = submissions.get_blob_client.return_value
        image_blob.download_blob.return_value.readall.return_value = b"jpeg"
        with (
            patch.dict("os.environ", {"AZURE_STORAGE_CONNECTION_STRING": "test"}),
            patch.object(function_app.BlobServiceClient, "from_connection_string") as client,
        ):
            client.return_value.get_container_client.return_value = submissions
            response = thumbnail_route(self.request(
                "GET",
                f"/api/thumbnail?id={upload_id}&name={thumbnail_name}",
            ))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_body(), b"jpeg")
        self.assertEqual(
            submissions.get_blob_client.call_args.args[0],
            f"thumbnails/{upload_id}/0123456789abcdef.jpg",
        )
        image_blob.delete_blob.assert_called_once_with()

    def test_thumbnail_route_reports_deletion_failure(self):
        upload_id = "a" * 32
        thumbnail_name = "thumbnails/0123456789abcdef.jpg"
        payload = {
            "thumbnailTestStatus": "complete",
            "working": [{"thumbnail": thumbnail_name, "thumbnailAvailable": True}],
        }
        submissions = Mock()
        submissions.download_blob.return_value.readall.return_value = json.dumps(payload).encode()
        image_blob = submissions.get_blob_client.return_value
        image_blob.download_blob.return_value.readall.return_value = b"jpeg"
        image_blob.delete_blob.side_effect = OSError("storage failure")
        with (
            patch.dict("os.environ", {"AZURE_STORAGE_CONNECTION_STRING": "test"}),
            patch.object(function_app.BlobServiceClient, "from_connection_string") as client,
        ):
            client.return_value.get_container_client.return_value = submissions
            response = thumbnail_route(self.request(
                "GET", f"/api/thumbnail?id={upload_id}&name={thumbnail_name}",
            ))
        self.assertEqual(response.status_code, 503)

    def test_thumbnail_route_rejects_unregistered_image(self):
        upload_id = "a" * 32
        payload = {"status": "complete", "thumbnailTestStatus": "complete", "working": []}
        submissions = Mock()
        response_data = Mock()
        response_data.readall.return_value = json.dumps(payload).encode()
        submissions.download_blob.return_value = response_data
        with (
            patch.dict("os.environ", {"AZURE_STORAGE_CONNECTION_STRING": "test"}),
            patch.object(function_app.BlobServiceClient, "from_connection_string") as client,
        ):
            client.return_value.get_container_client.return_value = submissions
            response = thumbnail_route(self.request(
                "GET",
                f"/api/thumbnail?id={upload_id}&name=thumbnails/0123456789abcdef.jpg",
            ))

        self.assertEqual(response.status_code, 404)
        submissions.download_blob.assert_called_once_with(f"{upload_id}.json")
        for error in (
            HTTPError("https://example.test", 403, "forbidden", {}, None),
            URLError("unavailable"),
        ):
            with self.subTest(error=type(error).__name__):
                with (
                    patch.dict("os.environ", {"GITHUB_DISPATCH_TOKEN": "test-token"}),
                    patch.object(function_app, "urlopen", Mock(side_effect=error)),
                ):
                    self.assertFalse(function_app.start_upload_processing())


if __name__ == "__main__":
    unittest.main()
