from __future__ import annotations

import argparse
import ctypes
import json
import os
import stat
import subprocess
import sys
import time
import urllib.request
from ctypes import wintypes
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from design_gateway import (
    ORIGINAL,
    PATCHED,
    PROXY_URL,
    GatewayError,
    _atomic_write,
    sha256,
)
from runtime_paths import PROJECT_ID, runtime_configuration

SUPPORTED_VERSION = "4.0.19"
SUPPORTED_BUILD = "4.0.19.176"
ORIGINAL_SHA256 = "e2f8e1b259fdc6c4fe563c5539078ae30443e33b12c84111d4461c02b02c1900"
PATCHED_SHA256 = "e0b7a67b7dc0c1837c8bc7ef288d509c32b590deafba59a7f720e5de77d45008"

RUNTIME = runtime_configuration()
ROOT = RUNTIME.paths.resource_dir
BACKUP_ROOT = RUNTIME.paths.data_dir / "design-gateway-backup"
LAUNCH_RECORD = RUNTIME.paths.design_launch_record
EXECUTABLE_NAME = "MiniMax Design.exe"
TH32CS_SNAPPROCESS = 0x00000002
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
ERROR_NO_MORE_FILES = 18
WINDOWS_EPOCH_OFFSET_100NS = 116444736000000000
LAUNCH_BUDGET = 20.0
LAUNCH_STABILITY_SECONDS = 2.0
LAUNCH_POLL_INTERVAL = 0.2


@dataclass(frozen=True)
class Installation:
    app: Path
    executable: Path
    gateway: Path
    version: str
    build: str


@dataclass(frozen=True)
class ProcessEntry:
    pid: int
    parent_pid: int
    executable_name: str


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


class VS_FIXEDFILEINFO(ctypes.Structure):
    _fields_ = [(name, wintypes.DWORD) for name in (
        "dwSignature",
        "dwStrucVersion",
        "dwFileVersionMS",
        "dwFileVersionLS",
        "dwProductVersionMS",
        "dwProductVersionLS",
        "dwFileFlagsMask",
        "dwFileFlags",
        "dwFileOS",
        "dwFileType",
        "dwFileSubtype",
        "dwFileDateMS",
        "dwFileDateLS",
    )]


def _require_windows() -> None:
    if sys.platform != "win32":
        raise GatewayError("MiniMax Design Windows 网关适配器仅支持 Windows。")


def _windows_error(action: str) -> GatewayError:
    code = ctypes.get_last_error()
    detail = ctypes.FormatError(code).strip() if code else "未知错误"
    return GatewayError(f"{action}失败（Windows 错误 {code}）：{detail}")


def _read_exe_version(executable: Path) -> str:
    _require_windows()
    try:
        version = ctypes.WinDLL("version", use_last_error=True)
    except (AttributeError, OSError) as exc:
        raise GatewayError("无法加载 Windows version.dll，拒绝识别客户端版本。") from exc
    size_api = version.GetFileVersionInfoSizeW
    size_api.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(wintypes.DWORD)]
    size_api.restype = wintypes.DWORD
    get_api = version.GetFileVersionInfoW
    get_api.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID]
    get_api.restype = wintypes.BOOL
    query_api = version.VerQueryValueW
    query_api.argtypes = [
        wintypes.LPCVOID,
        wintypes.LPCWSTR,
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.POINTER(wintypes.UINT),
    ]
    query_api.restype = wintypes.BOOL

    ignored = wintypes.DWORD()
    size = size_api(str(executable), ctypes.byref(ignored))
    if not size:
        raise _windows_error(f"读取客户端版本资源大小：{executable}")
    buffer = ctypes.create_string_buffer(size)
    if not get_api(str(executable), 0, size, buffer):
        raise _windows_error(f"读取客户端版本资源：{executable}")
    pointer = ctypes.c_void_p()
    length = wintypes.UINT()
    if not query_api(buffer, "\\", ctypes.byref(pointer), ctypes.byref(length)):
        raise _windows_error(f"查询客户端固定版本信息：{executable}")
    if not pointer.value or length.value < ctypes.sizeof(VS_FIXEDFILEINFO):
        raise GatewayError(f"客户端固定版本信息不完整：{executable}")
    info = ctypes.cast(pointer, ctypes.POINTER(VS_FIXEDFILEINFO)).contents
    if info.dwSignature != 0xFEEF04BD:
        raise GatewayError(f"客户端固定版本信息签名无效：{executable}")
    parts = (
        info.dwFileVersionMS >> 16,
        info.dwFileVersionMS & 0xFFFF,
        info.dwFileVersionLS >> 16,
        info.dwFileVersionLS & 0xFFFF,
    )
    return ".".join(str(part) for part in parts)


