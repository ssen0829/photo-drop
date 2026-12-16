import json
import logging
import os
import re
import sys
import tempfile
import threading
import uuid
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from logging.handlers import RotatingFileHandler
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

def load_dotenv(path: Path) -> None:
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


load_dotenv(Path(__file__).resolve().parent / ".env")

HOST = os.environ.get("PHOTO_HOST", "0.0.0.0")
PORT = int(os.environ.get("PHOTO_PORT", "8765"))
API_TOKEN = os.environ.get("PHOTO_API_TOKEN", "").strip()
STORAGE_DIR = Path(os.environ.get("PHOTO_STORAGE_DIR", Path(__file__).resolve().parent / "uploads"))
MAX_UPLOAD_BYTES = int(os.environ.get("PHOTO_MAX_MB", "100")) * 1024 * 1024
CHUNK_SIZE = 128 * 1024

EXTENSIONS = {
    "image/jpeg": "jpg",
    "image/jpg": "jpg",
    "image/png": "png",
    "image/heic": "heic",
    "image/webp": "webp",
}
CONTENT_TYPES = {
    ".jpg": "image/jpeg",
    ".png": "image/png",
    ".heic": "image/heic",
    ".webp": "image/webp",
}
KEY_PATTERN = re.compile(r"^[0-9]{8}_[0-9]{6}(?:_[0-9a-f-]{36})?\.(?:jpg|png|heic|webp)$")

STORAGE_DIR.mkdir(parents=True, exist_ok=True)
UPLOAD_CONDITION = threading.Condition()

logger = logging.getLogger("photo-drop-server")
logger.setLevel(logging.INFO)
_formatter = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
_file_handler = RotatingFileHandler(
    Path(__file__).resolve().parent / "server.log",
    maxBytes=2 * 1024 * 1024,
    backupCount=2,
    encoding="utf-8",
)
_file_handler.setFormatter(_formatter)
logger.addHandler(_file_handler)
_stream_handler = logging.StreamHandler()
_stream_handler.setFormatter(_formatter)
logger.addHandler(_stream_handler)


def list_pending_keys() -> list[str]:
    keys = [
        entry.name
        for entry in STORAGE_DIR.iterdir()
        if entry.is_file() and KEY_PATTERN.fullmatch(entry.name)
    ]
    keys.sort()
    return keys


class PhotoDropHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args) -> None:
        logger.info("%s - %s", self.address_string(), format % args)

    def _send_bytes(self, status: int, body: bytes = b"", content_type: str = "text/plain; charset=utf-8") -> None:
        self.send_response(status)
        self.send_header("Cache-Control", "no-store")
        if body:
            self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if body:
            self.wfile.write(body)

    def _send_json(self, status: int, payload) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send_bytes(status, data, "application/json; charset=utf-8")

    def _authorized(self) -> bool:
        if not API_TOKEN:
            return False
        return self.headers.get("Authorization") == f"Bearer {API_TOKEN}"

    def _require_auth(self) -> bool:
        if not self._authorized():
            self._send_bytes(HTTPStatus.UNAUTHORIZED, b"Unauthorized")
            return False
        return True

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        pathname = parsed.path

        if pathname == "/health":
            self._send_bytes(HTTPStatus.OK, b"ok")
            return

        if not self._require_auth():
            return

        if pathname == "/pending":
            self._send_json(HTTPStatus.OK, list_pending_keys())
            return

        if pathname == "/wait":
            params = parse_qs(parsed.query)
            try:
                timeout = float(params.get("timeout", ["25"])[0])
            except ValueError:
                timeout = 25.0
            timeout = max(1.0, min(timeout, 55.0))

            keys = list_pending_keys()
            if not keys:
                with UPLOAD_CONDITION:
                    keys = list_pending_keys()
                    if not keys:
                        UPLOAD_CONDITION.wait(timeout=timeout)
                        keys = list_pending_keys()
            self._send_json(HTTPStatus.OK, keys)
            return

        if pathname.startswith("/file/"):
            key = unquote(pathname[len("/file/") :])
            if not KEY_PATTERN.fullmatch(key):
                self._send_bytes(HTTPStatus.BAD_REQUEST, b"Invalid key")
                return
            file_path = STORAGE_DIR / key
            if not file_path.is_file():
                self._send_bytes(HTTPStatus.NOT_FOUND, b"Not found")
                return
            size = file_path.stat().st_size
            content_type = CONTENT_TYPES.get(file_path.suffix.lower(), "application/octet-stream")
            self.send_response(HTTPStatus.OK)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(size))
            self.end_headers()
            try:
                with file_path.open("rb") as f:
                    while True:
                        chunk = f.read(CHUNK_SIZE)
                        if not chunk:
                            break
                        self.wfile.write(chunk)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                logger.warning("Client disconnected while downloading %s", key)
            return

        self._send_bytes(HTTPStatus.NOT_FOUND, b"Not found")

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        pathname = parsed.path

        if not self._require_auth():
            return

        if pathname == "/upload":
            self._handle_upload()
            return

        if pathname.startswith("/ack/"):
            key = unquote(pathname[len("/ack/") :])
            if not KEY_PATTERN.fullmatch(key):
                self._send_bytes(HTTPStatus.BAD_REQUEST, b"Invalid key")
                return
            file_path = STORAGE_DIR / key
            try:
                file_path.unlink(missing_ok=True)
            except OSError as exc:
                logger.error("Failed to delete %s: %s", key, exc)
                self._send_bytes(HTTPStatus.INTERNAL_SERVER_ERROR, b"Delete failed")
                return
            logger.info("Ack & deleted: %s", key)
            self._send_bytes(HTTPStatus.NO_CONTENT)
            return

        self._send_bytes(HTTPStatus.NOT_FOUND, b"Not found")

    def _handle_upload(self) -> None:
        raw_type = self.headers.get("Content-Type", "")
        mime = raw_type.split(";")[0].strip().lower()
        extension = EXTENSIONS.get(mime)
        if not extension:
            self._send_bytes(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, b"Unsupported image type")
            return

        length_header = self.headers.get("Content-Length")
        if length_header is None:
            self._send_bytes(HTTPStatus.LENGTH_REQUIRED, b"Content-Length required")
            return
        try:
            content_length = int(length_header)
        except ValueError:
            self._send_bytes(HTTPStatus.BAD_REQUEST, b"Invalid Content-Length")
            return
        if content_length <= 0:
            self._send_bytes(HTTPStatus.BAD_REQUEST, b"Missing image body")
            return
        if content_length > MAX_UPLOAD_BYTES:
            self._send_bytes(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, b"File too large")
            return

        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        key = f"{timestamp}_{uuid.uuid4()}.{extension}"
        target_path = STORAGE_DIR / key

        temp_path = None
        try:
            with tempfile.NamedTemporaryFile(dir=STORAGE_DIR, suffix=".part", delete=False) as tmp:
                temp_path = Path(tmp.name)
                remaining = content_length
                while remaining > 0:
                    chunk = self.rfile.read(min(CHUNK_SIZE, remaining))
                    if not chunk:
                        raise OSError("Incomplete upload body")
                    tmp.write(chunk)
                    remaining -= len(chunk)
                tmp.flush()
                os.fsync(tmp.fileno())
            temp_path.replace(target_path)
            temp_path = None
        except Exception as exc:
            logger.error("Upload failed: %s", exc)
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)
            self._send_bytes(HTTPStatus.BAD_REQUEST, b"Upload failed")
            return

        with UPLOAD_CONDITION:
            UPLOAD_CONDITION.notify_all()

        logger.info("Uploaded: %s (%d bytes)", key, content_length)
        self._send_json(HTTPStatus.CREATED, {"key": key})


def main() -> None:
    if not API_TOKEN:
        sys.exit("PHOTO_API_TOKEN is required. Set it in server/.env or environment variables.")
    server = ThreadingHTTPServer((HOST, PORT), PhotoDropHandler)
    server.daemon_threads = True
    logger.info("PhotoDrop server listening on http://%s:%d (storage: %s)", HOST, PORT, STORAGE_DIR)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        logger.info("Shutting down...")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
