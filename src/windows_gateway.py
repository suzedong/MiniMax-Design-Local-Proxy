from __future__ import annotations

import argparse
import ctypes
import json
import os
import subprocess
import sys
import time
from ctypes import wintypes
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import gateway_common
import gateway_profiles
from runtime_paths import PROJECT_ID, runtime_configuration

PLATFORM = "win32"

RUNTIME = runtime_configuration()
ROOT = RUNTIME.paths.resource_dir
USER_PROFILE_PATH = RUNTIME.paths.data_dir / gateway_profiles.USER_PROFILE_FILENAME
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

PROXY_URL = gateway_common.PROXY_URL
ORIGINAL = gateway_common.ORIGINAL
PATCHED = gateway_common.PATCHED
GatewayError = gateway_common.GatewayError
PatchSpec = gateway_common.PatchSpec
sha256 = gateway_common.sha256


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


def _profile_registry() -> gateway_profiles.ProfileRegistry:
    return gateway_profiles.load_registry(
        USER_PROFILE_PATH,
        known_transform_ids=gateway_common.TRANSFORM_IDS,
    )


def _default_executable() -> Path:
    local_app_data = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    return local_app_data / "Programs" / "MiniMax Design" / "current" / EXECUTABLE_NAME


def find_installation() -> Installation:
    _require_windows()
    executable = _default_executable()
    if not executable.is_file():
        registry = _profile_registry()
        raise gateway_common.InstallationNotFound(
            f"未找到 MiniMax Design：{executable}；当前可用档案："
            f"{registry.supported_versions_text(PLATFORM)}。"
        )
    return inspect_installation(executable)


def discover_installation(executable: Path) -> Installation:
    """只识别安装结构和版本，不用档案支持范围截断状态检测。"""

    executable = executable.absolute()
    app = executable.parent
    gateway = app / "resources" / "gateway" / "dist" / "main.js"
    if (
        executable.name.casefold() != EXECUTABLE_NAME.casefold()
        or app.name != "current"
        or app.parent.name != "MiniMax Design"
        or not executable.is_file()
    ):
        raise gateway_common.InstallationNotFound(
            f"不支持的 MiniMax Design Windows 安装结构：{executable}"
        )
    if not gateway.is_file():
        raise GatewayError(f"未找到客户端网关文件：{gateway}")
    build = _read_exe_version(executable)
    parts = build.split(".")
    version = ".".join(parts[:3]) if len(parts) == 4 else ""
    if not version:
        raise GatewayError(f"无法解析客户端版本：{build!r}")
    return Installation(app, executable, gateway, version, build)


def inspect_installation(executable: Path) -> Installation:
    installation = discover_installation(executable)
    registry = _profile_registry()
    if not registry.supports(PLATFORM, installation.version, installation.build):
        detail = ""
        if registry.local_error:
            detail = f"；本地档案未生效：{registry.local_error}"
        raise GatewayError(
            "不支持的 MiniMax Design 版本："
            f"version={installation.version!r}, build={installation.build!r}；"
            f"当前可用档案：{registry.supported_versions_text(PLATFORM)}。{detail}"
        )
    return installation


IDENTITY_KEYS = (
    "schema",
    "platform",
    "version",
    "build",
    "original_sha256",
    "patched_sha256",
)


def _status_resolver(
    installation: Installation, backup_root: Path
) -> gateway_common.GatewayStatusResolver:
    return gateway_common.GatewayStatusResolver(
        platform=PLATFORM,
        registry=_profile_registry(),
        backup_root=backup_root,
        identity_keys=IDENTITY_KEYS,
        manifest_base={"schema": 1, "platform": PLATFORM},
    )


def _revalidate_installation(installation: Installation) -> Installation:
    current = discover_installation(installation.executable)
    if current.version != installation.version or current.build != installation.build:
        raise GatewayError(
            "客户端版本或 Build 在操作前发生变化（restore_blocked_upgrade）；"
            "拒绝跨 Build 恢复或写入，旧启动记录与备份均保留；请重新检测。"
        )
    if current.app != installation.app or current.gateway != installation.gateway:
        raise GatewayError("客户端版本或安装结构在操作前发生变化，拒绝修改；请重新检测。")
    return current


def _patch_spec(installation: Installation, backup_root: Path) -> PatchSpec:
    current = _revalidate_installation(installation)
    resolver = _status_resolver(current, backup_root)
    status = resolver.resolve_file(current.gateway, current.version, current.build)
    status.require_file_ready("补丁或恢复")
    assert status.profile is not None
    return resolver.patch_spec(
        current.gateway, current.version, current.build, status.profile
    )


def detect_gateway_state(
    executable: Path | None = None,
    backup_root: Path = BACKUP_ROOT,
    *,
    cached: gateway_common.GatewayStatus | None = None,
) -> gateway_common.GatewayStatus:
    if executable is None:
        if sys.platform != "win32":
            return gateway_common.GatewayStatus(
                PLATFORM,
                None,
                None,
                gateway_common.FILE_CHECK_FAILED,
                errors=("Windows 网关检测仅支持 Windows。",),
            )
        executable = _default_executable()
        if not executable.is_file():
            return gateway_common.GatewayStatus(
                PLATFORM,
                None,
                None,
                gateway_common.FILE_NOT_INSTALLED,
                errors=(f"未找到 MiniMax Design：{executable}",),
            )
    try:
        installation = discover_installation(executable)
    except gateway_common.InstallationNotFound as exc:
        return gateway_common.GatewayStatus(
            PLATFORM,
            None,
            None,
            gateway_common.FILE_NOT_INSTALLED,
            errors=(str(exc),),
        )
    except GatewayError as exc:
        return gateway_common.GatewayStatus(
            PLATFORM,
            None,
            None,
            gateway_common.FILE_CHECK_FAILED,
            errors=(str(exc),),
        )
    resolver = _status_resolver(installation, backup_root)
    return resolver.resolve(
        installation.gateway,
        installation.version,
        installation.build,
        cached=cached,
    )


