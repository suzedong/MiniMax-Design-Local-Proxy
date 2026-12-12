from __future__ import annotations

import argparse
import json
import os
import plistlib
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import gateway_common
import gateway_profiles
from runtime_paths import PROJECT_ID, runtime_configuration

RUNTIME = runtime_configuration()
ROOT = RUNTIME.paths.resource_dir
PLATFORM = "darwin"
USER_PROFILE_PATH = RUNTIME.paths.data_dir / gateway_profiles.USER_PROFILE_FILENAME
SUPPORTED_BUNDLE_ID = "com.minimax.hub"
BACKUP_ROOT = Path.home() / "Library" / "Application Support" / "MiniMaxDesignLocalProxy"
LAUNCH_RECORD = RUNTIME.paths.design_launch_record
LAUNCH_BUDGET = 30.0
LAUNCH_CLEANUP_GRACE = 5.0
CONSOLE_LAUNCH_TIMEOUT = LAUNCH_BUDGET + LAUNCH_CLEANUP_GRACE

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
    bundle_id: str
    version: str
    build: str


def _profile_registry() -> gateway_profiles.ProfileRegistry:
    return gateway_profiles.load_registry(
        USER_PROFILE_PATH,
        known_transform_ids=gateway_common.TRANSFORM_IDS,
    )


def _find_application() -> Path | None:
    candidates = (
        Path("/Applications/MiniMax Design.app"),
        Path.home() / "Applications" / "MiniMax Design.app",
    )
    return next((app for app in candidates if app.is_dir()), None)


def find_installation() -> Installation:
    app = _find_application()
    if app is None:
        registry = _profile_registry()
        raise gateway_common.InstallationNotFound(
            "未找到 MiniMax Design.app；当前可用档案："
            f"{registry.supported_versions_text(PLATFORM)}。"
        )
    return inspect_installation(app)


def discover_installation(app: Path) -> Installation:
    """只识别安装结构和版本，不用档案支持范围截断状态检测。"""

    app = app.absolute()
    if not app.is_dir():
        raise gateway_common.InstallationNotFound(f"未找到 MiniMax Design.app：{app}")
    try:
        with (app / "Contents" / "Info.plist").open("rb") as stream:
            info = plistlib.load(stream)
    except (OSError, ValueError) as exc:
        raise GatewayError(f"无法读取客户端 Info.plist：{app}") from exc
    version = info.get("CFBundleShortVersionString")
    build = info.get("CFBundleVersion")
    bundle_id = info.get("CFBundleIdentifier")
    executable_name = info.get("CFBundleExecutable")
    if bundle_id != SUPPORTED_BUNDLE_ID or executable_name != "MiniMax Design":
        raise gateway_common.InstallationNotFound(
            "不支持的 MiniMax Design 版本或结构："
            f"version={version!r}, build={build!r}, bundle={bundle_id!r}。"
        )
    if not isinstance(version, str) or not version or not isinstance(build, str) or not build:
        raise GatewayError(
            f"客户端版本信息无效：version={version!r}, build={build!r}"
        )
    executable = app / "Contents" / "MacOS" / executable_name
    gateway = app / "Contents" / "Resources" / "gateway" / "dist" / "main.js"
    if not executable.is_file() or not os.access(executable, os.X_OK):
        raise GatewayError(f"客户端主程序不存在或不可执行：{executable}")
    if not gateway.is_file():
        raise GatewayError(f"未找到客户端网关文件：{gateway}")
    return Installation(app, executable, gateway, bundle_id, version, build)


def inspect_installation(app: Path) -> Installation:
    installation = discover_installation(app)
    registry = _profile_registry()
    if not registry.supports(PLATFORM, installation.version, installation.build):
        detail = ""
        if registry.local_error:
            detail = f"；本地档案未生效：{registry.local_error}"
        raise GatewayError(
            "不支持的 MiniMax Design 版本或结构："
            f"version={installation.version!r}, build={installation.build!r}, "
            f"bundle={installation.bundle_id!r}。"
            f"当前可用档案：{registry.supported_versions_text(PLATFORM)}。{detail}"
        )
    return installation


