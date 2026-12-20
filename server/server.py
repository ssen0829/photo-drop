import json
import logging
import mimetypes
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
from urllib.parse import parse_qs, quote, unquote, urlparse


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
OUTBOX_DIR = STORAGE_DIR / "outbox"
MAX_UPLOAD_BYTES = int(os.environ.get("PHOTO_MAX_MB", "100")) * 1024 * 1024
CHUNK_SIZE = 128 * 1024

MIME_TO_EXT = {
    "image/jpeg": "jpg",
    "image/jpg": "jpg",
    "image/png": "png",
    "image/heic": "heic",
    "image/webp": "webp",
    "image/gif": "gif",
    "application/pdf": "pdf",
    "text/plain": "txt",
    "application/zip": "zip",
    "video/mp4": "mp4",
}

STORAGE_DIR.mkdir(parents=True, exist_ok=True)
OUTBOX_DIR.mkdir(parents=True, exist_ok=True)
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


def is_safe_key(key: str) -> bool:
    if not key or len(key) > 220:
        return False
    if "/" in key or "\\" in key or ".." in key or key.startswith(".") or key.endswith(".part"):
        return False
    if any(ord(ch) < 32 for ch in key):
        return False
    return True


def sanitize_filename(raw_name: str, fallback_ext: str) -> str:
    name = unquote(raw_name or "").strip()
    name = Path(name).name if name else ""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", name).strip(". ")
    if not name:
        return f"file.{fallback_ext}"
    if "." not in name and fallback_ext:
        name = f"{name}.{fallback_ext}"
    if len(name) > 120:
        stem, dot, ext = name.rpartition(".")
        if dot and len(ext) <= 12:
            name = stem[: 120 - len(ext) - 1] + "." + ext
        else:
            name = name[:120]
    return name


def make_storage_key(raw_filename: str, mime: str) -> str:
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    short_id = uuid.uuid4().hex[:8]
    ext = MIME_TO_EXT.get(mime) or (mimetypes.guess_extension(mime) or ".bin").lstrip(".")
    if raw_filename:
        clean = sanitize_filename(raw_filename, ext)
        return f"{timestamp}_{short_id}_{clean}"
    return f"{timestamp}_{uuid.uuid4()}.{ext}"


def display_name_from_key(key: str) -> str:
    # Strip YYYYMMDD_HHMMSS_<8hex>_ prefix when present
    m = re.match(r"^[0-9]{8}_[0-9]{6}_[0-9a-f]{8}_(.+)$", key)
    return m.group(1) if m else key


def list_keys(directory: Path) -> list[str]:
    keys = [entry.name for entry in directory.iterdir() if entry.is_file() and is_safe_key(entry.name)]
    keys.sort()
    return keys


def list_outbox_items() -> list[dict]:
    items = []
    for key in reversed(list_keys(OUTBOX_DIR)):
        p = OUTBOX_DIR / key
        try:
            st = p.stat()
        except OSError:
            continue
        mime = mimetypes.guess_type(key)[0] or "application/octet-stream"
        preview = None
        if mime == "text/plain" and st.st_size <= 8192:
            try:
                preview = p.read_text(encoding="utf-8", errors="replace")
            except OSError:
                preview = None
        items.append(
            {
                "key": key,
                "name": display_name_from_key(key),
                "size": st.st_size,
                "mime": mime,
                "isImage": mime.startswith("image/"),
                "isText": mime == "text/plain",
                "textPreview": preview,
                "mtime": int(st.st_mtime),
            }
        )
    return items


