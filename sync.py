import base64
import ipaddress
import logging
import mimetypes
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from logging.handlers import RotatingFileHandler
from pathlib import Path
from urllib.parse import quote, urlparse

import requests

try:
    import pyperclip
except ImportError:
    pyperclip = None

MAX_WORKERS = 4
DOWNLOAD_RETRIES = 3
WAIT_TIMEOUT_SECONDS = 25
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif", ".heic"}


def is_safe_key(key: str) -> bool:
    if not isinstance(key, str) or not key or len(key) > 220:
        return False
    if "/" in key or "\\" in key or ".." in key or key.startswith(".") or key.endswith(".part"):
        return False
    return not any(ord(ch) < 32 for ch in key)


def target_path_for_key(desktop: Path, key: str) -> Path:
    m = re.match(r"^[0-9]{8}_[0-9]{6}_[0-9a-f]{8}_(.+)$", key)
    raw_name = m.group(1) if m else key
    safe_name = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", Path(raw_name).name).strip(". ") or key
    candidate = desktop / safe_name
    if not candidate.exists():
        return candidate
    stem = candidate.stem
    suffix = candidate.suffix
    for idx in range(2, 1000):
        alt = desktop / f"{stem} ({idx}){suffix}"
        if not alt.exists():
            return alt
    return desktop / key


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

logger = logging.getLogger("photo-drop-sync")
logger.setLevel(logging.INFO)
_formatter = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
_file_handler = RotatingFileHandler(
    Path(__file__).resolve().parent / "sync.log",
    maxBytes=2 * 1024 * 1024,
    backupCount=2,
    encoding="utf-8",
)
_file_handler.setFormatter(_formatter)
logger.addHandler(_file_handler)
if sys.stderr is not None:
    _stream_handler = logging.StreamHandler()
    _stream_handler.setFormatter(_formatter)
    logger.addHandler(_stream_handler)

_clipboard_lock = threading.Lock()
_thread_local = threading.local()

_WINDOWS_CLIPBOARD_PS = r"""
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
$p = $env:PHOTODROP_CLIP_PATH
$name = [System.IO.Path]::GetFileName($p)
$ext = [System.IO.Path]::GetExtension($p).ToLowerInvariant()
$isImg = @('.jpg','.jpeg','.png','.webp','.bmp','.gif') -contains $ext
$data = New-Object System.Windows.Forms.DataObject
$files = New-Object System.Collections.Specialized.StringCollection
[void]$files.Add($p)
$data.SetFileDropList($files)
if ($isImg) {
    try {
        $bytes = [System.IO.File]::ReadAllBytes($p)
        $ms = New-Object System.IO.MemoryStream(, $bytes)
        $img = [System.Drawing.Image]::FromStream($ms)
        $bmp = New-Object System.Drawing.Bitmap($img)
        $img.Dispose()
        $ms.Dispose()
        $data.SetImage($bmp)
    } catch {}
}
[System.Windows.Forms.Clipboard]::SetDataObject($data, $true)
if ($env:PHOTODROP_NOTIFY -ne '0') {
    try {
        [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
        [Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null
        $safeName = [System.Security.SecurityElement]::Escape($name)
        $xml = New-Object Windows.Data.Xml.Dom.XmlDocument
        if ($isImg) {
            $imgUri = ([System.Uri]$p).AbsoluteUri
            $safeUri = [System.Security.SecurityElement]::Escape($imgUri)
            $xml.LoadXml("<toast><visual><binding template='ToastGeneric'><image placement='appLogoOverride' src='$safeUri'/><text>PhotoDrop · 已收到新照片</text><text>已写入剪贴板，按 Ctrl+V 即可粘贴</text></binding></visual></toast>")
        } else {
            $xml.LoadXml("<toast><visual><binding template='ToastGeneric'><text>PhotoDrop · 已收到新文件</text><text>$safeName（已复制，按 Ctrl+V 粘贴）</text></binding></visual></toast>")
        }
        $toast = New-Object Windows.UI.Notifications.ToastNotification $xml
        $appId = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe'
        [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($appId).Show($toast)
    } catch {}
}
""".strip()
_WINDOWS_CLIPBOARD_PS_B64 = base64.b64encode(_WINDOWS_CLIPBOARD_PS.encode("utf-16le")).decode("ascii")

