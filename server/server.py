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

UPLOAD_PAGE_HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no,viewport-fit=cover">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<meta name="apple-mobile-web-app-title" content="PhotoDrop">
<meta name="theme-color" content="#0b1120">
<title>PhotoDrop · 手机秒传电脑</title>
<style>
  :root{--bg:#0b1120;--card:#131c31;--border:#24324d;--text:#f1f5f9;--muted:#94a3b8;--blue:#2563eb;--cyan:#0ea5e9;--green:#10b981;--red:#ef4444}
  *{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
  body{margin:0;min-height:100dvh;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;background:radial-gradient(circle at 20% 0%,#172554 0%,var(--bg) 55%);color:var(--text);padding:max(20px,env(safe-area-inset-top)) 16px max(24px,env(safe-area-inset-bottom))}
  .wrap{max-width:460px;margin:0 auto}
  .head{display:flex;align-items:center;justify-content:space-between;margin-bottom:16px}
  .brand{display:flex;align-items:center;gap:10px}
  .logo{width:36px;height:36px;border-radius:10px;background:linear-gradient(135deg,var(--blue),var(--cyan));display:grid;place-items:center;font-weight:700;font-size:18px;box-shadow:0 8px 24px rgba(37,99,235,.35)}
  h1{margin:0;font-size:20px;letter-spacing:-.2px}
  .sub{font-size:12px;color:var(--muted);margin-top:2px}
  .pill{font-size:11px;padding:5px 10px;border-radius:99px;background:rgba(16,185,129,.12);color:#6ee7b7;border:1px solid rgba(16,185,129,.35)}
  .card{background:rgba(19,28,49,.88);border:1px solid var(--border);border-radius:18px;padding:16px;margin-bottom:14px;backdrop-filter:blur(12px)}
  .row{display:flex;align-items:center;justify-content:space-between;gap:10px}
  label.lbl{font-size:13px;color:var(--muted);display:block;margin-bottom:8px}
  input[type="password"],input[type="text"]{width:100%;background:#0b1120;border:1px solid var(--border);color:var(--text);border-radius:12px;padding:11px 13px;font-size:14px;outline:none}
  input:focus{border-color:var(--cyan)}
  .btn-sm{background:#1e293b;color:var(--text);border:1px solid var(--border);border-radius:10px;padding:8px 12px;font-size:12px;cursor:pointer;white-space:nowrap}
  .actions{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-top:4px}
  .big-btn{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:8px;padding:24px 12px;border-radius:16px;border:1px solid transparent;color:#fff;font-size:15px;font-weight:600;cursor:pointer;transition:transform .12s,opacity .12s}
  .big-btn:active{transform:scale(.97)}
  .big-btn.cam{background:linear-gradient(135deg,#2563eb,#0ea5e9);box-shadow:0 10px 26px rgba(37,99,235,.35)}
  .big-btn.gal{background:#1e293b;border-color:#334155}
  .big-btn span.ico{font-size:28px;line-height:1}
  .big-btn small{font-size:11px;font-weight:400;opacity:.82}
  .toggle{display:flex;align-items:center;justify-content:space-between;margin-top:14px;padding-top:12px;border-top:1px solid rgba(36,50,77,.8);font-size:13px}
  .toggle small{display:block;font-size:11px;color:var(--muted);margin-top:2px}
  .switch{position:relative;width:44px;height:25px;flex-shrink:0}
  .switch input{opacity:0;width:0;height:0}
  .slider{position:absolute;inset:0;background:#334155;border-radius:99px;transition:.2s;cursor:pointer}
  .slider:before{content:"";position:absolute;width:19px;height:19px;left:3px;top:3px;background:#fff;border-radius:50%;transition:.2s}
  .switch input:checked+.slider{background:var(--green)}
  .switch input:checked+.slider:before{transform:translateX(19px)}
  .list{display:flex;flex-direction:column;gap:10px}
  .item{display:flex;align-items:center;gap:12px;background:#0b1120;border:1px solid var(--border);border-radius:14px;padding:10px}
  .thumb{width:48px;height:48px;border-radius:10px;object-fit:cover;background:#1e293b;flex-shrink:0}
  .meta{flex:1;min-width:0}
  .name{font-size:13px;font-weight:500;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .info{font-size:11px;color:var(--muted);margin-top:3px}
  .st{font-size:12px;font-weight:600;white-space:nowrap}
  .st.ok{color:var(--green)}
  .st.err{color:var(--red)}
  .st.ing{color:var(--cyan)}
  .tip{text-align:center;font-size:11px;color:var(--muted);margin-top:10px;line-height:1.6}
  .hidden{display:none}
</style>
</head>
<body>
<div class="wrap">
  <div class="head">
    <div class="brand">
      <div class="logo">P</div>
      <div>
        <h1>PhotoDrop</h1>
        <div class="sub">拍照即达电脑桌面 · 自动进剪贴板</div>
      </div>
    </div>
    <div class="pill" id="statusPill">就绪</div>
  </div>

  <div class="card" id="tokenCard">
    <label class="lbl" for="tokenInput">访问令牌（首次填写，自动保存在本机浏览器）</label>
    <div class="row">
      <input id="tokenInput" type="password" placeholder="输入服务端 API_TOKEN" autocomplete="off">
      <button class="btn-sm" id="saveTokenBtn" type="button">保存</button>
    </div>
  </div>

  <div class="card hidden" id="tokenSavedBar">
    <div class="row">
      <span style="font-size:13px;color:#94a3b8">已保存访问令牌</span>
      <button class="btn-sm" id="editTokenBtn" type="button">修改令牌</button>
    </div>
  </div>

  <div class="card">
    <div class="actions">
      <button class="big-btn cam" id="camBtn" type="button">
        <span class="ico">&#128247;</span>
        <span>直接拍照</span>
        <small>拍完立刻秒传</small>
      </button>
      <button class="big-btn gal" id="galBtn" type="button">
        <span class="ico">&#128444;</span>
        <span>相册选图</span>
        <small>支持一次多选</small>
      </button>
    </div>
    <input id="camInput" class="hidden" type="file" accept="image/*" capture="environment">
    <input id="galInput" class="hidden" type="file" accept="image/*" multiple>

    <div class="toggle">
      <div>
        <div>智能高清压缩（推荐）</div>
        <small>长边限制 2048px · 体积小 4 倍，弱网也能秒传</small>
      </div>
      <label class="switch">
        <input id="compressToggle" type="checkbox" checked>
        <span class="slider"></span>
      </label>
    </div>
  </div>

  <div class="list" id="uploadList"></div>
  <div class="tip">提示：点浏览器「分享 → 添加到主屏幕」即可像 App 一样一键打开。<br>电脑端收到后自动写入剪贴板，直接按 Ctrl+V 粘贴。</div>
</div>

<script>
const $ = id => document.getElementById(id);
const TOKEN_KEY = 'photodrop_api_token';
const COMP_KEY = 'photodrop_compress';

function syncTokenUI() {
  const saved = localStorage.getItem(TOKEN_KEY) || '';
  $('tokenInput').value = saved;
  $('tokenCard').classList.toggle('hidden', !!saved);
  $('tokenSavedBar').classList.toggle('hidden', !saved);
}
syncTokenUI();

const savedComp = localStorage.getItem(COMP_KEY);
if (savedComp !== null) $('compressToggle').checked = savedComp === '1';
$('compressToggle').onchange = () => localStorage.setItem(COMP_KEY, $('compressToggle').checked ? '1' : '0');

$('saveTokenBtn').onclick = () => {
  const v = $('tokenInput').value.trim();
  if (!v) return alert('请先输入访问令牌');
  localStorage.setItem(TOKEN_KEY, v);
  syncTokenUI();
};
$('editTokenBtn').onclick = () => {
  $('tokenCard').classList.remove('hidden');
  $('tokenSavedBar').classList.add('hidden');
  $('tokenInput').focus();
};

$('camBtn').onclick = () => $('camInput').click();
$('galBtn').onclick = () => $('galInput').click();
$('camInput').onchange = e => handleFiles(e.target.files, e.target);
$('galInput').onchange = e => handleFiles(e.target.files, e.target);

function fmtSize(b) {
  return b >= 1048576 ? (b / 1048576).toFixed(2) + ' MB' : Math.round(b / 1024) + ' KB';
}

async function compressImage(file) {
  if (!$('compressToggle').checked || !file.type.startsWith('image/') || file.type === 'image/gif') {
    return { blob: file, mime: file.type || 'image/jpeg' };
  }
  try {
    const bmp = await createImageBitmap(file);
    const maxEdge = 2048;
    const scale = Math.min(1, maxEdge / Math.max(bmp.width, bmp.height));
    const w = Math.max(1, Math.round(bmp.width * scale));
    const h = Math.max(1, Math.round(bmp.height * scale));
    const canvas = document.createElement('canvas');
    canvas.width = w;
    canvas.height = h;
    canvas.getContext('2d').drawImage(bmp, 0, 0, w, h);
    bmp.close();
    const blob = await new Promise(res => canvas.toBlob(res, 'image/jpeg', 0.82));
    if (blob && blob.size < file.size) return { blob, mime: 'image/jpeg' };
  } catch (_) {}
  return { blob: file, mime: file.type || 'image/jpeg' };
}

async function handleFiles(fileList, inputEl) {
  const files = Array.from(fileList || []);
  if (inputEl) inputEl.value = '';
  if (!files.length) return;
  const token = (localStorage.getItem(TOKEN_KEY) || $('tokenInput').value).trim();
  if (!token) {
    $('tokenCard').classList.remove('hidden');
    $('tokenInput').focus();
    return alert('请先填写并保存访问令牌');
  }
  localStorage.setItem(TOKEN_KEY, token);
  syncTokenUI();

  for (const file of files) {
    await uploadOne(file, token);
  }
}

async function uploadOne(file, token) {
  const row = document.createElement('div');
  row.className = 'item';
  const thumbUrl = URL.createObjectURL(file);
  row.innerHTML = `<img class="thumb" src="${thumbUrl}"><div class="meta"><div class="name"></div><div class="info"></div></div><div class="st ing">处理中...</div>`;
  row.querySelector('.name').textContent = file.name || 'photo.jpg';
  const infoEl = row.querySelector('.info');
  const stEl = row.querySelector('.st');
  $('uploadList').prepend(row);

  const t0 = performance.now();
  try {
    const { blob, mime } = await compressImage(file);
    infoEl.textContent = blob.size < file.size
      ? `${fmtSize(file.size)} → ${fmtSize(blob.size)}`
      : fmtSize(blob.size);
    stEl.textContent = '上传中...';
    $('statusPill').textContent = '传输中...';

    const res = await fetch('/upload', {
      method: 'POST',
      headers: { 'Authorization': 'Bearer ' + token, 'Content-Type': mime },
      body: blob,
    });
    if (res.status === 401) throw new Error('令牌错误 (401)');
    if (!res.ok) throw new Error('上传失败 (' + res.status + ')');
    const sec = ((performance.now() - t0) / 1000).toFixed(1);
    stEl.className = 'st ok';
    stEl.textContent = `已秒传 ${sec}s`;
    $('statusPill').textContent = '已送达';
  } catch (err) {
    stEl.className = 'st err';
    stEl.textContent = err.message || '失败';
    $('statusPill').textContent = '出错';
  }
}
</script>
</body>
</html>
""".encode("utf-8")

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

    def _send_bytes(
        self,
        status: int,
        body: bytes = b"",
        content_type: str = "text/plain; charset=utf-8",
        close_connection: bool = False,
    ) -> None:
        self.send_response(status)
        self.send_header("Cache-Control", "no-store")
        if body:
            self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        if close_connection:
            self.send_header("Connection", "close")
            self.close_connection = True
        self.end_headers()
        if body:
            self.wfile.write(body)

    def _send_json(self, status: int, payload, close_connection: bool = False) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send_bytes(status, data, "application/json; charset=utf-8", close_connection=close_connection)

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

        if pathname == "/" or pathname == "/index.html":
            self._send_bytes(HTTPStatus.OK, UPLOAD_PAGE_HTML, "text/html; charset=utf-8", close_connection=True)
            return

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
        self._send_json(HTTPStatus.CREATED, {"key": key}, close_connection=True)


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
