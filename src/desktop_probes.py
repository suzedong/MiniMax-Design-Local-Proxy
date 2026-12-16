from __future__ import annotations

import ctypes
import json
import os
import re
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from collections import deque
from collections.abc import Callable
from concurrent.futures import CancelledError, Future, wait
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
PROBE_QUEUE_LIMIT = PROBE_WORKER_COUNT * 2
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


def request_proxy_shutdown(
    process_start_token: int | str, *, base_url: str = PROXY_URL
) -> None:
    request = urllib.request.Request(
        f"{base_url}/__proxy/shutdown",
        data=b"",
        method="POST",
        headers={"X-Proxy-Process-Token": str(process_start_token)},
    )
    with _LOOPBACK_OPENER.open(request, timeout=2.0) as response:
        response.read()


def request_proxy_tela_action(
    process_start_token: int | str,
    action: str,
    *,
    base_url: str = PROXY_URL,
) -> dict:
    request = urllib.request.Request(
        f"{base_url}/__proxy/tela/action",
        data=json.dumps({"action": action}).encode("utf-8"),
        method="POST",
        headers={
            "X-Proxy-Process-Token": str(process_start_token),
            "Content-Type": "application/json",
        },
    )
    try:
        with _LOOPBACK_OPENER.open(request, timeout=10.0) as response:
            data = json.load(response)
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            payload = json.load(exc)
        except (ValueError, OSError):
            payload = None
        if isinstance(payload, dict) and payload.get("error"):
            detail = str(payload["error"])
        raise RuntimeError(detail or f"代理返回 HTTP {exc.code}") from exc
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        raise RuntimeError(str(exc) or exc.__class__.__name__) from exc
    if not isinstance(data, dict):
        raise RuntimeError("tela 服务接口返回值不是对象")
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
        raise RuntimeError(f"检查代理监听端口失败：netstat 返回 {result.returncode}")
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
    """守护线程池：限制排队数量，同类排队任务以新代旧，超时任务立即出队。"""

    def __init__(
        self,
        max_workers: int = PROBE_WORKER_COUNT,
        max_pending: int = PROBE_QUEUE_LIMIT,
    ) -> None:
        if max_workers < 1 or max_pending < 1:
            raise ValueError("探测线程数和排队上限必须大于零")
        self.max_workers = max_workers
        self.max_pending = max_pending
        self._jobs: deque[
            tuple[Future, Callable[[], object], str | None] | None
        ] = deque()
        self._queued: dict[str, tuple[Future, Callable[[], object], str | None]] = {}
        self._threads: list[threading.Thread] = []
        self._condition = threading.Condition()
        self._closed = False

    def submit(self, probe: Callable[[], object], key: str | None = None) -> Future:
        future: Future = Future()
        job = (future, probe, key)
        with self._condition:
            if self._closed:
                raise RuntimeError("探测线程池已关闭")
            if key is not None and key in self._queued:
                old_job = self._queued.pop(key)
                try:
                    self._jobs.remove(old_job)
                except ValueError:
                    pass
                old_job[0].cancel()
            while len(self._jobs) >= self.max_pending:
                old_job = self._jobs.popleft()
                if old_job is None:
                    continue
                old_future, _, old_key = old_job
                if old_key is not None and self._queued.get(old_key) is old_job:
                    self._queued.pop(old_key, None)
                old_future.cancel()
            self._jobs.append(job)
            if key is not None:
                self._queued[key] = job
            if len(self._threads) < self.max_workers:
                thread = threading.Thread(
                    target=self._work,
                    name=f"desktop-probe-{len(self._threads)}",
                    daemon=True,
                )
                self._threads.append(thread)
                thread.start()
            self._condition.notify()
        return future

    def cancel(self, future: Future) -> None:
        with self._condition:
            for job in tuple(self._jobs):
                if job is None or job[0] is not future:
                    continue
                try:
                    self._jobs.remove(job)
                except ValueError:
                    pass
                if job[2] is not None and self._queued.get(job[2]) is job:
                    self._queued.pop(job[2], None)
                future.cancel()
                self._condition.notify()
                return
        future.cancel()

    def _work(self) -> None:
        while True:
            with self._condition:
                while not self._jobs:
                    self._condition.wait()
                job = self._jobs.popleft()
                if job is None:
                    return
                future, _probe, key = job
                if key is not None and self._queued.get(key) is job:
                    self._queued.pop(key, None)
            if not future.set_running_or_notify_cancel():
                continue
            try:
                future.set_result(job[1]())
            except Exception as exc:
                future.set_exception(exc)

    def shutdown(self) -> None:
        with self._condition:
            if self._closed:
                return
            self._closed = True
            thread_count = len(self._threads)
            for queued in list(self._queued.values()):
                queued[0].cancel()
            self._queued.clear()
            self._jobs.clear()
            for _ in range(thread_count):
                self._jobs.append(None)
            self._condition.notify_all()


_PROBE_POOL = ProbePool()


def _run_probe(
    name: str,
    probe: Callable[[], object],
    timeout: float = PROBE_TIMEOUT_SECONDS,
    *,
    pool: ProbePool | None = None,
) -> object:
    probe_pool = pool or _PROBE_POOL
    future = probe_pool.submit(probe, key=name)
    done, _ = wait([future], timeout=timeout)
    if not done:
        probe_pool.cancel(future)
        raise TimeoutError(f"{name} 探测超过 {timeout:g} 秒")
    try:
        return future.result()
    except CancelledError as exc:
        raise RuntimeError(f"{name} 探测已被更新的请求取消") from exc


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
