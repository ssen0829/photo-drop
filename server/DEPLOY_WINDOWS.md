# 阿里云 Windows 服务器部署指南

## 1. 上传服务端文件夹
把本机 `D:\photo-drop\server` 整个文件夹复制到阿里云 Windows 服务器（例如 `C:\photo-drop-server` 或 `D:\photo-drop-server`）。

> 服务端仅使用 Python 3 标准库，**无需 `pip install` 任何依赖**（确保服务器已安装 Python 3.9+ 并加入 PATH）。

## 2. 放行端口（两个地方都要放行）
1. **阿里云控制台 -> 安全组 -> 配置规则 -> 入方向 -> 手动添加**：
   - 协议类型：`自定义 TCP`
   - 端口范围：`8765/8765`
   - 授权对象：`0.0.0.0/0`
2. **Windows 服务器内放行防火墙**（以管理员身份打开 PowerShell 执行）：
   ```powershell
   New-NetFirewallRule -DisplayName "PhotoDrop 8765" -Direction Inbound -Protocol TCP -LocalPort 8765 -Action Allow
   ```

## 3. 配置令牌并启动测试
1. 把 `server/.env.example` 复制为 `server/.env`，修改 `PHOTO_API_TOKEN` 为你自己设置的随机长令牌。
2. 在服务器上双击 `start_server.bat`，看到类似输出即启动成功：
   ```text
   PhotoDrop server listening on http://0.0.0.0:8765
   ```
2. 在**自己电脑或手机浏览器**打开：
   ```text
   http://你的阿里云公网IP:8765/health
   ```
   页面显示 `ok` 说明外网已完全连通！

## 4. 后台静默运行 & 开机自启
测试正常后，关掉 `start_server.bat` 黑框：
- **静默启动**：双击 `start_server_silent.vbs`（日志会自动写入同目录的 `server.log`）。
- **开机自启**：按 `Win + R` 输入 `shell:startup`，把 `start_server_silent.vbs` 的快捷方式拖进去即可。
  （如果想在无人登录时也能开机自启，可用 Windows 任务计划程序创建一个“不管用户是否登录都要运行”的启动任务，程序填 `pythonw.exe`，参数填 `server.py` 的完整路径。）

## 5. 修改手机和实验室电脑配置
- **iPhone 快捷指令**：只改 URL 一项：
  `http://你的阿里云公网IP:8765/upload`
  （方法 `POST`、请求头 `Authorization: Bearer 你的令牌` 和 `Content-Type: image/jpeg` 保持不变）
- **实验室电脑**：把项目根目录的 `.env.example` 复制为 `.env`，填入 `PHOTO_BASE_URL=http://你的阿里云公网IP:8765` 和相同的 `PHOTO_API_TOKEN`，然后重启 `sync.py`。
