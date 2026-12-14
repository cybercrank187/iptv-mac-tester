import hashlib
import json
import logging
import os
import re
import threading
import time
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import azure.functions as func
from azure.identity import DefaultAzureCredential
from azure.storage.blob import BlobServiceClient


app = func.FunctionApp(http_auth_level=func.AuthLevel.ANONYMOUS)

MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_BYTES", "1048576"))
MAX_MAC_COUNT = 100
MAC_PATTERN = re.compile(
    r"(?<![0-9A-Za-z:])(?:"
    r"(?:[0-9A-Fa-f]{1,2}:){5}[0-9A-Fa-f]{1,2}"
    r"|(?:[0-9A-Fa-f]{2}-){5}[0-9A-Fa-f]{2}"
    r")(?![0-9A-Za-z:])"
)
RATE_WINDOW_SECONDS = 3600
RATE_LIMIT = 5
_rate_lock = threading.Lock()
_uploads = defaultdict(list)


def allowed_origin(req: func.HttpRequest) -> str:
    origin = req.headers.get("Origin", "")
    if origin in ("https://cybercrank187.github.io", "http://localhost:5500"):
        return origin
    return ""


def cors_headers(req: func.HttpRequest) -> dict:
    origin = allowed_origin(req)
    headers = {"Cache-Control": "no-store"}
    if origin:
        headers.update({
            "Access-Control-Allow-Origin": origin,
            "Access-Control-Allow-Methods": "POST, OPTIONS",
            "Access-Control-Allow-Headers": "Content-Type",
            "Vary": "Origin",
        })
    return headers


def client_ip(req: func.HttpRequest) -> str:
    forwarded = req.headers.get("X-Forwarded-For", "")
    return forwarded.split(",")[0].strip() if forwarded else "unknown"


def is_rate_limited(ip: str) -> tuple[bool, int]:
    now = time.time()
    with _rate_lock:
        recent = [stamp for stamp in _uploads[ip] if now - stamp < RATE_WINDOW_SECONDS]
        if len(recent) >= RATE_LIMIT:
            retry = max(1, int(RATE_WINDOW_SECONDS - (now - recent[0])))
            _uploads[ip] = recent
            return True, retry
        recent.append(now)
        _uploads[ip] = recent
    return False, 0


def validate_mac_text(text: str) -> tuple[bool, str]:
    if not text or not text.strip():
        return False, "Die Liste ist leer."
    encoded = text.encode("utf-8")
    if len(encoded) > MAX_UPLOAD_BYTES:
        return False, f"Die Liste darf maximal {MAX_UPLOAD_BYTES} Bytes gross sein."
    if text.count("\x00") > 0:
        return False, "Ungultige Zeichen in der Liste."
    mac_count = sum(1 for _ in MAC_PATTERN.finditer(text))
    if mac_count == 0:
        return False, "Keine gueltige MAC-Adresse gefunden."
    if mac_count > MAX_MAC_COUNT:
        return False, f"Eine Liste darf maximal {MAX_MAC_COUNT} MAC-Adressen enthalten."
    return True, ""


def start_upload_processing() -> bool:
    token = os.getenv("GITHUB_DISPATCH_TOKEN", "")
    if not token:
        logging.error("Sofortstart nicht eingerichtet: GITHUB_DISPATCH_TOKEN fehlt.")
        return False

    request = Request(
        "https://api.github.com/repos/cybercrank187/iptv-mac-tester/"
        "actions/workflows/process-azure-uploads.yml/dispatches",
        data=json.dumps({"ref": "main"}).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
            "User-Agent": "iptv-mac-tester",
            "X-GitHub-Api-Version": "2022-11-28",
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=10) as response:
            if response.status in (200, 204):
                return True
            logging.error("GitHub hat den Sofortstart mit HTTP %s abgelehnt.", response.status)
    except HTTPError as exc:
        logging.error("GitHub hat den Sofortstart mit HTTP %s abgelehnt.", exc.code)
    except (URLError, TimeoutError, OSError) as exc:
        logging.error("GitHub-Sofortstart fehlgeschlagen: %s", type(exc).__name__)
    return False


@app.route(route="health", methods=["GET"])
def health(req: func.HttpRequest) -> func.HttpResponse:
    headers = cors_headers(req)
    return func.HttpResponse(
        '{"status":"ok"}',
        status_code=200,
        headers={**headers, "Content-Type": "application/json"},
    )