IDENTITY_KEYS = (
    "schema",
    "bundle_id",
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
        manifest_base={"schema": 1, "bundle_id": installation.bundle_id},
    )


def _revalidate_installation(installation: Installation) -> Installation:
    current = discover_installation(installation.app)
    if current.version != installation.version or current.build != installation.build:
        raise GatewayError(
            "客户端版本或 Build 在操作前发生变化（restore_blocked_upgrade）；"
            "拒绝跨 Build 恢复或写入，旧启动记录与备份均保留；请重新检测。"
        )
    if (
        current.bundle_id != installation.bundle_id
        or current.gateway != installation.gateway
    ):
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
    app: Path | None = None,
    backup_root: Path = BACKUP_ROOT,
    *,
    cached: gateway_common.GatewayStatus | None = None,
) -> gateway_common.GatewayStatus:
    if app is None:
        app = _find_application()
        if app is None:
            return gateway_common.GatewayStatus(
                PLATFORM,
                None,
                None,
                gateway_common.FILE_NOT_INSTALLED,
                errors=("未找到 MiniMax Design.app。",),
            )
    try:
        installation = discover_installation(app)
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
    app = _find_application()
    if app is None:
        raise gateway_common.InstallationNotFound("未找到 MiniMax Design.app。")
    installation = discover_installation(app)
    try:
        data = installation.gateway.read_bytes()
    except OSError as exc:
        raise GatewayError(f"无法读取当前客户端网关：{installation.gateway}：{exc}") from exc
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
        raise GatewayError("请先完全退出 MiniMax Design（包括托盘），再替换网关。")
    return apply_patch(installation, backup_root)


def check_proxy_health(timeout: float = 3.0) -> dict:
    health = gateway_common.read_proxy_health(
        timeout,
        hint="请先通过控制台启动代理；无界面运行时可使用 ./scripts/start_proxy.command。",
    )
    if (
        health.get("project_id") != PROJECT_ID
        or health.get("instance_id") != RUNTIME.paths.instance_id
        or health.get("project_root") != str(ROOT)
    ):
        raise GatewayError("8787 端口不是当前项目或安装实例启动的代理，拒绝启动客户端。")
    return health


def design_processes(executable: Path, timeout: float = 10.0) -> dict[int, str]:
    result = subprocess.run(
        ["/bin/ps", "-axo", "pid=,lstart=,command="],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        env={**os.environ, "LC_ALL": "C"},
    )
    if result.returncode != 0:
        raise GatewayError(f"检查 MiniMax Design 进程失败：{result.stderr.strip()}")
    processes: dict[int, str] = {}
    command_prefix = str(executable)
    for line in result.stdout.splitlines():
        columns = line.strip().split(None, 6)
        if len(columns) != 7:
            continue
        command = columns[6].strip()
        if "--type=" in command or not (
            command == command_prefix or command.startswith(command_prefix + " ")
        ):
            continue
        try:
            pid = int(columns[0])
        except ValueError:
            continue
        processes[pid] = " ".join(columns[1:6])
    return processes


def _write_launch_record(
    record_path: Path,
    pid: int,
    token: str,
    launch_source: str,
    installation: Installation,
) -> None:
    record = gateway_common.launch_record(
        pid=pid,
        token=token,
        platform="darwin",
        launch_source=launch_source,
        extra={
            "pending_restore": {
                "version": installation.version,
                "build": installation.build,
            }
        },
    )
    gateway_common.write_launch_record(record_path, record)


def _launch_remaining(deadline: float) -> float:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise GatewayError(f"MiniMax Design 启动超过 {LAUNCH_BUDGET:g} 秒总预算")
    return remaining


def _launch_operation_timeout(deadline: float, limit: float) -> float:
    return min(limit, _launch_remaining(deadline))