def find_installation() -> Installation:
    _require_windows()
    local_app_data = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    executable = local_app_data / "Programs" / "MiniMax Design" / "current" / EXECUTABLE_NAME
    if not executable.is_file():
        raise GatewayError(
            f"未找到 MiniMax Design：{executable}；仅支持 {SUPPORTED_VERSION}（{SUPPORTED_BUILD}）。"
        )
    return inspect_installation(executable)


def inspect_installation(executable: Path) -> Installation:
    executable = executable.absolute()
    app = executable.parent
    gateway = app / "resources" / "gateway" / "dist" / "main.js"
    if (
        executable.name.casefold() != EXECUTABLE_NAME.casefold()
        or app.name != "current"
        or app.parent.name != "MiniMax Design"
        or not executable.is_file()
    ):
        raise GatewayError(f"不支持的 MiniMax Design Windows 安装结构：{executable}")
    if not gateway.is_file():
        raise GatewayError(f"未找到客户端网关文件：{gateway}")
    build = _read_exe_version(executable)
    parts = build.split(".")
    version = ".".join(parts[:3]) if len(parts) == 4 else ""
    if version != SUPPORTED_VERSION or build != SUPPORTED_BUILD:
        raise GatewayError(
            "不支持的 MiniMax Design 版本："
            f"version={version!r}, build={build!r}；仅支持 {SUPPORTED_VERSION}（{SUPPORTED_BUILD}）。"
        )
    return Installation(app, executable, gateway, version, build)


def _read_gateway(installation: Installation) -> tuple[bytes, str, str]:
    data = installation.gateway.read_bytes()
    digest = sha256(data)
    if digest not in (ORIGINAL_SHA256, PATCHED_SHA256):
        raise GatewayError(
            f"客户端网关哈希不受支持，拒绝修改：{installation.gateway}\nSHA-256={digest}"
        )
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise GatewayError("客户端网关不是有效 UTF-8，拒绝修改。") from exc
    original_count = text.count(ORIGINAL)
    patched_count = text.count(PATCHED)
    expected_counts = (1, 0) if digest == ORIGINAL_SHA256 else (0, 1)
    if (original_count, patched_count) != expected_counts:
        raise GatewayError("客户端网关代码特征不唯一或不符合预期，拒绝修改。")
    return data, text, digest


def _backup_paths(installation: Installation, backup_root: Path) -> tuple[Path, Path]:
    directory = backup_root / f"{installation.version}-{installation.build}"
    return directory / "main.js.original", directory / "manifest.json"


