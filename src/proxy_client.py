from __future__ import annotations

import ctypes
import json
import os
import queue
import re
import signal
import subprocess
import sys
import threading
import time
import tkinter as tk
import urllib.request
from ctypes import wintypes
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from desktop_services import (
    DesktopError,
    DesktopSettings,
    SingleInstance,
    default_desktop_settings,
    load_desktop_settings,
    redact_diagnostic_text,
    save_desktop_settings,
    validate_comfyui_urls,
)
from design_gateway import CONSOLE_LAUNCH_TIMEOUT
from process_identity import process_start_token as _operating_process_start_token
from runtime_paths import PROJECT_ID, runtime_configuration
from ui_theme import (
    BG,
    BORDER,
    BRAND,
    DANGER,
    FONT_MONO,
    FONT_MONO_SMALL,
    FONT_SANS,
    FONT_SANS_BOLD,
    FONT_SMALL,
    INSET,
    MUTED,
    RAISED,
    SUCCESS,
    SURFACE,
    TEXT,
    Backdrop,
    HudPanel,
    apply_theme,
    brand_bar,
    button_shell,
    style_log_text,
)
from workflows import WorkflowManager

RUNTIME = runtime_configuration()
USER_CONFIG_PATH = RUNTIME.user_config_path or RUNTIME.paths.user_config
ROOT = RUNTIME.paths.resource_dir
MODULE_DIR = Path(__file__).resolve().parent
ICON_ICO = ROOT / "assets" / "h3_proxy.ico"
ICON_PNG = ROOT / "assets" / "h3_proxy.png"
PROXY_ENDPOINT = "127.0.0.1:8787"
PROXY_URL = f"http://{PROXY_ENDPOINT}"
LOG_DIR = RUNTIME.paths.logs_dir
STDOUT_LOG = LOG_DIR / "minimax_h3_proxy.stdout.log"
STDERR_LOG = LOG_DIR / "minimax_h3_proxy.stderr.log"
CLIENT_LOG = LOG_DIR / "minimax_h3_proxy.client.log"
CLIENT_LOG_BACKUP = Path(f"{CLIENT_LOG}.1")
LOG_TEXT_MAX_LINES = 2000
CLIENT_LOG_MAX_BYTES = 1024 * 1024
EVENT_BATCH_SIZE = 100
DESIGN_LAUNCH_RECORD = RUNTIME.paths.design_launch_record
DESIGN_EXE = "MiniMax Design.exe"
DESIGN_MAC_EXECUTABLES = tuple(
    root / "MiniMax Design.app" / "Contents" / "MacOS" / "MiniMax Design"
    for root in (Path("/Applications"), Path.home() / "Applications")
)
CREATE_NO_WINDOW = 0x08000000
TH32CS_SNAPPROCESS = 0x00000002
WINDOWS_EPOCH_OFFSET_100NS = 116444736000000000
START_TIMEOUT = 15.0
STOP_TIMEOUT = 10.0


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", wintypes.LONG),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", ctypes.c_wchar * 260),
    ]


if sys.platform == "win32":
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _CreateToolhelp32Snapshot = _kernel32.CreateToolhelp32Snapshot
    _CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    _CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    _Process32FirstW = _kernel32.Process32FirstW
    _Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    _Process32FirstW.restype = wintypes.BOOL
    _Process32NextW = _kernel32.Process32NextW
    _Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    _Process32NextW.restype = wintypes.BOOL
    _CloseHandle = _kernel32.CloseHandle
    _CloseHandle.argtypes = [wintypes.HANDLE]
    _CloseHandle.restype = wintypes.BOOL


def _process_start_filetime(pid: int) -> int | None:
    if sys.platform != "win32":
        return None
    try:
        token = _operating_process_start_token(pid)
    except (OSError, RuntimeError):
        return None
    return token if isinstance(token, int) else None


def _darwin_design_processes() -> dict[int, str]:
    result = subprocess.run(
        ["/bin/ps", "-axo", "pid=,lstart=,command="],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=10,
        env={**os.environ, "LC_ALL": "C"},
    )
    if result.returncode != 0:
        raise RuntimeError(f"检查 MiniMax Design 进程失败：{result.stderr.strip()}")
    executables = {str(path) for path in DESIGN_MAC_EXECUTABLES}
    processes: dict[int, str] = {}
    for line in result.stdout.splitlines():
        columns = line.strip().split(None, 6)
        if len(columns) != 7:
            continue
        pid_text, command = columns[0], columns[6].strip()
        if "--type=" in command or not any(
            command == executable or command.startswith(executable + " ")
            for executable in executables
        ):
            continue
        try:
            pid = int(pid_text)
        except ValueError:
            continue
        processes[pid] = " ".join(columns[1:6])
    return processes


def _design_processes() -> dict[int, int | str | None]:
    if sys.platform == "darwin":
        return _darwin_design_processes()
    if sys.platform != "win32":
        return {}
    snapshot = _CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not snapshot or snapshot == ctypes.c_void_p(-1).value:
        return {}
    entry = PROCESSENTRY32W()
    entry.dwSize = ctypes.sizeof(entry)
    processes: dict[int, int | None] = {}
    try:
        if not _Process32FirstW(snapshot, ctypes.byref(entry)):
            return {}
        while True:
            if entry.szExeFile.casefold() == DESIGN_EXE.casefold():
                pid = int(entry.th32ProcessID)
                processes[pid] = _process_start_filetime(pid)
            if not _Process32NextW(snapshot, ctypes.byref(entry)):
                break
        return processes
    finally:
        _CloseHandle(snapshot)


def _design_process_ids() -> set[int]:
    return set(_design_processes())


def _design_launch_record() -> dict:
    try:
        with DESIGN_LAUNCH_RECORD.open("r", encoding="utf-8-sig") as stream:
            data = json.load(stream)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


_STARTED_AT_PATTERN = re.compile(
    r"^(?P<base>\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})"
    r"(?:\.(?P<fraction>\d{1,7}))?(?P<zone>Z|z|[+-]\d{2}:\d{2})$"
)


def _started_at_filetime(value: object) -> int | None:
    if not isinstance(value, str):
        return None
    match = _STARTED_AT_PATTERN.fullmatch(value.strip())
    if match is None:
        return None
    zone = "+00:00" if match.group("zone").casefold() == "z" else match.group("zone")
    try:
        parsed = datetime.fromisoformat(match.group("base") + zone).astimezone(timezone.utc)
    except ValueError:
        return None
    epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
    delta = parsed - epoch
    whole_seconds = delta.days * 86400 + delta.seconds
    fraction = int((match.group("fraction") or "").ljust(7, "0") or 0)
    return WINDOWS_EPOCH_OFFSET_100NS + whole_seconds * 10_000_000 + fraction


def _design_record_matches(record: dict, processes: dict[int, int | str | None]) -> bool:
    if record.get("proxy_url") != PROXY_URL:
        return False
    try:
        pid = int(record.get("pid", 0))
    except (TypeError, ValueError):
        return False
    if pid not in processes:
        return False
    actual = processes[pid]
    if record.get("platform") == "darwin":
        expected_token = record.get("process_start_token")
        return (
            isinstance(record.get("started_at"), str)
            and isinstance(expected_token, str)
            and bool(expected_token)
            and actual == expected_token
        )
    expected = _started_at_filetime(record.get("started_at"))
    if expected is None:
        return False
    if isinstance(actual, str):
        actual = _started_at_filetime(actual)
    return actual is not None and actual == expected


def _is_current_result(sequence: int, latest_sequence: int) -> bool:
    return sequence == latest_sequence


