# PhotoDrop 📸➡️💻

> **手机 ⇄ 电脑，图片与任意文件双向秒传。** 跨网络（4G/5G/Wi-Fi）、免数据线、不吃微信压缩、电脑关机也能先暂存云端，收到后自动写入剪贴板直接 `Ctrl+V` 粘贴。

[![Python](https://img.shields.io/badge/Python-3.9%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Cloudflare Workers](https://img.shields.io/badge/Cloudflare-Workers%20%2B%20R2-F38020?logo=cloudflare&logoColor=white)](https://workers.cloudflare.com/)
[![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20macOS%20%7C%20iOS%20%7C%20Android-555555)]()
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

<p align="center">
  <img src="assets/demo-shortcuts.gif" alt="PhotoDrop iPhone 快捷指令版演示：点击快捷指令拍照，灵动岛提示秒传，Windows 11 自动进剪贴板直接 Ctrl+V 粘贴" width="100%" />
</p>

<details>
<summary>📱 点击查看：免快捷指令 · 手机网页直传版演示（iOS / Android 通用）</summary>
<p align="center">
  <img src="assets/demo-web.gif" alt="PhotoDrop 手机网页版演示：浏览器打开即拍，智能高清压缩秒传电脑剪贴板" width="100%" />
</p>
</details>

---

## ✨ 核心特性

- **手机 ⇄ 电脑双向互通（图片 + 任意文件 + 剪贴板文字）**：
  - **手机 → 电脑**：不仅支持拍照/相册多选，还支持 **PDF / Word / PPT / ZIP / 视频等任意文件**（保留原文件名、最大 100 MB），电脑收到后自动写入剪贴板（图片直接 `Ctrl+V` 贴图，文件直接 `Ctrl+V` 粘出文件）；
  - **电脑 → 手机**：右键托盘图标即可 **「发送文件/图片到手机」** 或 **「发送当前剪贴板到手机」**（自动识别电脑剪贴板里的截图、文件或一段文字/网址），在手机网页一键下载或一键复制！
- **开箱即用的手机网页端（无需快捷指令）**：自建服务端与 Cloudflare Worker 均内置高颜值手机网页（访问根路径 `/` 即可），支持 **iPhone & Android 直接拍照、相册选图、传任意文件、接收电脑发来的文件/文字**，添加到主屏幕即可当独立 App 使用；同时也完整兼容 iPhone 快捷指令一键秒拍。
- **跨网秒传 + 离线暂存不丢图**：不受局域网 / 校园网 AP 隔离限制，5G 流量或异地 Wi-Fi 都能直传；电脑关机或休眠时先暂存云端，开机联网自动补拉到桌面 `PhotoDrop` 文件夹。
- **自动写入剪贴板 + Windows 缩略图通知**：收到照片自动将**图片本体与文件**写入系统剪贴板并弹出带缩略图的系统通知，在微信、QQ、Word、PPT、Markdown 里直接按 `Ctrl+V` / `Cmd+V` 就能粘出图片。
- **双后端任选，阅后即焚**：支持 **自建轻量服务器**（纯 Python 标准库零依赖，国内免 VPN 直连 `/wait` 毫秒级推送）和 **Cloudflare Workers + R2**（绑定自定义域名即可免 VPN 零成本使用）；电脑拉取校验后自动通知云端删除（`/ack`）。
- **不怕开关 VPN / 切节点**：电脑端自动绕过本地系统代理直连自建服务器，并内置 4 线程并发下载、断线自动重建 Session 与失败重试机制。

---

## 🏗️ 工作原理

```mermaid
flowchart LR
    Phone["📱 手机（iOS 快捷指令 / Android）"] -->|"POST /upload (Bearer Token)"| Server["☁️ 中转服务端\n(自建 Python Server 或 CF Worker + R2)"]
    Server -->|"GET /wait 实时唤醒\nGET /file/:key 并发下载"| PC["💻 电脑端 sync.py"]
    PC -->|"POST /ack/:key 下载确认并清理"| Server
    PC -->|"自动落盘 + 写入剪贴板 (可直接 Ctrl+V)"| Desktop["📂 桌面/PhotoDrop"]
```

---

## ⚖️ 两种部署后端对比

| 特性 | 方案 A：自建服务器（推荐国内用户） | 方案 B：Cloudflare Workers + R2 |
| --- | --- | --- |
| **延迟与速度** | 国内直连极快（~100ms 级别），免 VPN | 国内访问通常绕道海外节点 |
| **推送方式** | `/wait` 长轮询，上传完成毫秒级触发 | 定时轮询 `/pending` |
| **依赖要求** | 仅需 Python 3.9+（**零第三方依赖**） | 需 Cloudflare 账号并启用 R2 |
| **适用场景** | 已有阿里云/腾讯云/轻量应用服务器 | 不想维护服务器、或主要在海外网络使用 |

---

## 🚀 3 步零代码极速上手（无需装 Python / Node.js）

### 第 1 步：一键部署免费服务端（二选一）

#### 方案 A：Cloudflare Workers + R2 网页一键部署（零服务器成本，免敲命令）

点击下方按钮，在网页登录你的 Cloudflare 账号（需先在控制台开启 R2 免费额度），即可自动创建 Worker 与 R2 存储桶：

[![Deploy to Cloudflare](https://deploy.workers.cloudflare.com/button)](https://deploy.workers.cloudflare.com/?url=https://github.com/ssen0829/photo-drop/tree/main/worker)

部署完成后只需做 2 下网页配置：
1. 进入刚建好的 Worker → **Settings → Variables and Secrets** → 新增一条 **Secret**：名称填 `API_TOKEN`，值填你自己随便设的一串密码；
2. （国内免 VPN 必做）在 **Settings → Domains & Routes** 绑定一个自己的自定义域名（默认 `*.workers.dev` 在国内无法直连）。

> 命令行部署（适合开发者）：进入 [`worker/`](worker) 目录依次执行 `npx wrangler login`、`npx wrangler r2 bucket create photo-drop`、`npx wrangler deploy`、`npx wrangler secret put API_TOKEN`。

#### 方案 B：自建国内服务器（阿里云 / 腾讯云，延迟最低，免 VPN）

服务端代码在 [`server/server.py`](server/server.py)，仅使用 Python 3 标准库，无需 `pip install`。

```bash
cd server
cp .env.example .env
# 编辑 .env，将 PHOTO_API_TOKEN 改为一段随机长令牌
python3 server.py
```

- 在云服务器安全组和系统防火墙放行 TCP **`8765`** 端口。
- 浏览器访问 `http://你的服务器IP:8765/` 看到上传页面即部署成功。
- Windows 服务器详细配置（含防火墙放行、无登录开机自启）见 [`server/DEPLOY_WINDOWS.md`](server/DEPLOY_WINDOWS.md)。

---

### 第 2 步：下载电脑接收端（双击即用）

#### 方式 A：Windows 一键免安装版（推荐，无需装 Python）

1. 前往 **[Releases](https://github.com/ssen0829/photo-drop/releases/latest)** 下载最新的 **`PhotoDrop.exe`**；
2. 双击运行，在弹出的设置窗口填入第 1 步得到的 **服务地址** 和 **访问令牌（`API_TOKEN`）**，点 **「测试连接」→「保存并启动」**；
3. 程序常驻右下角系统托盘，支持一键勾选 **开机静默自启**、一键打开 `PhotoDrop` 文件夹、一键重复制最新照片到剪贴板。

#### 方式 B：Python 源码运行（Windows / macOS）

要求 Python 3.9+：

```bash
pip install -r requirements.txt
cp .env.example .env
```

编辑根目录下的 `.env`：

```env
PHOTO_BASE_URL=http://你的服务器IP:8765
PHOTO_API_TOKEN=你的随机长令牌
```

启动接收端：

```bash
python sync.py
```

#### 开机静默自启

- **Windows**：按 `Win + R` 输入 `shell:startup`，将 [`start_silent.vbs`](start_silent.vbs) 的快捷方式放进打开的目录即可（日志保存在同目录 `sync.log`）。
- **macOS**：创建 `~/Library/LaunchAgents/com.photo-drop.sync.plist` 指向 `python3` 和 `sync.py` 绝对路径，然后执行 `launchctl bootstrap "gui/$(id -u)" ~/Library/LaunchAgents/com.photo-drop.sync.plist`。

---

### 第 3 步：手机端拍照秒传（两种方式任选）

#### 方式一：手机浏览器直传（推荐，iPhone / Android 通用，零配置）

直接在手机浏览器打开你的服务地址（例如 `http://你的服务器IP:8765/` 或 `https://你的域名/`）：

1. 首次输入你在服务端设置的 `API_TOKEN` 并点击保存（自动保存在本地浏览器，以后免输）；
2. 点击 **「直接拍照」** 或 **「相册选图（支持多选）」** 即可秒传，默认开启「智能高清压缩」（可随时切换原图）；
3. 建议点浏览器菜单 **「分享 → 添加到主屏幕」**，桌面上会生成一个独立图标，打开就像原生 App。

> 💡 **提示**：如果手机开着 VPN，建议给自建国内服务器 IP 加一条 `DIRECT` 直连分流规则，避免流量绕海外变慢；若使用 Cloudflare Workers，请务必绑定自定义域名（`*.workers.dev` 在国内无法直连）。

#### 方式二：iPhone「快捷指令」（进阶，支持锁屏小组件 / 操作按钮一键秒拍）

新建快捷指令，依次添加 3 个动作（可添加到主屏幕或锁定屏幕小组件）：

1. **拍照**（或 **选择照片**）
2. **转换图像**：格式选 **JPEG**（建议质量设为 `75%~80%`，体积小、传输极快）
3. **获取 URL 内容**：
   - URL：`http://你的服务器IP:8765/upload`（或 Cloudflare Worker 地址 `https://你的域名/upload`）
   - 方法：`POST`
   - 请求头：
     - `Authorization`: `Bearer 你的随机长令牌`
     - `Content-Type`: `image/jpeg`
   - 请求体：**文件** → 选择上一步的「转换后的图像」

#### 命令行测试上传

```bash
curl -f -X POST "http://你的服务器IP:8765/upload" \
  -H "Authorization: Bearer 你的随机长令牌" \
  -H "Content-Type: image/jpeg" \
  --data-binary "@photo.jpg"
```

---

## 📡 API 接口一览

除 `/health` 外，所有接口均需携带请求头 `Authorization: Bearer <API_TOKEN>`。

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/` | 内置手机网页端（PWA，支持拍照/多选/传任意文件/接收电脑发来的文件与文字） |
| `GET` | `/health` | 健康检查，返回 `200 ok`（无需鉴权） |
| `POST` | `/upload` | 手机 → 电脑上传图片或任意文件（可选 `X-Filename` 请求头保留原文件名），返回 `201 {"key", "name"}` |
| `GET` | `/wait?timeout=25` | 长轮询等待新文件，有文件立即返回 key 数组（仅自建服务端支持） |
| `GET` | `/pending` | 立即返回当前待拉取的 key 数组 |
| `GET` | `/file/:key` | 流式下载指定文件 |
| `POST` | `/ack/:key` | 确认已安全落盘，服务端删除该临时文件（返回 `204`） |
| `POST` | `/outbox/upload` | 电脑 → 手机上传文件、截图或 `text/plain` 剪贴板文字 |
| `GET` | `/outbox/list` | 手机网页端拉取电脑发来的文件与文本列表 |
| `GET` | `/outbox/file/:key` | 手机网页端下载电脑发来的文件 |
| `POST` | `/outbox/ack/:key` | 手机端清理已接收的云端文件 |

---

## 📁 目录结构

```text
photo-drop/
├── sync.py                    # 电脑端接收程序（并发下载 / 长轮询 / 断线重连 / 自动绕代理）
├── start_silent.vbs           # Windows 后台静默启动脚本
├── requirements.txt           # 电脑端 Python 依赖
├── .env.example               # 电脑端配置模板
├── server/                    # 自建服务端（纯 Python 标准库，零依赖）
│   ├── server.py              # HTTP 服务端（支持 /wait 长轮询实时推送）
│   ├── start_server.bat       # Windows 前台启动脚本
│   ├── start_server_silent.vbs# Windows 后台静默启动脚本
│   ├── .env.example           # 服务端配置模板
│   └── DEPLOY_WINDOWS.md      # 阿里云 / Windows 服务器详细部署指南
└── worker/                    # Cloudflare Workers + R2 服务端（可选替代方案）
    ├── src/index.ts
    └── wrangler.toml
```

---

## 📄 License

[MIT](LICENSE)
