from __future__ import annotations

import ctypes
import json
import os
import queue
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
import urllib.request
from ctypes import wintypes
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from tkinter import scrolledtext, ttk

from design_gateway import CONSOLE_LAUNCH_TIMEOUT

ROOT = Path(__file__).resolve().parent
ICON_ICO = ROOT / "assets" / "h3_proxy.ico"
ICON_PNG = ROOT / "assets" / "h3_proxy.png"
PROXY_ENDPOINT = "127.0.0.1:8787"
PROXY_URL = f"http://{PROXY_ENDPOINT}"
LOG_DIR = ROOT / "logs"
STDOUT_LOG = LOG_DIR / "minimax_h3_proxy.stdout.log"
STDERR_LOG = LOG_DIR / "minimax_h3_proxy.stderr.log"
CLIENT_LOG = LOG_DIR / "minimax_h3_proxy.client.log"
CLIENT_LOG_BACKUP = Path(f"{CLIENT_LOG}.1")
LOG_TEXT_MAX_LINES = 2000
CLIENT_LOG_MAX_BYTES = 1024 * 1024
EVENT_BATCH_SIZE = 100
DESIGN_LAUNCH_RECORD = Path(tempfile.gettempdir()) / "minimax_h3_proxy.design.json"
DESIGN_EXE = "MiniMax Design.exe"
DESIGN_MAC_EXECUTABLES = tuple(
    root / "MiniMax Design.app" / "Contents" / "MacOS" / "MiniMax Design"
    for root in (Path("/Applications"), Path.home() / "Applications")
)
CREATE_NO_WINDOW = 0x08000000
TH32CS_SNAPPROCESS = 0x00000002
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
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
    _OpenProcess = _kernel32.OpenProcess
    _OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _OpenProcess.restype = wintypes.HANDLE
    _GetProcessTimes = _kernel32.GetProcessTimes
    _GetProcessTimes.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(wintypes.FILETIME),
        ctypes.POINTER(wintypes.FILETIME),
        ctypes.POINTER(wintypes.FILETIME),
        ctypes.POINTER(wintypes.FILETIME),
    ]
    _GetProcessTimes.restype = wintypes.BOOL
    _CloseHandle = _kernel32.CloseHandle
    _CloseHandle.argtypes = [wintypes.HANDLE]
    _CloseHandle.restype = wintypes.BOOL


def _process_start_filetime(pid: int) -> int | None:
    if sys.platform != "win32":
        return None
    handle = _OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return None
    try:
        creation = wintypes.FILETIME()
        exit_time = wintypes.FILETIME()
        kernel = wintypes.FILETIME()
        user = wintypes.FILETIME()
        if not _GetProcessTimes(
            handle,
            ctypes.byref(creation),
            ctypes.byref(exit_time),
            ctypes.byref(kernel),
            ctypes.byref(user),
        ):
            return None
        return (int(creation.dwHighDateTime) << 32) | int(creation.dwLowDateTime)
    finally:
        _CloseHandle(handle)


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
    return (
        f"{message}\n"
        "macOS 权限提示：请在“系统设置 → 隐私与安全性 → App 管理”中允许实际启动控制台的宿主应用。"
        "该权限属于宿主，不会从另一终端自动继承。授权并重启宿主后，"
        "请从已授权终端运行 ./start_console.command 重新启动控制台，再重试。"
    )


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