@app.route(route="status", methods=["GET", "OPTIONS"])
def status(req: func.HttpRequest) -> func.HttpResponse:
    headers = cors_headers(req)
    if req.method == "OPTIONS":
        return func.HttpResponse(status_code=204, headers=headers)

    upload_id = req.params.get("id", "")
    if not re.fullmatch(r"[0-9a-f]{32}", upload_id):
        return func.HttpResponse(
            '{"status":"invalid"}',
            status_code=400,
            headers={**headers, "Content-Type": "application/json"},
        )

    account_name = os.getenv("STORAGE_ACCOUNT_NAME", "")
    connection_string = os.getenv("AZURE_STORAGE_CONNECTION_STRING", "")
    try:
        if connection_string:
            blob_service = BlobServiceClient.from_connection_string(connection_string)
        elif account_name:
            credential = DefaultAzureCredential()
            blob_service = BlobServiceClient(
                account_url=f"https://{account_name}.blob.core.windows.net",
                credential=credential,
            )
        else:
            raise RuntimeError("storage_not_configured")

        submissions = blob_service.get_container_client("submissions")
        blob_name = f"{upload_id}.json"
        try:
            payload = submissions.download_blob(blob_name).readall()
        except Exception:
            return func.HttpResponse(
                '{"status":"processing"}',
                status_code=202,
                headers={**headers, "Content-Type": "application/json"},
            )
        return func.HttpResponse(
            payload,
            status_code=200,
            headers={**headers, "Content-Type": "application/json"},
        )
    except Exception as exc:
        return func.HttpResponse(
            '{"status":"error","reason":"status_unavailable"}',
            status_code=503,
            headers={**headers, "Content-Type": "application/json"},
        )


@app.route(route="upload", methods=["POST", "OPTIONS"])
def upload(req: func.HttpRequest) -> func.HttpResponse:
    headers = cors_headers(req)

    if req.method == "OPTIONS":
        return func.HttpResponse(status_code=204, headers=headers)

    ip = client_ip(req)
    limited, retry = is_rate_limited(ip)
    if limited:
        headers["Retry-After"] = str(retry)
        return func.HttpResponse(
            "Zu viele Uploads. Bitte spaeter erneut versuchen.",
            status_code=429,
            headers=headers,
            mimetype="text/plain",
        )

    content_type = req.headers.get("Content-Type", "").lower()
    if "text/plain" not in content_type:
        return func.HttpResponse(
            "Content-Type muss text/plain sein.",
            status_code=415,
            headers=headers,
            mimetype="text/plain",
        )

    try:
        body = req.get_body()
    except Exception:
        body = b""

    if len(body) > MAX_UPLOAD_BYTES:
        return func.HttpResponse(
            f"Die Liste darf maximal {MAX_UPLOAD_BYTES} Bytes gross sein.",
            status_code=413,
            headers=headers,
            mimetype="text/plain",
        )

    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError:
        return func.HttpResponse(
            "Die Liste muss UTF-8 sein.",
            status_code=400,
            headers=headers,
            mimetype="text/plain",
        )

    valid, error = validate_mac_text(text)
    if not valid:
        return func.HttpResponse(error, status_code=400, headers=headers, mimetype="text/plain")

    account_name = os.getenv("STORAGE_ACCOUNT_NAME", "")
    if not account_name:
        return func.HttpResponse(
            "Upload-Service ist nicht konfiguriert.",
            status_code=503,
            headers=headers,
            mimetype="text/plain",
        )

    digest = hashlib.sha256(body).hexdigest()
    upload_id = uuid.uuid4().hex
    now = datetime.now(timezone.utc)
    blob_name = f"incoming/{now.strftime('%Y/%m/%d')}/{upload_id}.txt"

    try:
        connection_string = os.getenv("AZURE_STORAGE_CONNECTION_STRING", "")
        if connection_string:
            blob_service = BlobServiceClient.from_connection_string(connection_string)
        else:
            credential = DefaultAzureCredential()
            blob_service = BlobServiceClient(
                account_url=f"https://{account_name}.blob.core.windows.net",
                credential=credential,
            )
        container_name = os.getenv("INCOMING_CONTAINER", "incoming")
        container = blob_service.get_container_client(container_name)
        container.upload_blob(
            name=blob_name,
            data=body,
            overwrite=False,
            metadata={
                "sha256": digest,
                "source": "github-pages",
                "uploaded_at": now.isoformat(),
            },
        )
    except Exception as exc:
        return func.HttpResponse(
            f"Upload konnte nicht gespeichert werden: {type(exc).__name__}",
            status_code=502,
            headers=headers,
            mimetype="text/plain",
        )

    dispatch_accepted = start_upload_processing()
    return func.HttpResponse(
        json.dumps({
            "uploadId": upload_id,
            "expiresHours": 24,
            "dispatchAccepted": dispatch_accepted,
        }),
        status_code=201,
        headers={**headers, "Content-Type": "application/json"},
    )