def _process_output(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return str(value)


def _combined_process_output(stdout: object, stderr: object) -> str:
    return "\n".join(
        part
        for part in (_process_output(stdout).strip(), _process_output(stderr).strip())
        if part
    )


def _design_failure_message(message: str) -> str:
    if "operation not permitted" not in message.casefold():
        return message
    guidance = (
        f"{message}\n"
        "macOS 权限提示：请在“系统设置 → 隐私与安全性 → App 管理”中允许实际启动控制台的宿主应用。"
        "该权限属于宿主，不会从另一终端自动继承。授权并重启宿主后，"
    )
    if RUNTIME.paths.packaged:
        return guidance + "请重新打开桌面应用，再重试补丁或恢复。"
    return guidance + "请从已授权终端运行 ./scripts/start_console.command 重新启动控制台，再重试。"


def _design_gateway_command(*arguments: str) -> list[str]:
    entry = (
        [sys.executable, "--design-gateway"]
        if RUNTIME.paths.packaged
        else [sys.executable, str(MODULE_DIR / "design_gateway.py")]
    )
    return [*entry, *arguments]


class SettingsDialog(tk.Toplevel):
    def __init__(
        self,
        master: tk.Tk,
        settings: DesktopSettings,
        config_path: Path,
        data_dir: Path,
        on_finish,
        first_run: bool = False,
    ) -> None:
        super().__init__(master)
        apply_theme(self)
        self.configure(background=BG)
        self.config_path = config_path
        self.on_finish = on_finish
        self.first_run = first_run
        self.finished = False
        self.check_queue: queue.Queue[tuple[bool, str]] = queue.Queue()
        self.title("首次设置" if first_run else "设置")
        self.geometry("1120x820")
        self.minsize(860, 600)
        self.transient(master)
        backdrop = Backdrop(self)
        backdrop.pack(fill=tk.BOTH, expand=True)
        brand_bar(
            backdrop,
            title="MINIMAX DESIGN / SETTINGS",
            subtitle="本地代理运行参数",
        ).pack(fill=tk.X, padx=10, pady=(8, 4))

        actions = tk.Frame(backdrop, bg=BG)
        actions.pack(side=tk.BOTTOM, fill=tk.X, padx=10, pady=(6, 14))
        scroll_host = tk.Frame(backdrop, bg=BG)
        scroll_host.pack(fill=tk.BOTH, expand=True, padx=10)
        scroll_host.rowconfigure(0, weight=1)
        scroll_host.columnconfigure(0, weight=1)
        scroll_canvas = tk.Canvas(
            scroll_host, bg=BG, highlightthickness=0, borderwidth=0
        )
        scroll_bar = ttk.Scrollbar(
            scroll_host, orient=tk.VERTICAL, command=scroll_canvas.yview
        )
        scroll_canvas.configure(yscrollcommand=scroll_bar.set)
        scroll_canvas.grid(row=0, column=0, sticky="nsew")
        scroll_bar.grid(row=0, column=1, sticky="ns")
        content = tk.Frame(scroll_canvas, bg=BG)
        content_window = scroll_canvas.create_window(
            (0, 0), window=content, anchor="nw"
        )

        intro = HudPanel(content, title="设置", subtitle="LOCAL RUNTIME", padding=14)
        intro.pack(fill=tk.X, pady=(0, 6))
        intro_text = "配置本地 ComfyUI 实例与生成目录；保存后代理继续使用原健康检查、预检和实例调度规则。"
        if first_run:
            intro_text += "\n首次使用：保存设置并启动代理后，再启动 MiniMax Design。"
        tk.Label(
            intro.body,
            text=intro_text,
            bg=SURFACE,
            fg=MUTED,
            font=FONT_SANS,
            justify=tk.LEFT,
            anchor="w",
            wraplength=900,
        ).pack(fill=tk.X)

        form = HudPanel(
            content,
            title="基础配置",
            subtitle="CONNECTION & STORAGE",
            padding=12,
        )
        form.pack(fill=tk.X, pady=(0, 6))
        form.body.columnconfigure(0, weight=1, uniform="settings")
        form.body.columnconfigure(1, weight=1, uniform="settings")

        address_card = HudPanel(
            form.body,
            title="01 / COMFYUI 服务地址",
            surface=BG,
            padding=12,
        )
        address_card.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        self.urls_text = tk.Text(
            address_card.body,
            width=48,
            height=4,
            wrap=tk.NONE,
            font=FONT_MONO,
        )
        style_log_text(self.urls_text)
        self.urls_text.pack(fill=tk.BOTH, expand=True)
        self.urls_text.insert("1.0", "\n".join(settings.comfyui_urls))
        tk.Label(
            address_card.body,
            text="每行一个实例 · HTTP(S) · 支持同端口多个工作流",
            bg=BG,
            fg=MUTED,
            font=FONT_SMALL,
            anchor="w",
        ).pack(anchor="w", pady=(8, 0))

        storage_card = HudPanel(
            form.body,
            title="02 / 生成目录与启动",
            surface=BG,
            padding=12,
        )
        storage_card.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        self.output_var = tk.StringVar(value=settings.output_dir)
        self.auto_start_var = tk.BooleanVar(value=settings.auto_start)
        directory_row = tk.Frame(storage_card.body, bg=BG)
        directory_row.pack(fill=tk.X)
        ttk.Entry(directory_row, textvariable=self.output_var, font=FONT_SANS).pack(
            side=tk.LEFT, fill=tk.X, expand=True
        )
        ttk.Button(
            directory_row,
            text="浏览…",
            command=self._browse,
            style="Ghost.TButton",
        ).pack(side=tk.LEFT, padx=(8, 0))
        ttk.Checkbutton(
            storage_card.body,
            text="应用启动时自动启动或安全接管代理",
            variable=self.auto_start_var,
            style="Ghost.TCheckbutton",
        ).pack(anchor="w", pady=(12, 10))

        path_card = tk.Frame(
            storage_card.body,
            bg=INSET,
            highlightbackground=BORDER,
            highlightthickness=1,
        )
        path_card.pack(fill=tk.X)
        tk.Label(
            path_card,
            text="只读资源与生产模板 / 用户配置覆盖 / 可写数据",
            bg=INSET,
            fg=TEXT,
            font=FONT_SMALL,
            anchor="w",
        ).pack(fill=tk.X, padx=10, pady=(8, 3))
        for path in (RUNTIME.paths.resource_dir, config_path, data_dir):
            tk.Label(
                path_card,
                text=str(path),
                bg=INSET,
                fg=MUTED,
                font=FONT_MONO_SMALL,
                anchor="w",
                justify=tk.LEFT,
                wraplength=380,
            ).pack(fill=tk.X, padx=10)
        tk.Label(
            path_card,
            text="生产模板保持只读；用户配置、任务数据库、日志与生成结果独立保存。",
            bg=INSET,
            fg=MUTED,
            font=FONT_SMALL,
            anchor="w",
            justify=tk.LEFT,
            wraplength=380,
        ).pack(fill=tk.X, padx=10, pady=(6, 8))

        connection = HudPanel(
            content,
            title="连接检查",
            subtitle="PREFLIGHT",
            padding=12,
        )
        connection.pack(fill=tk.X, pady=(0, 6))
        connection.body.columnconfigure(0, weight=1)
        connection.body.columnconfigure(1, weight=1)
        tk.Label(
            connection.body,
            text="只检查实例 /system_stats 连通性，不提交生成任务。\n保存设置前无需先通过检查。",
            bg=SURFACE,
            fg=MUTED,
            font=FONT_SMALL,
            justify=tk.LEFT,
            anchor="w",
        ).grid(row=0, column=0, sticky="w")
        self.check_button = ttk.Button(
            connection.body,
            text="检查 ComfyUI 连接",
            command=self._check_comfy,
            style="Primary.TButton",
        )
        self.check_button.grid(row=0, column=1, sticky="e")
        self.check_status = tk.StringVar(value="尚未检查；检查不会提交生成任务。")
        ttk.Label(
            connection.body,
            textvariable=self.check_status,
            style="StatusMuted.TLabel",
            wraplength=860,
        ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(8, 0))

        footer = actions
        save_shell = button_shell(
            footer,
            text="保存设置",
            command=self._save,
            style="Primary.TButton",
            accent=BRAND,
            width=112,
        )
        save_shell.pack(side=tk.RIGHT)
        ttk.Button(footer, text="取消", command=self._cancel, style="Ghost.TButton").pack(
            side=tk.RIGHT, padx=(0, 10), pady=4
        )

        def refresh_scroll_region(_event: tk.Event | None = None) -> None:
            width = scroll_canvas.winfo_width()
            if width > 1:
                scroll_canvas.itemconfigure(content_window, width=width)
            bounds = scroll_canvas.bbox("all")
            needs_scroll = bool(bounds and bounds[3] > scroll_canvas.winfo_height() + 1)
            if needs_scroll:
                scroll_bar.grid()
            else:
                scroll_bar.grid_remove()
                scroll_canvas.yview_moveto(0)
            if bounds:
                scroll_canvas.configure(scrollregion=bounds)

        def scroll_settings(event: tk.Event) -> str | None:
            if not scroll_bar.winfo_ismapped() or event.widget is self.urls_text:
                return None
            number = getattr(event, "num", None)
            delta = getattr(event, "delta", 0)
            if number not in (4, 5) and not delta:
                return None
            direction = -1 if number == 4 or (number is None and delta > 0) else 1
            scroll_canvas.yview_scroll(direction, "units")
            return "break"

        content.bind("<Configure>", refresh_scroll_region, add=True)
        scroll_canvas.bind("<Configure>", refresh_scroll_region, add=True)
        self.bind("<MouseWheel>", scroll_settings, add=True)
        self.bind("<Button-4>", scroll_settings, add=True)
        self.bind("<Button-5>", scroll_settings, add=True)
        self.after_idle(refresh_scroll_region)
        self.protocol("WM_DELETE_WINDOW", self._cancel)
        self.after(100, self._poll_check)
        self.grab_set()
        self.urls_text.focus_set()

    def _browse(self) -> None:
        selected = filedialog.askdirectory(parent=self, initialdir=self.output_var.get() or None)
        if selected:
            self.output_var.set(selected)

    def _check_comfy(self) -> None:
        try:
            urls = validate_comfyui_urls(self.urls_text.get("1.0", "end").splitlines())
        except DesktopError as exc:
            messagebox.showerror("ComfyUI 地址无效", str(exc), parent=self)
            return
        self.check_button.state(["disabled"])
        self.check_status.set("正在后台检查…")

        def check() -> None:
            messages = []
            passed = 0
            for url in urls:
                try:
                    with urllib.request.urlopen(f"{url}/system_stats", timeout=4) as response:
                        result = json.load(response)
                    if not isinstance(result, dict):
                        raise ValueError("响应不是 JSON 对象")
                    passed += 1
                    messages.append(f"{url}：可用")
                except Exception as exc:
                    messages.append(f"{url}：{exc}")
            self.check_queue.put((passed == len(urls), "；".join(messages)))

        threading.Thread(target=check, name="comfyui-settings-check", daemon=True).start()

    def _poll_check(self) -> None:
        try:
            passed, message = self.check_queue.get_nowait()
        except queue.Empty:
            pass
        else:
            self.check_button.state(["!disabled"])
            self.check_status.set(message)
            if not passed:
                messagebox.showwarning(
                    "ComfyUI 检查未全部通过", message + "\n仍可保存配置并稍后重试。", parent=self
                )
        if self.winfo_exists():
            self.after(100, self._poll_check)

    def _save(self) -> None:
        try:
            settings = DesktopSettings(
                validate_comfyui_urls(self.urls_text.get("1.0", "end").splitlines()),
                self.output_var.get().strip(),
                bool(self.auto_start_var.get()),
            )
            save_desktop_settings(self.config_path, settings)
        except DesktopError as exc:
            messagebox.showerror("无法保存设置", str(exc), parent=self)
            return
        self.finished = True
        self.destroy()
        self.on_finish(settings)

    def _cancel(self) -> None:
        self.destroy()
        self.on_finish(None)


@dataclass(frozen=True)
class HealthState:
    online: bool | None = None
    failures: int = 0
    health: dict | None = None
    error: str | None = None


def _reduce_health_state(
    state: HealthState, health: dict | None = None, error: str | None = None
) -> HealthState:
    if health is not None:
        return HealthState(online=True, failures=0, health=health)
    failures = state.failures + 1
    if failures >= 2:
        return HealthState(online=False, failures=failures, error=error)
    return replace(state, failures=failures, error=error)


@dataclass(frozen=True)
class PreflightSummary:
    available: bool = False
    passed: int = 0
    checking: int = 0
    failed: int = 0
    errors: tuple[str, ...] = ()


def _summarize_preflight(health: dict) -> PreflightSummary:
    if "preflight" not in health:
        return PreflightSummary()
    preflight = health.get("preflight")
    if isinstance(preflight, dict) and "instances" in preflight:
        preflight = preflight.get("instances")
    entries: list[tuple[str, object]] = []
    if isinstance(preflight, dict):
        entries = [(str(instance), result) for instance, result in preflight.items()]
    elif isinstance(preflight, list):
        for index, result in enumerate(preflight):
            if isinstance(result, dict):
                instance = result.get("instance") or result.get("url") or result.get("base_url") or index
            else:
                instance = index
            entries.append((str(instance), result))
    else:
        return PreflightSummary(available=True)

    passed = checking = failed = 0
    errors: list[str] = []
    for instance, result in entries:
        if isinstance(result, dict):
            raw_status = result.get("status", "checking")
        else:
            raw_status = result
        status = str(raw_status or "checking").casefold()
        if status == "passed":
            passed += 1
        elif status == "failed":
            failed += 1
        else:
            checking += 1
        if isinstance(result, dict):
            detail = result.get("error") or result.get("detail") or result.get("errors")
            if detail or status == "failed":
                if not isinstance(detail, str):
                    detail = json.dumps(detail, ensure_ascii=False) if detail is not None else "未提供详细错误"
                errors.append(f"{instance}：{detail}")
    return PreflightSummary(True, passed, checking, failed, tuple(errors))


NOISY_PROXY_LOGS = (
    "INFO HTTP Request:",
    '"GET /__proxy/health',
    '"GET /api/v1/video/minimax-v3/tasks/',
    '"GET /api/v2/image/',
    '"GET /api/v2/audio/music/minimax/tasks/',
)
KEY_PROXY_LOGS = (
    "接管 ",
    "任务 ",
    '"POST /api/v1/video/minimax-v3/generate',
    '"POST /api/v1/video/minimax-v3/continuation/generate',
    '"POST /api/v2/image/',
    '"POST /api/v2/audio/music/minimax',
    '"GET /__proxy/files/',
    "Started server process",
    "Uvicorn running",
    "Application startup complete",
    "Application shutdown complete",
)
PROBLEM_PROXY_LOGS = (" ERROR ", "ERROR:", "CRITICAL", "WARNING", "Traceback", "Exception", "失败")


def _health() -> dict:
    with urllib.request.urlopen(f"{PROXY_URL}/__proxy/health", timeout=1.5) as response:
        data = json.load(response)
    if not isinstance(data, dict):
        raise ValueError("健康接口返回值不是对象")
    return data


def _recent_tasks(limit: int = 8) -> list[dict]:
    try:
        with urllib.request.urlopen(
            f"{PROXY_URL}/__proxy/tasks?limit={limit}", timeout=1.5
        ) as response:
            data = json.load(response)
    except Exception:
        return []
    tasks = data.get("tasks") if isinstance(data, dict) else None
    if not isinstance(tasks, list):
        return []
    return [item for item in tasks if isinstance(item, dict)]


def _proxy_listener_pid() -> int | None:
    if sys.platform == "darwin":
        port = PROXY_ENDPOINT.rsplit(":", 1)[1]
        result = subprocess.run(
            ["/usr/sbin/lsof", "-nP", f"-iTCP:{port}", "-sTCP:LISTEN", "-t"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
        )
        if result.returncode == 1 and not result.stdout.strip():
            return None
        if result.returncode != 0:
            raise RuntimeError(f"检查代理监听端口失败：{result.stderr.strip()}")
        try:
            pids = {int(line.strip()) for line in result.stdout.splitlines() if line.strip()}
        except ValueError as exc:
            raise RuntimeError("lsof 返回了无法识别的代理进程号。") from exc
        if len(pids) > 1:
            raise RuntimeError(f"8787 端口存在多个监听进程：{sorted(pids)}")
        return next(iter(pids), None)

    result = subprocess.run(
        ["netstat", "-ano", "-p", "tcp"],
        capture_output=True,
        text=True,
        encoding="gbk",
        errors="replace",
        timeout=10,
        creationflags=CREATE_NO_WINDOW,
    )
    if result.returncode != 0:
        return None
    for line in result.stdout.splitlines():
        columns = line.split()
        if (
            len(columns) >= 5
            and columns[0] == "TCP"
            and columns[1] == PROXY_ENDPOINT
            and columns[3] == "LISTENING"
        ):
            return int(columns[4])
    return None


@dataclass(frozen=True)
class ProxyIdentity:
    pid: int
    instance_id: str
    process_start_token: int | str
    started_at: float
    health: dict = field(compare=False)


def _proxy_process_identity(expected_pid: int | None = None) -> ProxyIdentity | None:
    pid = _proxy_listener_pid()
    if pid is None:
        return None
    if expected_pid is not None and pid != expected_pid:
        raise RuntimeError("代理监听进程已变化，拒绝继续进程操作。")
    health = _health()
    health_pid = health.get("pid")
    if (
        health.get("status") != "ok"
        or isinstance(health_pid, bool)
        or not isinstance(health_pid, int)
        or health_pid != pid
    ):
        raise RuntimeError("8787 端口健康信息与监听进程不一致，拒绝进程操作。")
    if health.get("project_id") != PROJECT_ID:
        raise RuntimeError("8787 端口不是 MiniMax Design 本地代理，拒绝接管或停止。")
    if health.get("instance_id") != RUNTIME.paths.instance_id:
        raise RuntimeError(
            "8787 端口属于另一项目或安装实例；请从原实例安全停止，拒绝接管或停止。"
        )
    started_at = health.get("started_at")
    if isinstance(started_at, bool) or not isinstance(started_at, (int, float)):
        raise RuntimeError("代理健康信息缺少有效启动时间，拒绝进程操作。")
    expected_token = health.get("process_start_token")
    if isinstance(expected_token, bool) or not isinstance(expected_token, (int, str)):
        raise RuntimeError("代理健康信息缺少进程启动令牌，拒绝进程操作。")
    actual_token = _operating_process_start_token(pid)
    if type(actual_token) is not type(expected_token) or actual_token != expected_token:
        raise RuntimeError("代理 PID 已被复用或进程已替换，拒绝进程操作。")
    return ProxyIdentity(
        pid, str(health["instance_id"]), expected_token, float(started_at), health
    )


def _require_same_proxy_identity(expected: ProxyIdentity) -> None:
    current = _proxy_process_identity(expected.pid)
    if current != expected:
        raise RuntimeError("代理进程实例在操作前发生变化，拒绝继续。")


def _starts_log_record(line: str) -> bool:
    return line.startswith(("INFO:", "WARNING:", "ERROR:", "CRITICAL:")) or (
        len(line) > 23 and line[:4].isdigit() and line[4:5] == "-" and line[10:11] == " "
    )


@dataclass(frozen=True)
class WorkerEvent:
    kind: str
    sequence: int
    action_sequence: int
    payload: dict


class ProxyWorker:
    def __init__(
        self,
        commands: queue.Queue,
        events: queue.Queue,
    ) -> None:
        self.commands = commands
        self.events = events
        self.process: subprocess.Popen | None = None
        self.proxy_pid: int | None = None
        self.process_generation = 0
        self.stopping_generations: set[int] = set()
        self.offsets = {STDOUT_LOG: 0, STDERR_LOG: 0}
        self.tracebacks = {STDOUT_LOG: False, STDERR_LOG: False}

    def run(self) -> None:
        while True:
            kind, sequence, action_sequence, payload = self.commands.get()
            if kind == "close":
                return
            try:
                if kind == "refresh":
                    self._refresh(sequence, action_sequence)
                elif kind == "start_proxy":
                    self._start_proxy(sequence, action_sequence, payload["generation"])
                elif kind == "stop_proxy":
                    self._stop_proxy(sequence, action_sequence, payload["generation"])
                elif kind == "start_design":
                    self._start_design(sequence, action_sequence)
                elif kind == "restore_design":
                    self._restore_design(sequence, action_sequence)
                elif kind == "export_diagnostics":
                    self._export_diagnostics(sequence, action_sequence)
                elif kind == "open_generated":
                    self._open_generated_files(sequence, action_sequence)
            except Exception as exc:
                if kind == "refresh":
                    self.events.put(
                        WorkerEvent(
                            "refresh",
                            sequence,
                            action_sequence,
                            {"health": None, "error": f"后台状态刷新失败：{exc}", "logs": ""},
                        )
                    )
                else:
                    self._action_result(
                        kind,
                        sequence,
                        action_sequence,
                        False,
                        [f"后台操作失败：{exc}"],
                        self._process_info(),
                    )

    def _process_info(self) -> dict | None:
        if self.process is None or self.process.poll() is not None:
            return None
        return {"generation": self.process_generation, "pid": self.process.pid}

    def _action_result(
        self,
        action: str,
        sequence: int,
        action_sequence: int,
        ok: bool,
        messages: list[str],
        process: dict | None,
        health: dict | None = None,
    ) -> None:
        self.events.put(
            WorkerEvent(
                "action",
                sequence,
                action_sequence,
                {
                    "action": action,
                    "ok": ok,
                    "messages": messages,
                    "process": process,
                    "health": health,
                },
            )
        )

    def _start_proxy(self, sequence: int, action_sequence: int, generation: int) -> None:
        try:
            identity = _proxy_process_identity()
        except Exception as exc:
            self._action_result(
                "start_proxy",
                sequence,
                action_sequence,
                False,
                [f"现有代理身份核验失败，未启动或接管：{exc}"],
                self._process_info(),
            )
            return
        if identity is not None:
            own_running = self.process is not None and self.process.poll() is None
            if own_running and self.process.pid != identity.pid:
                self._action_result(
                    "start_proxy",
                    sequence,
                    action_sequence,
                    False,
                    ["自有代理仍在运行，但 8787 端口由另一实例监听；未执行接管。"],
                    self._process_info(),
                )
                return
            if own_running:
                self.process_generation = generation
                message = "自有代理连接正常，身份复核通过。"
            else:
                self.process = None
                message = "已复核项目、安装实例和进程启动令牌，接管现有代理。"
            self._action_result(
                "start_proxy",
                sequence,
                action_sequence,
                True,
                [message],
                self._process_info(),
                identity.health,
            )
            return

        if self.process is not None and self.process.poll() is None:
            self.process_generation = generation
            self._action_result(
                "start_proxy",
                sequence,
                action_sequence,
                False,
                ["自有代理进程仍在运行，但健康检查未通过；请等待恢复或先停止代理。"],
                self._process_info(),
            )
            return
        self.process = None

        try:
            for path in (STDOUT_LOG, STDERR_LOG):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"")
                self.offsets[path] = 0
            stdout = STDOUT_LOG.open("wb")
            stderr = STDERR_LOG.open("wb")
            try:
                environment = {**os.environ, "PYTHONIOENCODING": "utf-8"}
                if RUNTIME.paths.packaged:
                    environment["H3_PROXY_DATA_DIR"] = str(RUNTIME.paths.data_dir)
                    command = [sys.executable, "--proxy-child"]
                else:
                    command = [sys.executable, str(MODULE_DIR / "proxy.py")]
                popen_options = {
                    "cwd": ROOT,
                    "stdout": stdout,
                    "stderr": stderr,
                    "stdin": subprocess.DEVNULL,
                    "env": environment,
                }
                if sys.platform == "win32":
                    popen_options["creationflags"] = CREATE_NO_WINDOW
                elif sys.platform == "darwin":
                    popen_options["start_new_session"] = True
                process = subprocess.Popen(command, **popen_options)
            finally:
                stdout.close()
                stderr.close()
        except Exception as exc:
            self._action_result(
                "start_proxy", sequence, action_sequence, False, [f"代理启动失败：{exc}"], None
            )
            return

        self.process = process
        self.process_generation = generation
        self.stopping_generations.discard(generation)
        messages = [
            f"已启动代理，PID={process.pid}，地址={PROXY_URL}",
            f"标准输出：{STDOUT_LOG}",
            f"标准错误：{STDERR_LOG}",
        ]
        deadline = time.monotonic() + START_TIMEOUT
        ready_health = None
        while True:
            returncode = process.poll()
            if returncode is not None:
                self.process = None
                messages.append(f"代理启动失败：进程已退出，退出码={returncode}")
                self._action_result("start_proxy", sequence, action_sequence, False, messages, None)
                return
            try:
                expected_pid = process.pid if RUNTIME.paths.packaged else None
                identity = _proxy_process_identity(expected_pid)
            except RuntimeError as exc:
                messages.append(f"代理启动后的身份核验失败：{exc}")
                self._action_result(
                    "start_proxy",
                    sequence,
                    action_sequence,
                    False,
                    messages,
                    self._process_info(),
                )
                return
            except Exception:
                if time.monotonic() >= deadline:
                    messages.append("代理健康或身份检查暂未通过；后台将继续检查，但不会执行未核验的停止。")
                    break
                time.sleep(0.2)
            else:
                if identity is not None:
                    ready_health = identity.health
                    self.proxy_pid = identity.pid
                    if identity.pid != process.pid:
                        messages.append(
                            f"检测到 Python 启动器；实际代理 PID={identity.pid}，已按项目、实例和启动令牌核验。"
                        )
                    messages.append("代理启动后的健康与进程身份检查已通过。")
                    break
                if time.monotonic() >= deadline:
                    messages.append("代理尚未开始监听；后台将继续检查。")
                    break
                time.sleep(0.2)
        self._action_result(
            "start_proxy",
            sequence,
            action_sequence,
            True,
            messages,
            self._process_info(),
            ready_health,
        )

    def _stop_proxy(self, sequence: int, action_sequence: int, generation: int) -> None:
        process = self.process
        if process is not None and process.poll() is not None:
            self.process = None
            process = None
        own_running = process is not None
        direct_running = False
        identity: ProxyIdentity | None = None
        try:
            expected_pid = None
            if own_running:
                expected_pid = process.pid if RUNTIME.paths.packaged else self.proxy_pid
            identity = _proxy_process_identity(expected_pid)
            if identity is None:
                if own_running:
                    raise RuntimeError("自有代理尚未监听或无法核验身份，拒绝直接结束进程。")
                self._action_result(
                    "stop_proxy",
                    sequence,
                    action_sequence,
                    True,
                    ["未找到正在监听 8787 端口的代理进程。"],
                    None,
                )
                return
            _require_same_proxy_identity(identity)
            active_tasks = identity.health.get("active_tasks")
            if isinstance(active_tasks, bool) or not isinstance(active_tasks, int) or active_tasks < 0:
                raise RuntimeError("活动任务数量未知，为保护任务拒绝停止代理。")
            if active_tasks:
                raise RuntimeError(f"仍有 {active_tasks} 个活动任务，完成前不会停止代理。")
            direct_running = own_running and process.pid == identity.pid
            if own_running:
                self.stopping_generations.add(self.process_generation)
            if direct_running:
                process.terminate()
            else:
                os.kill(identity.pid, signal.SIGTERM)
        except ProcessLookupError:
            if identity is None:
                self._action_result(
                    "stop_proxy",
                    sequence,
                    action_sequence,
                    False,
                    ["代理进程在身份核验期间消失，未执行停止。"],
                    self._process_info(),
                )
                return
        except Exception as exc:
            self._action_result(
                "stop_proxy",
                sequence,
                action_sequence,
                False,
                [f"停止代理失败：{exc}"],
                self._process_info(),
            )
            return

        stopped = True
        if direct_running:
            messages = [f"已向复核后的自有代理发送退出信号，PID={identity.pid}"]
            try:
                process.wait(timeout=STOP_TIMEOUT)
            except subprocess.TimeoutExpired:
                try:
                    _require_same_proxy_identity(identity)
                    process.kill()
                    process.wait(timeout=STOP_TIMEOUT)
                    messages.append("身份复核未变，已结束超时的自有代理进程。")
                except ProcessLookupError:
                    messages.append("代理进程已退出。")
                except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
                    stopped = False
                    messages.append(f"代理进程尚未确认退出，未继续操作：{exc}")
            except ProcessLookupError:
                messages.append("代理进程已退出。")
            except OSError as exc:
                stopped = False
                messages.append(f"代理进程尚未确认退出：{exc}")
            else:
                messages.append("代理进程已退出。")
            if process.poll() is not None:
                self.process = None
            self._action_result(
                "stop_proxy",
                sequence,
                action_sequence,
                stopped,
                messages,
                self._process_info(),
            )
            return

        messages = [f"已向复核后的接管代理发送退出信号，PID={identity.pid}"]
        deadline = time.monotonic() + STOP_TIMEOUT
        while True:
            try:
                listener = _proxy_listener_pid()
            except RuntimeError as exc:
                stopped = False
                messages.append(str(exc))
                break
            if listener is None:
                messages.append("8787 端口监听已释放。")
                self.proxy_pid = None
                if own_running and process.poll() is not None:
                    self.process = None
                break
            if time.monotonic() >= deadline:
                stopped = False
                messages.append("8787 端口仍在监听；接管进程不会被强制终止。")
                break
            time.sleep(0.2)
        self._action_result(
            "stop_proxy", sequence, action_sequence, stopped, messages, None
        )

    def _start_design(self, sequence: int, action_sequence: int) -> None:
        if sys.platform == "win32":
            try:
                import windows_gateway

                installation = windows_gateway.find_installation()
                pid = windows_gateway.launch(installation, launch_source="console")
            except Exception as exc:
                self._action_result(
                    "start_design",
                    sequence,
                    action_sequence,
                    False,
                    [_design_failure_message(f"MiniMax Design 启动失败：{exc}")],
                    self._process_info(),
                )
                return
            self._action_result(
                "start_design",
                sequence,
                action_sequence,
                True,
                [f"MiniMax Design 已启动，PID={pid}。"],
                self._process_info(),
            )
            return
        if sys.platform != "darwin":
            self._action_result(
                "start_design",
                sequence,
                action_sequence,
                False,
                ["当前平台不支持 MiniMax Design 客户端适配。"],
                self._process_info(),
            )
            return
        command = _design_gateway_command("--launch-source", "console")
        try:
            result = subprocess.run(
                command,
                cwd=ROOT,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=CONSOLE_LAUNCH_TIMEOUT,
            )
        except subprocess.TimeoutExpired as exc:
            stdout = exc.stdout if exc.stdout is not None else exc.output
            output = _combined_process_output(stdout, exc.stderr)
            message = (
                f"MiniMax Design 启动超过 {CONSOLE_LAUNCH_TIMEOUT:g} 秒外层超时："
                f"{output or '无输出'}"
            )
            self._action_result(
                "start_design",
                sequence,
                action_sequence,
                False,
                [_design_failure_message(message)],
                self._process_info(),
            )
            return
        except Exception as exc:
            self._action_result(
                "start_design",
                sequence,
                action_sequence,
                False,
                [_design_failure_message(f"MiniMax Design 启动失败：{exc}")],
                self._process_info(),
            )
            return
        output = _combined_process_output(result.stdout, result.stderr)
        if result.returncode != 0:
            message = (
                f"MiniMax Design 启动失败（退出码={result.returncode}）："
                f"{output or '无输出'}"
            )
            self._action_result(
                "start_design",
                sequence,
                action_sequence,
                False,
                [_design_failure_message(message)],
                self._process_info(),
            )
            return
        messages = ["MiniMax Design 启动脚本执行完成。"]
        if output:
            messages.append(output)
        self._action_result(
            "start_design", sequence, action_sequence, True, messages, self._process_info()
        )

    def _open_generated_files(self, sequence: int, action_sequence: int) -> None:
        try:
            manager = WorkflowManager(
                RUNTIME.config_path,
                user_config_path=RUNTIME.user_config_path,
                storage_base_dir=RUNTIME.storage_base_dir,
            )
            output_dir = manager.storage_path("output_dir", "generated_files")
            output_dir.mkdir(parents=True, exist_ok=True)
            if sys.platform == "darwin":
                subprocess.run(["/usr/bin/open", str(output_dir)], check=True, timeout=10)
            else:
                os.startfile(output_dir)
        except Exception as exc:
            self._action_result(
                "open_generated",
                sequence,
                action_sequence,
                False,
                [f"打开生成文件目录失败：{exc}"],
                self._process_info(),
            )
            return
        self._action_result(
            "open_generated",
            sequence,
            action_sequence,
            True,
            [f"已打开生成文件目录：{output_dir}"],
            self._process_info(),
        )

    def _restore_design(self, sequence: int, action_sequence: int) -> None:
        try:
            if sys.platform == "win32":
                import windows_gateway

                windows_gateway.restore(windows_gateway.find_installation())
            elif sys.platform == "darwin":
                result = subprocess.run(
                    _design_gateway_command("--restore"),
                    cwd=ROOT,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=CONSOLE_LAUNCH_TIMEOUT,
                )
                if result.returncode != 0:
                    raise RuntimeError(
                        _combined_process_output(result.stdout, result.stderr)
                        or f"恢复失败，退出码 {result.returncode}"
                    )
            else:
                raise RuntimeError("当前平台不支持客户端恢复。")
            self._action_result(
                "restore_design",
                sequence,
                action_sequence,
                True,
                ["MiniMax Design 网关已按外部备份恢复并复核。"],
                self._process_info(),
            )
        except Exception as exc:
            self._action_result(
                "restore_design",
                sequence,
                action_sequence,
                False,
                [_design_failure_message(f"恢复 MiniMax Design 失败：{exc}")],
                self._process_info(),
            )

    def _export_diagnostics(self, sequence: int, action_sequence: int) -> None:
        try:
            try:
                health = _health()
                error = None
            except Exception as exc:
                health = None
                error = str(exc)
            recent_tasks = []
            if health is not None:
                for task in health.get("recent_tasks", []):
                    if isinstance(task, dict):
                        recent_tasks.append({
                            key: task.get(key)
                            for key in ("kind", "status", "created_at", "updated_at")
                            if key in task
                        })
            log_excerpts = {}
            for path in (STDOUT_LOG, STDERR_LOG, CLIENT_LOG):
                try:
                    content = path.read_text(encoding="utf-8", errors="replace")[-131072:]
                    log_excerpts[path.name] = redact_diagnostic_text(content)
                except OSError as exc:
                    log_excerpts[path.name] = f"读取失败：{exc}"
            if health is not None:
                health = dict(health)
                health["recent_tasks"] = recent_tasks
            report = {
                "schema": 1,
                "created_at": datetime.now(timezone.utc).isoformat(),
                "project_id": PROJECT_ID,
                "instance_id": RUNTIME.paths.instance_id,
                "platform": sys.platform,
                "packaged": RUNTIME.paths.packaged,
                "python": sys.version.split()[0],
                "config_path": str(RUNTIME.config_path),
                "user_config_path": str(USER_CONFIG_PATH),
                "health": health,
                "health_error": error,
                "recent_tasks": recent_tasks,
                "logs": log_excerpts,
            }
            serialized = redact_diagnostic_text(json.dumps(report, ensure_ascii=False, indent=2))
            LOG_DIR.mkdir(parents=True, exist_ok=True)
            path = LOG_DIR / f"diagnostic-{datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
            path.write_text(serialized, encoding="utf-8")
            self._action_result(
                "export_diagnostics",
                sequence,
                action_sequence,
                True,
                [f"诊断已导出（不含任务错误详情，日志已脱敏）：{path}"],
                self._process_info(),
            )
        except Exception as exc:
            self._action_result(
                "export_diagnostics", sequence, action_sequence, False, [f"导出诊断失败：{exc}"]
            )

    def _format_proxy_log(self, path: Path, label: str, line: str) -> str | None:
        if self.tracebacks[path]:
            if _starts_log_record(line):
                self.tracebacks[path] = False
            else:
                return f"[{label}] {line}\n"
        if not line.strip():
            return None
        if "Traceback (most recent call last)" in line:
            self.tracebacks[path] = True
        elif not any(marker in line for marker in PROBLEM_PROXY_LOGS):
            if any(marker in line for marker in NOISY_PROXY_LOGS):
                return None
            if not any(marker in line for marker in KEY_PROXY_LOGS):
                return None
        return f"[{label}] {line}\n"

    def _read_proxy_logs(self) -> tuple[str, list[str]]:
        output_parts: list[str] = []
        errors: list[str] = []
        for path, label in ((STDOUT_LOG, "请求"), (STDERR_LOG, "运行")):
            try:
                if not path.exists():
                    continue
                size = path.stat().st_size
                if size < self.offsets[path]:
                    self.offsets[path] = 0
                with path.open("rb") as stream:
                    stream.seek(self.offsets[path])
                    data = stream.read()
                    self.offsets[path] = stream.tell()
                if not data:
                    continue
                complete_end = data.rfind(b"\n") + 1
                self.offsets[path] -= len(data) - complete_end
                if not complete_end:
                    continue
                text = data[:complete_end].decode("utf-8", errors="replace")
                lines = (self._format_proxy_log(path, label, line) for line in text.splitlines())
                output = "".join(line for line in lines if line is not None)
                if output:
                    output_parts.append(output)
            except OSError as exc:
                errors.append(f"读取代理日志失败（{path}）：{exc}")
        return "".join(output_parts), errors

    def _refresh(self, sequence: int, action_sequence: int) -> None:
        process_exit = None
        if self.process is not None:
            returncode = self.process.poll()
            if returncode is not None:
                process_exit = {
                    "generation": self.process_generation,
                    "pid": self.process.pid,
                    "returncode": returncode,
                    "intentional_stop": self.process_generation in self.stopping_generations,
                }
                self.process = None
        try:
            health = _health()
            tasks = _recent_tasks()
            error = None
        except Exception as exc:
            health = None
            tasks = []
            error = str(exc)
        logs, log_errors = self._read_proxy_logs()
        self.events.put(
            WorkerEvent(
                "refresh",
                sequence,
                action_sequence,
                {
                    "health": health,
                    "tasks": tasks,
                    "error": error,
                    "process": self._process_info(),
                    "process_exit": process_exit,
                    "design_processes": _design_processes(),
                    "design_record": _design_launch_record(),
                    "logs": logs,
                    "log_errors": log_errors,
                },
            )
        )


class ProxyClient(tk.Tk):
    def __init__(self, single_instance: SingleInstance | None = None) -> None:
        super().__init__()
        self.single_instance = single_instance
        os.environ["H3_PROXY_USER_CONFIG"] = str(USER_CONFIG_PATH)
        self.title("MiniMax Design 本地代理-控制台")
        self._window_icon = None
        if sys.platform == "win32":
            self.iconbitmap(default=str(ICON_ICO))
        else:
            self._window_icon = tk.PhotoImage(file=str(ICON_PNG))
            self.iconphoto(True, self._window_icon)
        self.geometry("1440x900")
        self.minsize(900, 560)
        self.health_state = HealthState()
        self.last_tasks: int | None = None
        self.last_status: str | None = None
        self.last_design_status: str | None = None
        self.last_preflight_errors: tuple[str, ...] = ()
        self.last_metrics: tuple[int, ...] | None = None
        self.tasks_snapshot: tuple[tuple[str, ...], ...] | None = None
        self.design_processes: dict[int, int | str | None] = {}
        self.owned_process: dict | None = None
        self.generation = 0
        self.stopping_generations: set[int] = set()
        self.action_sequence = 0
        self.busy_action: str | None = None
        self.restart_after_stop = False
        self.close_after_stop = False
        self.refresh_sequence = 0
        self.pending_refresh: int | None = None
        self.closed = False
        self.settings_error: str | None = None
        try:
            self.settings = load_desktop_settings(
                USER_CONFIG_PATH, RUNTIME.paths.packaged
            )
        except DesktopError as exc:
            self.settings = default_desktop_settings(False)
            self.settings_error = str(exc)
        self.first_run = RUNTIME.paths.packaged and not USER_CONFIG_PATH.exists()
        self.desktop_ready = not self.first_run and self.settings_error is None
        self.auto_start_pending = (
            self.settings_error is None and self.settings.auto_start and not self.first_run
        )
        self.commands: queue.Queue = queue.Queue()
        self.events: queue.Queue = queue.Queue()
        self.worker = ProxyWorker(self.commands, self.events)
        self.worker_thread = threading.Thread(
            target=self.worker.run, name="proxy-client-worker", daemon=True
        )
        apply_theme(self)
        self._build_ui()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.log_event("控制台已启动；关闭窗口默认保留后台代理。")
        if self.settings_error:
            self.log_event(f"用户配置读取失败：{self.settings_error}")
        self.worker_thread.start()
        self.refresh_after = self.after(200, self._schedule_refresh)
        self.events_after = self.after(50, self._drain_events)
        self.after(0, self._desktop_startup)
        self.after(250, self._poll_single_instance)

    def _build_ui(self) -> None:
        backdrop = Backdrop(self)
        backdrop.pack(fill=tk.BOTH, expand=True)
        brand_bar(
            backdrop,
            title="H3 LOCAL PROXY / CONSOLE",
            subtitle="MiniMax Design · 本地生成工作流",
        ).pack(fill=tk.X, padx=10, pady=(8, 4))

        self.status_var = tk.StringVar(value="正在检查代理状态…")
        self.detail_var = tk.StringVar(value="")
        self.design_status_var = tk.StringVar(value="MiniMax Design：正在检查…")

        operations = HudPanel(backdrop, padding=9)
        operations.pack(fill=tk.X, padx=10, pady=(0, 4))
        for column in range(4):
            operations.body.columnconfigure(column, weight=1, uniform="operations")

        def add_operation(column: int, text: str, command, style: str, accent: str):
            shell = button_shell(
                operations.body,
                text=text,
                command=command,
                style=style,
                accent=accent,
            )
            shell.grid(row=0, column=column, sticky="ew", padx=4)
            return shell.button

        self.start_button = add_operation(
            0, "启动代理", self.start_proxy, "Primary.TButton", BRAND
        )
        self.stop_button = add_operation(
            1, "停止代理", self.stop_proxy, "Ghost.TButton", BORDER
        )
        self.stop_button.configure(state=tk.DISABLED)
        self.design_button = add_operation(
            2, "启动 MiniMax Design", self.start_design, "Design.TButton", "#C348A0"
        )
        self.generated_button = add_operation(
            3, "打开生成目录", self.open_generated_files, "Ghost.TButton", BORDER
        )
        management = HudPanel(backdrop, padding=8)
        management.pack(fill=tk.X, padx=10, pady=(0, 4))
        management.body.columnconfigure(0, weight=1)
        management.body.columnconfigure(1, weight=1)
        management_actions = tk.Frame(management.body, bg=SURFACE)
        management_actions.grid(row=0, column=0, sticky="w")
        self.settings_button = ttk.Button(
            management_actions, text="设置", command=self.open_settings, style="Ghost.TButton"
        )
        self.settings_button.pack(side=tk.LEFT)
        self.restore_button = ttk.Button(
            management_actions, text="恢复客户端", command=self.restore_design, style="Ghost.TButton"
        )
        self.restore_button.pack(side=tk.LEFT, padx=8)
        self.diagnostic_button = ttk.Button(
            management_actions, text="导出诊断", command=self.export_diagnostics, style="Ghost.TButton"
        )
        self.diagnostic_button.pack(side=tk.LEFT)
        paths = tk.Frame(management.body, bg=SURFACE)
        paths.grid(row=0, column=1, sticky="e")
        tk.Label(
            paths,
            text=f"数据目录：{RUNTIME.paths.data_dir}",
            bg=SURFACE,
            fg=MUTED,
            font=FONT_SMALL,
            anchor="e",
            justify=tk.RIGHT,
            wraplength=440,
        ).pack(anchor="e")
        routing_label = tk.Label(
            paths,
            text="仅本机监听 · 官方云端兜底 · 配置与工作流就绪",
            bg=SURFACE,
            fg=TEXT,
            font=FONT_SMALL,
            anchor="e",
        )
        routing_label.pack(anchor="e", pady=(2, 0))

        status_panel = HudPanel(
            backdrop,
            title="状态总览",
            subtitle="LOCAL HEALTH MONITOR",
            padding=14,
        )
        status_panel.pack(fill=tk.X, padx=10, pady=(0, 4))
        status_values: list[tk.Label] = []
        for column, (heading, variable, color) in enumerate(
            (
                ("代理服务", self.status_var, TEXT),
                ("运行环境 / 任务", self.detail_var, MUTED),
                ("MiniMax Design", self.design_status_var, TEXT),
            )
        ):
            status_panel.body.columnconfigure(column, weight=1, uniform="status")
            cell = tk.Frame(status_panel.body, bg=SURFACE)
            cell.grid(row=0, column=column, sticky="nsew", padx=(0 if column == 0 else 12, 0))
            if column:
                tk.Frame(cell, width=1, bg=BORDER).pack(side=tk.LEFT, fill=tk.Y, padx=(0, 10))
            content = tk.Frame(cell, bg=SURFACE)
            content.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
            tk.Label(
                content,
                text=f"◆  {heading}",
                bg=SURFACE,
                fg=BRAND,
                font=FONT_SMALL,
                anchor="w",
            ).pack(anchor="w")
            value = tk.Label(
                content,
                textvariable=variable,
                bg=SURFACE,
                fg=color,
                font=FONT_MONO_SMALL,
                anchor="w",
                justify=tk.LEFT,
                wraplength=260,
            )
            value.pack(anchor="w", pady=(5, 0))
            status_values.append(value)

        def update_status_wrap(_event=None) -> None:
            wrap = max(170, status_panel.body.winfo_width() // 3 - 42)
            for value in status_values:
                value.configure(wraplength=wrap)

        status_panel.body.bind("<Configure>", update_status_wrap, add=True)

        panes = ttk.Panedwindow(backdrop, orient=tk.HORIZONTAL)
        panes.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 4))
        runtime_frame, self.runtime_text = self._make_log_panel(panes, "运行日志", "控制台事件")
        proxy_frame, self.proxy_text = self._make_log_panel(
            panes, "关键代理日志", "生成 / ComfyUI / 错误"
        )
        panes.add(runtime_frame, weight=1)
        panes.add(proxy_frame, weight=2)

        tasks_panel = HudPanel(
            backdrop,
            title="最近任务",
            subtitle="RECENT TASKS",
            padding=8,
        )
        tasks_panel.pack(fill=tk.X, padx=10, pady=(0, 4))
        self.tasks_tree = ttk.Treeview(
            tasks_panel.body,
            columns=("time", "kind", "provider", "status", "error"),
            show="headings",
            height=5,
            selectmode="none",
        )
        for column, title, width in (
            ("time", "更新时间", 120),
            ("kind", "类型", 70),
            ("provider", "提供方", 120),
            ("status", "状态", 80),
            ("error", "提示 / 错误摘要", 700),
        ):
            self.tasks_tree.heading(column, text=title)
            self.tasks_tree.column(
                column, width=width, anchor=tk.W, stretch=column == "error"
            )
        self.tasks_tree.tag_configure("failed", foreground=DANGER)
        self.tasks_tree.tag_configure("success", foreground=SUCCESS)
        self.tasks_tree.pack(fill=tk.X)

        compact_layout: bool | None = None

        def update_compact_layout(_event=None) -> None:
            nonlocal compact_layout
            compact = self.winfo_height() < 650
            if compact == compact_layout:
                return
            compact_layout = compact
            self.tasks_tree.configure(height=1 if compact else 5)
            if compact:
                routing_label.pack_forget()
            else:
                routing_label.pack(anchor="e", pady=(2, 0))

        self.bind("<Configure>", update_compact_layout, add=True)

    @staticmethod
    def _make_log_panel(
        parent: ttk.Panedwindow, title: str, subtitle: str = ""
    ) -> tuple[HudPanel, tk.Text]:
        panel = HudPanel(
            parent,
            title=title,
            subtitle=subtitle,
            padding=7,
            auto_height=False,
        )
        body = tk.Frame(panel.body, background=INSET)
        body.pack(fill=tk.BOTH, expand=True)
        widget = tk.Text(body, wrap=tk.WORD, font=FONT_MONO, height=4, state=tk.DISABLED)
        style_log_text(widget)
        scrollbar = ttk.Scrollbar(
            body, orient=tk.VERTICAL, command=widget.yview, style="Vertical.TScrollbar"
        )
        widget.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        widget.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        return panel, widget

    @staticmethod
    def _append(widget: tk.Text, message: str) -> None:
        widget.configure(state=tk.NORMAL)
        widget.insert(tk.END, message)
        line_count = int(widget.index("end-1c").split(".", 1)[0])
        if widget.get("end-2c", "end-1c") == "\n":
            line_count -= 1
        if line_count > LOG_TEXT_MAX_LINES:
            widget.delete("1.0", f"{line_count - LOG_TEXT_MAX_LINES + 1}.0")
        widget.see(tk.END)
        widget.configure(state=tk.DISABLED)

    def log_event(self, message: str) -> None:
        CLIENT_LOG.parent.mkdir(parents=True, exist_ok=True)
        line = f"[{datetime.now():%H:%M:%S}] {message}\n"
        self._append(self.runtime_text, line)
        encoded = line.encode("utf-8")
        size = CLIENT_LOG.stat().st_size if CLIENT_LOG.exists() else 0
        if size > 0 and size + len(encoded) > CLIENT_LOG_MAX_BYTES:
            CLIENT_LOG.replace(CLIENT_LOG_BACKUP)
        with CLIENT_LOG.open("a", encoding="utf-8") as stream:
            stream.write(line)

    def _begin_action(self, action: str) -> int | None:
        if self.closed or self.busy_action is not None:
            return None
        self.action_sequence += 1
        self.busy_action = action
        self._update_buttons()
        return self.action_sequence

    def start_proxy(self) -> None:
        if self.busy_action is not None or self.closed:
            return
        sequence = self._begin_action("start_proxy")
        if sequence is None:
            return
        self.generation += 1
        self.status_var.set(f"正在检查或启动代理…  ·  {PROXY_URL}")
        self.detail_var.set("")
        self.commands.put(
            (
                "start_proxy",
                sequence,
                self.action_sequence,
                {"generation": self.generation},
            )
        )

    def stop_proxy(self) -> None:
        if not self._has_no_active_tasks():
            self.restart_after_stop = False
            self.close_after_stop = False
            return
        sequence = self._begin_action("stop_proxy")
        if sequence is None:
            return
        if self.owned_process is not None:
            self.stopping_generations.add(self.generation)
        self.status_var.set(f"正在停止代理…  ·  {PROXY_URL}")
        self.detail_var.set("")
        self.commands.put(
            (
                "stop_proxy",
                sequence,
                self.action_sequence,
                {"generation": self.generation},
            )
        )

    def start_design(self) -> None:
        sequence = self._begin_action("start_design")
        if sequence is None:
            return
        self.commands.put(("start_design", sequence, self.action_sequence, {}))

    def open_generated_files(self) -> None:
        sequence = self._begin_action("open_generated")
        if sequence is None:
            return
        self.commands.put(("open_generated", sequence, self.action_sequence, {}))

    def _desktop_startup(self) -> None:
        if self.first_run:
            self.open_settings(first_run=True)

    def open_settings(self, first_run: bool = False) -> None:
        if self.closed or self.busy_action is not None:
            return
        try:
            settings = load_desktop_settings(
                USER_CONFIG_PATH, RUNTIME.paths.packaged
            )
        except DesktopError as exc:
            messagebox.showerror("用户配置无效", str(exc), parent=self)
            return
        SettingsDialog(
            self,
            settings,
            USER_CONFIG_PATH,
            RUNTIME.paths.data_dir,
            lambda result: self._settings_finished(result, first_run),
            first_run,
        )

    def _settings_finished(self, settings: DesktopSettings | None, first_run: bool) -> None:
        self.desktop_ready = True
        if first_run:
            self.first_run = False
            self.auto_start_pending = bool(settings and settings.auto_start)
        if settings is None:
            if first_run:
                self.log_event("已跳过首次设置；可使用“设置”按钮重新配置，未自动启动代理。")
            return
        self.settings = settings
        self.log_event(f"设置已保存：{USER_CONFIG_PATH}")
        if not first_run and self.health_state.online is True:
            if messagebox.askyesno(
                "重启代理",
                "代理正在运行。是否立即安全重启以应用设置？\n活动任务会阻止停止，不会被静默中断。",
                parent=self,
            ):
                self.restart_after_stop = True
                self.stop_proxy()
        self._enqueue_refresh()

    def _has_no_active_tasks(self) -> bool:
        if self.health_state.online is not True:
            return True
        health = self.health_state.health or {}
        active = health.get("active_tasks")
        if isinstance(active, bool) or not isinstance(active, int) or active < 0:
            messagebox.showwarning("活动任务状态未知", "无法确认活动任务数量，为保护任务暂不停止代理。", parent=self)
            return False
        if active:
            messagebox.showinfo(
                "活动任务仍在运行", f"当前有 {active} 个活动任务；请等待完成后再停止代理。", parent=self
            )
            return False
        return True

    def restore_design(self) -> None:
        if not messagebox.askyesno(
            "恢复 MiniMax Design",
            "将从安装目录外的备份恢复官方 main.js，并在恢复后复核。\n"
            "客户端必须已退出；如仍处于修改状态，MiniMax Design 网关将失效。是否继续？",
            parent=self,
        ):
            return
        sequence = self._begin_action("restore_design")
        if sequence is not None:
            self.commands.put(("restore_design", sequence, self.action_sequence, {}))

    def export_diagnostics(self) -> None:
        sequence = self._begin_action("export_diagnostics")
        if sequence is not None:
            self.commands.put(("export_diagnostics", sequence, self.action_sequence, {}))

    def _poll_single_instance(self) -> None:
        if self.closed:
            return
        if self.single_instance is not None and self.single_instance.poll_activation():
            self.deiconify()
            self.lift()
            self.focus_force()
            self.log_event("已响应另一个控制台启动请求并激活当前窗口。")
        self.after(250, self._poll_single_instance)

    def _schedule_refresh(self) -> None:
        if self.closed:
            return
        self._enqueue_refresh()
        self.refresh_after = self.after(700, self._schedule_refresh)

    def _enqueue_refresh(self) -> None:
        if self.closed or self.pending_refresh is not None:
            return
        self.refresh_sequence += 1
        self.pending_refresh = self.refresh_sequence
        self.commands.put(
            ("refresh", self.refresh_sequence, self.action_sequence, {})
        )

    def _drain_events(self) -> None:
        if self.closed:
            return
        processed = 0
        try:
            while processed < EVENT_BATCH_SIZE:
                event = self.events.get_nowait()
                processed += 1
                if event.kind == "refresh":
                    self._handle_refresh(event)
                elif event.kind == "action":
                    self._handle_action(event)
        except queue.Empty:
            pass
        if not self.closed:
            self.events_after = self.after(50, self._drain_events)

    def _handle_action(self, event: WorkerEvent) -> None:
        if (
            self.closed
            or self.busy_action is None
            or event.action_sequence != self.action_sequence
            or not _is_current_result(event.sequence, self.action_sequence)
        ):
            return
        payload = event.payload
        action = payload.get("action")
        process = payload.get("process")
        if action in ("start_proxy", "stop_proxy"):
            if isinstance(process, dict) and process.get("generation") == self.generation:
                self.owned_process = process
            else:
                self.owned_process = None
        for message in payload.get("messages", []):
            self.log_event(str(message))
        action_health = payload.get("health")
        if isinstance(action_health, dict):
            previous = self.health_state
            self.health_state = _reduce_health_state(previous, health=action_health)
            self._show_health(action_health, previous)
        self.busy_action = None
        ok = payload.get("ok") is True
        if action == "stop_proxy" and self.restart_after_stop:
            self.restart_after_stop = False
            if ok:
                self.start_proxy()
            else:
                self.log_event("代理未停止，已取消设置重启。")
        if action == "stop_proxy" and self.close_after_stop:
            self.close_after_stop = False
            if ok:
                self.after_idle(self._finish_close)
            else:
                self.log_event("代理未停止，已取消退出。")
        self._update_buttons()
        self._enqueue_refresh()

    def _handle_refresh(self, event: WorkerEvent) -> None:
        if event.sequence == self.pending_refresh:
            self.pending_refresh = None
        if (
            self.closed
            or event.action_sequence != self.action_sequence
            or not _is_current_result(event.sequence, self.refresh_sequence)
        ):
            return
        payload = event.payload
        process_exit = payload.get("process_exit")
        if isinstance(process_exit, dict) and process_exit.get("generation") == self.generation:
            self.owned_process = None
            if (
                not process_exit.get("intentional_stop")
                and self.generation not in self.stopping_generations
            ):
                self.log_event(
                    "警告：自有代理进程意外退出，"
                    f"PID={process_exit.get('pid')}，退出码={process_exit.get('returncode')}"
                )
        process = payload.get("process")
        if isinstance(process, dict):
            if process.get("generation") == self.generation:
                self.owned_process = process
        else:
            self.owned_process = None

        health = payload.get("health")
        error = payload.get("error")
        previous = self.health_state
        self.health_state = _reduce_health_state(
            previous,
            health if isinstance(health, dict) else None,
            str(error) if error else "健康检查失败",
        )
        if isinstance(health, dict):
            self._show_health(health, previous)
        elif self.health_state.online is False:
            self._show_offline(str(error or "健康检查失败"), previous)
        elif previous.failures == 0:
            self.log_event(f"代理健康检查失败（1/2），保留上一状态：{error}")

        self.design_processes = payload.get("design_processes", {})
        self._refresh_design_status(payload.get("design_record", {}))
        self._render_tasks(payload.get("tasks") or [])
        logs = payload.get("logs", "")
        if logs:
            self._append(self.proxy_text, logs)
        for log_error in payload.get("log_errors", []):
            self.log_event(str(log_error))
        if self.desktop_ready and self.auto_start_pending and self.busy_action is None:
            self.auto_start_pending = False
            self.log_event("正在按设置自动启动或安全接管本实例代理。")
            self.start_proxy()
        self._update_buttons()

    def _show_health(self, health: dict, previous: HealthState) -> None:
        try:
            tasks = int(health.get("tasks", 0))
        except (TypeError, ValueError):
            tasks = 0
        try:
            active_value = health.get("active_tasks")
            active_tasks = int(active_value) if active_value is not None else None
        except (TypeError, ValueError):
            active_tasks = None
        comfyui = health.get("comfyui", [])
        if not isinstance(comfyui, list):
            comfyui = []
        instances = "、".join(str(item).rsplit(":", 1)[-1] for item in comfyui)
        preflight = _summarize_preflight(health)
        if preflight.available:
            preflight_text = (
                f"通过 {preflight.passed} · 检查中 {preflight.checking} · 失败 {preflight.failed}"
            )
        else:
            preflight_text = "检查中"
        active_text = str(active_tasks) if active_tasks is not None else "—"
        counts = health.get("instances")
        if isinstance(counts, dict):
            load_text = "/".join(str(counts.get(item, "—")) for item in comfyui) or "—"
        else:
            load_text = "—"
        metric_values = self._metric_counts(health.get("metrics"))
        self.status_var.set(
            f"● 运行中  ·  {PROXY_URL}  ·  任务 {tasks}  ·  活动任务 {active_text}"
        )
        detail = (
            f"ComfyUI {instances}  ·  实例负载 {load_text}  ·  预检 {preflight_text}"
        )
        if metric_values is not None:
            detail += (
                f"  ·  完成 {metric_values['completed']}"
                f" / 失败 {metric_values['failed']}"
                f" / 拒绝 {metric_values['rejected']}"
            )
        self.detail_var.set(detail)
        if self.last_status != "运行中":
            self.log_event(f"代理连接正常；ComfyUI 实例：{instances}")
        elif previous.failures:
            self.log_event("代理健康检查已恢复。")
        if self.last_tasks is not None and tasks != self.last_tasks:
            self.log_event(f"持久化任务记录数：{self.last_tasks} → {tasks}")
        self.last_status = "运行中"
        self.last_tasks = tasks
        if preflight.errors != self.last_preflight_errors:
            for detail in preflight.errors:
                self.log_event(f"预检失败详情：{detail}")
            if self.last_preflight_errors and not preflight.errors:
                self.log_event("预检失败详情已清除。")
            self.last_preflight_errors = preflight.errors
        if metric_values is not None:
            snapshot = (
                metric_values["accepted"],
                metric_values["reused"],
                metric_values["rejected"],
                metric_values["request_rejected"],
                metric_values["completed"],
                metric_values["failed"],
                metric_values["instance_switches"],
            )
            if self.last_metrics is not None and snapshot != self.last_metrics:
                self.log_event(
                    "指标：接收 %d · 复用 %d · 拒绝 %d（请求体 %d）"
                    " · 完成 %d · 失败 %d · 实例切换 %d" % snapshot
                )
            self.last_metrics = snapshot

    @staticmethod
    def _metric_counts(metrics: object) -> dict[str, int] | None:
        """把 health.metrics 归一化为固定键的整数映射，缺失或异常时返回 None。"""
        if not isinstance(metrics, dict):
            return None
        result: dict[str, int] = {}
        for key in (
            "accepted",
            "reused",
            "rejected",
            "request_rejected",
            "completed",
            "failed",
            "instance_switches",
        ):
            try:
                result[key] = int(metrics.get(key, 0) or 0)
            except (TypeError, ValueError):
                result[key] = 0
        return result

    @staticmethod
    def _task_row(task: dict) -> tuple[str, str, str, str, str, str]:
        """把任务记录转换为表格一行；最后一列是原始状态，用于着色。"""
        status = str(task.get("status") or "")
        labels = {
            "pending": "排队",
            "submitting": "提交中",
            "running": "运行中",
            "unknown": "未知",
            "success": "成功",
            "failed": "失败",
        }
        try:
            updated = datetime.fromtimestamp(float(task.get("updated_at") or 0))
            time_text = updated.strftime("%m-%d %H:%M:%S")
        except (TypeError, ValueError, OSError):
            time_text = "-"
        error = " ".join(str(task.get("error") or "").split())
        if len(error) > 160:
            error = error[:157] + "..."
        return (
            time_text,
            str(task.get("kind") or "-"),
            str(task.get("provider") or "-"),
            labels.get(status, status or "-"),
            error,
            status,
        )

    def _render_tasks(self, tasks: list) -> None:
        rows = [self._task_row(item) for item in tasks if isinstance(item, dict)]
        snapshot = tuple(row[:5] for row in rows)
        if snapshot == self.tasks_snapshot:
            return
        self.tasks_snapshot = snapshot
        tree = self.tasks_tree
        tree.delete(*tree.get_children())
        for row in rows:
            tags = (row[5],) if row[5] in {"failed", "success"} else ()
            tree.insert("", tk.END, values=row[:5], tags=tags)

    def _show_offline(self, error: str, previous: HealthState) -> None:
        status = "代理未运行或无法连接"
        self.status_var.set(f"○ {status}  ·  {PROXY_URL}")
        self.detail_var.set("")
        if previous.online is not False or previous.failures < 2:
            self.log_event(f"代理连续两次健康检查失败，显示离线：{error}")
        self.last_status = status
        self.last_tasks = None
        self.last_preflight_errors = ()

    def _refresh_design_status(self, record: dict) -> None:
        if not self.design_processes:
            status = "MiniMax Design：○ 未运行"
        else:
            configured = _design_record_matches(record, self.design_processes)
            launch_source = record.get("launch_source") if configured else None
            if launch_source == "console":
                if self.health_state.online is False:
                    status = "MiniMax Design：● 运行中 · 已由控制台接管，但代理离线"
                elif self.health_state.online is None:
                    status = "MiniMax Design：● 运行中 · 已由控制台接管，代理状态检查中"
                else:
                    status = "MiniMax Design：● 运行中 · 已由控制台接管"
            else:
                source = (
                    "检测到外部启动（命令行）"
                    if launch_source == "command_line"
                    else "启动来源未确认"
                )
                status = (
                    f"MiniMax Design：● 运行中 · {source}；"
                    "请完全退出 MiniMax Design 后再通过控制台启动"
                )
        self.design_status_var.set(status)
        if status != self.last_design_status:
            self.log_event(status)
            self.last_design_status = status

    def _update_buttons(self) -> None:
        management_state = tk.DISABLED if self.busy_action is not None else tk.NORMAL
        for button in (self.settings_button, self.restore_button, self.diagnostic_button):
            button.configure(state=management_state)
        if self.busy_action is not None:
            for button in (
                self.start_button,
                self.stop_button,
                self.design_button,
                self.generated_button,
            ):
                button.configure(state=tk.DISABLED)
            return
        proxy_running = self.health_state.online is True
        own_process_running = self.owned_process is not None
        self.start_button.configure(
            state=tk.DISABLED if proxy_running or own_process_running else tk.NORMAL
        )
        self.stop_button.configure(
            state=tk.NORMAL if proxy_running or own_process_running else tk.DISABLED
        )
        self.design_button.configure(state=tk.DISABLED if self.design_processes else tk.NORMAL)
        self.generated_button.configure(state=tk.NORMAL)

    def _on_close(self) -> None:
        if self.closed:
            return
        if self.busy_action is not None:
            messagebox.showinfo("操作正在进行", "请等待当前操作完成后再关闭控制台。", parent=self)
            return
        choice = messagebox.askyesnocancel(
            "关闭控制台",
            "是否同时停止代理？\n\n是：检查活动任务后停止并退出\n否：保留后台代理并退出\n取消：返回控制台",
            parent=self,
        )
        if choice is None:
            return
        if choice:
            self.close_after_stop = True
            self.stop_proxy()
            return
        self._finish_close()

    def _finish_close(self) -> None:
        if self.closed:
            return
        self.closed = True
        self.restart_after_stop = False
        self.close_after_stop = False
        for after_id in (self.refresh_after, self.events_after):
            try:
                self.after_cancel(after_id)
            except tk.TclError:
                pass
        self.commands.put(("close", 0, self.action_sequence, {}))
        if self.single_instance is not None:
            self.single_instance.close()
        self.log_event("控制台已关闭。")
        self.destroy()


def _run_proxy_child() -> None:
    import uvicorn

    from proxy import app, manager

    server = manager.config.get("server", {})
    uvicorn.run(
        app,
        host=str(server.get("host", "127.0.0.1")),
        port=int(server.get("port", 8787)),
        reload=False,
    )


def _run_design_gateway_child(arguments: list[str]) -> None:
    import design_gateway

    raise SystemExit(design_gateway.main(arguments))


if __name__ == "__main__":
    if "--proxy-child" in sys.argv:
        _run_proxy_child()
        raise SystemExit(0)
    if len(sys.argv) > 1 and sys.argv[1] == "--design-gateway":
        _run_design_gateway_child(sys.argv[2:])
    if sys.platform == "win32":
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "MiniMaxDesign.H3LocalProxy"
        )
        ctypes.windll.user32.SetProcessDPIAware()
    instance = SingleInstance(RUNTIME.paths)
    try:
        if not instance.acquire():
            instance.activate_existing()
            raise SystemExit(0)
    except (DesktopError, OSError, RuntimeError) as exc:
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror("控制台无法启动", str(exc), parent=root)
        root.destroy()
        raise SystemExit(1)
    try:
        ProxyClient(instance).mainloop()
    finally:
        instance.close()
