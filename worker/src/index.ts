interface Env {
  API_TOKEN: string;
  MEDIA_BUCKET: R2Bucket;
}

const mimeToExt: ReadonlyMap<string, string> = new Map([
  ["image/jpeg", "jpg"],
  ["image/jpg", "jpg"],
  ["image/png", "png"],
  ["image/heic", "heic"],
  ["image/webp", "webp"],
  ["image/gif", "gif"],
  ["application/pdf", "pdf"],
  ["text/plain", "txt"],
  ["application/zip", "zip"],
  ["video/mp4", "mp4"],
]);

function isSafeKey(key: string): boolean {
  if (!key || key.length > 220) return false;
  if (key.includes("/") || key.includes("\\") || key.includes("..") || key.startsWith(".")) return false;
  return !/[\x00-\x1f]/.test(key);
}

function sanitizeFilename(raw: string, fallbackExt: string): string {
  let name = "";
  try {
    name = decodeURIComponent(raw || "").trim();
  } catch {
    name = (raw || "").trim();
  }
  name = name.split(/[/\\]/).pop() ?? "";
  name = name.replace(/[<>:"/\\|?*\x00-\x1f]+/g, "_").replace(/^[.\s]+|[.\s]+$/g, "");
  if (!name) return `file.${fallbackExt}`;
  if (!name.includes(".") && fallbackExt) name = `${name}.${fallbackExt}`;
  if (name.length > 120) {
    const idx = name.lastIndexOf(".");
    if (idx > 0 && name.length - idx <= 13) {
      const ext = name.slice(idx);
      name = name.slice(0, 120 - ext.length) + ext;
    } else {
      name = name.slice(0, 120);
    }
  }
  return name;
}

function makeKey(rawFilename: string, mime: string): string {
  const timestamp = new Date().toISOString().slice(0, 19).replace(/[-:]/g, "").replace("T", "_");
  const ext = mimeToExt.get(mime) ?? "bin";
  if (rawFilename) {
    const shortId = crypto.randomUUID().replace(/-/g, "").slice(0, 8);
    return `${timestamp}_${shortId}_${sanitizeFilename(rawFilename, ext)}`;
  }
  return `${timestamp}_${crypto.randomUUID()}.${ext}`;
}

function displayNameFromKey(key: string): string {
  const m = /^[0-9]{8}_[0-9]{6}_[0-9a-f]{8}_(.+)$/.exec(key);
  return m ? m[1] : key;
}

const uploadPageHtml = `<!DOCTYPE html>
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
  :root{--bg:#0b1120;--card:#131c31;--border:#24324d;--text:#f1f5f9;--muted:#94a3b8;--blue:#2563eb;--cyan:#0ea5e9;--green:#10b981;--red:#ef4444}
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
  .big-btn.gal,.big-btn.file{background:#1e293b;border-color:#334155}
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
  .st.ok{color:var(--green)}.st.err{color:var(--red)}.st.ing{color:var(--cyan)}
  .out-actions{display:flex;gap:6px;flex-shrink:0}
  .empty{font-size:12px;color:var(--muted);text-align:center;padding:14px 4px}
  .tip{text-align:center;font-size:11px;color:var(--muted);margin-top:8px;line-height:1.6}
  .hidden{display:none}
</style>
</head>
<body>
<div class="wrap">
  <div class="head">
    <div class="brand"><div class="logo">P</div><div><h1>PhotoDrop</h1><div class="sub">手机 ⇄ 电脑 · 图片与任意文件双向秒传</div></div></div>
    <div class="pill" id="statusPill">就绪</div>
  </div>
  <div class="card" id="tokenCard">
    <label class="lbl" for="tokenInput">访问令牌（首次填写，自动保存在本机浏览器）</label>
    <div class="row"><input id="tokenInput" type="password" placeholder="输入服务端 API_TOKEN" autocomplete="off"><button class="btn-sm pri" id="saveTokenBtn" type="button">保存</button></div>
  </div>
  <div class="card hidden" id="tokenSavedBar">
    <div class="row"><span style="font-size:12.5px;color:#94a3b8">已连接 · 访问令牌已保存</span><button class="btn-sm" id="editTokenBtn" type="button">修改令牌</button></div>
  </div>
  <div class="card">
    <div class="sec-title"><span>&#128241; 发送到电脑（自动进剪贴板，直接 Ctrl+V）</span></div>
    <div class="actions">
      <button class="big-btn cam" id="camBtn" type="button"><span class="ico">&#128247;</span><span>直接拍照</span><small>拍完立刻秒传</small></button>
      <button class="big-btn gal" id="galBtn" type="button"><span class="ico">&#128444;</span><span>相册选图</span><small>支持多选</small></button>
      <button class="big-btn file" id="fileBtn" type="button"><span class="ico">&#128206;</span><span>传任意文件</span><small>PDF / Word / ZIP</small></button>
    </div>
    <input id="camInput" class="hidden" type="file" accept="image/*" capture="environment">
    <input id="galInput" class="hidden" type="file" accept="image/*" multiple>
    <input id="fileInput" class="hidden" type="file" multiple>
    <div class="toggle">
      <div><div>图片智能高清压缩（推荐）</div><small>仅压缩图片，PDF / Word / ZIP 等文件始终原样无损传输</small></div>
      <label class="switch"><input id="compressToggle" type="checkbox" checked><span class="slider"></span></label>
    </div>
  </div>
  <div class="list" id="uploadList" style="margin-bottom:14px"></div>
  <div class="card">
    <div class="sec-title"><span>&#128187; 来自电脑的文件 / 剪贴板</span><button class="btn-sm" id="refreshOutboxBtn" type="button">刷新</button></div>
    <div class="list" id="outboxList"><div class="empty">暂无电脑发来的文件（在电脑托盘右键「发送到手机」即可在此接收）</div></div>
  </div>
  <div class="tip">点浏览器「分享 → 添加到主屏幕」即可像 App 一样一键打开。</div>
</div>
<script>
const $ = id => document.getElementById(id);
const TOKEN_KEY = 'photodrop_api_token', COMP_KEY = 'photodrop_compress';
const getToken = () => (localStorage.getItem(TOKEN_KEY) || $('tokenInput').value || '').trim();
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
$('saveTokenBtn').onclick = () => { const v = $('tokenInput').value.trim(); if (!v) return alert('请先输入访问令牌'); localStorage.setItem(TOKEN_KEY, v); syncTokenUI(); loadOutbox(); };
$('editTokenBtn').onclick = () => { $('tokenCard').classList.remove('hidden'); $('tokenSavedBar').classList.add('hidden'); $('tokenInput').focus(); };
$('camBtn').onclick = () => $('camInput').click();
$('galBtn').onclick = () => $('galInput').click();
$('fileBtn').onclick = () => $('fileInput').click();
$('camInput').onchange = e => handleFiles(e.target.files, e.target, true);
$('galInput').onchange = e => handleFiles(e.target.files, e.target, true);
$('fileInput').onchange = e => handleFiles(e.target.files, e.target, false);
$('refreshOutboxBtn').onclick = () => loadOutbox();
const fmtSize = b => b >= 1048576 ? (b / 1048576).toFixed(2) + ' MB' : Math.max(1, Math.round(b / 1024)) + ' KB';
async function compressImage(file, allowCompress) {
  const mime = file.type || 'application/octet-stream';
  if (!allowCompress || !$('compressToggle').checked || !mime.startsWith('image/') || mime === 'image/gif') return { blob: file, mime, filename: file.name || 'file.bin' };
  try {
    const bmp = await createImageBitmap(file);
    const scale = Math.min(1, 2048 / Math.max(bmp.width, bmp.height));
    const canvas = document.createElement('canvas');
    canvas.width = Math.max(1, Math.round(bmp.width * scale));
    canvas.height = Math.max(1, Math.round(bmp.height * scale));
    canvas.getContext('2d').drawImage(bmp, 0, 0, canvas.width, canvas.height);
    bmp.close();
    const blob = await new Promise(res => canvas.toBlob(res, 'image/jpeg', 0.82));
    if (blob && blob.size < file.size) return { blob, mime: 'image/jpeg', filename: (file.name || 'photo').replace(/\\.[^.]+$/, '') + '.jpg' };
  } catch (_) {}
  return { blob: file, mime, filename: file.name || 'photo.jpg' };
}
async function handleFiles(fileList, inputEl, allowCompress) {
  const files = Array.from(fileList || []);
  if (inputEl) inputEl.value = '';
  if (!files.length) return;
  const token = getToken();
  if (!token) { $('tokenCard').classList.remove('hidden'); $('tokenInput').focus(); return alert('请先填写并保存访问令牌'); }
  localStorage.setItem(TOKEN_KEY, token); syncTokenUI();
  for (const file of files) await uploadOne(file, token, allowCompress);
}
async function uploadOne(file, token, allowCompress) {
  const row = document.createElement('div');
  row.className = 'item';
  const isImg = (file.type || '').startsWith('image/');
  row.innerHTML = (isImg ? '<img class="thumb" src="' + URL.createObjectURL(file) + '">' : '<div class="thumb">&#128196;</div>') + '<div class="meta"><div class="name"></div><div class="info"></div></div><div class="st ing">处理中...</div>';
  row.querySelector('.name').textContent = file.name || 'file';
  const infoEl = row.querySelector('.info'), stEl = row.querySelector('.st');
  $('uploadList').prepend(row);
  const t0 = performance.now();
  try {
    const { blob, mime, filename } = await compressImage(file, allowCompress);
    infoEl.textContent = blob.size < file.size ? fmtSize(file.size) + ' → ' + fmtSize(blob.size) : fmtSize(blob.size);
    stEl.textContent = '上传中...'; $('statusPill').textContent = '传输中...';
    const res = await fetch('/upload', { method: 'POST', headers: { 'Authorization': 'Bearer ' + token, 'Content-Type': mime, 'X-Filename': encodeURIComponent(filename) }, body: blob });
    if (res.status === 401) throw new Error('令牌错误 (401)');
    if (!res.ok) throw new Error('上传失败 (' + res.status + ')');
    stEl.className = 'st ok'; stEl.textContent = '已秒传 ' + ((performance.now() - t0) / 1000).toFixed(1) + 's';
    $('statusPill').textContent = '已送达';
  } catch (err) {
    stEl.className = 'st err'; stEl.textContent = err.message || '失败'; $('statusPill').textContent = '出错';
  }
}
async function loadOutbox() {
  const token = getToken(); if (!token) return;
  try {
    const res = await fetch('/outbox/list', { headers: { 'Authorization': 'Bearer ' + token } });
    if (!res.ok) return;
    const items = await res.json();
    const box = $('outboxList');
    if (!items.length) { box.innerHTML = '<div class="empty">暂无电脑发来的文件（在电脑托盘右键「发送到手机」即可在此接收）</div>'; return; }
    box.innerHTML = '';
    for (const it of items) {
      const row = document.createElement('div');
      row.className = 'item';
      const icon = it.isImage ? '&#128444;' : (it.isText ? '&#128203;' : '&#128196;');
      row.innerHTML = '<div class="thumb">' + icon + '</div><div class="meta"><div class="name"></div><div class="info"></div></div><div class="out-actions"></div>';
      row.querySelector('.name').textContent = it.isText ? '电脑剪贴板文本' : it.name;
      row.querySelector('.info').textContent = it.isText && it.textPreview ? it.textPreview.replace(/\\s+/g, ' ').slice(0, 48) : fmtSize(it.size);
      const act = row.querySelector('.out-actions');
      if (it.isText && it.textPreview !== null) {
        const b = document.createElement('button'); b.className = 'btn-sm ok'; b.textContent = '复制';
        b.onclick = async () => { try { await navigator.clipboard.writeText(it.textPreview); b.textContent = '已复制'; } catch (_) { prompt('长按复制：', it.textPreview); } };
        act.appendChild(b);
      } else {
        const b = document.createElement('button'); b.className = 'btn-sm pri'; b.textContent = '下载';
        b.onclick = async () => {
          b.textContent = '下载中...';
          try {
            const r = await fetch('/outbox/file/' + encodeURIComponent(it.key), { headers: { 'Authorization': 'Bearer ' + token } });
            if (!r.ok) throw new Error();
            const a = document.createElement('a'); a.href = URL.createObjectURL(await r.blob()); a.download = it.name; document.body.appendChild(a); a.click(); a.remove(); b.textContent = '已保存';
          } catch (_) { b.textContent = '重试'; }
        };
        act.appendChild(b);
      }
      const d = document.createElement('button'); d.className = 'btn-sm'; d.textContent = '清除';
      d.onclick = async () => { await fetch('/outbox/ack/' + encodeURIComponent(it.key), { method: 'POST', headers: { 'Authorization': 'Bearer ' + token } }); loadOutbox(); };
      act.appendChild(d);
      box.appendChild(row);
    }
  } catch (_) {}
}
loadOutbox();
setInterval(loadOutbox, 4000);
</script>
</body>
</html>`;

async function storeToBucket(request: Request, bucket: R2Bucket, prefix: string, statusMeta: string): Promise<Response> {
  const mime = request.headers.get("Content-Type")?.split(";")[0].trim().toLowerCase() || "application/octet-stream";
  if (!request.body || request.headers.get("Content-Length") === "0") {
    return new Response("Missing body", { status: 400 });
  }
  const rawFilename = request.headers.get("X-Filename") ?? "";
  const shortKey = makeKey(rawFilename, mime);
  const r2Key = prefix + shortKey;
  const length = Number(request.headers.get("Content-Length"));
  let body: ReadableStream | ArrayBuffer;
  let transfer: Promise<void> = Promise.resolve();
  let textPreview: string | undefined;

  if (mime === "text/plain" && Number.isSafeInteger(length) && length > 0 && length <= 8192) {
    const buf = await request.arrayBuffer();
    body = buf;
    textPreview = new TextDecoder().decode(buf).slice(0, 1000);
  } else if (Number.isSafeInteger(length) && length > 0) {
    const stream = new FixedLengthStream(length);
    body = stream.readable;
    transfer = request.body.pipeTo(stream.writable);
  } else {
    body = await request.arrayBuffer();
    if (!body.byteLength) return new Response("Missing body", { status: 400 });
  }

  const customMetadata: Record<string, string> = { status: statusMeta };
  if (textPreview !== undefined) customMetadata.textPreview = textPreview;

  await Promise.all([
    bucket.put(r2Key, body, {
      httpMetadata: { contentType: mime },
      customMetadata,
    }),
    transfer,
  ]);
  return Response.json({ key: shortKey, name: displayNameFromKey(shortKey) }, { status: 201 });
}

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    const { pathname } = new URL(request.url);
    if (request.method === "GET" && (pathname === "/" || pathname === "/index.html")) {
      return new Response(uploadPageHtml, {
        headers: { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store" },
      });
    }
    if (request.method === "GET" && pathname === "/health") {
      return new Response("ok", { headers: { "Cache-Control": "no-store" } });
    }

    if (!env.API_TOKEN || request.headers.get("Authorization") !== `Bearer ${env.API_TOKEN}`) {
      return new Response("Unauthorized", { status: 401 });
    }

    const bucket = env.MEDIA_BUCKET;

    if (request.method === "POST" && pathname === "/upload") {
      return storeToBucket(request, bucket, "", "pending");
    }

    if (request.method === "POST" && pathname === "/outbox/upload") {
      return storeToBucket(request, bucket, "outbox/", "outbox");
    }

    if (request.method === "GET" && pathname === "/pending") {
      const keys: string[] = [];
      let cursor: string | undefined;
      do {
        const page = await bucket.list({ cursor, include: ["customMetadata"] } as R2ListOptions);
        for (const object of page.objects) {
          if (!object.key.startsWith("outbox/") && object.customMetadata?.status === "pending") {
            keys.push(object.key);
          }
        }
        cursor = page.truncated ? page.cursor : undefined;
      } while (cursor);
      return Response.json(keys, { headers: { "Cache-Control": "no-store" } });
    }

    if (request.method === "GET" && pathname === "/outbox/list") {
      const items: unknown[] = [];
      let cursor: string | undefined;
      do {
        const page = await bucket.list({ prefix: "outbox/", cursor, include: ["customMetadata", "httpMetadata"] } as R2ListOptions);
        for (const object of page.objects) {
          const shortKey = object.key.slice("outbox/".length);
          const mime = object.httpMetadata?.contentType ?? "application/octet-stream";
          items.push({
            key: shortKey,
            name: displayNameFromKey(shortKey),
            size: object.size,
            mime,
            isImage: mime.startsWith("image/"),
            isText: mime === "text/plain",
            textPreview: object.customMetadata?.textPreview ?? null,
            mtime: Math.floor(object.uploaded.getTime() / 1000),
          });
        }
        cursor = page.truncated ? page.cursor : undefined;
      } while (cursor);
      items.reverse();
      return Response.json(items, { headers: { "Cache-Control": "no-store" } });
    }

    const outboxMatch = /^\/outbox\/(file|ack)\/([^/]+)$/.exec(pathname);
    if (outboxMatch) {
      let key: string;
      try {
        key = decodeURIComponent(outboxMatch[2]);
      } catch {
        return new Response("Invalid key", { status: 400 });
      }
      if (!isSafeKey(key)) return new Response("Invalid key", { status: 400 });
      const r2Key = "outbox/" + key;
      if (outboxMatch[1] === "file" && request.method === "GET") {
        const object = await bucket.get(r2Key);
        if (!object) return new Response("Not found", { status: 404 });
        const headers = new Headers({
          "Cache-Control": "no-store",
          "Content-Length": String(object.size),
          "Content-Disposition": `attachment; filename*=UTF-8''${encodeURIComponent(displayNameFromKey(key))}`,
        });
        object.writeHttpMetadata(headers);
        return new Response(object.body, { headers });
      }
      if (outboxMatch[1] === "ack" && request.method === "POST") {
        await bucket.delete(r2Key);
        return new Response(null, { status: 204 });
      }
    }

    const match = /^\/(file|ack)\/([^/]+)$/.exec(pathname);
    if (match) {
      let key: string;
      try {
        key = decodeURIComponent(match[2]);
      } catch {
        return new Response("Invalid key", { status: 400 });
      }
      if (!isSafeKey(key)) return new Response("Invalid key", { status: 400 });
      if (match[1] === "file" && request.method === "GET") {
        const object = await bucket.get(key);
        if (!object) return new Response("Not found", { status: 404 });
        const headers = new Headers({
          "Cache-Control": "no-store",
          "Content-Length": String(object.size),
          "Content-Disposition": `attachment; filename*=UTF-8''${encodeURIComponent(displayNameFromKey(key))}`,
        });
        object.writeHttpMetadata(headers);
        return new Response(object.body, { headers });
      }
      if (match[1] === "ack" && request.method === "POST") {
        await bucket.delete(key);
        return new Response(null, { status: 204 });
      }
    }

    return new Response("Not found", { status: 404 });
  },
} satisfies ExportedHandler<Env>;
