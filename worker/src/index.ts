interface Env {
  API_TOKEN: string;
  MEDIA_BUCKET: R2Bucket;
}

const extensions: ReadonlyMap<string, string> = new Map([
  ["image/jpeg", "jpg"],
  ["image/jpg", "jpg"],
  ["image/png", "png"],
  ["image/heic", "heic"],
  ["image/webp", "webp"],
]);

const uploadPageHtml = `<!DOCTYPE html>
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
      <button class="big-btn cam" id="camBtn" type="button"><span class="ico">&#128247;</span><span>直接拍照</span><small>拍完立刻秒传</small></button>
      <button class="big-btn gal" id="galBtn" type="button"><span class="ico">&#128444;</span><span>相册选图</span><small>支持一次多选</small></button>
    </div>
    <input id="camInput" class="hidden" type="file" accept="image/*" capture="environment">
    <input id="galInput" class="hidden" type="file" accept="image/*" multiple>
    <div class="toggle">
      <div><div>智能高清压缩（推荐）</div><small>长边限制 2048px · 体积小 4 倍，弱网也能秒传</small></div>
      <label class="switch"><input id="compressToggle" type="checkbox" checked><span class="slider"></span></label>
    </div>
  </div>
  <div class="list" id="uploadList"></div>
  <div class="tip">提示：点浏览器「分享 → 添加到主屏幕」即可像 App 一样一键打开。<br>电脑端收到后自动写入剪贴板，直接按 Ctrl+V 粘贴。</div>
</div>
<script>
const $ = id => document.getElementById(id);
const TOKEN_KEY = 'photodrop_api_token', COMP_KEY = 'photodrop_compress';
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
$('editTokenBtn').onclick = () => { $('tokenCard').classList.remove('hidden'); $('tokenSavedBar').classList.add('hidden'); $('tokenInput').focus(); };
$('camBtn').onclick = () => $('camInput').click();
$('galBtn').onclick = () => $('galInput').click();
$('camInput').onchange = e => handleFiles(e.target.files, e.target);
$('galInput').onchange = e => handleFiles(e.target.files, e.target);
function fmtSize(b) { return b >= 1048576 ? (b / 1048576).toFixed(2) + ' MB' : Math.round(b / 1024) + ' KB'; }
async function compressImage(file) {
  if (!$('compressToggle').checked || !file.type.startsWith('image/') || file.type === 'image/gif') return { blob: file, mime: file.type || 'image/jpeg' };
  try {
    const bmp = await createImageBitmap(file);
    const scale = Math.min(1, 2048 / Math.max(bmp.width, bmp.height));
    const canvas = document.createElement('canvas');
    canvas.width = Math.max(1, Math.round(bmp.width * scale));
    canvas.height = Math.max(1, Math.round(bmp.height * scale));
    canvas.getContext('2d').drawImage(bmp, 0, 0, canvas.width, canvas.height);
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
  if (!token) { $('tokenCard').classList.remove('hidden'); $('tokenInput').focus(); return alert('请先填写并保存访问令牌'); }
  localStorage.setItem(TOKEN_KEY, token); syncTokenUI();
  for (const file of files) await uploadOne(file, token);
}
async function uploadOne(file, token) {
  const row = document.createElement('div');
  row.className = 'item';
  row.innerHTML = '<img class="thumb" src="' + URL.createObjectURL(file) + '"><div class="meta"><div class="name"></div><div class="info"></div></div><div class="st ing">处理中...</div>';
  row.querySelector('.name').textContent = file.name || 'photo.jpg';
  const infoEl = row.querySelector('.info'), stEl = row.querySelector('.st');
  $('uploadList').prepend(row);
  const t0 = performance.now();
  try {
    const { blob, mime } = await compressImage(file);
    infoEl.textContent = blob.size < file.size ? fmtSize(file.size) + ' → ' + fmtSize(blob.size) : fmtSize(blob.size);
    stEl.textContent = '上传中...'; $('statusPill').textContent = '传输中...';
    const res = await fetch('/upload', { method: 'POST', headers: { 'Authorization': 'Bearer ' + token, 'Content-Type': mime }, body: blob });
    if (res.status === 401) throw new Error('令牌错误 (401)');
    if (!res.ok) throw new Error('上传失败 (' + res.status + ')');
    stEl.className = 'st ok'; stEl.textContent = '已秒传 ' + ((performance.now() - t0) / 1000).toFixed(1) + 's';
    $('statusPill').textContent = '已送达';
  } catch (err) {
    stEl.className = 'st err'; stEl.textContent = err.message || '失败'; $('statusPill').textContent = '出错';
  }
}
</script>
</body>
</html>`;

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
      const type = request.headers.get("Content-Type")?.split(";")[0].trim().toLowerCase() ?? "";
      const extension = extensions.get(type);
      if (!extension) return new Response("Unsupported image type", { status: 415 });
      if (!request.body || request.headers.get("Content-Length") === "0") {
        return new Response("Missing image body", { status: 400 });
      }

      const timestamp = new Date().toISOString().slice(0, 19).replace(/[-:]/g, "").replace("T", "_");
      const key = `${timestamp}_${crypto.randomUUID()}.${extension}`;
      // R2 requires a known-length stream. Some clients send chunked bodies.
      const length = Number(request.headers.get("Content-Length"));
      let body: ReadableStream | ArrayBuffer;
      let transfer: Promise<void> = Promise.resolve();
      if (Number.isSafeInteger(length) && length > 0) {
        const stream = new FixedLengthStream(length);
        body = stream.readable;
        transfer = request.body.pipeTo(stream.writable);
      } else {
        body = await request.arrayBuffer();
        if (!body.byteLength) return new Response("Missing image body", { status: 400 });
      }
      await Promise.all([
        bucket.put(key, body, {
          httpMetadata: { contentType: type },
          customMetadata: { status: "pending" },
        }),
        transfer,
      ]);
      return Response.json({ key }, { status: 201 });
    }

    if (request.method === "GET" && pathname === "/pending") {
      const keys: string[] = [];
      let cursor: string | undefined;
      do {
        const page = await bucket.list({ cursor, include: ["customMetadata"] } as R2ListOptions);
        for (const object of page.objects) {
          if (object.customMetadata?.status === "pending") keys.push(object.key);
        }
        cursor = page.truncated ? page.cursor : undefined;
      } while (cursor);
      return Response.json(keys, { headers: { "Cache-Control": "no-store" } });
    }

    const match = /^\/(file|ack)\/([^/]+)$/.exec(pathname);
    if (match) {
      let key: string;
      try {
        key = decodeURIComponent(match[2]);
      } catch {
        return new Response("Invalid key", { status: 400 });
      }
      if (match[1] === "file" && request.method === "GET") {
        const object = await bucket.get(key);
        if (!object) return new Response("Not found", { status: 404 });
        const headers = new Headers({ "Cache-Control": "no-store", "Content-Length": String(object.size) });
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
