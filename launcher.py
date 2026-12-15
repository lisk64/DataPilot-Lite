"""Native Windows launcher and internal worker for packaged DataPilot Lite."""

from __future__ import annotations

import http.client
import os
import queue
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

from utils.runtime import get_runtime_root


APP_TITLE = "DataPilot Lite"
SERVER_HOST = "127.0.0.1"
STARTUP_TIMEOUT_SECONDS = 90


def resource_root() -> Path:
    """Locate files bundled by PyInstaller or source files in development."""

    bundled_root = getattr(sys, "_MEIPASS", None)
    return Path(bundled_root) if bundled_root else Path(__file__).resolve().parent


def choose_available_port() -> int:
    """Reserve and return one currently available localhost port."""

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server_socket:
        server_socket.bind((SERVER_HOST, 0))
        return int(server_socket.getsockname()[1])


def is_server_ready(port: int) -> bool:
    """Check Streamlit's health endpoint without using system HTTP proxies."""

    connection = http.client.HTTPConnection(SERVER_HOST, port, timeout=0.8)
    try:
        connection.request("GET", "/_stcore/health")
        response = connection.getresponse()
        return response.status == 200 and response.read().strip() == b"ok"
    except (OSError, http.client.HTTPException):
        return False
    finally:
        connection.close()


def worker_command(port: int) -> list[str]:
    """Build the command that starts the hidden local Streamlit worker."""

    if getattr(sys, "frozen", False):
        return [sys.executable, "--server-worker", "--port", str(port)]
    return [
        sys.executable,
        str(Path(__file__).resolve()),
        "--server-worker",
        "--port",
        str(port),
    ]


def worker_environment() -> dict[str, str]:
    """Return a clean environment for a nested one-file PyInstaller worker."""

    environment = os.environ.copy()
    for key in list(environment):
        if key.startswith("_PYI_"):
            environment.pop(key, None)
    return environment


def run_server_worker(port: int) -> int:
    """Run Streamlit in the worker process using only localhost."""

    app_path = resource_root() / "app.py"
    if not app_path.is_file():
        raise FileNotFoundError(f"Application entry point is missing: {app_path}")

    from streamlit.web import cli as streamlit_cli

    sys.argv = [
        "streamlit",
        "run",
        str(app_path),
        "--global.developmentMode=false",
        f"--server.address={SERVER_HOST}",
        f"--server.port={port}",
        "--server.headless=true",
        "--server.fileWatcherType=none",
        "--server.runOnSave=false",
        "--browser.gatherUsageStats=false",
        "--client.toolbarMode=minimal",
    ]
    return int(streamlit_cli.main() or 0)