_WINDOWS_TOAST_PS = r"""
try {
    [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
    [Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null
    $t = [System.Security.SecurityElement]::Escape($env:PHOTODROP_TOAST_TITLE)
    $b = [System.Security.SecurityElement]::Escape($env:PHOTODROP_TOAST_BODY)
    $xml = New-Object Windows.Data.Xml.Dom.XmlDocument
    $xml.LoadXml("<toast><visual><binding template='ToastGeneric'><text>$t</text><text>$b</text></binding></visual></toast>")
    $toast = New-Object Windows.UI.Notifications.ToastNotification $xml
    $appId = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe'
    [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($appId).Show($toast)
} catch {}
""".strip()
_WINDOWS_TOAST_PS_B64 = base64.b64encode(_WINDOWS_TOAST_PS.encode("utf-16le")).decode("ascii")


def show_notification(title: str, body: str) -> None:
    if sys.platform != "win32" or os.environ.get("PHOTO_NOTIFY", "1") == "0":
        return
    env = os.environ.copy()
    env["PHOTODROP_TOAST_TITLE"] = title
    env["PHOTODROP_TOAST_BODY"] = body
    try:
        subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", _WINDOWS_TOAST_PS_B64],
            env=env,
            creationflags=0x08000000,
            capture_output=True,
            timeout=10,
        )
    except Exception:
        pass


def send_bytes_to_phone(url: str, token: str, bypass_proxy: bool, data: bytes, filename: str, mime: str) -> dict:
    session = create_session(token, bypass_proxy)
    try:
        headers = {
            "Content-Type": mime,
            "X-Filename": quote(filename, safe=""),
        }
        with session.post(f"{url}/outbox/upload", headers=headers, data=data, timeout=(10, 120)) as resp:
            resp.raise_for_status()
            return resp.json()
    finally:
        session.close()


def send_file_to_phone(url: str, token: str, bypass_proxy: bool, file_path: Path) -> dict:
    mime = mimetypes.guess_type(file_path.name)[0] or "application/octet-stream"
    data = file_path.read_bytes()
    return send_bytes_to_phone(url, token, bypass_proxy, data, file_path.name, mime)


def send_text_to_phone(url: str, token: str, bypass_proxy: bool, text: str) -> dict:
    return send_bytes_to_phone(url, token, bypass_proxy, text.encode("utf-8"), "clipboard.txt", "text/plain")


def copy_image_to_clipboard(path: Path) -> None:
    if sys.platform == "win32":
        env = os.environ.copy()
        env["PHOTODROP_CLIP_PATH"] = str(path)
        env["PHOTODROP_NOTIFY"] = os.environ.get("PHOTO_NOTIFY", "1")
        result = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-STA",
                "-EncodedCommand",
                _WINDOWS_CLIPBOARD_PS_B64,
            ],
            env=env,
            creationflags=0x08000000,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
        )
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip() or f"powershell exit {result.returncode}")
        return

    if sys.platform == "darwin":
        suffix = path.suffix.lower()
        as_type = "«class PNGf»" if suffix == ".png" else "JPEG picture"
        escaped = str(path).replace("\\", "\\\\").replace('"', '\\"')
        script = f'set the clipboard to (read (POSIX file "{escaped}") as {as_type})'
        result = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=10)
        if result.returncode == 0:
            return

    if pyperclip is not None:
        pyperclip.copy(str(path))


def desktop_directory() -> Path:
    if sys.platform == "win32":
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders",
        ) as registry:
            path, _ = winreg.QueryValueEx(registry, "Desktop")
        desktop = Path(os.path.expandvars(path))
    else:
        desktop = Path.home() / "Desktop"
    folder = desktop / "PhotoDrop"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def should_bypass_proxy(url: str) -> bool:
    env_val = os.environ.get("PHOTO_BYPASS_PROXY")
    if env_val is not None:
        return env_val.strip().lower() not in ("0", "false", "no", "off")
    # Auto-bypass local HTTP/HTTPS proxy for direct IP or plain HTTP endpoints
    parsed = urlparse(url)
    if parsed.scheme == "http":
        return True
    host = parsed.hostname or ""
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


def create_session(token: str, bypass_proxy: bool) -> requests.Session:
    session = requests.Session()
    session.trust_env = not bypass_proxy
    session.headers["Authorization"] = f"Bearer {token}"
    return session


def get_worker_session(token: str, bypass_proxy: bool) -> requests.Session:
    session = getattr(_thread_local, "session", None)
    if session is None:
        session = create_session(token, bypass_proxy)
        _thread_local.session = session
    return session


def reset_worker_session() -> None:
    session = getattr(_thread_local, "session", None)
    if session is not None:
        try:
            session.close()
        except Exception:
            pass
        _thread_local.session = None


