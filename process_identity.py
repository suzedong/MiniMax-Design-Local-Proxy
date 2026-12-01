from __future__ import annotations

import ctypes
import os
import subprocess
import sys
from ctypes import wintypes

if sys.platform == "win32":
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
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


def _windows_process_start(pid: int) -> int:
    handle = _OpenProcess(0x1000, False, pid)
    if not handle:
        raise RuntimeError(f"无法读取进程启动时间，PID={pid}。")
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
            raise RuntimeError(f"无法读取进程启动时间，PID={pid}。")
        return (int(creation.dwHighDateTime) << 32) | int(creation.dwLowDateTime)
    finally:
        _CloseHandle(handle)


def _darwin_process_start(pid: int) -> str:
    result = subprocess.run(
        ["/bin/ps", "-p", str(pid), "-o", "lstart="],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=10,
        env={**os.environ, "LC_ALL": "C"},
    )
    token = " ".join(result.stdout.split())
    if result.returncode != 0 or not token:
        raise RuntimeError(f"无法读取进程启动时间，PID={pid}：{result.stderr.strip()}")
    return token


def process_start_token(pid: int) -> int | str:
    if sys.platform == "win32":
        return _windows_process_start(pid)
    if sys.platform == "darwin":
        return _darwin_process_start(pid)
    raise RuntimeError("当前平台不支持复核进程启动时间，已拒绝进程控制。")
