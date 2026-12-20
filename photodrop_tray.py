import ctypes
import io
import logging
import os
import subprocess
import sys
import threading
import time
import tkinter as tk
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from logging.handlers import RotatingFileHandler
from pathlib import Path
from tkinter import filedialog, messagebox

import pystray
import requests
from PIL import Image, ImageDraw, ImageGrab

import sync as core

APP_NAME = "PhotoDrop"
RUN_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"


def app_base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def config_file_path() -> Path:
    base = app_base_dir()
    candidate = base / ".env"
    try:
        base.mkdir(parents=True, exist_ok=True)
        test_path = base / ".write_test"
        test_path.write_text("ok", encoding="utf-8")
        test_path.unlink(missing_ok=True)
        return candidate
    except OSError:
        fallback = Path(os.environ.get("APPDATA", str(Path.home()))) / APP_NAME
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback / ".env"


CONFIG_PATH = config_file_path()
LOG_PATH = CONFIG_PATH.parent / "sync.log"


def configure_logging() -> None:
    for h in list(core.logger.handlers):
        core.logger.removeHandler(h)
    formatter = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
    fh = RotatingFileHandler(LOG_PATH, maxBytes=2 * 1024 * 1024, backupCount=2, encoding="utf-8")
    fh.setFormatter(formatter)
    core.logger.addHandler(fh)


def read_config() -> dict[str, str]:
    data: dict[str, str] = {}
    if CONFIG_PATH.is_file():
        for raw in CONFIG_PATH.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            data[k.strip()] = v.strip().strip('"').strip("'")
    return {
        "PHOTO_BASE_URL": data.get("PHOTO_BASE_URL", os.environ.get("PHOTO_BASE_URL", "")),
        "PHOTO_API_TOKEN": data.get("PHOTO_API_TOKEN", os.environ.get("PHOTO_API_TOKEN", "")),
        "PHOTO_BYPASS_PROXY": data.get("PHOTO_BYPASS_PROXY", os.environ.get("PHOTO_BYPASS_PROXY", "1")),
        "PHOTO_NOTIFY": data.get("PHOTO_NOTIFY", os.environ.get("PHOTO_NOTIFY", "1")),
    }


def write_config(cfg: dict[str, str]) -> None:
    lines = [
        f"PHOTO_BASE_URL={cfg['PHOTO_BASE_URL'].strip().rstrip('/')}",
        f"PHOTO_API_TOKEN={cfg['PHOTO_API_TOKEN'].strip()}",
        f"PHOTO_BYPASS_PROXY={'1' if cfg.get('PHOTO_BYPASS_PROXY') == '1' else '0'}",
        f"PHOTO_NOTIFY={'1' if cfg.get('PHOTO_NOTIFY') == '1' else '0'}",
        "",
    ]
    CONFIG_PATH.write_text("\n".join(lines), encoding="utf-8")
    for k, v in cfg.items():
        os.environ[k] = v


def get_autostart_enabled() -> bool:
    if sys.platform != "win32":
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_REG_PATH, 0, winreg.KEY_READ) as key:
            winreg.QueryValueEx(key, APP_NAME)
            return True
    except OSError:
        return False


def set_autostart_enabled(enabled: bool) -> None:
    if sys.platform != "win32":
        return
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_REG_PATH, 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            if getattr(sys, "frozen", False):
                cmd = f'"{Path(sys.executable).resolve()}"'
            else:
                pyw = Path(sys.executable).with_name("pythonw.exe")
                exe = pyw if pyw.exists() else Path(sys.executable)
                cmd = f'"{exe}" "{Path(__file__).resolve()}"'
            winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, cmd)
        else:
            try:
                winreg.DeleteValue(key, APP_NAME)
            except FileNotFoundError:
                pass


