from __future__ import annotations

import json
import os
import queue
import re
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path

import desktop_probes
import gateway_common
import gateway_profiles
from app_version import APP_VERSION
from design_gateway import CONSOLE_LAUNCH_TIMEOUT
from desktop_probes import (
    CREATE_NO_WINDOW,
    PROBE_TIMEOUT_SECONDS,
    PROXY_ENDPOINT,
    PROXY_URL,
    ProbePool,
    _design_launch_record,
    _design_processes,
    _design_record_matches,
    _health,
    _proxy_listener_pid,
    _recent_tasks,
    _run_probe,
    request_proxy_shutdown,
    request_proxy_tela_action,
)
from desktop_services import (
    DesktopError,
    DesktopSettings,
    SingleInstance,
    default_desktop_settings,
    is_internal_host,
    load_desktop_settings,
    redact_diagnostic_value,
)
from gateway_common import (
    BACKUP_AVAILABLE,
    FILE_PATCHED_READY,
    FILE_READY_STATES,
    TRANSFORM_IDS,
    launch_record_restore_warning,
    reconcile_launch_record_restore,
    write_launch_record,
)
from process_identity import process_start_token as _operating_process_start_token
from proxy_logging import (
    PROXY_MANAGED_LOGS_ENV,
    PROXY_STDERR_LOG_NAME,
    PROXY_STDOUT_LOG_NAME,
)
from runtime_paths import PROJECT_ID, runtime_configuration
from tasks import load_clear_journal, save_clear_journal
from workflows import WorkflowManager

RUNTIME = runtime_configuration()
USER_CONFIG_PATH = RUNTIME.user_config_path or RUNTIME.paths.user_config
USER_PROFILE_PATH = RUNTIME.paths.data_dir / gateway_profiles.USER_PROFILE_FILENAME
ROOT = RUNTIME.paths.resource_dir
MODULE_DIR = Path(__file__).resolve().parent
DESIGN_LAUNCH_RECORD = desktop_probes.DESIGN_LAUNCH_RECORD
DESIGN_MAC_EXECUTABLES = desktop_probes.DESIGN_MAC_EXECUTABLES
WINDOWS_EPOCH_OFFSET_100NS = desktop_probes.WINDOWS_EPOCH_OFFSET_100NS
_darwin_design_processes = desktop_probes._darwin_design_processes
LOG_DIR = RUNTIME.paths.logs_dir
STDOUT_LOG = LOG_DIR / PROXY_STDOUT_LOG_NAME
STDERR_LOG = LOG_DIR / PROXY_STDERR_LOG_NAME
CLIENT_LOG = LOG_DIR / "minimax_h3_proxy.client.log"
CLIENT_LOG_BACKUP = Path(f"{CLIENT_LOG}.1")
LOG_TEXT_MAX_LINES = 2000
CLIENT_LOG_MAX_BYTES = 1024 * 1024
CLIENT_LOG_LOCK = threading.Lock()
EVENT_BATCH_SIZE = 100
START_TIMEOUT = 15.0
STOP_TIMEOUT = 15.0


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


_PREFLIGHT_INSTANCE_FIELDS = ("instance", "url", "base_url")


def _preflight_entries(preflight: object) -> list[tuple[str, object]] | None:
    """把实例映射或列表规范化为 (实例名, 结果) 序列；其他形状返回 None。"""
    if isinstance(preflight, dict):
        return [(str(instance), result) for instance, result in preflight.items()]
    if not isinstance(preflight, list):
        return None
    entries: list[tuple[str, object]] = []
    for index, result in enumerate(preflight):
        instance: object = index
        if isinstance(result, dict):
            for key in _PREFLIGHT_INSTANCE_FIELDS:
                if result.get(key):
                    instance = result[key]
                    break
        entries.append((str(instance), result))
    return entries


def _preflight_status(result: object) -> str:
    raw_status = result.get("status", "checking") if isinstance(result, dict) else result
    return str(raw_status or "checking").casefold()


def _preflight_error(instance: str, result: object, status: str) -> str | None:
    if not isinstance(result, dict):
        return None
    detail = result.get("error") or result.get("detail") or result.get("errors")
    if not detail and status != "failed":
        return None
    if not isinstance(detail, str):
        detail = (
            json.dumps(detail, ensure_ascii=False)
            if detail is not None
            else "未提供详细错误"
        )
    return f"{instance}：{detail}"


def _summarize_preflight(health: dict) -> PreflightSummary:
    if "preflight" not in health:
        return PreflightSummary()
    preflight = health.get("preflight")
    if isinstance(preflight, dict) and "instances" in preflight:
        preflight = preflight.get("instances")
    entries = _preflight_entries(preflight)
    if entries is None:
        return PreflightSummary(available=True)

    passed = failed = 0
    errors: list[str] = []
    for instance, result in entries:
        status = _preflight_status(result)
        if status == "passed":
            passed += 1
        elif status == "failed":
            failed += 1
        error = _preflight_error(instance, result, status)
        if error is not None:
            errors.append(error)
    checking = len(entries) - passed - failed
    return PreflightSummary(True, passed, checking, failed, tuple(errors))


def _tela_status_text(health: dict) -> str | None:
    tela = health.get("tela")
    if not isinstance(tela, dict):
        return None
    if tela.get("enabled") is not True:
        return "tela 关闭"
    service = tela.get("service")
    if isinstance(service, dict) and service.get("managed") is True:
        if service.get("studio_active") is True and service.get("pid") is None:
            return "tela 让出（Tela-H3-Studio 运行中）"
        state = str(service.get("state") or "stopped")
        labels = {
            "stopped": "tela 未启动",
            "starting": "tela 启动中",
            "ready": "tela 就绪",
            "conflict": "tela 让出（Tela-H3-Studio 运行中）",
            "error": "tela 异常",
            "unconfigured": "tela 未配置目录",
        }
        return labels.get(state, "tela 状态未知")
    instances = tela.get("instances")
    if not isinstance(instances, dict) or not instances:
        return "tela 未配置节点"
    nodes = []
    for url, result in instances.items():
        if not isinstance(result, dict):
            continue
        parsed = urllib.parse.urlsplit(str(url))
        label = parsed.netloc or str(url)
        status = {"passed": "通过", "failed": "失败"}.get(
            str(result.get("preflight") or "unknown").casefold(), "未知"
        )
        nodes.append(
            f"{label} {result.get('active', '—')}"
            f"/{result.get('capacity', 1)}·{status}"
        )
    if not nodes:
        return "tela 状态未知"
    return "tela " + "、".join(nodes)