def _manifest(installation: Installation) -> dict[str, object]:
    return {
        "schema": 1,
        "platform": "win32",
        "version": installation.version,
        "build": installation.build,
        "original_sha256": ORIGINAL_SHA256,
        "patched_sha256": PATCHED_SHA256,
        "created_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    }


def _validate_backup(
    installation: Installation, backup_root: Path
) -> tuple[Path, bytes, dict[str, object]]:
    backup, manifest_path = _backup_paths(installation, backup_root)
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        original = backup.read_bytes()
    except (OSError, ValueError) as exc:
        raise GatewayError(f"原始网关备份或元数据不可读：{backup.parent}") from exc
    if not isinstance(manifest, dict):
        raise GatewayError("原始网关备份元数据格式无效。")
    expected = _manifest(installation)
    for key in (
        "schema",
        "platform",
        "version",
        "build",
        "original_sha256",
        "patched_sha256",
    ):
        if manifest.get(key) != expected[key]:
            raise GatewayError(f"备份元数据与当前客户端不匹配，拒绝使用：{manifest_path}")
    if sha256(original) != ORIGINAL_SHA256:
        raise GatewayError(f"原始网关备份哈希校验失败：{backup}")
    return backup, original, manifest


def _ensure_backup(installation: Installation, backup_root: Path, original: bytes) -> Path:
    backup, manifest_path = _backup_paths(installation, backup_root)
    if backup.exists() or manifest_path.exists():
        _validate_backup(installation, backup_root)
        return backup
    _atomic_write(backup, original)
    try:
        manifest = _manifest(installation)
        _atomic_write(
            manifest_path,
            (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
        )
    except Exception:
        backup.unlink(missing_ok=True)
        manifest_path.unlink(missing_ok=True)
        raise
    _validate_backup(installation, backup_root)
    return backup


def _file_mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def apply_patch(installation: Installation, backup_root: Path = BACKUP_ROOT) -> bool:
    original, text, digest = _read_gateway(installation)
    if digest == PATCHED_SHA256:
        _validate_backup(installation, backup_root)
        return False

    patched = text.replace(ORIGINAL, PATCHED, 1).encode("utf-8")
    if sha256(patched) != PATCHED_SHA256:
        raise GatewayError("补丁结果哈希与已核验版本不一致，拒绝写入。")
    backup = _ensure_backup(installation, backup_root, original)
    mode = _file_mode(installation.gateway)
    if installation.gateway.read_bytes() != original:
        raise GatewayError("客户端网关在备份期间发生变化，拒绝覆盖。")
    try:
        _atomic_write(installation.gateway, patched, mode)
        written, _, written_digest = _read_gateway(installation)
        if written_digest != PATCHED_SHA256 or written != patched:
            raise GatewayError("补丁写入后回读哈希校验失败。")
        if _file_mode(installation.gateway) != mode:
            raise GatewayError("补丁写入后文件权限校验失败。")
    except Exception as exc:
        try:
            was_modified = installation.gateway.read_bytes() != original
            if was_modified:
                _atomic_write(installation.gateway, original, mode)
                restored, _, restored_digest = _read_gateway(installation)
                if restored_digest != ORIGINAL_SHA256 or restored != original:
                    raise GatewayError("回滚后的网关哈希或代码特征不一致。")
                if _file_mode(installation.gateway) != mode:
                    raise GatewayError("回滚后的文件权限不一致。")
        except Exception as rollback_error:
            raise GatewayError(
                f"补丁写入失败且自动回滚失败：{rollback_error}；原始备份：{backup}"
            ) from exc
        outcome = "已回滚原始文件" if was_modified else "原始文件未改变"
        raise GatewayError(f"补丁写入失败，{outcome}：{exc}") from exc
    return True


def restore(installation: Installation, backup_root: Path = BACKUP_ROOT) -> bool:
    current, _, digest = _read_gateway(installation)
    backup, original, _ = _validate_backup(installation, backup_root)
    if digest == ORIGINAL_SHA256:
        return False
    mode = _file_mode(installation.gateway)
    if installation.gateway.read_bytes() != current:
        raise GatewayError("客户端网关在恢复前发生变化，拒绝覆盖。")
    try:
        _atomic_write(installation.gateway, original, mode)
        restored, _, restored_digest = _read_gateway(installation)
        if restored_digest != ORIGINAL_SHA256 or restored != original:
            raise GatewayError("恢复后的网关哈希或代码特征不一致。")
        if _file_mode(installation.gateway) != mode:
            raise GatewayError("恢复后的文件权限不一致。")
    except Exception as exc:
        raise GatewayError(
            f"恢复写入或回读复核失败；原始备份仍保留在：{backup}：{exc}"
        ) from exc
    return True


def check_proxy_health(timeout: float = 3.0) -> dict:
    try:
        with urllib.request.urlopen(f"{PROXY_URL}/__proxy/health", timeout=timeout) as response:
            health = json.load(response)
    except Exception as exc:
        raise GatewayError(
            f"本地代理未响应：{PROXY_URL}/__proxy/health。请先通过控制台启动代理。"
        ) from exc
    if not isinstance(health, dict) or health.get("status") != "ok":
        raise GatewayError("本地代理健康检查异常。")
    if (
        health.get("project_id") != PROJECT_ID
        or health.get("instance_id") != RUNTIME.paths.instance_id
    ):
        raise GatewayError("8787 端口不是当前安装实例启动的代理，拒绝启动客户端。")
    return health


_KERNEL32 = None


def _kernel32():
    global _KERNEL32
    _require_windows()
    if _KERNEL32 is not None:
        return _KERNEL32
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    except (AttributeError, OSError) as exc:
        raise GatewayError("无法加载 Windows kernel32.dll，无法检查客户端进程。") from exc
    kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    kernel32.Process32FirstW.restype = wintypes.BOOL
    kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    kernel32.Process32NextW.restype = wintypes.BOOL
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD),
    ]
    kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
    kernel32.GetProcessTimes.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(wintypes.FILETIME),
        ctypes.POINTER(wintypes.FILETIME),
        ctypes.POINTER(wintypes.FILETIME),
        ctypes.POINTER(wintypes.FILETIME),
    ]
    kernel32.GetProcessTimes.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL
    _KERNEL32 = kernel32
    return kernel32