def launch(
    installation: Installation,
    backup_root: Path = BACKUP_ROOT,
    record_path: Path = LAUNCH_RECORD,
    launch_source: str = "command_line",
) -> int:
    deadline = time.monotonic() + LAUNCH_BUDGET
    check_proxy_health(timeout=_launch_operation_timeout(deadline, 3.0))
    if design_processes(
        installation.executable, timeout=_launch_operation_timeout(deadline, 10.0)
    ):
        raise GatewayError("MiniMax Design 已在运行。请先完全退出（包括托盘），再重新启动。")

    apply_patch(
        installation, backup_root, require_backup_for_patched=False
    )
    if design_processes(
        installation.executable, timeout=_launch_operation_timeout(deadline, 10.0)
    ):
        raise GatewayError("检测到 MiniMax Design 同时被启动，本次不再重复启动。")
    command = [
        "/usr/bin/open",
        "-n",
        "--env",
        f"CLOUD_GATEWAY_BASE_URL={PROXY_URL}",
        "--env",
        f"HILO_LOCAL_CLOUD_GATEWAY_BASE_URL={PROXY_URL}",
        "--env",
        f"HILO_VIBE_BASE_URL={PROXY_URL}",
        str(installation.app),
    ]
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=_launch_operation_timeout(deadline, 15.0),
        )
        if result.returncode != 0:
            raise GatewayError(result.stderr.strip() or result.stdout.strip() or "open 启动失败")
        while True:
            processes = design_processes(
                installation.executable,
                timeout=_launch_operation_timeout(deadline, 10.0),
            )
            if len(processes) == 1:
                pid, token = next(iter(processes.items()))
                _write_launch_record(record_path, pid, token, launch_source, installation)
                return pid
            if len(processes) > 1:
                raise GatewayError(f"检测到多个新客户端主进程，无法记录启动身份：{sorted(processes)}")
            time.sleep(min(0.2, _launch_remaining(deadline)))
    except Exception as exc:
        cleanup_deadline = deadline + LAUNCH_CLEANUP_GRACE
        try:
            processes = design_processes(
                installation.executable,
                timeout=min(10.0, _launch_remaining(cleanup_deadline)),
            )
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
    parser = argparse.ArgumentParser(description="MiniMax Design macOS 本地网关适配器")
    operation = parser.add_mutually_exclusive_group()
    operation.add_argument(
        "--restore", action="store_true", help="恢复原始网关文件，不启动客户端"
    )
    operation.add_argument(
        "--inspect-gateway", action="store_true", help="输出统一网关状态 JSON 并退出"
    )
    operation.add_argument(
        "--prepare-patch", action="store_true", help=argparse.SUPPRESS
    )
    operation.add_argument("--export-patch", metavar="PATH", help=argparse.SUPPRESS)
    operation.add_argument("--replace-patch", metavar="JSON", help=argparse.SUPPRESS)
    parser.add_argument(
        "--launch-source",
        choices=("command_line", "console"),
        default="command_line",
        help="记录启动来源，供控制台显示接管状态",
    )
    args = parser.parse_args(argv)
    if sys.platform != "darwin":
        parser.error("此适配器仅支持 macOS；Windows 请使用 .\\scripts\\start_design.ps1。")
    try:
        if args.inspect_gateway:
            print(json.dumps(detect_gateway_state().to_dict(), ensure_ascii=False, sort_keys=True))
            return 0
        if args.prepare_patch:
            candidate = prepare_patch()
            print(json.dumps(candidate.to_dict(), ensure_ascii=False, sort_keys=True))
            return 0
        if args.export_patch is not None:
            candidate, output_path = export_patch(Path(args.export_patch))
            print(json.dumps({
                "candidate": candidate.to_dict(),
                "output_path": str(output_path),
            }, ensure_ascii=False, sort_keys=True))
            return 0
        if args.replace_patch is not None:
            candidate = gateway_common.PatchCandidate.from_dict(
                json.loads(args.replace_patch)
            )
            changed = replace_candidate(candidate)
            print(json.dumps({
                "changed": changed,
                "candidate": candidate.to_dict(),
            }, ensure_ascii=False, sort_keys=True))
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