UPLOAD_PAGE_HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no,viewport-fit=cover">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<meta name="apple-mobile-web-app-title" content="PhotoDrop">
<meta name="theme-color" content="#0b1120">
<title>PhotoDrop · 手机电脑双向秒传</title>
<style>
  :root{--bg:#0b1120;--card:#131c31;--border:#24324d;--text:#f1f5f9;--muted:#94a3b8;--blue:#2563eb;--cyan:#0ea5e9;--green:#10b981;--red:#ef4444;--amber:#f59e0b}
  *{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
  body{margin:0;min-height:100dvh;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;background:radial-gradient(circle at 20% 0%,#172554 0%,var(--bg) 55%);color:var(--text);padding:max(20px,env(safe-area-inset-top)) 16px max(28px,env(safe-area-inset-bottom))}
  .wrap{max-width:480px;margin:0 auto}
  .head{display:flex;align-items:center;justify-content:space-between;margin-bottom:16px}
  .brand{display:flex;align-items:center;gap:10px}
  .logo{width:36px;height:36px;border-radius:10px;background:linear-gradient(135deg,var(--blue),var(--cyan));display:grid;place-items:center;font-weight:700;font-size:18px;box-shadow:0 8px 24px rgba(37,99,235,.35)}
  h1{margin:0;font-size:20px;letter-spacing:-.2px}
  .sub{font-size:12px;color:var(--muted);margin-top:2px}
  .pill{font-size:11px;padding:5px 10px;border-radius:99px;background:rgba(16,185,129,.12);color:#6ee7b7;border:1px solid rgba(16,185,129,.35)}
  .card{background:rgba(19,28,49,.88);border:1px solid var(--border);border-radius:18px;padding:15px;margin-bottom:14px;backdrop-filter:blur(12px)}
  .sec-title{display:flex;align-items:center;justify-content:space-between;font-size:13px;font-weight:600;color:#cbd5e1;margin-bottom:10px}
  .row{display:flex;align-items:center;justify-content:space-between;gap:10px}
  label.lbl{font-size:13px;color:var(--muted);display:block;margin-bottom:8px}
  input[type="password"],input[type="text"]{width:100%;background:#0b1120;border:1px solid var(--border);color:var(--text);border-radius:12px;padding:11px 13px;font-size:14px;outline:none}
  input:focus{border-color:var(--cyan)}
  .btn-sm{background:#1e293b;color:var(--text);border:1px solid var(--border);border-radius:10px;padding:7px 11px;font-size:12px;cursor:pointer;white-space:nowrap}
  .btn-sm.pri{background:var(--blue);border-color:transparent;color:#fff}
  .btn-sm.ok{background:rgba(16,185,129,.16);border-color:rgba(16,185,129,.4);color:#6ee7b7}
  .actions{display:grid;grid-template-columns:1fr 1fr 1fr;gap:10px;margin-top:4px}
  .big-btn{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:6px;padding:18px 8px;border-radius:15px;border:1px solid transparent;color:#fff;font-size:13.5px;font-weight:600;cursor:pointer;transition:transform .12s}
  .big-btn:active{transform:scale(.96)}
  .big-btn.cam{background:linear-gradient(135deg,#2563eb,#0ea5e9);box-shadow:0 8px 22px rgba(37,99,235,.32)}
  .big-btn.gal{background:#1e293b;border-color:#334155}
  .big-btn.file{background:#1e293b;border-color:#334155}
  .big-btn span.ico{font-size:24px;line-height:1}
  .big-btn small{font-size:10.5px;font-weight:400;opacity:.8}
  .toggle{display:flex;align-items:center;justify-content:space-between;margin-top:12px;padding-top:11px;border-top:1px solid rgba(36,50,77,.8);font-size:12.5px}
  .toggle small{display:block;font-size:11px;color:var(--muted);margin-top:2px}
  .switch{position:relative;width:42px;height:24px;flex-shrink:0}
  .switch input{opacity:0;width:0;height:0}
  .slider{position:absolute;inset:0;background:#334155;border-radius:99px;transition:.2s;cursor:pointer}
  .slider:before{content:"";position:absolute;width:18px;height:18px;left:3px;top:3px;background:#fff;border-radius:50%;transition:.2s}
  .switch input:checked+.slider{background:var(--green)}
  .switch input:checked+.slider:before{transform:translateX(18px)}
  .list{display:flex;flex-direction:column;gap:9px}
  .item{display:flex;align-items:center;gap:10px;background:#0b1120;border:1px solid var(--border);border-radius:13px;padding:10px}
  .thumb{width:44px;height:44px;border-radius:9px;object-fit:cover;background:#1e293b;flex-shrink:0;display:grid;place-items:center;font-size:20px}
  .meta{flex:1;min-width:0}
  .name{font-size:13px;font-weight:500;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .info{font-size:11px;color:var(--muted);margin-top:3px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .st{font-size:11.5px;font-weight:600;white-space:nowrap}
  .st.ok{color:var(--green)}
  .st.err{color:var(--red)}
  .st.ing{color:var(--cyan)}
  .out-actions{display:flex;gap:6px;flex-shrink:0}
  .empty{font-size:12px;color:var(--muted);text-align:center;padding:14px 4px}
  .tip{text-align:center;font-size:11px;color:var(--muted);margin-top:8px;line-height:1.6}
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
        <div class="sub">手机 ⇄ 电脑 · 图片与任意文件双向秒传</div>
      </div>
    </div>
    <div class="pill" id="statusPill">就绪</div>
  </div>

  <div class="card" id="tokenCard">
    <label class="lbl" for="tokenInput">访问令牌（首次填写，自动保存在本机浏览器）</label>
    <div class="row">
      <input id="tokenInput" type="password" placeholder="输入服务端 API_TOKEN" autocomplete="off">
      <button class="btn-sm pri" id="saveTokenBtn" type="button">保存</button>
    </div>
  </div>

  <div class="card hidden" id="tokenSavedBar">
    <div class="row">
      <span style="font-size:12.5px;color:#94a3b8">已连接 · 访问令牌已保存</span>
      <button class="btn-sm" id="editTokenBtn" type="button">修改令牌</button>
    </div>
  </div>

  <div class="card">
    <div class="sec-title"><span>&#128241; 发送到电脑（自动进剪贴板，直接 Ctrl+V）</span></div>
    <div class="actions">
      <button class="big-btn cam" id="camBtn" type="button">
        <span class="ico">&#128247;</span>
        <span>直接拍照</span>
        <small>拍完立刻秒传</small>
      </button>
      <button class="big-btn gal" id="galBtn" type="button">
        <span class="ico">&#128444;</span>
        <span>相册选图</span>
        <small>支持多选</small>
      </button>
      <button class="big-btn file" id="fileBtn" type="button">
        <span class="ico">&#128206;</span>
        <span>传任意文件</span>
        <small>PDF / Word / ZIP</small>
      </button>
    </div>
    <input id="camInput" class="hidden" type="file" accept="image/*" capture="environment">
    <input id="galInput" class="hidden" type="file" accept="image/*" multiple>
    <input id="fileInput" class="hidden" type="file" multiple>

    <div class="toggle">
      <div>
        <div>图片智能高清压缩（推荐）</div>
        <small>仅压缩图片，PDF / Word / ZIP 等文件始终原样无损传输</small>
      </div>
      <label class="switch">
        <input id="compressToggle" type="checkbox" checked>
        <span class="slider"></span>
      </label>
    </div>
  </div>

  <div class="list" id="uploadList" style="margin-bottom:14px"></div>

  <div class="card">
    <div class="sec-title">
      <span>&#128187; 来自电脑的文件 / 剪贴板</span>
      <button class="btn-sm" id="refreshOutboxBtn" type="button">刷新</button>
    </div>
    <div class="list" id="outboxList">
      <div class="empty">暂无电脑发来的文件（在电脑托盘右键「发送到手机」即可在此接收）</div>
    </div>
  </div>

  <div class="tip">点浏览器「分享 → 添加到主屏幕」即可像 App 一样一键打开。</div>
</div>

<script>
const $ = id => document.getElementById(id);
const TOKEN_KEY = 'photodrop_api_token';
const COMP_KEY = 'photodrop_compress';

function getToken() {
  return (localStorage.getItem(TOKEN_KEY) || $('tokenInput').value || '').trim();
}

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
  loadOutbox();
};
$('editTokenBtn').onclick = () => {
  $('tokenCard').classList.remove('hidden');
  $('tokenSavedBar').classList.add('hidden');
  $('tokenInput').focus();
};

$('camBtn').onclick = () => $('camInput').click();
$('galBtn').onclick = () => $('galInput').click();
$('fileBtn').onclick = () => $('fileInput').click();
$('camInput').onchange = e => handleFiles(e.target.files, e.target, true);
$('galInput').onchange = e => handleFiles(e.target.files, e.target, true);
$('fileInput').onchange = e => handleFiles(e.target.files, e.target, false);
$('refreshOutboxBtn').onclick = () => loadOutbox();

function fmtSize(b) {
  return b >= 1048576 ? (b / 1048576).toFixed(2) + ' MB' : Math.max(1, Math.round(b / 1024)) + ' KB';
}

async function compressImage(file, allowCompress) {
  const mime = file.type || 'application/octet-stream';
  if (!allowCompress || !$('compressToggle').checked || !mime.startsWith('image/') || mime === 'image/gif') {
    return { blob: file, mime, filename: file.name || 'file.bin' };
  }
  try {
    const bmp = await createImageBitmap(file);
    const scale = Math.min(1, 2048 / Math.max(bmp.width, bmp.height));
    const w = Math.max(1, Math.round(bmp.width * scale));
    const h = Math.max(1, Math.round(bmp.height * scale));
    const canvas = document.createElement('canvas');
    canvas.width = w;
    canvas.height = h;
    canvas.getContext('2d').drawImage(bmp, 0, 0, w, h);
    bmp.close();
    const blob = await new Promise(res => canvas.toBlob(res, 'image/jpeg', 0.82));
    if (blob && blob.size < file.size) {
      const base = (file.name || 'photo').replace(/\\.[^.]+$/, '');
      return { blob, mime: 'image/jpeg', filename: base + '.jpg' };
    }
  } catch (_) {}
  return { blob: file, mime, filename: file.name || 'photo.jpg' };
}

async function handleFiles(fileList, inputEl, allowCompress) {
  const files = Array.from(fileList || []);
  if (inputEl) inputEl.value = '';
  if (!files.length) return;
  const token = getToken();
  if (!token) {
    $('tokenCard').classList.remove('hidden');
    $('tokenInput').focus();
    return alert('请先填写并保存访问令牌');
  }
  localStorage.setItem(TOKEN_KEY, token);
  syncTokenUI();
  for (const file of files) {
    await uploadOne(file, token, allowCompress);
  }
}

async function uploadOne(file, token, allowCompress) {
  const row = document.createElement('div');
  row.className = 'item';
  const isImg = (file.type || '').startsWith('image/');
  const thumbHtml = isImg
    ? `<img class="thumb" src="${URL.createObjectURL(file)}">`
    : `<div class="thumb">&#128196;</div>`;
  row.innerHTML = `${thumbHtml}<div class="meta"><div class="name"></div><div class="info"></div></div><div class="st ing">处理中...</div>`;
  row.querySelector('.name').textContent = file.name || 'file';
  const infoEl = row.querySelector('.info');
  const stEl = row.querySelector('.st');
  $('uploadList').prepend(row);

  const t0 = performance.now();
  try {
    const { blob, mime, filename } = await compressImage(file, allowCompress);
    infoEl.textContent = blob.size < file.size
      ? `${fmtSize(file.size)} → ${fmtSize(blob.size)}`
      : fmtSize(blob.size);
    stEl.textContent = '上传中...';
    $('statusPill').textContent = '传输中...';

    const res = await fetch('/upload', {
      method: 'POST',
      headers: {
        'Authorization': 'Bearer ' + token,
        'Content-Type': mime,
        'X-Filename': encodeURIComponent(filename),
      },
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

async function loadOutbox() {
  const token = getToken();
  if (!token) return;
  try {
    const res = await fetch('/outbox/list', { headers: { 'Authorization': 'Bearer ' + token } });
    if (!res.ok) return;
    const items = await res.json();
    const box = $('outboxList');
    if (!items.length) {
      box.innerHTML = '<div class="empty">暂无电脑发来的文件（在电脑托盘右键「发送到手机」即可在此接收）</div>';
      return;
    }
    box.innerHTML = '';
    for (const it of items) {
      const row = document.createElement('div');
      row.className = 'item';
      const icon = it.isImage ? '&#128444;' : (it.isText ? '&#128203;' : '&#128196;');
      const sub = it.isText && it.textPreview ? it.textPreview.replace(/\\s+/g, ' ').slice(0, 48) : fmtSize(it.size);
      row.innerHTML = `<div class="thumb">${icon}</div><div class="meta"><div class="name"></div><div class="info"></div></div><div class="out-actions"></div>`;
      row.querySelector('.name').textContent = it.isText ? '电脑剪贴板文本' : it.name;
      row.querySelector('.info').textContent = sub;
      const act = row.querySelector('.out-actions');

      if (it.isText && it.textPreview !== null) {
        const copyBtn = document.createElement('button');
        copyBtn.className = 'btn-sm ok';
        copyBtn.textContent = '复制';
        copyBtn.onclick = async () => {
          try {
            await navigator.clipboard.writeText(it.textPreview);
            copyBtn.textContent = '已复制';
          } catch (_) {
            prompt('长按复制以下内容：', it.textPreview);
          }
        };
        act.appendChild(copyBtn);
      } else {
        const dlBtn = document.createElement('button');
        dlBtn.className = 'btn-sm pri';
        dlBtn.textContent = '下载';
        dlBtn.onclick = async () => {
          dlBtn.textContent = '下载中...';
          try {
            const r = await fetch('/outbox/file/' + encodeURIComponent(it.key), {
              headers: { 'Authorization': 'Bearer ' + token },
            });
            if (!r.ok) throw new Error('下载失败');
            const blob = await r.blob();
            const a = document.createElement('a');
            a.href = URL.createObjectURL(blob);
            a.download = it.name;
            document.body.appendChild(a);
            a.click();
            a.remove();
            dlBtn.textContent = '已保存';
          } catch (_) {
            dlBtn.textContent = '重试';
          }
        };
        act.appendChild(dlBtn);
      }

      const delBtn = document.createElement('button');
      delBtn.className = 'btn-sm';
      delBtn.textContent = '清除';
      delBtn.onclick = async () => {
        await fetch('/outbox/ack/' + encodeURIComponent(it.key), {
          method: 'POST',
          headers: { 'Authorization': 'Bearer ' + token },
        });
        loadOutbox();
      };
      act.appendChild(delBtn);
      box.appendChild(row);
    }
  } catch (_) {}
}

loadOutbox();
setInterval(loadOutbox, 4000);
</script>
</body>
</html>
""".encode("utf-8")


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

    def _stream_file(self, directory: Path, key: str) -> None:
        if not is_safe_key(key):
            self._send_bytes(HTTPStatus.BAD_REQUEST, b"Invalid key")
            return
        file_path = directory / key
        if not file_path.is_file():
            self._send_bytes(HTTPStatus.NOT_FOUND, b"Not found")
            return
        size = file_path.stat().st_size
        content_type = mimetypes.guess_type(key)[0] or "application/octet-stream"
        disp_name = display_name_from_key(key)
        self.send_response(HTTPStatus.OK)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(size))
        self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{quote(disp_name)}")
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

    def _save_upload(self, directory: Path, notify_waiters: bool) -> None:
        raw_type = self.headers.get("Content-Type", "application/octet-stream")
        mime = raw_type.split(";")[0].strip().lower() or "application/octet-stream"
        raw_filename = self.headers.get("X-Filename", "")

        length_header = self.headers.get("Content-Length")
        if length_header is None:
            self._send_bytes(HTTPStatus.LENGTH_REQUIRED, b"Content-Length required", close_connection=True)
            return
        try:
            content_length = int(length_header)
        except ValueError:
            self._send_bytes(HTTPStatus.BAD_REQUEST, b"Invalid Content-Length", close_connection=True)
            return
        if content_length <= 0:
            self._send_bytes(HTTPStatus.BAD_REQUEST, b"Missing body", close_connection=True)
            return
        if content_length > MAX_UPLOAD_BYTES:
            self._send_bytes(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, b"File too large", close_connection=True)
            return

        key = make_storage_key(raw_filename, mime)
        target_path = directory / key

        temp_path = None
        try:
            with tempfile.NamedTemporaryFile(dir=directory, suffix=".part", delete=False) as tmp:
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
            self._send_bytes(HTTPStatus.BAD_REQUEST, b"Upload failed", close_connection=True)
            return

        if notify_waiters:
            with UPLOAD_CONDITION:
                UPLOAD_CONDITION.notify_all()

        logger.info("Uploaded (%s): %s (%d bytes)", "pc-inbox" if notify_waiters else "phone-outbox", key, content_length)
        self._send_json(HTTPStatus.CREATED, {"key": key, "name": display_name_from_key(key)}, close_connection=True)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        pathname = parsed.path

        if pathname in ("/", "/index.html"):
            self._send_bytes(HTTPStatus.OK, UPLOAD_PAGE_HTML, "text/html; charset=utf-8", close_connection=True)
            return

        if pathname == "/health":
            self._send_bytes(HTTPStatus.OK, b"ok")
            return

        if not self._require_auth():
            return

        if pathname == "/pending":
            self._send_json(HTTPStatus.OK, list_keys(STORAGE_DIR))
            return

        if pathname == "/wait":
            params = parse_qs(parsed.query)
            try:
                timeout = float(params.get("timeout", ["25"])[0])
            except ValueError:
                timeout = 25.0
            timeout = max(1.0, min(timeout, 55.0))

            keys = list_keys(STORAGE_DIR)
            if not keys:
                with UPLOAD_CONDITION:
                    keys = list_keys(STORAGE_DIR)
                    if not keys:
                        UPLOAD_CONDITION.wait(timeout=timeout)
                        keys = list_keys(STORAGE_DIR)
            self._send_json(HTTPStatus.OK, keys)
            return

        if pathname.startswith("/file/"):
            self._stream_file(STORAGE_DIR, unquote(pathname[len("/file/") :]))
            return

        if pathname == "/outbox/list":
            self._send_json(HTTPStatus.OK, list_outbox_items())
            return

        if pathname.startswith("/outbox/file/"):
            self._stream_file(OUTBOX_DIR, unquote(pathname[len("/outbox/file/") :]))
            return

        self._send_bytes(HTTPStatus.NOT_FOUND, b"Not found")

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        pathname = parsed.path

        if not self._require_auth():
            return

        if pathname == "/upload":
            self._save_upload(STORAGE_DIR, notify_waiters=True)
            return

        if pathname == "/outbox/upload":
            self._save_upload(OUTBOX_DIR, notify_waiters=False)
            return

        if pathname.startswith("/ack/"):
            key = unquote(pathname[len("/ack/") :])
            if not is_safe_key(key):
                self._send_bytes(HTTPStatus.BAD_REQUEST, b"Invalid key")
                return
            try:
                (STORAGE_DIR / key).unlink(missing_ok=True)
            except OSError as exc:
                logger.error("Failed to delete %s: %s", key, exc)
                self._send_bytes(HTTPStatus.INTERNAL_SERVER_ERROR, b"Delete failed")
                return
            logger.info("Ack & deleted: %s", key)
            self._send_bytes(HTTPStatus.NO_CONTENT)
            return

        if pathname.startswith("/outbox/ack/"):
            key = unquote(pathname[len("/outbox/ack/") :])
            if not is_safe_key(key):
                self._send_bytes(HTTPStatus.BAD_REQUEST, b"Invalid key")
                return
            try:
                (OUTBOX_DIR / key).unlink(missing_ok=True)
            except OSError as exc:
                logger.error("Failed to delete outbox %s: %s", key, exc)
                self._send_bytes(HTTPStatus.INTERNAL_SERVER_ERROR, b"Delete failed")
                return
            logger.info("Outbox deleted: %s", key)
            self._send_bytes(HTTPStatus.NO_CONTENT)
            return

        self._send_bytes(HTTPStatus.NOT_FOUND, b"Not found")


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