def make_tray_icon(status: str = "online") -> Image.Image:
    size = 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    bg = (37, 99, 235, 255) if status == "online" else ((245, 158, 11, 255) if status == "reconnecting" else (100, 116, 139, 255))
    d.rounded_rectangle([4, 4, size - 4, size - 4], radius=16, fill=bg)
    # Crisp geometric "P"
    d.rectangle([19, 15, 27, 49], fill=(255, 255, 255, 255))
    d.rounded_rectangle([24, 15, 45, 36], radius=10, fill=(255, 255, 255, 255))
    d.rounded_rectangle([27, 21, 38, 30], radius=4, fill=bg)
    # Status dot at bottom-right
    dot_col = (34, 197, 94, 255) if status == "online" else (251, 191, 36, 255)
    d.ellipse([42, 42, 60, 60], fill=(15, 23, 42, 255))
    d.ellipse([45, 45, 57, 57], fill=dot_col)
    return img


class SyncWorker:
    def __init__(self, on_status_change):
        self.on_status_change = on_status_change
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self.received_count = 0
        self.last_photo: Path | None = None
        self.state_text = "未配置"

    def start(self, cfg: dict[str, str]) -> None:
        self.stop()
        url = cfg.get("PHOTO_BASE_URL", "").strip().rstrip("/")
        token = cfg.get("PHOTO_API_TOKEN", "").strip()
        if not (url.startswith("http://") or url.startswith("https://")) or not token:
            self.state_text = "未配置（请先打开设置）"
            self.on_status_change("idle", self.state_text)
            return
        os.environ["PHOTO_NOTIFY"] = cfg.get("PHOTO_NOTIFY", "1")
        bypass_proxy = cfg.get("PHOTO_BYPASS_PROXY", "1") == "1"
        self._stop_event = threading.Event()
        self._thread = threading.Thread(
            target=self._run_loop,
            args=(url, token, bypass_proxy, self._stop_event),
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.5)
        self._thread = None

    def _run_loop(self, url: str, token: str, bypass_proxy: bool, stop_event: threading.Event) -> None:
        desktop = core.desktop_directory()
        core.logger.info("Tray sync started: url=%s, bypass_proxy=%s, save_dir=%s", url, bypass_proxy, desktop)
        use_long_poll = True
        poll_session = core.create_session(token, bypass_proxy)
        backoff = 1.0
        self.state_text = "连接中..."
        self.on_status_change("reconnecting", self.state_text)

        with ThreadPoolExecutor(max_workers=core.MAX_WORKERS) as executor:
            try:
                while not stop_event.is_set():
                    try:
                        if use_long_poll:
                            endpoint = f"{url}/wait?timeout={core.WAIT_TIMEOUT_SECONDS}"
                            timeout = (10, core.WAIT_TIMEOUT_SECONDS + 15)
                        else:
                            endpoint = f"{url}/pending"
                            timeout = (10, 20)

                        with poll_session.get(endpoint, timeout=timeout) as response:
                            if use_long_poll and response.status_code == 404:
                                use_long_poll = False
                                continue
                            response.raise_for_status()
                            keys = response.json()

                        if not isinstance(keys, list):
                            raise ValueError("Expected a JSON array")

                        backoff = 1.0
                        self.state_text = f"在线 · 已接收 {self.received_count} 张"
                        self.on_status_change("online", self.state_text)

                        if keys:
                            futures = [
                                executor.submit(core.download_and_ack, url, token, bypass_proxy, key, desktop)
                                for key in keys
                            ]
                            for key, future in zip(keys, futures):
                                try:
                                    saved_path = future.result()
                                    if isinstance(saved_path, Path) and saved_path.is_file():
                                        self.received_count += 1
                                        self.last_photo = saved_path
                                except Exception as exc:
                                    core.logger.error("Worker error: %s", exc)
                            self.state_text = f"在线 · 已接收 {self.received_count} 张"
                            self.on_status_change("online", self.state_text)
                        elif not use_long_poll:
                            stop_event.wait(2.0)
                    except (requests.RequestException, ValueError) as error:
                        if stop_event.is_set():
                            break
                        core.logger.warning("Poll error (%s), retry in %.1fs", error, backoff)
                        self.state_text = f"重连中 ({backoff:.0f}s)..."
                        self.on_status_change("reconnecting", self.state_text)
                        try:
                            poll_session.close()
                        except Exception:
                            pass
                        poll_session = core.create_session(token, bypass_proxy)
                        stop_event.wait(backoff)
                        backoff = min(backoff * 2, 10.0)
            finally:
                try:
                    poll_session.close()
                except Exception:
                    pass


