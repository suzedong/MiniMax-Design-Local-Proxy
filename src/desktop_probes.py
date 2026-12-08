from __future__ import annotations

import ctypes
import json
import os
import queue
import re
import subprocess
import sys
import threading
import urllib.request
from collections.abc import Callable
from concurrent.futures import Future, wait
from ctypes import wintypes
from datetime import datetime, timezone
from pathlib import Path

from process_identity import process_start_token
from runtime_paths import runtime_configuration

PROXY_ENDPOINT = "127.0.0.1:8787"
PROXY_URL = f"http://{PROXY_ENDPOINT}"
# 回环控制请求不能继承会失效的系统或环境代理；全局 urlopen 会缓存首次代理配置。
_LOOPBACK_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
PROBE_TIMEOUT_SECONDS = 4.0
PROBE_WORKER_COUNT = 5
DESIGN_LAUNCH_RECORD = runtime_configuration().paths.design_launch_record
DESIGN_EXE = "MiniMax Design.exe"
DESIGN_MAC_EXECUTABLES = tuple(
    root / "MiniMax Design.app" / "Contents" / "MacOS" / "MiniMax Design"
    for root in (Path("/Applications"), Path.home() / "Applications")
)
CREATE_NO_WINDOW = 0x08000000
TH32CS_SNAPPROCESS = 0x00000002
WINDOWS_EPOCH_OFFSET_100NS = 116444736000000000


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


def _design_launch_record() -> dict:
    try:
        with DESIGN_LAUNCH_RECORD.open("r", encoding="utf-8-sig") as stream:
            data = json.load(stream)
    except FileNotFoundError:
        return {}
    except ValueError as exc:
        raise RuntimeError(f"Design 启动记录不是有效 JSON：{exc}") from exc
    if not isinstance(data, dict):
        raise RuntimeError("Design 启动记录顶层必须是对象")
    return data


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


def _process_start_filetime(pid: int) -> int | None:
    if sys.platform != "win32":
        return None
    try:
        token = process_start_token(pid)
    except (OSError, RuntimeError):
        return None
    return token if isinstance(token, int) else None


def _health() -> dict:
    with _LOOPBACK_OPENER.open(
        f"{PROXY_URL}/__proxy/health", timeout=1.5
    ) as response:
        data = json.load(response)
    if not isinstance(data, dict):
        raise ValueError("健康接口返回值不是对象")
    return data


def _recent_tasks(limit: int = 8) -> list[dict]:
    with _LOOPBACK_OPENER.open(
        f"{PROXY_URL}/__proxy/tasks?limit={limit}", timeout=1.5
    ) as response:
        data = json.load(response)
    tasks = data.get("tasks") if isinstance(data, dict) else None
    if not isinstance(tasks, list):
        raise ValueError("最近任务响应缺少 tasks 数组")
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


class ProbePool:
    """有界守护线程池：复用探测线程，且退出时不等待卡住的探测。"""

    def __init__(self, max_workers: int = PROBE_WORKER_COUNT) -> None:
        self.max_workers = max_workers
        self._jobs: queue.Queue[tuple[Future, Callable[[], object]] | None] = queue.Queue()
        self._threads: list[threading.Thread] = []
        self._lock = threading.Lock()
        self._closed = False

    def submit(self, probe: Callable[[], object]) -> Future:
        future: Future = Future()
        with self._lock:
            if self._closed:
                raise RuntimeError("探测线程池已关闭")
            if len(self._threads) < self.max_workers:
                thread = threading.Thread(
                    target=self._work,
                    name=f"desktop-probe-{len(self._threads)}",
                    daemon=True,
                )
                self._threads.append(thread)
                thread.start()
        self._jobs.put((future, probe))
        return future

    def _work(self) -> None:
        while True:
            job = self._jobs.get()
            if job is None:
                return
            future, probe = job
            if not future.set_running_or_notify_cancel():
                continue
            try:
                future.set_result(probe())
            except Exception as exc:
                future.set_exception(exc)

    def shutdown(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            thread_count = len(self._threads)
        for _ in range(thread_count):
            self._jobs.put(None)


_PROBE_POOL = ProbePool()


def _run_probe(
    name: str,
    probe: Callable[[], object],
    timeout: float = PROBE_TIMEOUT_SECONDS,
    *,
    pool: ProbePool | None = None,
) -> object:
    future = (pool or _PROBE_POOL).submit(probe)
    done, _ = wait([future], timeout=timeout)
    if not done:
        raise TimeoutError(f"{name} 探测超过 {timeout:g} 秒")
    return future.result()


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