def _backup_paths(installation: Installation, backup_root: Path) -> tuple[Path, Path]:
    return gateway_common.backup_paths(installation.version, installation.build, backup_root)


def apply_patch(
    installation: Installation,
    backup_root: Path = BACKUP_ROOT,
    *,
    require_backup_for_patched: bool = True,
) -> bool:
    spec = _patch_spec(installation, backup_root)
    return gateway_common.apply_patch(
        spec,
        backup_root,
        require_backup_for_patched=require_backup_for_patched,
        revalidate=lambda: _revalidate_installation(installation),
    )


def restore(installation: Installation, backup_root: Path = BACKUP_ROOT) -> bool:
    spec = _patch_spec(installation, backup_root)
    return gateway_common.restore(
        spec,
        backup_root,
        revalidate=lambda: _revalidate_installation(installation),
    )


def _prepare_current_patch() -> tuple[Installation, gateway_common.PatchCandidate, bytes]:
    _require_windows()
    installation = discover_installation(_default_executable())
    try:
        data = installation.gateway.read_bytes()
    except OSError as exc:
        raise gateway_common.GatewayError(
            f"无法读取当前客户端网关：{installation.gateway}：{exc}"
        ) from exc
    candidate, patched_data = gateway_common.make_patch_candidate(
        platform=PLATFORM,
        version=installation.version,
        build=installation.build,
        app=installation.app,
        executable=installation.executable,
        gateway=installation.gateway,
        data=data,
    )
    return installation, candidate, patched_data


def prepare_patch() -> gateway_common.PatchCandidate:
    """用户显式生成补丁时，只校验代码特征，不经过已知 Build 白名单。"""
    _, candidate, _ = _prepare_current_patch()
    return candidate


def export_patch(output_path: Path) -> tuple[gateway_common.PatchCandidate, Path]:
    _, candidate, patched_data = _prepare_current_patch()
    written = gateway_common.export_patch_file(output_path, patched_data, candidate)
    return candidate, written


def replace_candidate(
    candidate: gateway_common.PatchCandidate,
    backup_root: Path = BACKUP_ROOT,
) -> bool:
    """替换前重新发现安装并核对候选，不读取候选中的路径作为操作目标。"""
    installation = find_installation()
    gateway_common.ensure_candidate_current(
        candidate,
        platform=PLATFORM,
        version=installation.version,
        build=installation.build,
        app=installation.app,
        executable=installation.executable,
        gateway=installation.gateway,
    )
    if design_processes(installation.executable):
        raise gateway_common.GatewayError(
            "请先完全退出 MiniMax Design（包括托盘），再替换网关。"
        )
    return apply_patch(installation, backup_root)


def check_proxy_health(timeout: float = 3.0) -> dict:
    health = gateway_common.read_proxy_health(
        timeout,
        hint="请先通过控制台启动代理。",
    )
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
    record_path: Path,
    pid: int,
    token: int,
    launch_source: str,
    installation: Installation,
) -> None:
    record = gateway_common.launch_record(
        pid=pid,
        token=str(token),
        platform="win32",
        launch_source=launch_source,
        started_at=_filetime_iso(token),
        extra={
            "process_start_filetime": token,
            "pending_restore": {
                "version": installation.version,
                "build": installation.build,
            },
        },
    )
    gateway_common.write_launch_record(record_path, record)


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

    apply_patch(
        installation, backup_root, require_backup_for_patched=False
    )
    if design_processes(installation.executable):
        raise GatewayError("检测到 MiniMax Design 同时被启动，本次不再重复启动。")
    environment = {
        **os.environ,
        "CLOUD_GATEWAY_BASE_URL": PROXY_URL,
        "HILO_LOCAL_CLOUD_GATEWAY_BASE_URL": PROXY_URL,
        "HILO_VIBE_BASE_URL": PROXY_URL,
    }
    environment.pop("ELECTRON_RUN_AS_NODE", None)
    try:
        process = subprocess.Popen(
            [str(installation.executable)],
            cwd=str(installation.app),
            env=environment,
        )
        pid, token = _await_launch(process, installation, deadline)
        _write_launch_record(record_path, pid, token, launch_source, installation)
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
    operation = parser.add_mutually_exclusive_group()
    operation.add_argument(
        "--restore", action="store_true", help="恢复原始网关文件，不启动客户端"
    )
    operation.add_argument(
        "--inspect-gateway", action="store_true", help="输出统一网关状态 JSON 并退出"
    )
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
        if args.inspect_gateway:
            print(json.dumps(detect_gateway_state().to_dict(), ensure_ascii=False, sort_keys=True))
            return 0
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
