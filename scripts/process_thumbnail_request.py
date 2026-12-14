#!/usr/bin/env python3
"""Fuehrt den Bildtest fuer einen abgeschlossenen Azure-Upload auf Anforderung aus."""

import json
import os
import re
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from azure.core.exceptions import ResourceNotFoundError
from azure.storage.blob import BlobServiceClient

from scripts.test_macs import MacEntry, test_mac

MAX_WORKERS = 5
THUMBNAIL_DELIVERY_SECONDS = 60


def process_thumbnail_request(upload_id: str) -> None:
    if not re.fullmatch(r"[0-9a-f]{32}", upload_id):
        raise ValueError("Ungueltige Upload-ID")

    service = BlobServiceClient.from_connection_string(
        os.environ["AZURE_STORAGE_CONNECTION_STRING"]
    )
    submissions = service.get_container_client("submissions")
    status_blob = submissions.get_blob_client(f"{upload_id}.json")
    payload = json.loads(status_blob.download_blob().readall())
    if payload.get("status") != "complete" or payload.get("thumbnailTestStatus") != "processing":
        raise ValueError("Upload ist nicht fuer einen Bildtest vorgemerkt")

    working = payload.get("working")
    if not isinstance(working, list):
        raise ValueError("Ungueltiges Ergebnisformat")

    updated = [dict(result) for result in working]
    confirmed = []
    uploaded_images = []
    try:
        with tempfile.TemporaryDirectory(prefix="iptv-thumbnails-") as temporary_directory:
            thumb_dir = Path(temporary_directory) / "thumbnails"
            thumb_dir.mkdir()
            with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
                futures = {
                    executor.submit(
                        test_mac,
                        MacEntry(
                            portal=result["portal"],
                            mac=result["mac"],
                            runtime_days=result.get("runtime_days", 0),
                        ),
                        str(thumb_dir),
                    ): index
                    for index, result in enumerate(updated)
                }

                completed = 0
                for future in as_completed(futures):
                    index = futures[future]
                    result = future.result()
                    completed += 1
                    thumbnail = result.get("thumbnail")
                    if thumbnail and result.get("working") is True:
                        image_path = thumb_dir / Path(thumbnail).name
                        image_name = Path(thumbnail).name
                        submissions.upload_blob(
                            name=f"thumbnails/{upload_id}/{image_name}",
                            data=image_path.read_bytes(),
                            overwrite=True,
                        )
                        uploaded_images.append(f"thumbnails/{upload_id}/{image_name}")
                        image_path.unlink()
                        updated[index]["thumbnail"] = thumbnail
                        updated[index]["thumbnailAvailable"] = True
                        confirmed.append({**result, "image_confirmed": True})
                    else:
                        updated[index]["thumbnailAvailable"] = False

                    payload["working"] = updated
                    payload["thumbnailTested"] = completed
                    status_blob.upload_blob(json.dumps(payload, ensure_ascii=False), overwrite=True)
                    print(
                        f"Thumbnail test {completed}/{len(updated)} abgeschlossen "
                        f"fuer {updated[index].get('mac', 'unbekannt')}",
                        flush=True,
                    )

        if os.getenv("PUBLISH_CONFIRMED_POOL") == "1" and confirmed:
            with tempfile.TemporaryDirectory(prefix="iptv-confirmed-") as directory:
                confirmed_path = Path(directory) / "confirmed.json"
                confirmed_path.write_text(json.dumps(confirmed), encoding="utf-8")
                subprocess.run(
                    ["bash", "scripts/publish_confirmed_pool.sh", str(confirmed_path)],
                    check=True,
                )

        payload["working"] = updated
        payload["thumbnailTestStatus"] = "complete"
        payload["thumbnailTested"] = len(updated)
        status_blob.upload_blob(json.dumps(payload, ensure_ascii=False), overwrite=True)
        if uploaded_images:
            time.sleep(THUMBNAIL_DELIVERY_SECONDS)
    except Exception as exc:
        payload["working"] = updated
        payload["thumbnailTestStatus"] = "error"
        payload["thumbnailTestReason"] = (
            "Pool-Speicherung fehlgeschlagen" if isinstance(exc, subprocess.CalledProcessError)
            else "worker_failed"
        )
        status_blob.upload_blob(json.dumps(payload, ensure_ascii=False), overwrite=True)
        print(f"Thumbnail-Test fehlgeschlagen: {type(exc).__name__}", file=sys.stderr, flush=True)
        raise
    finally:
        for image_name in uploaded_images:
            try:
                submissions.delete_blob(image_name)
            except ResourceNotFoundError:
                pass


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("Aufruf: process_thumbnail_request.py UPLOAD_ID")
    process_thumbnail_request(sys.argv[1])


if __name__ == "__main__":
    main()