def open_settings_dialog(on_saved) -> None:
    cfg = read_config()
    root = tk.Tk()
    root.title("PhotoDrop 设置")
    root.resizable(False, False)
    root.attributes("-topmost", True)

    pad = {"padx": 14, "pady": 6}
    frm = tk.Frame(root, padx=10, pady=10)
    frm.pack(fill="both", expand=True)

    tk.Label(frm, text="PhotoDrop 电脑接收端配置", font=("Microsoft YaHei UI", 12, "bold")).grid(row=0, column=0, columnspan=2, sticky="w", padx=14, pady=(4, 10))

    tk.Label(frm, text="服务地址 (URL):").grid(row=1, column=0, sticky="w", **pad)
    url_var = tk.StringVar(value=cfg["PHOTO_BASE_URL"])
    tk.Entry(frm, textvariable=url_var, width=38).grid(row=1, column=1, sticky="ew", **pad)

    tk.Label(frm, text="访问令牌 (Token):").grid(row=2, column=0, sticky="w", **pad)
    token_var = tk.StringVar(value=cfg["PHOTO_API_TOKEN"])
    tk.Entry(frm, textvariable=token_var, width=38, show="*").grid(row=2, column=1, sticky="ew", **pad)

    bypass_var = tk.BooleanVar(value=cfg["PHOTO_BYPASS_PROXY"] != "0")
    tk.Checkbutton(frm, text="绕过本地 VPN 代理（自建国内服务器强烈建议开启）", variable=bypass_var).grid(row=3, column=0, columnspan=2, sticky="w", padx=12, pady=4)

    notify_var = tk.BooleanVar(value=cfg["PHOTO_NOTIFY"] != "0")
    tk.Checkbutton(frm, text="收到照片时弹出 Windows 系统通知", variable=notify_var).grid(row=4, column=0, columnspan=2, sticky="w", padx=12, pady=4)

    autostart_var = tk.BooleanVar(value=get_autostart_enabled())
    tk.Checkbutton(frm, text="开机自动静默启动 PhotoDrop", variable=autostart_var).grid(row=5, column=0, columnspan=2, sticky="w", padx=12, pady=4)

    status_var = tk.StringVar(value=f"保存目录：{core.desktop_directory()}")
    tk.Label(frm, textvariable=status_var, fg="#475569", font=("Microsoft YaHei UI", 9)).grid(row=6, column=0, columnspan=2, sticky="w", padx=14, pady=(6, 10))

    def test_conn():
        url = url_var.get().strip().rstrip("/")
        token = token_var.get().strip()
        if not (url.startswith("http://") or url.startswith("https://")):
            messagebox.showwarning("地址无效", "服务地址必须以 http:// 或 https:// 开头", parent=root)
            return
        try:
            s = core.create_session(token, bypass_var.get())
            t0 = time.time()
            r = s.get(f"{url}/pending", timeout=(6, 10))
            ms = int((time.time() - t0) * 1000)
            s.close()
            if r.status_code == 200:
                messagebox.showinfo("连接成功", f"已成功连通服务端并验证令牌！\n响应延迟：{ms} ms", parent=root)
            elif r.status_code == 401:
                messagebox.showerror("令牌错误", "服务器已连通，但访问令牌不正确 (401)。", parent=root)
            else:
                messagebox.showerror("连接异常", f"服务器返回状态码：{r.status_code}", parent=root)
        except Exception as exc:
            messagebox.showerror("连接失败", f"无法连接到服务端：\n{exc}", parent=root)

    def save_and_close():
        url = url_var.get().strip().rstrip("/")
        token = token_var.get().strip()
        if not (url.startswith("http://") or url.startswith("https://")) or not token:
            messagebox.showwarning("配置不完整", "请填写有效的服务地址和访问令牌。", parent=root)
            return
        new_cfg = {
            "PHOTO_BASE_URL": url,
            "PHOTO_API_TOKEN": token,
            "PHOTO_BYPASS_PROXY": "1" if bypass_var.get() else "0",
            "PHOTO_NOTIFY": "1" if notify_var.get() else "0",
        }
        write_config(new_cfg)
        try:
            set_autostart_enabled(autostart_var.get())
        except Exception as exc:
            core.logger.warning("Autostart registry error: %s", exc)
        root.destroy()
        on_saved(new_cfg)

    btns = tk.Frame(frm)
    btns.grid(row=7, column=0, columnspan=2, sticky="e", padx=14, pady=(4, 6))
    tk.Button(btns, text="测试连接", width=11, command=test_conn).pack(side="left", padx=(0, 8))
    tk.Button(btns, text="保存并启动", width=12, bg="#2563eb", fg="white", command=save_and_close).pack(side="left")

    root.update_idletasks()
    w, h = root.winfo_width(), root.winfo_height()
    x = (root.winfo_screenwidth() - w) // 2
    y = (root.winfo_screenheight() - h) // 2
    root.geometry(f"+{x}+{y}")
    root.mainloop()


