from __future__ import annotations

import io
import os
import sys
import threading
from pathlib import Path
from urllib.parse import urlsplit

PROXY_STDOUT_LOG_NAME = "minimax_h3_proxy.stdout.log"
PROXY_STDERR_LOG_NAME = "minimax_h3_proxy.stderr.log"
PROXY_LOG_MAX_BYTES = 4 * 1024 * 1024
PROXY_MANAGED_LOGS_ENV = "H3_PROXY_MANAGED_LOGS"


def safe_log_path(value: object) -> str:
    """只保留 URL path，避免把 query 中的标识或签名写入日志。"""
    if value is None:
        return "<unknown>"
    text = str(value).replace("\r", " ").replace("\n", " ")
    try:
        path = urlsplit(text).path
    except ValueError:
        return "<invalid-path>"
    if not path:
        return "/" if text else "<unknown>"
    return path[:300]


def safe_log_detail(value: object, limit: int = 500) -> str:
    text = str(value).replace("\r", " ").replace("\n", " ")
    if len(text) <= limit:
        return text
    return text[:limit] + "..."


class RotatingLogStream(io.TextIOBase):
    def __init__(self, path: Path, max_bytes: int = PROXY_LOG_MAX_BYTES) -> None:
        self.path = path
        self.backup_path = Path(f"{path}.1")
        self.max_bytes = max_bytes
        self._lock = threading.Lock()
        path.touch(exist_ok=True)
        self._stream = path.open("r+b", buffering=0)
        self._stream.seek(0, os.SEEK_END)
        self._size = path.stat().st_size

    @property
    def encoding(self) -> str:
        return "utf-8"

    @property
    def errors(self) -> str:
        return "replace"

    def isatty(self) -> bool:
        return False

    def writable(self) -> bool:
        return True

    def write(self, text: str) -> int:
        data = text.encode("utf-8", errors="replace")
        with self._lock:
            if self._stream is None:
                raise ValueError("I/O operation on closed log stream")
            if self._size and self._size + len(data) > self.max_bytes:
                self._rotate_locked()
            self._stream.seek(0, os.SEEK_END)
            self._stream.write(data)
            self._size += len(data)
        return len(text)

    def flush(self) -> None:
        with self._lock:
            if self._stream is not None:
                self._stream.flush()

    def close(self) -> None:
        with self._lock:
            stream = self._stream
            self._stream = None
            if stream is not None:
                stream.close()
        super().close()

    def _rotate_locked(self) -> None:
        try:
            self._stream.seek(0)
            with self.backup_path.open("wb") as backup:
                while True:
                    chunk = self._stream.read(1024 * 1024)
                    if not chunk:
                        break
                    backup.write(chunk)
            self._stream.seek(0)
            self._stream.truncate(0)
            self._size = 0
        except OSError:
            # 轮转失败不能中断代理；回到原文件末尾继续写，后续记录会再次尝试。
            self._stream.seek(0, os.SEEK_END)
            self._size = self.path.stat().st_size


def _release_standard_handle(fd: int) -> None:
    devnull = os.open(os.devnull, os.O_RDWR)
    try:
        os.dup2(devnull, fd)
    finally:
        if devnull != fd:
            os.close(devnull)


def configure_proxy_logs(logs_dir: Path, max_bytes: int = PROXY_LOG_MAX_BYTES) -> None:
    logs_dir.mkdir(parents=True, exist_ok=True)
    if sys.stdout is not None:
        sys.stdout.close()
    if sys.stderr is not None:
        sys.stderr.close()
    _release_standard_handle(1)
    _release_standard_handle(2)
    stdout = RotatingLogStream(logs_dir / PROXY_STDOUT_LOG_NAME, max_bytes)
    stderr = RotatingLogStream(logs_dir / PROXY_STDERR_LOG_NAME, max_bytes)
    sys.stdout = stdout
    sys.stderr = stderr
    sys.__stdout__ = stdout
    sys.__stderr__ = stderr