class LauncherWindow:
    """Small native control window shown while the bundled server runs."""

    def __init__(self) -> None:
        import tkinter as tk
        from tkinter import ttk

        self.tk = tk
        self.root = tk.Tk()
        self.root.title(APP_TITLE)
        self.root.geometry("520x340")
        self.root.resizable(False, False)
        self.root.configure(background="#f4f7fb")
        self.root.protocol("WM_DELETE_WINDOW", self.exit_application)
        try:
            self.root.iconbitmap(str(resource_root() / "packaging" / "datapilot.ico"))
        except tk.TclError:
            pass

        project_root = resource_root()
        runtime_root = get_runtime_root(project_root)
        self.log_directory = runtime_root / "logs"
        self.log_directory.mkdir(parents=True, exist_ok=True)
        self.log_path = self.log_directory / "launcher.log"
        self.log_file = None
        self.process: subprocess.Popen[bytes] | None = None
        self.port = 0
        self.url = ""
        self.messages: queue.Queue[tuple[str, str]] = queue.Queue()
        self.closing = False

        style = ttk.Style(self.root)
        style.configure("App.Horizontal.TProgressbar", troughcolor="#e5eaf1")

        card = tk.Frame(self.root, background="#ffffff", padx=32, pady=25)
        card.pack(fill="both", expand=True, padx=20, pady=20)

        tk.Label(
            card,
            text=APP_TITLE,
            background="#ffffff",
            foreground="#172033",
            font=("Microsoft YaHei UI", 21, "bold"),
        ).pack(anchor="w")
        tk.Label(
            card,
            text="本地 CSV 数据分析工具",
            background="#ffffff",
            foreground="#526078",
            font=("Microsoft YaHei UI", 10),
        ).pack(anchor="w", pady=(3, 18))

        self.status_text = tk.StringVar(
            value="正在启动本地数据分析服务，首次启动可能需要几秒钟…"
        )
        self.status_label = tk.Label(
            card,
            textvariable=self.status_text,
            background="#eef4ff",
            foreground="#24446c",
            justify="left",
            anchor="w",
            wraplength=410,
            padx=14,
            pady=12,
            font=("Microsoft YaHei UI", 10),
        )
        self.status_label.pack(fill="x")

        self.progress = ttk.Progressbar(
            card,
            mode="indeterminate",
            style="App.Horizontal.TProgressbar",
        )
        self.progress.pack(fill="x", pady=(10, 18))
        self.progress.start(12)

        tk.Label(
            card,
            text="数据仅保存在这台电脑上。关闭应用时点击“退出”，无需手动结束后台进程。",
            background="#ffffff",
            foreground="#6b7688",
            justify="left",
            anchor="w",
            wraplength=410,
            font=("Microsoft YaHei UI", 9),
        ).pack(anchor="w", pady=(0, 18))

        buttons = tk.Frame(card, background="#ffffff")
        buttons.pack(fill="x")
        self.open_button = self._button(
            buttons,
            "打开界面",
            self.open_browser,
            background="#a9233f",
            foreground="#ffffff",
            state="disabled",
        )
        self.open_button.pack(side="left")
        self.log_button = self._button(
            buttons,
            "查看日志",
            self.open_log,
            background="#e8edf4",
            foreground="#26354d",
            state="disabled",
        )
        self.log_button.pack(side="left", padx=(9, 0))
        self.exit_button = self._button(
            buttons,
            "退出",
            self.exit_application,
            background="#e8edf4",
            foreground="#26354d",
        )
        self.exit_button.pack(side="right")

        self.root.after(150, self.start_server)
        self.root.after(100, self._poll_messages)

    def _button(
        self,
        parent,
        text: str,
        command,
        *,
        background: str,
        foreground: str,
        state: str = "normal",
    ):
        return self.tk.Button(
            parent,
            text=text,
            command=command,
            state=state,
            background=background,
            foreground=foreground,
            activebackground=background,
            activeforeground=foreground,
            disabledforeground="#98a2b3",
            relief="flat",
            borderwidth=0,
            padx=17,
            pady=9,
            cursor="hand2",
            font=("Microsoft YaHei UI", 10),
        )

    def start_server(self) -> None:
        self.port = choose_available_port()
        self.url = f"http://{SERVER_HOST}:{self.port}"
        creation_flags = (
            subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        )
        try:
            self.log_file = self.log_path.open("w", encoding="utf-8", buffering=1)
            self.process = subprocess.Popen(
                worker_command(self.port),
                stdin=subprocess.DEVNULL,
                stdout=self.log_file,
                stderr=subprocess.STDOUT,
                env=worker_environment(),
                creationflags=creation_flags,
            )
        except OSError as exc:
            self._set_failure(f"无法启动本地服务：{exc}")
            return

        threading.Thread(target=self._wait_for_server, daemon=True).start()

    def _wait_for_server(self) -> None:
        deadline = time.monotonic() + STARTUP_TIMEOUT_SECONDS
        while time.monotonic() < deadline:
            if self.process is None or self.process.poll() is not None:
                self.messages.put(
                    ("error", "本地服务未能启动，请点击“查看日志”了解详情。")
                )
                return
            if is_server_ready(self.port):
                self.messages.put(("ready", self.url))
                return
            time.sleep(0.25)
        self.messages.put(("error", "本地服务启动超时，请点击“查看日志”了解详情。"))

    def _poll_messages(self) -> None:
        if self.closing:
            return
        try:
            while True:
                kind, detail = self.messages.get_nowait()
                if kind == "ready":
                    self._set_ready(detail)
                else:
                    self._set_failure(detail)
        except queue.Empty:
            pass
        self.root.after(100, self._poll_messages)

    def _set_ready(self, url: str) -> None:
        self.url = url
        self.progress.stop()
        self.progress.pack_forget()
        self.status_text.set("应用已就绪，正在打开默认浏览器。")
        self.status_label.configure(background="#eaf8ef", foreground="#17643a")
        self.open_button.configure(state="normal")
        self.log_button.configure(state="normal")
        self.open_browser()

    def _set_failure(self, message: str) -> None:
        self.progress.stop()
        self.progress.pack_forget()
        self.status_text.set(message)
        self.status_label.configure(background="#fff0f1", foreground="#8f1d2c")
        self.log_button.configure(state="normal")

    def open_browser(self) -> None:
        if self.url:
            webbrowser.open(self.url, new=2)

    def open_log(self) -> None:
        if self.log_file is not None:
            self.log_file.flush()
        if sys.platform == "win32":
            os.startfile(self.log_path)
        else:
            webbrowser.open(self.log_path.as_uri())

    def _stop_worker(self) -> None:
        if self.process is None or self.process.poll() is not None:
            return
        if sys.platform == "win32":
            subprocess.run(
                [
                    "taskkill",
                    "/PID",
                    str(self.process.pid),
                    "/T",
                    "/F",
                ],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW,
                check=False,
                timeout=15,
            )
        else:
            self.process.terminate()
        try:
            self.process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            self.process.kill()

    def exit_application(self) -> None:
        if self.closing:
            return
        self.closing = True
        try:
            self._stop_worker()
        finally:
            if self.log_file is not None:
                self.log_file.close()
            self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()


def _parse_worker_port(arguments: list[str]) -> int:
    try:
        port_position = arguments.index("--port") + 1
        port = int(arguments[port_position])
    except (ValueError, IndexError) as exc:
        raise SystemExit("Missing or invalid --port for server worker") from exc
    if not 1 <= port <= 65535:
        raise SystemExit("Worker port must be between 1 and 65535")
    return port


def main() -> int:
    if "--server-worker" in sys.argv:
        return run_server_worker(_parse_worker_port(sys.argv))
    LauncherWindow().run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