def _filetime_value(value: wintypes.FILETIME) -> int:
    return (int(value.dwHighDateTime) << 32) | int(value.dwLowDateTime)


def _process_details(pid: int) -> tuple[str | None, int | None]:
    kernel32 = _kernel32()
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return None, None
    try:
        buffer = ctypes.create_unicode_buffer(32768)
        size = wintypes.DWORD(len(buffer))
        path = (
            buffer.value
            if kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size))
            else None
        )
        creation = wintypes.FILETIME()
        exit_time = wintypes.FILETIME()
        kernel = wintypes.FILETIME()
        user = wintypes.FILETIME()
        token = (
            _filetime_value(creation)
            if kernel32.GetProcessTimes(
                handle,
                ctypes.byref(creation),
                ctypes.byref(exit_time),
                ctypes.byref(kernel),
                ctypes.byref(user),
            )
            else None
        )
        return path, token
    finally:
        kernel32.CloseHandle(handle)


def _process_start_filetime(pid: int, handle: int | None = None) -> int | None:
    if handle is None:
        return _process_details(pid)[1]
    kernel32 = _kernel32()
    creation = wintypes.FILETIME()
    exit_time = wintypes.FILETIME()
    kernel = wintypes.FILETIME()
    user = wintypes.FILETIME()
    if not kernel32.GetProcessTimes(
        handle,
        ctypes.byref(creation),
        ctypes.byref(exit_time),
        ctypes.byref(kernel),
        ctypes.byref(user),
    ):
        return None
    return _filetime_value(creation)


def _enumerate_processes() -> list[ProcessEntry]:
    kernel32 = _kernel32()
    snapshot = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not snapshot or snapshot == ctypes.c_void_p(-1).value:
        raise _windows_error("创建进程快照")
    entry = PROCESSENTRY32W()
    entry.dwSize = ctypes.sizeof(entry)
    processes: list[ProcessEntry] = []
    try:
        ctypes.set_last_error(0)
        if not kernel32.Process32FirstW(snapshot, ctypes.byref(entry)):
            if ctypes.get_last_error() == ERROR_NO_MORE_FILES:
                return []
            raise _windows_error("读取进程快照")
        while True:
            processes.append(
                ProcessEntry(
                    int(entry.th32ProcessID),
                    int(entry.th32ParentProcessID),
                    entry.szExeFile,
                )
            )
            ctypes.set_last_error(0)
            if not kernel32.Process32NextW(snapshot, ctypes.byref(entry)):
                code = ctypes.get_last_error()
                if code not in (0, ERROR_NO_MORE_FILES):
                    raise _windows_error("遍历进程快照")
                break
    finally:
        kernel32.CloseHandle(snapshot)
    return processes


def _same_path(left: str | Path, right: str | Path) -> bool:
    return os.path.normcase(os.path.normpath(os.path.abspath(left))) == os.path.normcase(
        os.path.normpath(os.path.abspath(right))
    )


def design_processes(executable: Path) -> dict[int, int | None]:
    candidates: dict[int, tuple[ProcessEntry, int | None]] = {}
    for entry in _enumerate_processes():
        if entry.executable_name.casefold() != executable.name.casefold():
            continue
        path, token = _process_details(entry.pid)
        if path is not None and not _same_path(path, executable):
            continue
        candidates[entry.pid] = (entry, token)
    return {
        pid: token
        for pid, (entry, token) in candidates.items()
        if entry.parent_pid not in candidates
    }


