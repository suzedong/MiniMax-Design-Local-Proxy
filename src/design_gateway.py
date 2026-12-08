from __future__ import annotations

import argparse
import os
import plistlib
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import gateway_common
from runtime_paths import runtime_configuration

RUNTIME = runtime_configuration()
ROOT = RUNTIME.paths.resource_dir
SUPPORTED_VERSION = "4.0.19"
SUPPORTED_BUILD = "4.0.19.176"
SUPPORTED_BUNDLE_ID = "com.minimax.hub"
BACKUP_ROOT = Path.home() / "Library" / "Application Support" / "MiniMaxDesignLocalProxy"
LAUNCH_RECORD = RUNTIME.paths.design_launch_record
LAUNCH_BUDGET = 30.0
LAUNCH_CLEANUP_GRACE = 5.0
CONSOLE_LAUNCH_TIMEOUT = LAUNCH_BUDGET + LAUNCH_CLEANUP_GRACE

PROXY_URL = gateway_common.PROXY_URL
ORIGINAL = gateway_common.ORIGINAL
PATCHED = gateway_common.PATCHED
ORIGINAL_SHA256 = "e2f8e1b259fdc6c4fe563c5539078ae30443e33b12c84111d4461c02b02c1900"
PATCHED_SHA256 = "e0b7a67b7dc0c1837c8bc7ef288d509c32b590deafba59a7f720e5de77d45008"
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


def find_installation() -> Installation:
    candidates = (
        Path("/Applications/MiniMax Design.app"),
        Path.home() / "Applications" / "MiniMax Design.app",
    )
    for app in candidates:
        if app.is_dir():
            return inspect_installation(app)
    raise GatewayError(
        f"未找到 MiniMax Design.app；仅支持 macOS {SUPPORTED_VERSION}（{SUPPORTED_BUILD}）。"
    )


def inspect_installation(app: Path) -> Installation:
    app = app.absolute()
    try:
        with (app / "Contents" / "Info.plist").open("rb") as stream:
            info = plistlib.load(stream)
    except (OSError, ValueError) as exc:
        raise GatewayError(f"无法读取客户端 Info.plist：{app}") from exc
    version = info.get("CFBundleShortVersionString")
    build = info.get("CFBundleVersion")
    bundle_id = info.get("CFBundleIdentifier")
    executable_name = info.get("CFBundleExecutable")
    if (version, build, bundle_id, executable_name) != (
        SUPPORTED_VERSION,
        SUPPORTED_BUILD,
        SUPPORTED_BUNDLE_ID,
        "MiniMax Design",
    ):
        raise GatewayError(
            "不支持的 MiniMax Design 版本或结构："
            f"version={version!r}, build={build!r}, bundle={bundle_id!r}。"
            f"仅支持 {SUPPORTED_VERSION}（{SUPPORTED_BUILD}）。"
        )
    executable = app / "Contents" / "MacOS" / executable_name
    gateway = app / "Contents" / "Resources" / "gateway" / "dist" / "main.js"
    if not executable.is_file() or not os.access(executable, os.X_OK):
        raise GatewayError(f"客户端主程序不存在或不可执行：{executable}")
    if not gateway.is_file():
        raise GatewayError(f"未找到客户端网关文件：{gateway}")
    return Installation(app, executable, gateway, bundle_id, version, build)


def _manifest(installation: Installation) -> dict[str, object]:
    return {
        "schema": 1,
        "bundle_id": installation.bundle_id,
        "version": installation.version,
        "build": installation.build,
        "original_sha256": ORIGINAL_SHA256,
        "patched_sha256": PATCHED_SHA256,
        "created_at": gateway_common.timestamp(),
    }


def _patch_spec(installation: Installation) -> PatchSpec:
    return PatchSpec(
        gateway=installation.gateway,
        version=installation.version,
        build=installation.build,
        original_sha256=ORIGINAL_SHA256,
        patched_sha256=PATCHED_SHA256,
        manifest=_manifest(installation),
        identity_keys=(
            "schema",
            "bundle_id",
            "version",
            "build",
            "original_sha256",
            "patched_sha256",
        ),
    )


def _backup_paths(installation: Installation, backup_root: Path) -> tuple[Path, Path]:
    return gateway_common.backup_paths(installation.version, installation.build, backup_root)


def apply_patch(installation: Installation, backup_root: Path = BACKUP_ROOT) -> bool:
    return gateway_common.apply_patch(_patch_spec(installation), backup_root)


def restore(installation: Installation, backup_root: Path = BACKUP_ROOT) -> bool:
    return gateway_common.restore(_patch_spec(installation), backup_root)


def check_proxy_health(timeout: float = 3.0) -> dict:
    health = gateway_common.read_proxy_health(
        timeout,
        hint="请先通过控制台启动代理；无界面运行时可使用 ./scripts/start_proxy.command。",
    )
    if health.get("project_root") != str(ROOT):
        raise GatewayError("8787 端口不是本项目启动的代理，拒绝启动客户端。")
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
    record_path: Path, pid: int, token: str, launch_source: str
) -> None:
    record = gateway_common.launch_record(
        pid=pid,
        token=token,
        platform="darwin",
        launch_source=launch_source,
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

    apply_patch(installation, backup_root)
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
                _write_launch_record(record_path, pid, token, launch_source)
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
    parser.add_argument("--restore", action="store_true", help="恢复原始网关文件，不启动客户端")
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
