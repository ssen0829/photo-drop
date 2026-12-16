# PhotoDrop 📸➡️💻

> **手机拍照，秒传电脑桌面。** 跨网络（4G/5G/Wi-Fi）、免数据线、不吃微信压缩、电脑关机也能先暂存云端，开机自动补拉。

[![Python](https://img.shields.io/badge/Python-3.9%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Cloudflare Workers](https://img.shields.io/badge/Cloudflare-Workers%20%2B%20R2-F38020?logo=cloudflare&logoColor=white)](https://workers.cloudflare.com/)
[![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20macOS%20%7C%20iOS-555555)]()
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

---

## ✨ 核心特性

- **双后端任选**：支持 **自建轻量服务器**（纯 Python 标准库零依赖，国内直连无需 VPN）和 **Cloudflare Workers + R2**（零服务器成本）。
- **毫秒级实时推送**：自建服务端支持 `/wait` 长轮询，手机上传完毕的瞬间电脑即刻开始下载，告别干等；同时自动兼容仅支持 `/pending` 的 Cloudflare Worker。
- **不怕开关 VPN / 切节点**：电脑端自动绕过本地系统代理直连自建服务器，并内置断线自动重建 Session 与失败重试机制。
- **并发下载 + 自动清理**：多张连拍支持 4 线程并发落盘，下载校验完成后自动通知云端删除（`/ack`），不长期占用存储空间。
- **离线暂存不丢图**：电脑关机或休眠时，手机照常上传到云端；下次开机联网自动把积压照片全部补拉到桌面 `PhotoDrop` 文件夹。
- **自动写入剪贴板，直接 `Ctrl+V` 粘贴**：每收到一张照片，Windows / macOS 原生自动将**图片本体与文件**写入剪贴板（无需额外依赖），微信、QQ、Word、PPT、浏览器、资源管理器里直接按 `Ctrl+V` / `Cmd+V` 就能粘出图片。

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

## 🚀 快速开始

### 1. 部署服务端（二选一）

#### 方案 A：自建服务器（Windows / Linux 通用，推荐）

服务端代码在 [`server/server.py`](server/server.py)，仅使用 Python 3 标准库，无需 `pip install`。

```bash
cd server
cp .env.example .env
# 编辑 .env，将 PHOTO_API_TOKEN 改为一段随机长令牌
python3 server.py
```

- 在云服务器安全组和系统防火墙放行 TCP **`8765`** 端口。
- 浏览器访问 `http://你的服务器IP:8765/health`，看到 `ok` 即部署成功。
- Windows 服务器详细配置（含防火墙放行、无登录开机自启）见 [`server/DEPLOY_WINDOWS.md`](server/DEPLOY_WINDOWS.md)。

#### 方案 B：Cloudflare Workers + R2

需要先在 Cloudflare 控制台启用 R2，并在本地安装 Node.js：

```bash
cd worker
npx --yes wrangler login
npx --yes wrangler r2 bucket create photo-drop
npx --yes wrangler deploy
npx --yes wrangler secret put API_TOKEN
```

> 如需绑定自定义域名，取消 [`worker/wrangler.toml`](worker/wrangler.toml) 底部路由注释并重新 `wrangler deploy`。

---

### 2. 配置电脑接收端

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

### 3. 配置手机发送端

#### iPhone「快捷指令」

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
| `GET` | `/health` | 健康检查，返回 `200 ok`（无需鉴权） |
| `POST` | `/upload` | 上传原始图片二进制（支持 `image/jpeg`、`image/png`、`image/heic`、`image/webp`），返回 `201 {"key": "..."}` |
| `GET` | `/wait?timeout=25` | 长轮询等待新文件，有图立即返回 key 数组（仅自建服务端支持） |
| `GET` | `/pending` | 立即返回当前待拉取的 key 数组 |
| `GET` | `/file/:key` | 流式下载指定图片 |
| `POST` | `/ack/:key` | 确认已安全落盘，服务端删除该临时图片（返回 `204`） |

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