NOISY_PROXY_LOGS = (
    '"GET /__proxy/health',
    '"GET /api/v1/video/minimax-v3/tasks/',
    '"GET /api/v2/image/',
    '"GET /api/v2/audio/music/minimax/tasks/',
)
KEY_PROXY_LOGS = (
    "接管 ",
    "复用 ",
    "任务 ",
    "Design 本地查询",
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
LOG_LEVEL_PREFIX_RE = re.compile(r"^(INFO|WARNING|ERROR|CRITICAL):[\t ]+")
UVICORN_ACCESS_RE = re.compile(
    r"^(?P<level>INFO|WARNING|ERROR|CRITICAL):\s+"
    r"(?P<client>\S+) - "
    r"(?P<detail>\"(?P<method>[A-Z]+) (?P<target>\S+) HTTP/[^\"]+\" \d{3}.*)$"
)
HTTPX_REQUEST_RE = re.compile(
    r"\bHTTP Request:\s+(?P<method>[A-Z]+)\s+(?P<url>https?://\S+)\s+\"HTTP/"
)


def _is_key_request(method: str, target: str) -> bool:
    request = f'"{method} {target}'
    return any(marker in request for marker in KEY_PROXY_LOGS)


def _starts_log_record(line: str) -> bool:
    return line.startswith(("INFO:", "WARNING:", "ERROR:", "CRITICAL:")) or (
        len(line) > 23 and line[:4].isdigit() and line[4:5] == "-" and line[10:11] == " "
    )


def _diagnostic_hosts(health: object) -> tuple[str, ...]:
    """收集健康状态中配置的内网主机，供诊断导出统一替换为别名。"""
    hosts: set[str] = set()
    if isinstance(health, dict):
        for key in ("comfyui", "cloud"):
            value = health.get(key)
            values = value if isinstance(value, list) else [value]
            for item in values:
                if not isinstance(item, str) or "://" not in item:
                    continue
                host = urllib.parse.urlsplit(item).hostname
                if host and is_internal_host(host):
                    hosts.add(host)
    return tuple(hosts)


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


def _same_proxy_token_running(expected: ProxyIdentity) -> bool:
    """仅核验原 PID 的启动令牌；PID 复用或消失都视为原进程已退出。"""
    try:
        actual_token = _operating_process_start_token(expected.pid)
    except ProcessLookupError:
        return False
    if type(actual_token) is not type(expected.process_start_token):
        return False
    return actual_token == expected.process_start_token


def proxy_stop_activity_reason(health: dict) -> str | None:
    active_tasks = health.get("active_tasks")
    if isinstance(active_tasks, bool) or not isinstance(active_tasks, int) or active_tasks < 0:
        return "无法确认活动任务数量，为保护任务暂不停止代理。"
    if active_tasks > 0:
        return f"当前有 {active_tasks} 个活动任务；请等待完成后再停止代理。"
    optional_counts = (
        ("inflight_requests", "在途请求"),
        ("active_workers", "活动工作器"),
    )
    for key, label in optional_counts:
        if key not in health:
            continue
        value = health[key]
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            return f"代理{label}数量未知，为避免中断请求或清理，拒绝停止。"
        if value > 0:
            return f"代理仍有 {value} 个{label}，请等待全部结束后再停止。"
    return None


def _wait_for_proxy_exit(identity: ProxyIdentity | None, deadline: float) -> str:
    """只有监听消失且原 PID/启动令牌也消失时才确认停止。"""
    while True:
        token_running = False
        if identity is not None:
            try:
                token_running = _same_proxy_token_running(identity)
            except RuntimeError as exc:
                raise RuntimeError(f"停止后无法核验原代理 PID/启动令牌：{exc}") from exc
        listener = _proxy_listener_pid()
        if listener is None:
            if identity is None or not token_running:
                return "8787 监听已释放，原代理进程已确认退出。"
            detail = "8787 已无监听，但原代理进程仍在退出。"
        elif identity is None or listener != identity.pid:
            raise RuntimeError(
                f"停止后 8787 仍由 PID={listener} 监听，无法确认是原代理；拒绝继续重启、清理或删除。"
            )
        elif not token_running:
            raise RuntimeError(
                f"8787 仍由 PID={listener} 监听，但原进程启动令牌已消失；可能发生 PID 复用，拒绝视为停止成功。"
            )
        else:
            detail = "原代理仍在监听 8787 并退出中。"
        if time.monotonic() >= deadline:
            raise TimeoutError(f"{detail} 到达等待上限，尚未确认退出；拒绝继续重启、清理或删除。")
        time.sleep(0.2)


@dataclass
class WorkerEvent:
    kind: str
    sequence: int
    action_sequence: int
    payload: dict


@dataclass
class _StopPlan:
    """`ProxyWorker._stop_proxy` 内部使用的停止上下文，不对外暴露。"""

    process: subprocess.Popen | None = None
    own_running: bool = False
    identity: ProxyIdentity | None = None
    exit_identity: ProxyIdentity | None = None
    retained_identity: bool = False
    unverified_own: bool = False
    direct_running: bool = False
    messages: list[str] = field(default_factory=list)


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
        self.proxy_identity: ProxyIdentity | None = None
        self.process_generation = 0
        self.stopping_generations: set[int] = set()
        self.offsets = {STDOUT_LOG: 0, STDERR_LOG: 0}
        self.tracebacks = {STDOUT_LOG: False, STDERR_LOG: False}
        self.probe_pool = ProbePool()
        self.design_gateway_cache = None

    def run(self) -> None:
        while True:
            kind, sequence, action_sequence, payload = self.commands.get()
            if kind == "close":
                self.probe_pool.shutdown()
                return
            try:
                if kind == "refresh":
                    self._refresh(
                        sequence,
                        action_sequence,
                        force_gateway=payload.get("force_gateway") is True,
                    )
                elif kind == "start_proxy":
                    self._start_proxy(sequence, action_sequence, payload["generation"])
                elif kind == "stop_proxy":
                    self._stop_proxy(sequence, action_sequence, payload["generation"])
                elif kind == "start_design":
                    self.design_gateway_cache = None
                    self._start_design(sequence, action_sequence)
                elif kind == "restore_design":
                    self.design_gateway_cache = None
                    self._restore_design(sequence, action_sequence)
                elif kind == "export_diagnostics":
                    self._export_diagnostics(sequence, action_sequence)
                elif kind == "clear_artifacts":
                    self._clear_artifacts(sequence, action_sequence)
                elif kind == "open_generated":
                    self._open_generated_files(sequence, action_sequence)
                elif kind == "open_design_backups":
                    self._open_design_backups(sequence, action_sequence)
                elif kind == "preview_gateway_import":
                    self._preview_gateway_import(sequence, action_sequence, payload)
                elif kind == "commit_gateway_import":
                    self._commit_gateway_import(sequence, action_sequence, payload)
                elif kind == "prepare_design_patch":
                    self._prepare_design_patch(sequence, action_sequence)
                elif kind == "tela_service":
                    self._tela_service_action(sequence, action_sequence, payload["action"])
                elif kind == "export_design_patch":
                    self._export_design_patch(sequence, action_sequence, payload)
                elif kind == "replace_design_patch":
                    self.design_gateway_cache = None
                    self._replace_design_patch(sequence, action_sequence, payload)
                elif kind == "remove_gateway_profile":
                    self._remove_gateway_profile(sequence, action_sequence, payload)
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
        extra: dict | None = None,
    ) -> None:
        payload = {
            "action": action,
            "ok": ok,
            "messages": messages,
            "process": process,
            "health": health,
        }
        if extra:
            payload.update(extra)
        self.events.put(WorkerEvent("action", sequence, action_sequence, payload))

    def _tela_service_action(
        self, sequence: int, action_sequence: int, action: str
    ) -> None:
        labels = {
            "start": "启动",
            "stop": "停止",
            "restart": "重启",
            "check": "检查",
        }
        label = labels.get(action, action)
        try:
            identity = _proxy_process_identity()
        except Exception as exc:
            self._action_result(
                "tela_service",
                sequence,
                action_sequence,
                False,
                [f"无法确认代理进程状态，未执行 tela 服务{label}：{exc}"],
                self._process_info(),
                extra={"action_name": action},
            )
            return
        if identity is None:
            self._action_result(
                "tela_service",
                sequence,
                action_sequence,
                False,
                [f"本地代理未运行，无法执行 tela 服务{label}。"],
                self._process_info(),
                extra={"action_name": action},
            )
            return
        try:
            result = request_proxy_tela_action(identity.process_start_token, action)
        except Exception as exc:
            self._action_result(
                "tela_service",
                sequence,
                action_sequence,
                False,
                [f"tela 服务{label}失败：{exc}"],
                self._process_info(),
                extra={"action_name": action},
            )
            return
        if action == "check":
            ok = result.get("ok") is True
            detail = str(
                result.get("detail")
                or ("服务健康" if ok else "服务未就绪")
            )
            self._action_result(
                "tela_service",
                sequence,
                action_sequence,
                ok,
                [f"tela 服务检查{'通过' if ok else '未通过'}：{detail}"],
                self._process_info(),
                extra={"action_name": action, "result": result},
            )
            return
        self._action_result(
            "tela_service",
            sequence,
            action_sequence,
            True,
            [f"已发送 tela 服务{label}操作。"],
            self._process_info(),
            extra={"action_name": action, "result": result},
        )

    def _handle_existing_proxy(
        self,
        identity: ProxyIdentity | None,
        sequence: int,
        action_sequence: int,
        generation: int,
    ) -> bool:
        """接管或拒绝已有代理；已产出 action 结果时返回 True。"""
        if identity is not None:
            self.proxy_pid = identity.pid
            self.proxy_identity = identity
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
                return True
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
            return True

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
            return True
        if self.proxy_identity is not None:
            try:
                old_process_running = _same_proxy_token_running(self.proxy_identity)
            except RuntimeError as exc:
                self._action_result(
                    "start_proxy",
                    sequence,
                    action_sequence,
                    False,
                    [f"无法确认上一代理进程已退出，拒绝重启：{exc}"],
                    self._process_info(),
                )
                return True
            if old_process_running:
                self._action_result(
                    "start_proxy",
                    sequence,
                    action_sequence,
                    False,
                    ["8787 已无监听，但上一代理进程仍在退出；确认其 PID 和启动令牌消失前拒绝重启。"],
                    self._process_info(),
                )
                return True
        return False

    def _spawn_proxy_process(self) -> subprocess.Popen:
        for path in (STDOUT_LOG, STDERR_LOG):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"")
            self.offsets[path] = 0
        stdout = STDOUT_LOG.open("wb")
        stderr = STDERR_LOG.open("wb")
        try:
            environment = {
                **os.environ,
                "PYTHONIOENCODING": "utf-8",
                PROXY_MANAGED_LOGS_ENV: "1",
            }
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
            return subprocess.Popen(command, **popen_options)
        finally:
            stdout.close()
            stderr.close()

    def _wait_for_proxy_ready(
        self,
        process: subprocess.Popen,
        sequence: int,
        action_sequence: int,
        messages: list[str],
    ) -> tuple[bool, dict | None]:
        """等待健康与身份核验；返回 (是否继续成功返回, 健康信息)。"""
        deadline = time.monotonic() + START_TIMEOUT
        ready_health = None
        while True:
            returncode = process.poll()
            if returncode is not None:
                self.process = None
                messages.append(f"代理启动失败：进程已退出，退出码={returncode}")
                self._action_result(
                    "start_proxy", sequence, action_sequence, False, messages, None
                )
                return False, None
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
                return False, None
            except Exception:
                if time.monotonic() >= deadline:
                    messages.append(
                        "代理健康或身份检查暂未通过；后台将继续检查，"
                        "停止时只会结束能够确认归属的自有子进程。"
                    )
                    return True, None
                time.sleep(0.2)
                continue
            if identity is not None:
                ready_health = identity.health
                self.proxy_pid = identity.pid
                self.proxy_identity = identity
                if identity.pid != process.pid:
                    messages.append(
                        f"检测到 Python 启动器；实际代理 PID={identity.pid}，"
                        "已按项目、实例和启动令牌核验。"
                    )
                messages.append("代理启动后的健康与进程身份检查已通过。")
                return True, ready_health
            if time.monotonic() >= deadline:
                messages.append("代理尚未开始监听；后台将继续检查。")
                return True, None
            time.sleep(0.2)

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
        if self._handle_existing_proxy(identity, sequence, action_sequence, generation):
            return

        self.process = None
        self.proxy_pid = None
        self.proxy_identity = None

        try:
            process = self._spawn_proxy_process()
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
        ok, ready_health = self._wait_for_proxy_ready(
            process, sequence, action_sequence, messages
        )
        if not ok:
            return
        self._action_result(
            "start_proxy",
            sequence,
            action_sequence,
            True,
            messages,
            self._process_info(),
            ready_health,
        )

    def _prepare_stop(self, sequence: int, action_sequence: int) -> _StopPlan | None:
        """解析停止目标与身份；已产出 action 结果时返回 None。"""
        process = self.process
        if process is not None and process.poll() is not None:
            self.process = None
            process = None
        plan = _StopPlan(
            process=process,
            own_running=process is not None,
            exit_identity=self.proxy_identity,
        )
        expected_pid = None
        if plan.own_running:
            expected_pid = process.pid if RUNTIME.paths.packaged else self.proxy_pid

        try:
            plan.identity = _proxy_process_identity(expected_pid)
        except Exception as exc:
            if not plan.own_running:
                self._action_result(
                    "stop_proxy",
                    sequence,
                    action_sequence,
                    False,
                    [f"停止代理失败：无法确认监听进程状态：{exc}"],
                    self._process_info(),
                )
                return None
            try:
                listener_pid = _proxy_listener_pid()
            except Exception as probe_exc:
                self._action_result(
                    "stop_proxy",
                    sequence,
                    action_sequence,
                    False,
                    [f"停止代理失败：{exc}；且无法确认自有子进程是否占用 8787：{probe_exc}"],
                    self._process_info(),
                )
                return None
            if listener_pid not in (None, process.pid):
                self._action_result(
                    "stop_proxy",
                    sequence,
                    action_sequence,
                    False,
                    [f"停止代理失败：{exc}；拒绝结束无法确认归属的监听进程。"],
                    self._process_info(),
                )
                return None
            plan.unverified_own = True
            plan.messages.append(f"健康身份尚未建立或核验未通过，仅结束已知自有子进程：{exc}")

        if plan.identity is None and not plan.unverified_own:
            if plan.own_running:
                plan.unverified_own = True
                plan.messages.append("自有代理尚未建立健康身份；仅结束该已知自有子进程。")
            elif self.proxy_identity is not None:
                plan.identity = self.proxy_identity
                plan.retained_identity = True
                plan.messages.append("8787 当前无监听；继续核验此前识别的代理进程是否已退出。")
            else:
                self.proxy_pid = None
                self.proxy_identity = None
                self._action_result(
                    "stop_proxy",
                    sequence,
                    action_sequence,
                    True,
                    ["已确认 8787 无监听，且没有待核验的代理进程。"],
                    None,
                )
                return None
        return plan

    def _signal_stop(
        self, plan: _StopPlan, sequence: int, action_sequence: int
    ) -> bool:
        """复核归属并请求退出；已产出失败结果时返回 False。"""
        process = plan.process
        identity = plan.identity
        try:
            if identity is not None and not plan.retained_identity:
                _require_same_proxy_identity(identity)
                plan.exit_identity = identity
                activity_reason = proxy_stop_activity_reason(identity.health)
                if activity_reason:
                    raise RuntimeError(activity_reason)
                if (
                    plan.own_running
                    and process.pid != identity.pid
                    and self.proxy_pid != identity.pid
                ):
                    raise RuntimeError("无法确认监听进程属于当前自有代理，拒绝结束其他进程。")
            plan.direct_running = plan.own_running and (
                plan.unverified_own or (identity is not None and process.pid == identity.pid)
            )
            if plan.own_running:
                self.stopping_generations.add(self.process_generation)
            if identity is not None and plan.retained_identity:
                plan.exit_identity = identity
                if _same_proxy_token_running(identity):
                    if plan.direct_running:
                        process.terminate()
                    else:
                        os.kill(identity.pid, signal.SIGTERM)
                else:
                    plan.messages.append("原进程启动令牌已消失，无需再次发送退出信号。")
            elif identity is not None and sys.platform == "win32":
                try:
                    request_proxy_shutdown(identity.process_start_token)
                    plan.messages.append("已请求复核后的代理优雅退出。")
                except urllib.error.HTTPError as exc:
                    if exc.code not in {404, 405, 503}:
                        raise RuntimeError(
                            f"代理拒绝本地关闭请求（HTTP {exc.code}），未强制结束。"
                        ) from exc
                    if plan.direct_running:
                        process.terminate()
                    else:
                        os.kill(identity.pid, signal.SIGTERM)
                except (urllib.error.URLError, OSError) as exc:
                    plan.messages.append(
                        f"关闭请求未得到完整响应，继续等待原进程退出：{exc}"
                    )
            elif plan.direct_running:
                process.terminate()
            else:
                os.kill(identity.pid, signal.SIGTERM)
        except ProcessLookupError:
            plan.messages.append("发送退出信号时代理进程已消失，继续核验监听和启动令牌。")
        except Exception as exc:
            self._action_result(
                "stop_proxy",
                sequence,
                action_sequence,
                False,
                [f"停止代理失败：{exc}"],
                self._process_info(),
            )
            return False
        return True

    def _finish_owned_stop(
        self, plan: _StopPlan, sequence: int, action_sequence: int, deadline: float
    ) -> None:
        """等待已知自有子进程退出并产出 action 结果。"""
        process = plan.process
        messages = plan.messages
        messages.append(f"已请求已知自有代理子进程退出，PID={process.pid}")
        exited = False
        try:
            process.wait(timeout=STOP_TIMEOUT)
            exited = True
            messages.append("自有子进程已由 wait 确认退出。")
            if plan.identity is not None:
                plan.exit_identity = plan.identity
        except subprocess.TimeoutExpired:
            try:
                if plan.identity is not None and not _same_proxy_token_running(plan.identity):
                    messages.append("原进程启动令牌已消失，但直接子进程尚未由 wait 确认退出。")
                else:
                    process.kill()
                    process.wait(timeout=STOP_TIMEOUT)
                    exited = True
                    messages.append("已强制结束超时的自有代理子进程。")
            except ProcessLookupError:
                exited = True
                messages.append("自有子进程已退出。")
            except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
                messages.append(f"自有子进程尚未确认退出，未继续操作：{exc}")
        except ProcessLookupError:
            exited = True
            messages.append("自有子进程已退出。")
        except OSError as exc:
            messages.append(f"自有子进程尚未确认退出：{exc}")
        if not exited:
            self._action_result(
                "stop_proxy",
                sequence,
                action_sequence,
                False,
                messages,
                self._process_info(),
            )
            return
        self.process = None
        try:
            messages.append(_wait_for_proxy_exit(plan.exit_identity, deadline))
        except Exception as exc:
            messages.append(f"停止后未确认退出：{exc}")
            self._action_result(
                "stop_proxy", sequence, action_sequence, False, messages, None
            )
            return
        self.proxy_pid = None
        self.proxy_identity = None
        self._action_result("stop_proxy", sequence, action_sequence, True, messages, None)

    def _stop_proxy(self, sequence: int, action_sequence: int, generation: int) -> None:
        plan = self._prepare_stop(sequence, action_sequence)
        if plan is None:
            return
        if not self._signal_stop(plan, sequence, action_sequence):
            return

        deadline = time.monotonic() + STOP_TIMEOUT
        if plan.direct_running:
            self._finish_owned_stop(plan, sequence, action_sequence, deadline)
            return

        identity = plan.identity
        if identity is None:
            self._action_result(
                "stop_proxy",
                sequence,
                action_sequence,
                False,
                ["停止状态未知：没有可核验的代理进程身份。"],
                self._process_info(),
            )
            return
        plan.messages.append(f"已请求复核后的代理退出，PID={identity.pid}")
        try:
            plan.messages.append(_wait_for_proxy_exit(identity, deadline))
        except Exception as exc:
            plan.messages.append(f"停止后未确认退出：{exc}")
            self._action_result(
                "stop_proxy",
                sequence,
                action_sequence,
                False,
                plan.messages,
                self._process_info(),
            )
            return
        self.proxy_pid = None
        self.proxy_identity = None
        if plan.own_running and plan.process.poll() is not None:
            self.process = None
        self._action_result(
            "stop_proxy",
            sequence,
            action_sequence,
            True,
            plan.messages,
            self._process_info(),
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

    def _prepare_patch_candidate(self) -> gateway_common.PatchCandidate:
        if sys.platform == "win32":
            import windows_gateway

            return windows_gateway.prepare_patch()
        if sys.platform != "darwin":
            raise gateway_common.GatewayError("当前平台不支持 Design 网关补丁工具。")
        result = subprocess.run(
            _design_gateway_command("--prepare-patch"),
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60.0,
        )
        output = _combined_process_output(result.stdout, result.stderr)
        if result.returncode != 0:
            raise gateway_common.GatewayError(output or "准备补丁失败。")
        try:
            document = json.loads(result.stdout)
        except json.JSONDecodeError as exc:
            raise gateway_common.GatewayError(f"补丁准备结果不是有效 JSON：{output}") from exc
        return gateway_common.PatchCandidate.from_dict(document)

    def _export_patch_file(self, output_path: Path) -> gateway_common.PatchCandidate:
        if sys.platform == "win32":
            import windows_gateway

            candidate, _ = windows_gateway.export_patch(output_path)
            return candidate
        if sys.platform != "darwin":
            raise gateway_common.GatewayError("当前平台不支持 Design 网关补丁工具。")
        result = subprocess.run(
            _design_gateway_command("--export-patch", str(output_path)),
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60.0,
        )
        output = _combined_process_output(result.stdout, result.stderr)
        if result.returncode != 0:
            raise gateway_common.GatewayError(output or "导出补丁失败。")
        try:
            document = json.loads(result.stdout)
            return gateway_common.PatchCandidate.from_dict(document["candidate"])
        except (json.JSONDecodeError, KeyError, TypeError) as exc:
            raise gateway_common.GatewayError(f"补丁导出结果无效：{output}") from exc

    def _replace_patch_candidate(
        self, candidate: gateway_common.PatchCandidate
    ) -> None:
        if sys.platform == "win32":
            import windows_gateway

            windows_gateway.replace_candidate(candidate)
            return
        if sys.platform != "darwin":
            raise gateway_common.GatewayError("当前平台不支持 Design 网关补丁工具。")
        result = subprocess.run(
            _design_gateway_command(
                "--replace-patch", json.dumps(candidate.to_dict(), ensure_ascii=False)
            ),
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60.0,
        )
        if result.returncode != 0:
            output = _combined_process_output(result.stdout, result.stderr)
            raise gateway_common.GatewayError(output or "替换当前安装失败。")

    def _prepare_design_patch(self, sequence: int, action_sequence: int) -> None:
        try:
            candidate = self._prepare_patch_candidate()
            plan = gateway_profiles.plan_automatic_profile(
                USER_PROFILE_PATH,
                candidate.profile(),
                known_transform_ids=TRANSFORM_IDS,
            )
        except Exception as exc:
            self._action_result(
                "prepare_design_patch",
                sequence,
                action_sequence,
                False,
                [f"无法准备替换：{exc}"],
                self._process_info(),
            )
            return
        changed = plan.changes[0].action == "add"
        messages = [
            "已从当前安装的唯一已知代码特征生成补丁候选。",
            "确认后将登记本地档案并替换当前安装；取消不会写入档案或修改客户端。",
        ]
        if not changed:
            messages.append("现有档案与候选完全一致，无需重复写入。")
        self._action_result(
            "prepare_design_patch",
            sequence,
            action_sequence,
            True,
            messages,
            self._process_info(),
            extra={
                "import_plan": plan,
                "patch_candidate": candidate.to_dict(),
                "patch_mode": "replace",
            },
        )

    def _export_design_patch(
        self, sequence: int, action_sequence: int, payload: dict
    ) -> None:
        try:
            raw_path = str(payload.get("output_path", "")).strip()
            if not raw_path:
                raise gateway_common.GatewayError("未选择补丁保存路径。")
            output_path = Path(raw_path).expanduser()
            candidate = self._export_patch_file(output_path)
        except Exception as exc:
            self._action_result(
                "export_design_patch",
                sequence,
                action_sequence,
                False,
                [f"生成补丁文件失败：{exc}"],
                self._process_info(),
            )
            return
        self._action_result(
            "export_design_patch",
            sequence,
            action_sequence,
            True,
            [
                f"完整已补丁 main.js 已保存并回读校验：{output_path}",
                f"version={candidate.version}, build={candidate.build}",
                f"original_sha256={candidate.original_sha256}",
                f"patched_sha256={candidate.patched_sha256}",
            ],
            self._process_info(),
            extra={"output_path": str(output_path), "patch_candidate": candidate.to_dict()},
        )

    def _replace_design_patch(
        self, sequence: int, action_sequence: int, payload: dict
    ) -> None:
        try:
            candidate = gateway_common.PatchCandidate.from_dict(
                payload.get("patch_candidate")
            )
            plan = payload.get("import_plan")
            if not isinstance(plan, gateway_profiles.ProfileImportPlan):
                raise gateway_common.GatewayError("缺少已确认的档案计划，请重新准备。")
            if plan.path != USER_PROFILE_PATH or len(plan.changes) != 1:
                raise gateway_common.GatewayError("档案计划与当前替换操作不匹配。")
            change = plan.changes[0]
            if (
                change.action not in {"add", "unchanged"}
                or change.incoming is None
                or not change.incoming.equivalent_content(candidate.profile())
            ):
                raise gateway_common.GatewayError("档案计划不是当前候选的新增或一致条目。")
        except Exception as exc:
            self._action_result(
                "replace_design_patch",
                sequence,
                action_sequence,
                False,
                [f"替换前复核失败：{exc}"],
                self._process_info(),
            )
            return
        try:
            profile_changed = gateway_profiles.commit_import_plan(plan, confirmed=True)
        except Exception as exc:
            self._action_result(
                "replace_design_patch",
                sequence,
                action_sequence,
                False,
                [f"本地档案登记失败，未修改客户端：{exc}"],
                self._process_info(),
            )
            return
        profile_message = (
            "新的本地档案已写入。" if profile_changed else "现有一致档案已生效，无需写入。"
        )
        try:
            self._replace_patch_candidate(candidate)
        except Exception as exc:
            self._action_result(
                "replace_design_patch",
                sequence,
                action_sequence,
                False,
                [
                    f"{profile_message}客户端替换未完成：{exc}",
                    "已登记的有效本地档案会保留，可在核对状态后重试或恢复。",
                ],
                self._process_info(),
                extra={"profile_changed": profile_changed},
            )
            return
        self._action_result(
            "replace_design_patch",
            sequence,
            action_sequence,
            True,
            [
                f"{profile_message}当前安装的 main.js 已补丁并完成回读校验。",
                f"version={candidate.version}, build={candidate.build}",
                f"original_sha256={candidate.original_sha256}",
                f"patched_sha256={candidate.patched_sha256}",
            ],
            self._process_info(),
            extra={"profile_changed": profile_changed},
        )

    def _preview_gateway_import(
        self, sequence: int, action_sequence: int, payload: dict
    ) -> None:
        try:
            source = Path(str(payload.get("path", "")))
            plan = gateway_profiles.plan_import_file(
                USER_PROFILE_PATH,
                source,
                replace_invalid=True,
                known_transform_ids=TRANSFORM_IDS,
            )
        except (OSError, gateway_profiles.GatewayProfileError) as exc:
            self._action_result(
                "preview_gateway_import",
                sequence,
                action_sequence,
                False,
                [f"无法读取或校验网关档案：{exc}"],
                self._process_info(),
            )
            return
        changed = sum(change.action != "unchanged" for change in plan.changes)
        messages = [f"网关档案预览完成：{len(plan.changes)} 项输入，{changed} 项存在差异。"]
        if plan.existing_invalid_error:
            messages.append(f"现有本地档案无法解析，确认后将整体替换：{plan.existing_invalid_error}")
        self._action_result(
            "preview_gateway_import",
            sequence,
            action_sequence,
            True,
            messages,
            self._process_info(),
            extra={"import_plan": plan, "source_path": str(source)},
        )

    def _commit_gateway_import(
        self, sequence: int, action_sequence: int, payload: dict
    ) -> None:
        plan = payload.get("import_plan")
        if not isinstance(plan, gateway_profiles.ProfileImportPlan):
            self._action_result(
                "commit_gateway_import",
                sequence,
                action_sequence,
                False,
                ["导入计划已失效，请重新选择 JSON 文件并预览。"],
                self._process_info(),
            )
            return
        try:
            written = gateway_profiles.commit_import_plan(plan, confirmed=True)
        except (OSError, gateway_profiles.GatewayProfileError) as exc:
            self._action_result(
                "commit_gateway_import",
                sequence,
                action_sequence,
                False,
                [f"网关档案未写入：{exc}"],
                self._process_info(),
            )
            return
        message = (
            f"网关档案已写入：{USER_PROFILE_PATH}"
            if written
            else "档案没有变化，无需写入。"
        )
        self._action_result(
            "commit_gateway_import",
            sequence,
            action_sequence,
            True,
            [message],
            self._process_info(),
        )

    def _remove_gateway_profile(
        self, sequence: int, action_sequence: int, payload: dict
    ) -> None:
        try:
            plan = gateway_profiles.plan_remove_local_profile(
                USER_PROFILE_PATH,
                payload.get("key"),
                expected_digest=payload.get("expected_digest"),
            )
            gateway_profiles.commit_removal_plan(plan, confirmed=True)
        except (OSError, gateway_profiles.GatewayProfileError) as exc:
            self._action_result(
                "remove_gateway_profile",
                sequence,
                action_sequence,
                False,
                [f"本地档案条目未移除：{exc}"],
                self._process_info(),
            )
            return
        profile = plan.removed
        self._action_result(
            "remove_gateway_profile",
            sequence,
            action_sequence,
            True,
            [
                f"已移除 {profile.platform} / {profile.version} / Build "
                f"{profile.build} 的本地档案条目：{USER_PROFILE_PATH}"
            ],
            self._process_info(),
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

    def _open_design_backups(self, sequence: int, action_sequence: int) -> None:
        try:
            if sys.platform == "win32":
                import windows_gateway

                backup_root = windows_gateway.BACKUP_ROOT
            elif sys.platform == "darwin":
                import design_gateway

                backup_root = design_gateway.BACKUP_ROOT
            else:
                raise RuntimeError("当前平台不支持打开 Design 备份目录。")
            if not backup_root.is_dir():
                raise RuntimeError(
                    f"备份目录尚不存在：{backup_root}；成功补丁并创建备份后会自动生成。"
                )
            if sys.platform == "darwin":
                subprocess.run(["/usr/bin/open", str(backup_root)], check=True, timeout=10)
            else:
                os.startfile(backup_root)
        except Exception as exc:
            self._action_result(
                "open_design_backups",
                sequence,
                action_sequence,
                False,
                [f"打开 Design 备份目录失败：{exc}"],
                self._process_info(),
            )
            return
        self._action_result(
            "open_design_backups",
            sequence,
            action_sequence,
            True,
            [f"已打开 Design 备份目录：{backup_root}"],
            self._process_info(),
        )

    def _restore_design(self, sequence: int, action_sequence: int) -> None:
        try:
            if sys.platform == "win32":
                import windows_gateway

                installation = windows_gateway.find_installation()
                if windows_gateway.design_processes(installation.executable):
                    raise RuntimeError("请先完全退出 MiniMax Design，再执行恢复。")
                windows_gateway.restore(installation)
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
                    log_excerpts[path.name] = path.read_text(
                        encoding="utf-8", errors="replace"
                    )[-131072:]
                except OSError as exc:
                    log_excerpts[path.name] = f"读取失败：{exc}"
            if health is not None:
                health = dict(health)
                health["recent_tasks"] = recent_tasks
            report = {
                "schema": 1,
                "created_at": datetime.now(timezone.utc).isoformat(),
                "app_version": APP_VERSION,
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
            serialized = json.dumps(
                redact_diagnostic_value(
                    report,
                    _diagnostic_hosts(health),
                    (RUNTIME.paths.data_dir, USER_CONFIG_PATH.parent, LOG_DIR),
                ),
                ensure_ascii=False,
                indent=2,
            )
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
                "export_diagnostics",
                sequence,
                action_sequence,
                False,
                [f"导出诊断失败：{exc}"],
                None,
            )

    def _clear_artifacts(self, sequence: int, action_sequence: int) -> None:
        try:
            if self.process is not None and self.process.poll() is None:
                raise RuntimeError("自有代理仍在运行，拒绝清理。")
            self.process = None
            identity = _proxy_process_identity()
            if identity is not None:
                raise RuntimeError(f"代理仍在监听 8787 端口（PID={identity.pid}），拒绝清理。")
            if self.proxy_identity is not None:
                if _same_proxy_token_running(self.proxy_identity):
                    raise RuntimeError("8787 虽无监听，但原代理进程仍在退出；确认 PID/启动令牌消失前拒绝清理。")
                self.proxy_identity = None
                self.proxy_pid = None
            manager = WorkflowManager(
                RUNTIME.config_path,
                user_config_path=RUNTIME.user_config_path,
                storage_base_dir=RUNTIME.storage_base_dir,
            )
            output_dir = manager.storage_path("output_dir", "generated_files")
            state_db = manager.storage_path("state_db", RUNTIME.paths.state_db_default)
            output_targets = load_clear_journal(state_db, output_dir=output_dir)
            for pattern in ("comfy_file_*", ".*.part"):
                output_targets.extend(
                    path
                    for path in output_dir.glob(pattern)
                    if path.is_file() or path.is_symlink()
                )
            output_targets = list(dict.fromkeys(output_targets))
            # 在删除数据库和任何输出前持久化完整精确路径；即使中途崩溃，
            # 下次代理启动也只重试清单中的文件，不重新扫描扩大范围。
            save_clear_journal(state_db, output_targets, output_dir=output_dir)

            targets = [
                STDOUT_LOG,
                STDERR_LOG,
                Path(f"{STDOUT_LOG}.1"),
                Path(f"{STDERR_LOG}.1"),
                CLIENT_LOG,
                CLIENT_LOG_BACKUP,
            ]
            targets.extend(
                path for path in LOG_DIR.glob("diagnostic-*.json") if path.is_file()
            )
            targets.extend(Path(f"{state_db}{suffix}") for suffix in ("", "-wal", "-shm"))
            targets.extend(output_targets)
        except Exception as exc:
            self._action_result(
                "clear_artifacts",
                sequence,
                action_sequence,
                False,
                [f"清理前检查失败，未删除任何内容：{exc}"],
                self._process_info(),
            )
            return

        deleted = 0
        errors = []
        failed_outputs = []
        output_target_set = set(output_targets)
        for path in dict.fromkeys(targets):
            try:
                path.unlink()
                deleted += 1
            except FileNotFoundError:
                pass
            except OSError as exc:
                errors.append(f"删除失败：{path}：{exc}")
                if path in output_target_set:
                    failed_outputs.append(path)
        try:
            save_clear_journal(state_db, failed_outputs, output_dir=output_dir)
        except OSError as exc:
            errors.append(f"删除失败：清除重试记录：{exc}")
        for path in (STDOUT_LOG, STDERR_LOG):
            if not path.exists():
                self.offsets[path] = 0
                self.tracebacks[path] = False
        messages = (
            [f"一键清除完成：共删除 {deleted} 个文件。"]
            if not errors
            else [
                f"一键清除部分完成：已删除 {deleted} 个文件，{len(errors)} 项删除失败。",
                *errors,
            ]
        )
        self._action_result(
            "clear_artifacts",
            sequence,
            action_sequence,
            not errors,
            messages,
            self._process_info(),
        )

    def _format_access_log_line(self, line: str, access: re.Match[str]) -> str | None:
        method = access.group("method")
        target = access.group("target")
        if any(marker in line for marker in NOISY_PROXY_LOGS):
            return None
        if not _is_key_request(method, target):
            return None
        category = "下载" if target.startswith("/__proxy/files/") else "接收"
        return (
            f"[{category}] {access.group('level')}: "
            f"客户端 {access.group('client')} → 代理 {PROXY_ENDPOINT} | "
            f"{access.group('detail')}\n"
        )

    def _format_outbound_log_line(self, line: str, outbound: re.Match[str]) -> str | None:
        method = outbound.group("method")
        url = outbound.group("url")
        target = urllib.parse.urlsplit(url).path
        if target == "/view":
            return f"[取回] {line}\n"
        if target in {"/prompt", "/upload/image"} or _is_key_request(method, target):
            return f"[出站] {line}\n"
        return None

    def _format_general_proxy_log_line(
        self, path: Path, label: str, line: str
    ) -> str | None:
        problem = any(marker in line for marker in PROBLEM_PROXY_LOGS)
        if not problem and "Design 云端转发" in line:
            return f"[透传] {line}\n"
        if not problem and "Design 本地文件" in line:
            return f"[下载] {line}\n"
        if not problem and "ComfyUI API" in line:
            return f"[ComfyUI] {line}\n"
        if not problem and ("Design 接管" in line or "Design 复用" in line):
            return f"[接收] {line}\n"
        if "Traceback (most recent call last)" in line:
            self.tracebacks[path] = True
        elif not problem:
            if any(marker in line for marker in NOISY_PROXY_LOGS):
                return None
            if not any(marker in line for marker in KEY_PROXY_LOGS):
                return None
        return f"[{'错误' if problem else label}] {line}\n"

    def _format_proxy_log(self, path: Path, label: str, line: str) -> str | None:
        line = LOG_LEVEL_PREFIX_RE.sub(r"\1: ", line, count=1)
        if self.tracebacks[path]:
            if _starts_log_record(line):
                self.tracebacks[path] = False
            else:
                return f"[错误] {line}\n"
        if not line.strip():
            return None

        access = UVICORN_ACCESS_RE.match(line)
        if access:
            return self._format_access_log_line(line, access)

        outbound = HTTPX_REQUEST_RE.search(line)
        if outbound:
            return self._format_outbound_log_line(line, outbound)

        return self._format_general_proxy_log_line(path, label, line)

    def _read_proxy_logs(self) -> tuple[str, list[str]]:
        output_parts: list[str] = []
        errors: list[str] = []
        for path, label in ((STDOUT_LOG, "运行"), (STDERR_LOG, "运行")):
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

    def _refresh(
        self, sequence: int, action_sequence: int, *, force_gateway: bool = False
    ) -> None:
        if force_gateway:
            self.design_gateway_cache = None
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
        probe_errors: dict[str, str] = {}

        def probe(key: str, callback: Callable[[], object]) -> object:
            try:
                return _run_probe(
                    key, callback, PROBE_TIMEOUT_SECONDS, pool=self.probe_pool
                )
            except Exception as exc:
                probe_errors[key] = str(exc) or exc.__class__.__name__
                return None

        health = probe("health", _health)
        tasks = probe("tasks", _recent_tasks)
        design_processes = probe("design_processes", _design_processes)
        design_record = probe("design_record", _design_launch_record)
        gateway = probe(
            "design_gateway",
            lambda: _detect_design_gateway(self.design_gateway_cache),
        )
        if gateway is not None:
            self.design_gateway_cache = gateway
        design_restore_warning = None
        if isinstance(design_record, dict):
            record_write_error = None
            if gateway is not None:
                design_record, changed = reconcile_launch_record_restore(
                    design_record,
                    current_version=gateway.version,
                    current_build=gateway.build,
                )
                if changed:
                    try:
                        write_launch_record(DESIGN_LAUNCH_RECORD, design_record)
                    except Exception as exc:
                        record_write_error = str(exc) or exc.__class__.__name__
            design_restore_warning = launch_record_restore_warning(design_record)
            if design_restore_warning and record_write_error:
                design_restore_warning += (
                    f"\n阻断标记写入启动记录失败：{record_write_error}；"
                    "本次检测仍禁止依据旧记录恢复，原记录和备份未删除。"
                )
        logs_result = probe("logs", self._read_proxy_logs)
        if isinstance(logs_result, tuple) and len(logs_result) == 2:
            logs, log_errors = logs_result
        else:
            logs, log_errors = "", []
        self.events.put(
            WorkerEvent(
                "refresh",
                sequence,
                action_sequence,
                {
                    "health": health,
                    "tasks": tasks,
                    "error": probe_errors.get("health"),
                    "probe_errors": probe_errors,
                    "process": self._process_info(),
                    "process_exit": process_exit,
                    "design_processes": design_processes,
                    "design_record": design_record,
                    "design_restore_warning": design_restore_warning,
                    "design_gateway": gateway.to_dict() if gateway is not None else None,
                    "logs": logs,
                    "log_errors": log_errors,
                },
            )
        )


def task_row(task: dict) -> tuple[str, str, str, str, str, str, str, str]:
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
        updated = datetime.fromtimestamp(float(task.get("updated_at") or task.get("created_at") or 0))
        time_text = updated.strftime("%m-%d %H:%M:%S")
    except (TypeError, ValueError, OSError):
        time_text = "-"
    raw_error = str(task.get("error") or "").strip()
    raw_prompt = str(task.get("prompt") or "").strip()
    error = " ".join(raw_error.split())
    prompt = " ".join(raw_prompt.split())
    params = " ".join(str(task.get("params") or "").split())
    summary = error or prompt
    detail = raw_error or raw_prompt
    if len(summary) > 160:
        summary = summary[:157] + "..."
    executor = str(task.get("executor") or "").strip()
    service = str(task.get("service") or "").strip()
    if executor and service:
        provider_text = f"{executor} · {service}"
    elif executor:
        provider_text = executor
    else:
        provider_text = str(task.get("provider") or "-")
    return (
        time_text,
        str(task.get("kind") or "-"),
        provider_text,
        labels.get(status, status or "-"),
        summary,
        status,
        params,
        detail,
    )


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

def _design_gateway_command(*arguments: str) -> list[str]:
    entry = (
        [sys.executable, "--design-gateway"]
        if RUNTIME.paths.packaged
        else [sys.executable, str(MODULE_DIR / "design_gateway.py")]
    )
    return [*entry, *arguments]


def _detect_design_gateway(cached=None):
    if sys.platform == "darwin":
        from design_gateway import detect_gateway_state
    elif sys.platform == "win32":
        from windows_gateway import detect_gateway_state
    else:
        raise RuntimeError("当前平台不支持 MiniMax Design 网关检测。")
    return detect_gateway_state(cached=cached)


def design_gateway_allows_launch(status: object) -> bool:
    return isinstance(status, dict) and status.get("file_state") in FILE_READY_STATES


def design_gateway_allows_restore(status: object) -> bool:
    return (
        isinstance(status, dict)
        and status.get("file_state") == FILE_PATCHED_READY
        and status.get("backup_state") == BACKUP_AVAILABLE
    )


class ConsoleSession:
    """GUI 无关的桌面会话；listener 方法由 GUI 在事件队列排水时调用。"""

    def __init__(self, single_instance: SingleInstance | None = None, listener=None):
        self.listener = listener
        self.single_instance = single_instance
        self.first_run = RUNTIME.paths.packaged and not USER_CONFIG_PATH.exists()
        self.settings: DesktopSettings | None = None
        settings_error = None
        try:
            self.settings = load_desktop_settings(USER_CONFIG_PATH, RUNTIME.paths.packaged)
        except DesktopError as exc:
            settings_error = str(exc)
            self.settings = default_desktop_settings(RUNTIME.paths.packaged)
        self.settings_error = settings_error
        self.desktop_ready = not self.first_run and settings_error is None
        self.auto_start_pending = self.desktop_ready and self.settings.auto_start
        self.tasks_error: str | None = None
        self.design_process_error: str | None = None
        self.design_record_error: str | None = None
        self.design_restore_warning: str | None = None
        self._notified_restore_warning: str | None = None
        self.design_gateway_status: dict | None = None
        self.last_design_gateway_snapshot: tuple | None = None
        self.gateway_import_plan: gateway_profiles.ProfileImportPlan | None = None
        self.gateway_import_source = ""
        self.gateway_import_mode = "file"
        self.design_patch_candidate: gateway_common.PatchCandidate | None = None
        self.probe_error_messages: dict[str, str] = {}
        self.closed = False
        self.closing = False
        self.close_choice_pending = False
        self.close_after_stop = False
        self.restart_pending = False
        self.restart_after_stop = False
        self.restore_pending = False
        self.clear_pending = False
        self.clear_after_stop = False
        self.restart_after_clear = False
        self.action_sequence = 0
        self.generation = 0
        self.stopping_generations: set[int] = set()
        self.refresh_sequence = 0
        self.pending_refresh: int | None = None
        self.owned_process: dict | None = None
        self.health_state = HealthState()
        self.busy_action: str | None = None
        self.commands: queue.Queue = queue.Queue()
        self.events: queue.Queue = queue.Queue()
        self.status_text = "正在连接本地代理…"
        self.detail_text = ""
        self.detail_secondary_text = "上传、执行与结果下载保持同一实例"
        self.design_status_text = "正在检测…"
        self.design_detail_text = ""
        self.last_status: str | None = None
        self.last_tasks: int | None = None
        self.last_preflight_errors: tuple[str, ...] = ()
        self.last_metrics: tuple | None = None
        self.design_processes: dict[int, int | str] = {}
        self.last_design_status: str | None = None
        self.last_task_snapshot: list[tuple] | None = None
        self.worker = ProxyWorker(self.commands, self.events)
        self.worker_thread: threading.Thread | None = None
        if settings_error:
            self.log_event(f"桌面设置读取失败：{settings_error}")

    def _notify(self, name: str, *args) -> None:
        callback = getattr(self.listener, name, None)
        if callback is not None:
            callback(*args)

    def _emit_state(self) -> None:
        self._notify("state_changed")

    def _note_probe_error(self, key: str, label: str, error: object) -> None:
        message = str(error) or "未知错误"
        if self.probe_error_messages.get(key) != message:
            self.log_event(f"{label}失败，状态未知：{message}")
        self.probe_error_messages[key] = message

    def _clear_probe_error(self, key: str) -> None:
        self.probe_error_messages.pop(key, None)

    def _set_status(self, text: str) -> None:
        self.status_text = text
        self._emit_state()

    def _set_detail(self, text: str, secondary: str = "") -> None:
        self.detail_text = text
        self.detail_secondary_text = secondary
        self._emit_state()

    def _set_design_status(self, text: str, detail: str = "") -> None:
        self.design_status_text = text
        self.design_detail_text = detail
        self._emit_state()

    def _message(self, title: str, message: str, severity: str = "info") -> None:
        self._notify("message_requested", title, message, severity)

    def log_event(self, message: str) -> None:
        line = f"[{datetime.now().strftime('%H:%M:%S')}] {message}"
        try:
            with CLIENT_LOG_LOCK:
                CLIENT_LOG.parent.mkdir(parents=True, exist_ok=True)
                encoded = (line + "\n").encode("utf-8")
                if CLIENT_LOG.exists() and CLIENT_LOG.stat().st_size + len(encoded) >= CLIENT_LOG_MAX_BYTES:
                    os.replace(CLIENT_LOG, CLIENT_LOG_BACKUP)
                with CLIENT_LOG.open("ab") as stream:
                    stream.write(encoded)
        except OSError:
            pass
        self._notify("runtime_log", line)

    def start(self) -> None:
        if self.worker_thread is not None:
            return
        self.worker_thread = threading.Thread(
            target=self.worker.run, name="proxy-console-worker", daemon=True
        )
        self.worker_thread.start()
        self.log_event(f"控制台已启动 · 本地代理 {PROXY_URL}")
        self.enqueue_refresh()

    def desktop_startup(self) -> None:
        if self.closed:
            return
        if self.first_run:
            self.open_settings(True)
        elif self.settings_error:
            self.open_settings(False)

    def settings_for_edit(self) -> DesktopSettings:
        return load_desktop_settings(USER_CONFIG_PATH, RUNTIME.paths.packaged)

    def recheck_design_gateway(self) -> None:
        if self.closed or self.busy_action is not None:
            return
        previous = self.design_gateway_status
        checking = dict(previous) if isinstance(previous, dict) else {}
        checking.update(file_state="checking", errors=[])
        self.design_gateway_status = checking
        self.log_event("正在重新检测 Design 网关…")
        self._emit_state()
        self._enqueue_refresh(force_gateway=True)

    def preview_gateway_import(self, path: str) -> bool:
        if self.closed or self.busy_action is not None:
            return False
        self.gateway_import_plan = None
        self.gateway_import_source = ""
        self.gateway_import_mode = "file"
        self.design_patch_candidate = None
        sequence = self._begin_action("preview_gateway_import")
        if sequence is None:
            return False
        self.commands.put(
            (
                "preview_gateway_import",
                sequence,
                self.action_sequence,
                {"path": str(path)},
            )
        )
        return True

    def prepare_design_patch_replace(self) -> bool:
        if self.closed or self.busy_action is not None:
            return False
        self.gateway_import_plan = None
        self.gateway_import_source = "当前安装的原版 main.js"
        self.gateway_import_mode = "replace"
        self.design_patch_candidate = None
        sequence = self._begin_action("prepare_design_patch")
        if sequence is None:
            return False
        self.commands.put(("prepare_design_patch", sequence, self.action_sequence, {}))
        return True

    def export_design_patch(self, output_path: str) -> bool:
        if self.closed or self.busy_action is not None or not output_path:
            return False
        self.cancel_gateway_import()
        sequence = self._begin_action("export_design_patch")
        if sequence is None:
            return False
        self.commands.put(
            (
                "export_design_patch",
                sequence,
                self.action_sequence,
                {"output_path": str(output_path)},
            )
        )
        return True

    def commit_gateway_import(self) -> bool:
        if self.closed or self.busy_action is not None:
            return False
        plan = self.gateway_import_plan
        if plan is None or self.gateway_import_mode != "file":
            return False
        sequence = self._begin_action("commit_gateway_import")
        if sequence is None:
            return False
        self.commands.put(
            (
                "commit_gateway_import",
                sequence,
                self.action_sequence,
                {"import_plan": plan},
            )
        )
        return True

    def replace_design_patch(self) -> bool:
        if self.closed or self.busy_action is not None:
            return False
        plan = self.gateway_import_plan
        candidate = self.design_patch_candidate
        if plan is None or candidate is None or self.gateway_import_mode != "replace":
            return False
        sequence = self._begin_action("replace_design_patch")
        if sequence is None:
            return False
        self.commands.put(
            (
                "replace_design_patch",
                sequence,
                self.action_sequence,
                {"import_plan": plan, "patch_candidate": candidate.to_dict()},
            )
        )
        return True

    def cancel_gateway_import(self) -> bool:
        if self.busy_action is not None:
            return False
        self.gateway_import_plan = None
        self.gateway_import_source = ""
        self.gateway_import_mode = "file"
        self.design_patch_candidate = None
        return True

    def gateway_profile_registry(self) -> gateway_profiles.ProfileRegistry:
        """读取设置页档案目录；实际补丁匹配仍由平台检测重新加载。"""
        return gateway_profiles.load_registry(USER_PROFILE_PATH)

    def remove_gateway_profile(
        self, key: tuple[str, str, str], expected_digest: str
    ) -> bool:
        if self.closed or self.busy_action is not None:
            return False
        sequence = self._begin_action("remove_gateway_profile")
        if sequence is None:
            return False
        self.commands.put(
            (
                "remove_gateway_profile",
                sequence,
                self.action_sequence,
                {"key": key, "expected_digest": expected_digest},
            )
        )
        return True

    def _begin_action(self, action: str) -> int | None:
        if self.closed or self.busy_action is not None:
            return None
        self.action_sequence += 1
        self.busy_action = action
        self._emit_state()
        return self.action_sequence

    def _queue_action(self, action: str, *, generation: int | None = None) -> bool:
        sequence = self._begin_action(action)
        if sequence is None:
            return False
        if generation is None:
            generation = self.generation
        options = {"generation": generation} if action in {"start_proxy", "stop_proxy"} else {}
        self.commands.put((action, sequence, self.action_sequence, options))
        return True

    def _queue_tela_service_action(self, action: str) -> bool:
        if self.closed or self.busy_action is not None:
            return False
        sequence = self._begin_action("tela_service")
        if sequence is None:
            return False
        self.commands.put(
            (
                "tela_service",
                sequence,
                self.action_sequence,
                {"action": action},
            )
        )
        return True

    def tela_service_start(self) -> bool:
        return self._queue_tela_service_action("start")

    def tela_service_stop(self) -> bool:
        return self._queue_tela_service_action("stop")

    def tela_service_restart(self) -> bool:
        return self._queue_tela_service_action("restart")

    def tela_service_check(self) -> bool:
        return self._queue_tela_service_action("check")

    def start_proxy(self) -> None:
        if self.busy_action is not None or self.closed:
            return
        sequence = self._begin_action("start_proxy")
        if sequence is None:
            return
        self.generation += 1
        self._set_status("正在检查或启动代理…")
        self._set_detail("等待代理状态更新", "上传、执行与结果下载保持同一实例")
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
            self.clear_after_stop = False
            self.restart_after_clear = False
            return
        sequence = self._begin_action("stop_proxy")
        if sequence is None:
            return
        if self.owned_process is not None:
            self.stopping_generations.add(self.generation)
        self._set_status("正在停止代理…")
        self._set_detail("等待代理状态更新", "上传、执行与结果下载保持同一实例")
        self.commands.put(
            (
                "stop_proxy",
                sequence,
                self.action_sequence,
                {"generation": self.generation},
            )
        )

    def _design_gateway_block_reason(self, restore: bool) -> str:
        status = self.design_gateway_status
        if not isinstance(status, dict) or status.get("file_state") == "checking":
            return "网关尚未完成检测或正在重新检测，请等待检测完成后再试。"
        errors = status.get("errors")
        detail = "\n".join(str(error) for error in errors) if isinstance(errors, list) else ""
        if restore and status.get("file_state") != FILE_PATCHED_READY:
            reason = "只有已补丁的客户端需要恢复；当前可能已是原版或状态不受支持。"
        elif restore:
            reason = "原始备份缺失、不匹配或无效，拒绝使用不可信备份恢复。"
        else:
            reason = "当前客户端版本、网关文件或备份状态不允许启动。"
        if detail:
            reason += f"\n\n{detail}"
        return reason

    def start_design(self) -> None:
        if self.design_process_error:
            self._message(
                "无法确认 Design 进程状态",
                "进程探测失败，为避免重复启动或误接管，请等待探测恢复后再试。",
                "warning",
            )
            return
        if not design_gateway_allows_launch(self.design_gateway_status):
            self._message(
                "暂不能启动 Design",
                self._design_gateway_block_reason(restore=False),
                "warning",
            )
            return
        sequence = self._begin_action("start_design")
        if sequence is None:
            return
        self.commands.put(("start_design", sequence, self.action_sequence, {}))

    def restore_design(self) -> None:
        if self.restore_pending or self.closed:
            return
        if not design_gateway_allows_restore(self.design_gateway_status):
            self._message(
                "暂不能恢复 Design 网关",
                self._design_gateway_block_reason(restore=True),
                "warning",
            )
            return
        self.restore_pending = True
        self._notify("restore_requested")

    def respond_restore(self, accepted: bool) -> None:
        if not self.restore_pending:
            return
        self.restore_pending = False
        if accepted and not design_gateway_allows_restore(self.design_gateway_status):
            self._message(
                "暂不能恢复 Design 网关",
                self._design_gateway_block_reason(restore=True),
                "warning",
            )
            self._emit_state()
            return
        if accepted:
            sequence = self._begin_action("restore_design")
            if sequence is not None:
                self.commands.put(("restore_design", sequence, self.action_sequence, {}))
        self._emit_state()

    def open_generated_files(self) -> None:
        sequence = self._begin_action("open_generated")
        if sequence is None:
            return
        self.commands.put(("open_generated", sequence, self.action_sequence, {}))

    def open_design_backups(self) -> None:
        sequence = self._begin_action("open_design_backups")
        if sequence is None:
            return
        self.commands.put(("open_design_backups", sequence, self.action_sequence, {}))

    def export_diagnostics(self) -> None:
        sequence = self._begin_action("export_diagnostics")
        if sequence is not None:
            self.commands.put(("export_diagnostics", sequence, self.action_sequence, {}))

    def clear_artifacts(self) -> None:
        if (
            self.closed
            or self.closing
            or self.busy_action is not None
            or self.auto_start_pending
            or self.restart_pending
            or self.restore_pending
            or self.close_choice_pending
            or self.clear_pending
        ):
            return
        self.clear_pending = True
        self._notify("clear_artifacts_requested")
        self._emit_state()

    def respond_clear_artifacts(self, accepted: bool) -> None:
        if not self.clear_pending:
            return
        self.clear_pending = False
        if accepted:
            self.restart_after_clear = (
                self.health_state.online is True or self.owned_process is not None
            )
            if self.restart_after_clear:
                self.clear_after_stop = True
                self.stop_proxy()
                if self.busy_action != "stop_proxy":
                    self.clear_after_stop = False
                    self.restart_after_clear = False
            else:
                self._queue_action("clear_artifacts")
        self._emit_state()

    def open_settings(self, first_run: bool = False) -> None:
        if self.closed or self.busy_action is not None:
            return
        self._notify("settings_requested", first_run)

    def settings_finished(self, settings: DesktopSettings | None, first_run: bool) -> None:
        if first_run:
            self.first_run = False
            if settings is None:
                self.desktop_ready = True
                self.auto_start_pending = False
                self.log_event("已跳过首次设置；可通过“设置”重新打开。")
                self._emit_state()
                return
        if settings is None:
            self._emit_state()
            return
        was_blocked = not self.desktop_ready
        previous = self.settings
        restart_required = (
            was_blocked
            or previous is None
            or previous.comfyui_urls != settings.comfyui_urls
            or previous.output_dir != settings.output_dir
            or previous.tela_enabled != settings.tela_enabled
            or previous.tela_root_dir != settings.tela_root_dir
            or previous.tela_mode != settings.tela_mode
        )
        self.settings = settings
        self.settings_error = None
        if was_blocked:
            self.desktop_ready = True
            self.auto_start_pending = settings.auto_start
        if restart_required:
            self.log_event(
                "桌面设置已保存；ComfyUI、生成目录或 tela 设置变更需要重启代理后生效。"
            )
        elif previous is not None and previous.multi_shot_local != settings.multi_shot_local:
            self.log_event("多角度接管设置已保存，对新任务立即生效，无需重启代理。")
        elif previous is not None and previous.relight_local != settings.relight_local:
            self.log_event("重打光接管设置已保存，对新任务立即生效，无需重启代理。")
        elif previous is not None and previous.storyboard_local != settings.storyboard_local:
            self.log_event("Storyboard 接管设置已保存，对新任务立即生效，无需重启代理。")
        elif previous is not None and previous.redraw_local != settings.redraw_local:
            self.log_event("重绘接管设置已保存，对新任务立即生效，无需重启代理。")
        elif previous is not None and previous.erase_local != settings.erase_local:
            self.log_event("擦除接管设置已保存，对新任务立即生效，无需重启代理。")
        elif previous is not None and previous.outpaint_local != settings.outpaint_local:
            self.log_event("扩图接管设置已保存，对新任务立即生效，无需重启代理。")
        elif previous is not None and previous.enhance_local != settings.enhance_local:
            self.log_event("高清接管设置已保存，对新任务立即生效，无需重启代理。")
        elif (
            previous is not None
            and previous.remove_background_local != settings.remove_background_local
        ):
            self.log_event("去背景接管设置已保存，对新任务立即生效，无需重启代理。")
        elif previous is not None and previous.panorama_local != settings.panorama_local:
            self.log_event("全景接管设置已保存，对新任务立即生效，无需重启代理。")
        elif previous is not None and previous.layer_local != settings.layer_local:
            self.log_event("图层拆分接管设置已保存，对新任务立即生效，无需重启代理。")
        else:
            self.log_event("桌面设置已保存，无需重启代理。")
        self._enqueue_refresh()
        if restart_required and self.health_state.online:
            self.restart_pending = True
            self._notify("restart_requested")
        self._emit_state()

    def respond_restart(self, accepted: bool) -> None:
        if not self.restart_pending:
            return
        self.restart_pending = False
        if accepted:
            self.restart_after_stop = True
            self.stop_proxy()
        self._emit_state()

    def _has_no_active_tasks(self) -> bool:
        if self.health_state.online is not True:
            return True
        reason = proxy_stop_activity_reason(self.health_state.health or {})
        if reason is None:
            return True
        active_only = "活动任务" in reason
        unknown = "未知" in reason
        if active_only:
            title = "活动任务状态未知" if unknown else "活动任务仍在运行"
        else:
            title = "工作状态未知" if unknown else "任务或请求仍在运行"
        self._message(title, reason, "warning")
        return False

    def poll_single_instance(self) -> None:
        if self.single_instance is not None and self.single_instance.poll_activation():
            self._notify("activation_requested")

    def enqueue_refresh(self) -> None:
        self._enqueue_refresh()

    def drain_events(self, maximum: int = 100) -> int:
        handled = 0
        while handled < maximum:
            try:
                event = self.events.get_nowait()
            except queue.Empty:
                break
            if self.closed:
                continue
            if event.kind == "refresh":
                self._handle_refresh(event)
            elif event.kind == "action":
                self._handle_action(event)
            handled += 1
        return handled

    def _apply_gateway_action_result(
        self, action: str, ok: bool, payload: dict
    ) -> tuple[bool, dict, gateway_profiles.ProfileImportPlan | None]:
        import_plan: gateway_profiles.ProfileImportPlan | None = None
        if action == "preview_gateway_import":
            candidate = payload.get("import_plan") if ok else None
            if isinstance(candidate, gateway_profiles.ProfileImportPlan):
                import_plan = candidate
            elif ok:
                ok = False
                payload = dict(payload)
                payload["messages"] = ["导入计划格式无效，请重新选择 JSON 文件。"]
            self.gateway_import_plan = import_plan
            self.gateway_import_source = (
                str(payload.get("source_path", "")) if import_plan is not None else ""
            )
            self.gateway_import_mode = "file"
            self.design_patch_candidate = None
        elif action == "prepare_design_patch":
            patch_candidate = None
            candidate_data = payload.get("patch_candidate") if ok else None
            try:
                if ok:
                    patch_candidate = gateway_common.PatchCandidate.from_dict(candidate_data)
                candidate = payload.get("import_plan") if ok else None
                if not isinstance(candidate, gateway_profiles.ProfileImportPlan):
                    raise gateway_common.GatewayError("档案计划格式无效。")
                import_plan = candidate
            except Exception as exc:
                if ok:
                    ok = False
                    payload = dict(payload)
                    payload["messages"] = [f"替换准备结果无效：{exc}"]
                import_plan = None
                patch_candidate = None
            self.gateway_import_plan = import_plan
            self.design_patch_candidate = patch_candidate
            self.gateway_import_mode = "replace" if import_plan is not None else "file"
            self.gateway_import_source = (
                "当前安装的原版 main.js" if import_plan is not None else ""
            )
        elif action == "commit_gateway_import":
            if not ok:
                self.gateway_import_plan = None
                self.gateway_import_source = ""
                self.gateway_import_mode = "file"
                self.design_patch_candidate = None
        elif action == "replace_design_patch":
            self.gateway_import_plan = None
            self.gateway_import_source = ""
            self.gateway_import_mode = "file"
            self.design_patch_candidate = None
        return ok, payload, import_plan

    def _notify_gateway_action_result(
        self,
        action: str,
        ok: bool,
        payload: dict,
        import_plan: gateway_profiles.ProfileImportPlan | None,
    ) -> None:
        if action in {"preview_gateway_import", "prepare_design_patch"}:
            self._notify(
                "gateway_import_previewed",
                ok,
                import_plan,
                payload.get("messages", []),
            )
        elif action == "commit_gateway_import":
            if ok:
                self.gateway_import_plan = None
                self.gateway_import_source = ""
            self._notify(
                "gateway_import_committed",
                ok,
                payload.get("messages", []),
            )
        elif action == "export_design_patch":
            self._notify(
                "design_patch_exported",
                ok,
                payload.get("messages", []),
                str(payload.get("output_path", "")),
            )
        elif action == "replace_design_patch":
            self._notify(
                "design_patch_replaced",
                ok,
                payload.get("messages", []),
                bool(payload.get("profile_changed")),
            )
        elif action == "remove_gateway_profile":
            if ok:
                self.gateway_import_plan = None
                self.gateway_import_source = ""
                self.gateway_import_mode = "file"
                self.design_patch_candidate = None
            self._notify(
                "gateway_profile_removed",
                ok,
                payload.get("messages", []),
            )

    def _handle_stop_action_followups(self, action: str, ok: bool) -> None:
        if action != "stop_proxy":
            return
        if self.clear_after_stop:
            self.clear_after_stop = False
            if ok:
                self._queue_action("clear_artifacts")
            else:
                self.restart_after_clear = False
                self.log_event("代理未停止，已取消一键清除；未删除任何内容。")
                self._message("已取消清除", "代理未安全停止，未删除任何内容。", "warning")
        if self.restart_after_stop:
            self.restart_after_stop = False
            if ok:
                self.start_proxy()
            else:
                self.log_event("代理未停止，已取消设置重启。")
        if self.close_after_stop:
            self.close_after_stop = False
            if ok:
                self._finish_close(preserve_proxy=False)
            else:
                self.log_event("代理未停止，已取消退出。")

    def _handle_clear_action_completion(self, action: str, ok: bool, payload: dict) -> None:
        if action != "clear_artifacts":
            return
        messages = payload.get("messages", [])
        self._message(
            "一键清除完成" if ok else "一键清除未完成",
            str(messages[0]) if messages else "请查看运行日志。",
            "info" if ok else "warning",
        )
        if self.restart_after_clear:
            self.restart_after_clear = False
            self.log_event("按清理前状态重新启动代理。")
            self.start_proxy()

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
        ok = payload.get("ok") is True
        process = payload.get("process")
        if action in ("start_proxy", "stop_proxy"):
            if isinstance(process, dict) and process.get("generation") == self.generation:
                self.owned_process = process
            else:
                self.owned_process = None
        if action == "clear_artifacts" and ok:
            self._notify("logs_cleared")
            self.last_task_snapshot = []
            self._notify("tasks_changed", [])
        for message in payload.get("messages", []):
            self.log_event(str(message))
        action_health = payload.get("health")
        if isinstance(action_health, dict):
            previous = self.health_state
            self.health_state = _reduce_health_state(previous, health=action_health)
            self._show_health(action_health, previous)
        ok, payload, import_plan = self._apply_gateway_action_result(action, ok, payload)
        self.busy_action = None
        self._notify_gateway_action_result(action, ok, payload, import_plan)
        self._handle_stop_action_followups(action, ok)
        self._handle_clear_action_completion(action, ok, payload)
        if action == "tela_service":
            messages = payload.get("messages", [])
            text = str(messages[0]) if messages else "请查看运行日志。"
            if payload.get("action_name") == "check":
                self._message(
                    "tela 服务检查", text, "info" if ok else "warning"
                )
            elif not ok:
                self._message("tela 服务操作未完成", text, "warning")
        if action == "open_design_backups" and not ok:
            messages = payload.get("messages", [])
            self._message(
                "无法打开 Design 备份目录",
                str(messages[0]) if messages else "请查看运行日志。",
                "warning",
            )
        self._emit_state()
        self._enqueue_refresh(
            force_gateway=action in {"start_design", "restore_design"}
            or (
                action
                in {"commit_gateway_import", "remove_gateway_profile", "replace_design_patch"}
                and ok
            )
        )

    def _apply_process_refresh(self, payload: dict) -> None:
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

    def _apply_health_refresh(self, payload: dict, probe_errors: dict) -> None:
        health = payload.get("health")
        error = probe_errors.get("health") or payload.get("error")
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

    def _apply_design_refresh(self, payload: dict, probe_errors: dict) -> object:
        if "design_processes" in payload:
            processes = payload.get("design_processes")
            if isinstance(processes, dict):
                self.design_processes = processes
                self.design_process_error = None
                self._clear_probe_error("design_processes")
            else:
                self.design_process_error = str(
                    probe_errors.get("design_processes") or "未返回有效进程列表"
                )
                self._note_probe_error(
                    "design_processes", "Design 进程探测", self.design_process_error
                )
        record = payload.get("design_record")
        if "design_record" in payload:
            if isinstance(record, dict):
                self.design_record_error = None
                self._clear_probe_error("design_record")
            else:
                self.design_record_error = str(
                    probe_errors.get("design_record") or "未返回有效启动记录"
                )
                self._note_probe_error(
                    "design_record", "Design 启动记录读取", self.design_record_error
                )
        if "design_restore_warning" in payload:
            warning = payload.get("design_restore_warning")
            warning = warning if isinstance(warning, str) and warning else None
            if warning:
                self.design_restore_warning = warning
                if warning != self._notified_restore_warning:
                    self.log_event(warning)
                    self._message("Design 旧版本恢复已阻断", warning, "warning")
                    self._notified_restore_warning = warning
            elif isinstance(record, dict) or not probe_errors.get("design_record"):
                self.design_restore_warning = None
                self._notified_restore_warning = None
        return record

    def _apply_gateway_refresh(
        self, payload: dict, probe_errors: dict, gateway_recheck: bool
    ) -> None:
        if "design_gateway" not in payload:
            return
        gateway = payload.get("design_gateway")
        if isinstance(gateway, dict):
            self.design_gateway_status = gateway
            self._clear_probe_error("design_gateway")
        else:
            error = str(probe_errors.get("design_gateway") or "未返回有效网关检测结果")
            self.design_gateway_status = {
                "file_state": "check_failed",
                "backup_state": "unknown",
                "errors": [error],
            }
            self._note_probe_error("design_gateway", "Design 网关检测", error)
        status = self.design_gateway_status
        errors = status.get("errors", [])
        error_text = "；".join(str(error) for error in errors) if isinstance(errors, list) else ""
        snapshot = (
            status.get("version"),
            status.get("build"),
            status.get("file_state"),
            status.get("profile_source"),
            status.get("transform_id"),
            status.get("backup_state"),
            error_text,
        )
        if gateway_recheck or snapshot != self.last_design_gateway_snapshot:
            self.last_design_gateway_snapshot = snapshot
            summary = (
                "Design 网关重新检测：" if gateway_recheck else "Design 网关检测："
            ) + (
                f"版本={status.get('version') or '未知'}，"
                f"build={status.get('build') or '未知'}，"
                f"文件={status.get('file_state')}，"
                f"档案={status.get('profile_source') or '无匹配'}，"
                f"备份={status.get('backup_state')}"
            )
            if error_text:
                summary += f"；{error_text}"
            self.log_event(summary)

    def _apply_tasks_refresh(self, payload: dict, probe_errors: dict) -> None:
        if "tasks" not in payload:
            return
        tasks = payload.get("tasks")
        if isinstance(tasks, list):
            self.tasks_error = None
            self._clear_probe_error("tasks")
            self._render_tasks(tasks)
        else:
            self.tasks_error = str(probe_errors.get("tasks") or "未返回有效任务列表")
            self._note_probe_error("tasks", "最近任务探测", self.tasks_error)

    def _apply_log_refresh(self, payload: dict, probe_errors: dict) -> None:
        logs = payload.get("logs", "")
        if logs:
            self._notify("proxy_logs", logs)
        if "logs" in payload and "logs" in probe_errors:
            self._note_probe_error("logs", "日志读取", probe_errors["logs"])
        elif "logs" in payload:
            self._clear_probe_error("logs")
        for log_error in payload.get("log_errors", []):
            self.log_event(str(log_error))

    def _maybe_auto_start_proxy(self) -> None:
        if self.desktop_ready and self.auto_start_pending and self.busy_action is None:
            self.auto_start_pending = False
            self.log_event("正在按设置自动启动或安全接管本实例代理。")
            self.start_proxy()

    def _handle_refresh(self, event: WorkerEvent) -> None:
        if event.sequence == self.pending_refresh:
            self.pending_refresh = None
        if (
            self.closed
            or event.action_sequence != self.action_sequence
            or not _is_current_result(event.sequence, self.refresh_sequence)
        ):
            return
        gateway_recheck = (
            isinstance(self.design_gateway_status, dict)
            and self.design_gateway_status.get("file_state") == gateway_common.FILE_CHECKING
        )
        payload = event.payload
        self._apply_process_refresh(payload)
        probe_errors = payload.get("probe_errors")
        if not isinstance(probe_errors, dict):
            probe_errors = {}
        self._apply_health_refresh(payload, probe_errors)
        record = self._apply_design_refresh(payload, probe_errors)
        self._apply_gateway_refresh(payload, probe_errors, gateway_recheck)
        self._refresh_design_status(
            record if isinstance(record, dict) else {},
            gateway_checked="design_gateway" in payload,
        )
        self._apply_tasks_refresh(payload, probe_errors)
        self._apply_log_refresh(payload, probe_errors)
        self._maybe_auto_start_proxy()
        self._emit_state()

    def _show_offline(self, error: str, previous: HealthState) -> None:
        status = "代理未运行或无法连接"
        self._set_status(f"○ {status}")
        self._set_detail("等待代理恢复", "恢复后重新检查 ComfyUI 实例与预检")
        if previous.online is not False or previous.failures < 2:
            self.log_event(f"代理连续两次健康检查失败，显示离线：{error}")
        self.last_status = status
        self.last_tasks = None
        self.last_preflight_errors = ()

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
        self._set_status(f"● 运行中 · 任务 {tasks} · 活动 {active_text}")
        detail = f"ComfyUI {instances} · 负载 {load_text}"
        secondary = f"预检 {preflight_text}"
        tela_text = _tela_status_text(health)
        if tela_text:
            secondary = f"{tela_text} · {secondary}"
        if metric_values is not None:
            secondary += (
                f" · 完成 {metric_values['completed']}"
                f" / 失败 {metric_values['failed']}"
                f" / 拒绝 {metric_values['rejected']}"
            )
        self._set_detail(detail, secondary)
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

    def _refresh_design_status(self, record: dict, *, gateway_checked: bool = False) -> None:
        if self.design_process_error:
            primary = "○ 状态未知"
            detail = "进程探测失败，已暂停启动与来源判断"
            status = "MiniMax Design：○ 状态未知（进程探测失败）"
        elif not self.design_processes:
            primary = "○ 未运行"
            detail = ""
            status = "MiniMax Design：○ 未运行"
        elif self.design_record_error:
            primary = "● 运行中 · 来源未知"
            detail = "启动记录读取失败，无法确认是否由控制台接管"
            status = "MiniMax Design：● 运行中 · 启动记录读取失败，来源未知"
        else:
            configured = _design_record_matches(record, self.design_processes)
            launch_source = record.get("launch_source") if configured else None
            if launch_source == "console":
                primary = "● 运行中 · 控制台接管"
                if self.health_state.online is False:
                    detail = "代理离线"
                    status = "MiniMax Design：● 运行中 · 已由控制台接管，但代理离线"
                elif self.health_state.online is None:
                    detail = "代理状态检查中"
                    status = "MiniMax Design：● 运行中 · 已由控制台接管，代理状态检查中"
                else:
                    detail = "代理连接正常"
                    status = "MiniMax Design：● 运行中 · 已由控制台接管"
            else:
                command_line = launch_source == "command_line"
                primary = "● 运行中 · " + ("外部启动（命令行）" if command_line else "来源未确认")
                detail = "请完全退出 MiniMax Design 后再通过控制台启动"
                source = "检测到外部启动（命令行）" if command_line else "启动来源未确认"
                status = f"MiniMax Design：● 运行中 · {source}；{detail}"
        if (
            gateway_checked
            and not self.design_process_error
            and not self.design_processes
            and not design_gateway_allows_launch(self.design_gateway_status)
        ):
            detail = "网关暂不允许启动，请查看下方检测信息"
        self._set_design_status(primary, detail)
        if status != self.last_design_status:
            self.log_event(status)
            self.last_design_status = status

    def _render_tasks(self, tasks: list[dict]) -> None:
        rows = [task_row(task) for task in tasks]
        snapshot = list(rows)
        if snapshot == self.last_task_snapshot:
            return
        self.last_task_snapshot = snapshot
        self._notify("tasks_changed", list(rows))

    def request_close(self) -> None:
        if self.closing or self.closed:
            return
        if self.busy_action is not None:
            self._message("操作正在进行", "请等待当前操作完成后再关闭控制台。", "info")
            return
        self.close_choice_pending = True
        self._notify("close_requested")

    def respond_close(self, choice: str) -> None:
        if not self.close_choice_pending or choice not in {"stop", "preserve", "cancel"}:
            return
        self.close_choice_pending = False
        if choice == "cancel":
            self._emit_state()
            return
        if choice == "preserve":
            self._finish_close()
            return
        self.close_after_stop = True
        self.stop_proxy()

    def _finish_close(self, preserve_proxy: bool = True) -> None:
        if self.closed or self.closing:
            return
        self.closing = True
        self.restart_after_stop = False
        self.close_after_stop = False
        self.close_choice_pending = False
        self.clear_pending = False
        self.clear_after_stop = False
        self.restart_after_clear = False
        self.commands.put(("close", 0, self.action_sequence, {}))
        if self.single_instance is not None:
            self.single_instance.close()
        self.closed = True
        self.log_event(
            "控制台已关闭；保留代理进程。"
            if preserve_proxy
            else "控制台已关闭；代理进程已停止。"
        )
        self._notify("close_finished")

    def _enqueue_refresh(self, *, force_gateway: bool = False) -> None:
        if self.closed or (self.pending_refresh is not None and not force_gateway):
            return
        self.refresh_sequence += 1
        self.pending_refresh = self.refresh_sequence
        self.commands.put(
            (
                "refresh",
                self.refresh_sequence,
                self.action_sequence,
                {"force_gateway": force_gateway},
            )
        )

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