def _filetime_iso(token: int) -> str:
    seconds, fraction = divmod(token - WINDOWS_EPOCH_OFFSET_100NS, 10_000_000)
    base = datetime.fromtimestamp(seconds, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    return f"{base}.{fraction:07d}Z"


def _write_launch_record(
    record_path: Path, pid: int, token: int, launch_source: str
) -> None:
    record = {
        "pid": pid,
        "started_at": _filetime_iso(token),
        "process_start_token": str(token),
        "process_start_filetime": token,
        "proxy_url": PROXY_URL,
        "platform": "win32",
        "launch_source": launch_source,
    }
    _atomic_write(record_path, json.dumps(record, ensure_ascii=False).encode("utf-8"))


def _await_launch(
    process: subprocess.Popen,
    installation: Installation,
    deadline: float,
) -> tuple[int, int]:
    """有界确认新进程持续存活并复核启动身份，避免 Popen 返回即判定成功。"""
    token = _process_start_filetime(process.pid, getattr(process, "_handle", None))
    if token is None:
        raise GatewayError("无法读取新客户端进程的真实启动 FILETIME。")
    started = time.monotonic()
    while True:
        code = process.poll()
        if code is not None:
            raise GatewayError(
                f"客户端启动后立即退出（退出码 {code}），未保持运行。"
            )
        if time.monotonic() - started >= LAUNCH_STABILITY_SECONDS:
            processes = design_processes(installation.executable)
            if processes.get(process.pid) != token:
                raise GatewayError(
                    f"客户端进程 {process.pid} 身份复核失败："
                    "进程列表中没有匹配的启动时间。"
                )
            return process.pid, token
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise GatewayError(f"MiniMax Design 启动超过 {LAUNCH_BUDGET:g} 秒总预算")
        time.sleep(min(LAUNCH_POLL_INTERVAL, remaining))


def launch(
    installation: Installation,
    backup_root: Path = BACKUP_ROOT,
    record_path: Path = LAUNCH_RECORD,
    launch_source: str = "command_line",
) -> int:
    _require_windows()
    deadline = time.monotonic() + LAUNCH_BUDGET
    check_proxy_health(timeout=3.0)
    if design_processes(installation.executable):
        raise GatewayError("MiniMax Design 已在运行。请先完全退出（包括托盘），再重新启动。")

    apply_patch(installation, backup_root)
    if design_processes(installation.executable):
        raise GatewayError("检测到 MiniMax Design 同时被启动，本次不再重复启动。")
    environment = {
        **os.environ,
        "CLOUD_GATEWAY_BASE_URL": PROXY_URL,
        "HILO_LOCAL_CLOUD_GATEWAY_BASE_URL": PROXY_URL,
    }
    environment.pop("ELECTRON_RUN_AS_NODE", None)
    try:
        process = subprocess.Popen(
            [str(installation.executable)],
            cwd=str(installation.app),
            env=environment,
        )
        pid, token = _await_launch(process, installation, deadline)
        _write_launch_record(record_path, pid, token, launch_source)
        return pid
    except Exception as exc:
        try:
            processes = design_processes(installation.executable)
        except Exception as check_error:
            raise GatewayError(
                f"客户端启动失败，且无法确认进程状态：{exc}；{check_error}；未自动恢复网关"
            ) from exc
        if processes:
            raise GatewayError(f"客户端已启动，但启动身份确认失败：{exc}") from exc
        try:
            restore(installation, backup_root)
        except Exception as restore_error:
            raise GatewayError(f"客户端启动失败：{exc}；自动恢复也失败：{restore_error}") from exc
        raise GatewayError(f"客户端启动失败，已恢复原始网关文件：{exc}") from exc


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="MiniMax Design Windows 本地网关适配器")
    parser.add_argument("--restore", action="store_true", help="恢复原始网关文件，不启动客户端")
    parser.add_argument(
        "--launch-source",
        choices=("command_line", "console"),
        default="command_line",
        help="记录启动来源，供控制台显示接管状态",
    )
    args = parser.parse_args(argv)
    if sys.platform != "win32":
        parser.error("此适配器仅支持 Windows。")
    try:
        installation = find_installation()
        if args.restore:
            if design_processes(installation.executable):
                raise GatewayError("请先完全退出 MiniMax Design，再执行恢复。")
            changed = restore(installation)
            print("已恢复原始客户端网关。" if changed else "客户端网关已经是原始版本。")
            print(f"SHA-256={sha256(installation.gateway.read_bytes())}")
        else:
            pid = launch(installation, launch_source=args.launch_source)
            print(f"MiniMax Design 已启动，PID={pid}")
            print(f"CLOUD_GATEWAY_BASE_URL={PROXY_URL}")
            print(f"HILO_LOCAL_CLOUD_GATEWAY_BASE_URL={PROXY_URL}")
        return 0
    except Exception as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