def _darwin_proxy_started_at(pid: int) -> float:
    if _proxy_listener_pid() != pid:
        raise RuntimeError("代理监听进程已变化，拒绝停止。")
    health = _health()
    if health.get("status") != "ok" or health.get("pid") != pid:
        raise RuntimeError("8787 端口健康信息与监听进程不一致，拒绝停止。")
    if health.get("project_root") != str(ROOT):
        raise RuntimeError("8787 端口不是本项目启动的代理，拒绝停止。")
    started_at = health.get("started_at")
    if isinstance(started_at, bool) or not isinstance(started_at, (int, float)):
        raise RuntimeError("代理健康信息缺少有效启动时间，拒绝停止。")
    return float(started_at)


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
            health = _health()
        except Exception:
            pass
        else:
            if self.process is not None and self.process.poll() is None:
                self.process_generation = generation
                message = "自有代理连接正常，继续监视该进程。"
            else:
                self.process = None
                message = "已接管现有代理的监视和停止控制。"
            self._action_result(
                "start_proxy",
                sequence,
                action_sequence,
                True,
                [message],
                self._process_info(),
                health,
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
                popen_options = {
                    "cwd": ROOT,
                    "stdout": stdout,
                    "stderr": stderr,
                    "stdin": subprocess.DEVNULL,
                    "env": {**os.environ, "PYTHONIOENCODING": "utf-8"},
                }
                if sys.platform == "win32":
                    popen_options["creationflags"] = CREATE_NO_WINDOW
                elif sys.platform == "darwin":
                    popen_options["start_new_session"] = True
                process = subprocess.Popen(
                    [sys.executable, str(ROOT / "proxy.py")],
                    **popen_options,
                )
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
                ready_health = _health()
            except Exception:
                if time.monotonic() >= deadline:
                    messages.append("代理健康检查暂未通过；后台将继续检查。")
                    break
                time.sleep(0.2)
            else:
                messages.append("代理启动后的健康检查已通过。")
                break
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
        if sys.platform == "darwin":
            self._stop_proxy_darwin(sequence, action_sequence, generation)
            return
        process = self.process
        if process is not None and process.poll() is not None:
            self.process = None
            process = None
        if process is not None:
            pid = process.pid
            self.stopping_generations.add(self.process_generation)
        else:
            pid = _proxy_listener_pid()
        if pid is None:
            self._action_result(
                "stop_proxy",
                sequence,
                action_sequence,
                True,
                ["未找到正在监听 8787 端口的代理进程。"],
                None,
            )
            return

        result = subprocess.run(
            ["taskkill", "/PID", str(pid), "/T", "/F"],
            capture_output=True,
            text=True,
            encoding="gbk",
            errors="replace",
            timeout=15,
            creationflags=CREATE_NO_WINDOW,
        )
        if result.returncode != 0:
            self._action_result(
                "stop_proxy",
                sequence,
                action_sequence,
                False,
                [f"停止代理失败：{result.stderr or result.stdout}"],
                self._process_info(),
            )
            return

        messages = [f"已停止代理进程，PID={pid}"]
        stopped = True
        if process is not None:
            try:
                process.wait(timeout=STOP_TIMEOUT)
            except subprocess.TimeoutExpired:
                stopped = False
                messages.append("代理进程尚未确认退出，请稍后重试。")
            else:
                self.process = None
        else:
            deadline = time.monotonic() + STOP_TIMEOUT
            while _proxy_listener_pid() is not None:
                if time.monotonic() >= deadline:
                    stopped = False
                    messages.append("8787 端口仍在监听，请检查代理进程。")
                    break
                time.sleep(0.2)
        self._action_result(
            "stop_proxy",
            sequence,
            action_sequence,
            stopped,
            messages,
            self._process_info(),
        )

    def _stop_proxy_darwin(
        self, sequence: int, action_sequence: int, generation: int
    ) -> None:
        process = self.process
        if process is not None and process.poll() is not None:
            self.process = None
            process = None
        if process is not None:
            pid = process.pid
            self.stopping_generations.add(self.process_generation)
            messages = [f"已向自有代理发送退出信号，PID={pid}"]
            stopped = True
            try:
                process.terminate()
                try:
                    process.wait(timeout=STOP_TIMEOUT)
                except subprocess.TimeoutExpired:
                    messages.append("代理未在退出期限内结束，仅对自有进程发送强制退出信号。")
                    process.kill()
                    process.wait(timeout=STOP_TIMEOUT)
            except ProcessLookupError:
                pass
            except (OSError, subprocess.TimeoutExpired) as exc:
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

        try:
            pid = _proxy_listener_pid()
            if pid is None:
                self._action_result(
                    "stop_proxy",
                    sequence,
                    action_sequence,
                    True,
                    ["未找到正在监听 8787 端口的代理进程。"],
                    None,
                )
                return
            started_at = _darwin_proxy_started_at(pid)
            if _darwin_proxy_started_at(pid) != started_at:
                raise RuntimeError("代理进程实例在停止前发生变化，拒绝停止。")
            os.kill(pid, signal.SIGTERM)
        except Exception as exc:
            self._action_result(
                "stop_proxy",
                sequence,
                action_sequence,
                False,
                [f"停止代理失败：{exc}"],
                None,
            )
            return

        messages = [f"已向接管的代理发送退出信号，PID={pid}"]
        stopped = True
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
        if sys.platform == "darwin":
            command = [
                sys.executable,
                str(ROOT / "design_gateway.py"),
                "--launch-source",
                "console",
            ]
            run_options = {}
        else:
            script = str(ROOT / "start_design.ps1").replace("'", "''")
            powershell_command = (
                "[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false); "
                f"& '{script}' -LaunchSource console"
            )
            command = ["powershell.exe", "-NoProfile", "-Command", powershell_command]
            run_options = {"creationflags": CREATE_NO_WINDOW}
        try:
            result = subprocess.run(
                command,
                cwd=ROOT,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=CONSOLE_LAUNCH_TIMEOUT,
                **run_options,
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
        output_dir = ROOT / "generated_files"
        try:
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
    def __init__(self) -> None:
        super().__init__()
        self.title("MiniMax Design 本地代理-控制台")
        self._window_icon = None
        if sys.platform == "win32":
            self.iconbitmap(default=str(ICON_ICO))
        else:
            self._window_icon = tk.PhotoImage(file=str(ICON_PNG))
            self.iconphoto(True, self._window_icon)
        self.geometry("1280x760")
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
        self.refresh_sequence = 0
        self.pending_refresh: int | None = None
        self.closed = False
        self.commands: queue.Queue = queue.Queue()
        self.events: queue.Queue = queue.Queue()
        self.worker = ProxyWorker(self.commands, self.events)
        self.worker_thread = threading.Thread(
            target=self.worker.run, name="proxy-client-worker", daemon=True
        )
        self._build_ui()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.log_event("控制台已启动；关闭此窗口不会停止代理。")
        self.worker_thread.start()
        self.refresh_after = self.after(200, self._schedule_refresh)
        self.events_after = self.after(50, self._drain_events)

    def _build_ui(self) -> None:
        header = ttk.Frame(self, padding=10)
        header.pack(fill=tk.X)
        self.start_button = ttk.Button(header, text="启动代理", command=self.start_proxy)
        self.start_button.pack(side=tk.LEFT)
        self.stop_button = ttk.Button(header, text="停止代理", command=self.stop_proxy, state=tk.DISABLED)
        self.stop_button.pack(side=tk.LEFT, padx=(8, 8))
        self.design_button = ttk.Button(header, text="启动 MiniMax Design", command=self.start_design)
        self.design_button.pack(side=tk.LEFT, padx=(0, 8))
        self.generated_button = ttk.Button(header, text="打开生成目录", command=self.open_generated_files)
        self.generated_button.pack(side=tk.LEFT, padx=(0, 18))
        self.status_var = tk.StringVar(value="正在检查代理状态…")
        ttk.Label(header, textvariable=self.status_var).pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.detail_var = tk.StringVar(value="")
        ttk.Label(self, textvariable=self.detail_var, padding=(10, 0)).pack(fill=tk.X)

        self.design_status_var = tk.StringVar(value="MiniMax Design：正在检查…")
        ttk.Label(self, textvariable=self.design_status_var, padding=(10, 0)).pack(fill=tk.X)

        panes = ttk.Panedwindow(self, orient=tk.HORIZONTAL)
        panes.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 6))
        runtime_frame, self.runtime_text = self._make_log_panel(panes, "运行日志")
        proxy_frame, self.proxy_text = self._make_log_panel(panes, "关键代理日志（生成 / ComfyUI / 错误）")
        panes.add(runtime_frame, weight=1)
        panes.add(proxy_frame, weight=2)

        tasks_frame = ttk.LabelFrame(self, text="最近任务", padding=5)
        tasks_frame.pack(fill=tk.X, padx=10, pady=(0, 10))
        self.tasks_tree = ttk.Treeview(
            tasks_frame,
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
        self.tasks_tree.tag_configure("failed", foreground="#d05c5c")
        self.tasks_tree.tag_configure("success", foreground="#5aa06a")
        self.tasks_tree.pack(fill=tk.X)

    @staticmethod
    def _make_log_panel(
        parent: ttk.Panedwindow, title: str
    ) -> tuple[ttk.LabelFrame, scrolledtext.ScrolledText]:
        frame = ttk.LabelFrame(parent, text=title, padding=5)
        widget = scrolledtext.ScrolledText(
            frame,
            wrap=tk.WORD,
            font=("Consolas", 10),
            state=tk.DISABLED,
            background="#101418",
            foreground="#d7dee7",
            insertbackground="#d7dee7",
        )
        widget.pack(fill=tk.BOTH, expand=True)
        return frame, widget

    @staticmethod
    def _append(widget: scrolledtext.ScrolledText, message: str) -> None:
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
        self.closed = True
        for after_id in (self.refresh_after, self.events_after):
            try:
                self.after_cancel(after_id)
            except tk.TclError:
                pass
        self.commands.put(("close", 0, self.action_sequence, {}))
        self.log_event("控制台已关闭；代理保持后台运行。")
        self.destroy()


if __name__ == "__main__":
    if sys.platform == "win32":
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "MiniMaxDesign.H3LocalProxy"
        )
        ctypes.windll.user32.SetProcessDPIAware()
    ProxyClient().mainloop()