def download_and_ack(url: str, token: str, bypass_proxy: bool, key: str, desktop: Path) -> Path | None:
    if not is_safe_key(key):
        raise ValueError(f"Invalid file key: {key!r}")

    path = target_path_for_key(desktop, key)
    encoded = quote(key, safe="")

    last_error = None
    for attempt in range(1, DOWNLOAD_RETRIES + 1):
        session = get_worker_session(token, bypass_proxy)
        temporary = None
        try:
            with session.get(f"{url}/file/{encoded}", stream=True, timeout=(10, 60)) as response:
                if response.status_code == 404:
                    logger.info("Already deleted on server: %s", key)
                    return
                response.raise_for_status()
                expected_size = int(response.headers.get("Content-Length", "0"))
                with tempfile.NamedTemporaryFile(dir=desktop, suffix=".part", delete=False) as file:
                    temporary = Path(file.name)
                    for chunk in response.iter_content(128 * 1024):
                        if chunk:
                            file.write(chunk)
                    actual_size = file.tell()
                    if expected_size > 0 and actual_size != expected_size:
                        raise OSError(f"Incomplete download ({actual_size}/{expected_size} bytes)")
                    if actual_size <= 0:
                        raise OSError("Empty download")
                    file.flush()
                    os.fsync(file.fileno())
            temporary.replace(path)
            temporary = None

            logger.info("Downloaded: %s", path)
            with _clipboard_lock:
                try:
                    copy_image_to_clipboard(path)
                    logger.info("Copied image to clipboard: %s", path.name)
                except Exception as error:
                    logger.warning("Clipboard error: %s", error)

            with session.post(f"{url}/ack/{encoded}", timeout=(10, 20)) as ack_resp:
                if ack_resp.status_code != 404:
                    ack_resp.raise_for_status()
            return path
        except (requests.RequestException, OSError, ValueError) as error:
            last_error = error
            logger.warning("Download attempt %d/%d failed for %s: %s", attempt, DOWNLOAD_RETRIES, key, error)
            reset_worker_session()
            if attempt < DOWNLOAD_RETRIES:
                time.sleep(min(2 * attempt, 5))
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    logger.error("Giving up on %s after %d attempts: %s", key, DOWNLOAD_RETRIES, last_error)


def main() -> None:
    load_dotenv(Path(__file__).resolve().parent / ".env")
    url = os.environ.get("PHOTO_BASE_URL", "").strip().rstrip("/")
    token = os.environ.get("PHOTO_API_TOKEN", "").strip()
    if not (url.startswith("http://") or url.startswith("https://")) or not token:
        sys.exit("Set PHOTO_BASE_URL (http://... or https://...) and PHOTO_API_TOKEN via .env or environment variables.")

    bypass_proxy = should_bypass_proxy(url)
    desktop = desktop_directory()
    logger.info("Sync started: url=%s, bypass_proxy=%s, save_dir=%s", url, bypass_proxy, desktop)

    use_long_poll = True
    poll_session = create_session(token, bypass_proxy)
    backoff = 1.0

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        try:
            while True:
                try:
                    if use_long_poll:
                        endpoint = f"{url}/wait?timeout={WAIT_TIMEOUT_SECONDS}"
                        timeout = (10, WAIT_TIMEOUT_SECONDS + 15)
                    else:
                        endpoint = f"{url}/pending"
                        timeout = (10, 20)

                    with poll_session.get(endpoint, timeout=timeout) as response:
                        if use_long_poll and response.status_code == 404:
                            logger.info("Server does not support /wait, falling back to /pending polling.")
                            use_long_poll = False
                            continue
                        response.raise_for_status()
                        keys = response.json()

                    if not isinstance(keys, list):
                        raise ValueError("Expected a JSON array")

                    backoff = 1.0
                    if keys:
                        futures = [
                            executor.submit(download_and_ack, url, token, bypass_proxy, key, desktop)
                            for key in keys
                        ]
                        for future in futures:
                            try:
                                future.result()
                            except Exception as exc:
                                logger.error("Worker error: %s", exc)
                    elif not use_long_poll:
                        time.sleep(2)
                except (requests.RequestException, ValueError) as error:
                    logger.warning("Poll error (%s), rebuilding session in %.1fs...", error, backoff)
                    try:
                        poll_session.close()
                    except Exception:
                        pass
                    poll_session = create_session(token, bypass_proxy)
                    time.sleep(backoff)
                    backoff = min(backoff * 2, 10.0)
        finally:
            try:
                poll_session.close()
            except Exception:
                pass


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
