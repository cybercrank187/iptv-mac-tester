#!/usr/bin/env python3
"""Entfernt verwaiste, voruebergehend gespeicherte Sichttest-Bilder."""

import os
import re
from datetime import datetime, timedelta, timezone

from azure.core.exceptions import ResourceModifiedError, ResourceNotFoundError
from azure.storage.blob import BlobServiceClient

THUMBNAIL_NAME = re.compile(r"thumbnails/[0-9a-f]{32}/[a-f0-9]{16}\.jpg")
MAX_AGE = timedelta(minutes=10)


def cleanup_thumbnails(container, now: datetime) -> int:
    cutoff = now - MAX_AGE
    deleted = 0
    for blob in container.list_blobs(name_starts_with="thumbnails/"):
        if not THUMBNAIL_NAME.fullmatch(blob.name) or blob.last_modified > cutoff:
            continue
        try:
            container.delete_blob(blob.name, if_unmodified_since=blob.last_modified)
        except (ResourceNotFoundError, ResourceModifiedError):
            continue
        deleted += 1
    return deleted


def main() -> None:
    service = BlobServiceClient.from_connection_string(os.environ["AZURE_STORAGE_CONNECTION_STRING"])
    container = service.get_container_client("submissions")
    deleted = cleanup_thumbnails(container, datetime.now(timezone.utc))
    print(f"Verwaiste Sichttest-Bilder entfernt: {deleted}", flush=True)


if __name__ == "__main__":
    main()