def acquire_single_instance_mutex():
    if sys.platform != "win32":
        return True
    mutex = ctypes.windll.kernel32.CreateMutexW(None, False, "Local\\PhotoDropTraySingleInstance")
    last_err = ctypes.windll.kernel32.GetLastError()
    if last_err == 183:  # ERROR_ALREADY_EXISTS
        return None
    return mutex


def main() -> None:
    configure_logging()
    mutex = acquire_single_instance_mutex()
    if mutex is None:
        return

    cfg = read_config()
    icon_holder: dict[str, pystray.Icon | None] = {"icon": None}
    settings_lock = threading.Lock()

    def on_status(status: str, text: str) -> None:
        ic = icon_holder["icon"]
        if ic is not None:
            ic.icon = make_tray_icon(status)
            ic.title = f"PhotoDrop - {text}"
            try:
                ic.update_menu()
            except Exception:
                pass

    worker = SyncWorker(on_status)

    def open_folder(_icon=None, _item=None):
        os.startfile(str(core.desktop_directory()))

    def open_web(_icon=None, _item=None):
        url = read_config().get("PHOTO_BASE_URL", "").strip()
        if url:
            webbrowser.open(url)

    def recopy_latest(_icon=None, _item=None):
        folder = core.desktop_directory()
        files = sorted(
            [p for p in folder.iterdir() if p.is_file() and not p.name.endswith(".part")],
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        target = worker.last_photo if (worker.last_photo and worker.last_photo.is_file()) else (files[0] if files else None)
        if target:
            threading.Thread(target=core.copy_image_to_clipboard, args=(target,), daemon=True).start()

    def send_files_to_phone(_icon=None, _item=None):
        def _runner():
            c = read_config()
            url = c.get("PHOTO_BASE_URL", "").strip().rstrip("/")
            token = c.get("PHOTO_API_TOKEN", "").strip()
            bypass = c.get("PHOTO_BYPASS_PROXY", "1") == "1"
            if not url or not token:
                show_settings()
                return
            root = tk.Tk()
            root.withdraw()
            root.attributes("-topmost", True)
            paths = filedialog.askopenfilenames(title="选择要发送到手机的文件或图片", parent=root)
            root.destroy()
            if not paths:
                return
            ok_names = []
            for p_str in paths:
                p = Path(p_str)
                try:
                    core.send_file_to_phone(url, token, bypass, p)
                    ok_names.append(p.name)
                    core.logger.info("Sent to phone: %s", p.name)
                except Exception as exc:
                    core.logger.error("Send to phone failed (%s): %s", p.name, exc)
                    core.show_notification("PhotoDrop · 发送失败", f"{p.name}: {exc}")
            if ok_names:
                label = ok_names[0] if len(ok_names) == 1 else f"{ok_names[0]} 等 {len(ok_names)} 个文件"
                core.show_notification("PhotoDrop · 已发送到手机", f"{label}（打开手机网页即可下载）")

        threading.Thread(target=_runner, daemon=True).start()

    def send_clipboard_to_phone(_icon=None, _item=None):
        def _runner():
            c = read_config()
            url = c.get("PHOTO_BASE_URL", "").strip().rstrip("/")
            token = c.get("PHOTO_API_TOKEN", "").strip()
            bypass = c.get("PHOTO_BYPASS_PROXY", "1") == "1"
            if not url or not token:
                show_settings()
                return
            try:
                clip = ImageGrab.grabclipboard()
                if isinstance(clip, list) and clip:
                    sent = []
                    for item in clip:
                        p = Path(item)
                        if p.is_file():
                            core.send_file_to_phone(url, token, bypass, p)
                            sent.append(p.name)
                    if sent:
                        core.show_notification("PhotoDrop · 已发送剪贴板文件到手机", f"{sent[0]} 等 {len(sent)} 个" if len(sent) > 1 else sent[0])
                        return
                elif isinstance(clip, Image.Image):
                    buf = io.BytesIO()
                    clip.save(buf, format="PNG")
                    core.send_bytes_to_phone(url, token, bypass, buf.getvalue(), "screenshot.png", "image/png")
                    core.show_notification("PhotoDrop · 已发送截图到手机", "打开手机网页即可下载保存")
                    return
                # Fallback: read clipboard text via tkinter
                root = tk.Tk()
                root.withdraw()
                try:
                    txt = root.clipboard_get()
                except tk.TclError:
                    txt = ""
                finally:
                    root.destroy()
                if txt and txt.strip():
                    core.send_text_to_phone(url, token, bypass, txt)
                    core.show_notification("PhotoDrop · 已发送文字到手机", txt.strip()[:40])
                else:
                    core.show_notification("PhotoDrop · 剪贴板为空", "先复制图片、文件或文字后再点此发送")
            except Exception as exc:
                core.logger.error("Send clipboard failed: %s", exc)
                core.show_notification("PhotoDrop · 发送剪贴板失败", str(exc))

        threading.Thread(target=_runner, daemon=True).start()

    def open_log(_icon=None, _item=None):
        if LOG_PATH.is_file():
            os.startfile(str(LOG_PATH))

    def show_settings(_icon=None, _item=None):
        if not settings_lock.acquire(blocking=False):
            return

        def _runner():
            try:
                open_settings_dialog(lambda new_cfg: worker.start(new_cfg))
            finally:
                settings_lock.release()

        threading.Thread(target=_runner, daemon=True).start()

    def quit_app(ic, _item=None):
        worker.stop()
        ic.stop()

    menu = pystray.Menu(
        pystray.MenuItem(lambda _i: f"状态：{worker.state_text}", None, enabled=False),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("发送文件 / 图片到手机...", send_files_to_phone),
        pystray.MenuItem("发送当前剪贴板到手机", send_clipboard_to_phone),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("打开 PhotoDrop 文件夹", open_folder, default=True),
        pystray.MenuItem("重新复制最新文件到剪贴板", recopy_latest),
        pystray.MenuItem("打开手机网页端", open_web),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("设置...", show_settings),
        pystray.MenuItem("查看运行日志", open_log),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("退出 PhotoDrop", quit_app),
    )

    icon = pystray.Icon(APP_NAME, make_tray_icon("idle"), "PhotoDrop", menu)
    icon_holder["icon"] = icon

    def setup(ic: pystray.Icon) -> None:
        ic.visible = True
        if cfg["PHOTO_BASE_URL"] and cfg["PHOTO_API_TOKEN"]:
            worker.start(cfg)
        else:
            show_settings()

    icon.run(setup=setup)


if __name__ == "__main__":
    main()
