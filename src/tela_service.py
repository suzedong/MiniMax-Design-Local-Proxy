from __future__ import annotations

import json
import logging
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

logger = logging.getLogger(__name__)

DEFAULT_TELA_PORT = 8765
DEFAULT_TELA_CHECKPOINT = "minimax-h3-image-int4.safetensors"
DEFAULT_TELA_IDLE_STOP_SECONDS = 300.0
DEFAULT_TELA_START_TIMEOUT_SECONDS = 120.0
STUDIO_PORT_RANGE = range(17860, 17890)
CREATE_NO_WINDOW = 0x08000000

STUDIO_CONFLICT_MESSAGE = (
    "Tela-H3-Studio 正在运行，代理已暂停使用 tela 并让出显存"
)
RESIDENT_RISK_TITLE = "启用常驻 tela 服务"
RESIDENT_RISK_MESSAGE = (
    "常驻模式会让 tela serve 持续运行并长期占用显存（当前 8GB 显卡上约 6.9GB），"
    "可能影响 ComfyUI、Tela-H3-Studio 及其他 GPU 程序的可用显存。\n\n"
    "代理会检测 Tela-H3-Studio 并自动让出，但检测到之前仍可能短暂争用显存。"
    "确认启用常驻服务吗？"
)


class TelaServiceError(RuntimeError):
    pass


@dataclass(frozen=True)
class TelaInstall:
    root_dir: Path
    executable: Path
    models_dir: Path
    checkpoint: str
    gpu_device: int | None
    port: int

    def command(self) -> list[str]:
        command = [
            str(self.executable),
            "serve",
            "--models",
            str(self.models_dir),
            "--checkpoint",
            self.checkpoint,
            "--listen",
            f"127.0.0.1:{self.port}",
        ]
        if isinstance(self.gpu_device, int) and self.gpu_device > 0:
            command.extend(["--device", str(self.gpu_device)])
        return command


def _default_studio_executable(root: Path) -> Path:
    return root / "bin" / ("tela.exe" if sys.platform == "win32" else "tela")


def autodetect_studio_root() -> str:
    """在本机常见位置探测 Tela-H3-Studio 安装目录；找不到时返回空串。"""
    override = os.environ.get("H3_TELA_STUDIO_ROOT", "").strip()
    if override:
        candidate = Path(override).expanduser()
        if candidate.is_dir() and _default_studio_executable(candidate).is_file():
            return str(candidate)
    candidates: list[Path] = []
    bases = [Path("D:/"), Path("C:/"), Path.home()]
    for base in bases:
        try:
            for child in base.glob("Tela-H3-Studio*"):
                if child.is_dir() and _default_studio_executable(child).is_file():
                    candidates.append(child)
        except OSError:
            continue
    if not candidates:
        return ""
    try:
        best = max(candidates, key=lambda item: item.stat().st_mtime)
    except OSError:
        best = candidates[0]
    return str(best)


def resolve_root_dir(root_setting: Any) -> tuple[Path, str]:
    raw = str(root_setting or "").strip()
    if not raw:
        raise TelaServiceError("未配置 Tela-H3-Studio 根目录")
    if raw.lower() == "auto":
        detected = autodetect_studio_root()
        if not detected:
            raise TelaServiceError("未自动找到 Tela-H3-Studio 根目录，请在设置中填写")
        raw = detected
    root = Path(raw).expanduser()
    try:
        root = root.resolve()
    except OSError:
        pass
    if not root.is_dir():
        raise TelaServiceError(f"Tela-H3-Studio 根目录不存在：{root}")
    return root, str(root)


def _read_studio_config(root: Path) -> dict[str, Any]:
    config_path = root / "studio_config.json"
    if not config_path.is_file():
        return {}
    try:
        data = json.loads(config_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise TelaServiceError(f"读取 studio_config.json 失败：{exc}") from exc
    return data if isinstance(data, dict) else {}


def _default_models_dir(root: Path, config: dict[str, Any]) -> Path | None:
    raw = config.get("models_dir")
    if isinstance(raw, str) and raw.strip():
        models = Path(raw.strip()).expanduser()
        if not models.is_absolute():
            models = root / models
        return models
    return None


def _pick_checkpoint(models_dir: Path) -> str:
    diffusion = models_dir / "diffusion_models"
    preferred = diffusion / DEFAULT_TELA_CHECKPOINT
    if preferred.is_file():
        return DEFAULT_TELA_CHECKPOINT
    try:
        candidates = sorted(
            path.name
            for path in diffusion.glob("minimax-h3-image*.safetensors")
            if path.is_file()
        )
    except OSError:
        candidates = []
    return candidates[0] if candidates else DEFAULT_TELA_CHECKPOINT


def resolve_install(root_setting: Any, *, port: int = DEFAULT_TELA_PORT) -> TelaInstall:
    root, _ = resolve_root_dir(root_setting)
    executable = _default_studio_executable(root)
    if not executable.is_file():
        raise TelaServiceError(f"未找到 tela 可执行文件：{executable}")
    config = _read_studio_config(root)
    models_dir = _default_models_dir(root, config)
    if models_dir is None:
        raise TelaServiceError("studio_config.json 缺少 models_dir，无法推导模型目录")
    if not models_dir.is_dir():
        raise TelaServiceError(f"tela 模型目录不存在：{models_dir}")
    gpu_device = config.get("gpu_device")
    if isinstance(gpu_device, bool) or not isinstance(gpu_device, int):
        gpu_device = None
    return TelaInstall(
        root_dir=root,
        executable=executable,
        models_dir=models_dir,
        checkpoint=_pick_checkpoint(models_dir),
        gpu_device=gpu_device,
        port=port,
    )


def _port_accepts(port: int, timeout: float = 0.05) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=timeout):
            return True
    except OSError:
        return False


def detect_studio_active(ports: Any = None, timeout: float = 0.05) -> bool:
    """Studio 的本地 Web 服务一旦监听即视为占用，代理不与其争用 GPU。"""
    targets = STUDIO_PORT_RANGE if ports is None else ports
    return any(_port_accepts(port, timeout) for port in targets)


def _local_port_in_use(port: int) -> bool:
    return _port_accepts(port, timeout=0.1)


def _process_image_name(pid: int) -> str:
    try:
        if sys.platform == "win32":
            result = subprocess.run(
                ["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=5,
                creationflags=CREATE_NO_WINDOW,
            )
            for line in result.stdout.splitlines():
                line = line.strip()
                if not line.startswith('"'):
                    continue
                image = line.split('","', 1)[0].strip('"')
                return image
            return ""
        return Path(f"/proc/{pid}/comm").read_text(encoding="utf-8").strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def _terminate_pid(pid: int) -> None:
    try:
        os.kill(pid, signal.SIGTERM)
    except (OSError, ValueError):
        return
    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline:
        if sys.platform != "win32" and not Path(f"/proc/{pid}").exists():
            return
        if sys.platform == "win32" and not _process_image_name(pid):
            return
        time.sleep(0.1)


class TelaService:
    """本地托管 tela serve 进程。

    - 按需模式：任务真正需要 tela 时启动，空闲超时或出现 Studio 冲突时停止。
    - 常驻模式：启动后保持就绪，Studio 运行时让出，Studio 退出后恢复。
    """

    def __init__(
        self,
        settings: dict[str, Any],
        state_dir: Path,
        *,
        studio_detector: Callable[[], bool] | None = None,
        popen_factory: Callable[..., Any] | None = None,
        port_checker: Callable[[int], bool] | None = None,
        clock: Callable[[], float] | None = None,
        sleep: Callable[[float], None] | None = None,
    ) -> None:
        self.settings = dict(settings or {})
        enabled = self.settings.get("enabled")
        if enabled is None:
            enabled = sys.platform == "win32"
        self.enabled = bool(enabled)
        mode = str(self.settings.get("mode") or "on_demand").strip().lower()
        self.mode = mode if mode in {"on_demand", "resident"} else "on_demand"
        self.root_setting: Any = self.settings.get("root_dir")
        raw_port = self.settings.get("port", DEFAULT_TELA_PORT)
        try:
            port = int(raw_port)
        except (TypeError, ValueError):
            port = DEFAULT_TELA_PORT
        self.port = port if 1 <= port <= 65535 else DEFAULT_TELA_PORT
        try:
            self.idle_stop_seconds = max(
                0.0,
                float(
                    self.settings.get(
                        "idle_stop_seconds", DEFAULT_TELA_IDLE_STOP_SECONDS
                    )
                ),
            )
        except (TypeError, ValueError):
            self.idle_stop_seconds = DEFAULT_TELA_IDLE_STOP_SECONDS
        try:
            self.start_timeout_seconds = max(
                1.0,
                float(
                    self.settings.get(
                        "start_timeout_seconds", DEFAULT_TELA_START_TIMEOUT_SECONDS
                    )
                ),
            )
        except (TypeError, ValueError):
            self.start_timeout_seconds = DEFAULT_TELA_START_TIMEOUT_SECONDS
        self.studio_detector = studio_detector or detect_studio_active
        self.popen_factory = popen_factory or subprocess.Popen
        self.port_checker = port_checker or _local_port_in_use
        self.clock = clock or time.monotonic
        self.sleep = sleep or time.sleep
        self.state_dir = Path(state_dir)
        self.log_path = self.state_dir / "tela-serve.log"
        self.pid_path = self.state_dir / "tela-serve.pid"
        self._lock = threading.RLock()
        self._process: Any | None = None
        self._pid: int | None = None
        self._install: TelaInstall | None = None
        self._resolved_root: str | None = None
        self._state = "stopped" if self.managed else "unconfigured"
        self._last_error: str | None = None
        self._studio_active = False
        self._wanted = self.mode == "resident"
        self._started_at: float | None = None
        self._last_activity = self.clock()

    @property
    def managed(self) -> bool:
        if isinstance(self.root_setting, str):
            return bool(self.root_setting.strip())
        return self.root_setting is not None

    @property
    def endpoint(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    @property
    def wanted(self) -> bool:
        with self._lock:
            return self._wanted

    def set_mode(self, mode: str) -> None:
        normalized = str(mode or "on_demand").strip().lower()
        with self._lock:
            self.mode = normalized if normalized in {"on_demand", "resident"} else "on_demand"
            if self.mode == "resident":
                self._wanted = True
            elif not self._alive_locked():
                self._wanted = False

    def _alive_locked(self) -> bool:
        return self._process is not None and self._process.poll() is None

    def _pid_alive_locked(self) -> bool:
        return self._pid if self._alive_locked() else None

    def _write_pid_file(self, pid: int, root: str) -> None:
        try:
            self.state_dir.mkdir(parents=True, exist_ok=True)
            self.pid_path.write_text(
                json.dumps({"pid": pid, "root": root}, ensure_ascii=False),
                encoding="utf-8",
            )
        except OSError as exc:
            logger.warning("写入 tela pid 文件失败：%s", exc)

    def _remove_pid_file(self) -> None:
        try:
            self.pid_path.unlink(missing_ok=True)
        except OSError:
            pass

    def studio_running(self) -> bool:
        try:
            active = bool(self.studio_detector())
        except Exception:
            active = False
        with self._lock:
            self._studio_active = active
        return active

    def _refresh_process_locked(self) -> None:
        if self._process is None:
            return
        returncode = self._process.poll()
        if returncode is None:
            return
        previous_state = self._state
        previous_pid = self._pid
        self._process = None
        self._pid = None
        self._remove_pid_file()
        if previous_state != "stopped":
            self._state = "error"
            self._last_error = f"tela serve 已退出（退出码 {returncode}）"
            logger.warning(
                "tela serve 进程已退出：pid=%s state=%s 退出码=%s",
                previous_pid,
                previous_state,
                returncode,
            )

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            self._refresh_process_locked()
            if not self.managed:
                state = "unconfigured"
            else:
                state = self._state
            return {
                "managed": self.managed,
                "enabled": self.enabled,
                "mode": self.mode,
                "risk_required": self.mode == "resident",
                "state": state,
                "studio_active": bool(self._studio_active),
                "root_dir": self._resolved_root
                if self._resolved_root is not None
                else (
                    str(self.root_setting).strip()
                    if isinstance(self.root_setting, str)
                    and self.root_setting.strip()
                    and self.root_setting.strip().lower() != "auto"
                    else None
                ),
                "root_setting": (
                    str(self.root_setting).strip()
                    if self.root_setting is not None
                    else ""
                ),
                "executable": str(self._install.executable)
                if self._install is not None
                else None,
                "models_dir": str(self._install.models_dir)
                if self._install is not None
                else None,
                "endpoint": self.endpoint,
                "pid": self._pid_alive_locked(),
                "log_path": str(self.log_path),
                "last_error": self._last_error,
                "idle_stop_seconds": self.idle_stop_seconds,
                "started_at": self._started_at,
            }

    def _start_locked(self) -> None:
        if self._alive_locked():
            return
        if not self.managed:
            raise TelaServiceError("未配置 Tela-H3-Studio 根目录")
        try:
            install = resolve_install(self.root_setting, port=self.port)
        except TelaServiceError as exc:
            self._state = "error"
            self._last_error = str(exc)
            raise
        self._install = install
        self._resolved_root = str(install.root_dir)
        if self.studio_running():
            self._state = "conflict"
            self._last_error = STUDIO_CONFLICT_MESSAGE
            raise TelaServiceError(STUDIO_CONFLICT_MESSAGE)
        if self.port_checker(self.port):
            message = (
                f"tela 端口 {self.port} 已被其他进程占用；"
                "请先停止外部 tela serve 后重试"
            )
            self._state = "error"
            self._last_error = message
            raise TelaServiceError(message)
        try:
            self.state_dir.mkdir(parents=True, exist_ok=True)
            command = install.command()
            popen_kwargs: dict[str, Any] = {
                "cwd": str(install.root_dir),
                "stdin": subprocess.DEVNULL,
                "stderr": subprocess.STDOUT,
                "env": {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"},
            }
            if sys.platform == "win32":
                popen_kwargs["creationflags"] = CREATE_NO_WINDOW
            else:
                popen_kwargs["start_new_session"] = True
            with self.log_path.open("ab") as log_stream:
                popen_kwargs["stdout"] = log_stream
                logger.info("启动托管 tela serve：%s", " ".join(command))
                process = self.popen_factory(command, **popen_kwargs)
        except OSError as exc:
            message = f"启动 tela serve 失败：{exc}"
            self._state = "error"
            self._last_error = message
            raise TelaServiceError(message) from exc
        self._process = process
        self._pid = getattr(process, "pid", None)
        self._state = "starting"
        self._last_error = None
        self._started_at = self.clock()
        self._wanted = True
        if isinstance(self._pid, int):
            self._write_pid_file(self._pid, str(install.root_dir))

    def start(self) -> dict[str, Any]:
        with self._lock:
            self._refresh_process_locked()
            try:
                self._start_locked()
            except TelaServiceError:
                # 启动失败通常来自配置或端口冲突；保留错误状态供健康接口展示。
                raise
            return self.snapshot()

    def mark_ready(self) -> None:
        with self._lock:
            self._refresh_process_locked()
            if self._alive_locked():
                self._state = "ready"
                self._last_error = None
                self._last_activity = self.clock()

    def mark_start_failed(self, message: str) -> None:
        with self._lock:
            if self._alive_locked():
                return
            self._state = "error"
            self._last_error = message
            self._process = None
            self._pid = None
            self._remove_pid_file()

    def touch(self) -> None:
        with self._lock:
            self._last_activity = self.clock()

    def idle_expired(self, *, active_tasks: int = 0) -> bool:
        with self._lock:
            if self.mode != "on_demand" or active_tasks > 0:
                return False
            if not self._alive_locked() or self._state != "ready":
                return False
            return self.clock() - self._last_activity >= self.idle_stop_seconds

    def note_studio_conflict(self) -> None:
        with self._lock:
            self._studio_active = True
            if self._state != "error":
                self._state = "conflict"
                self._last_error = None

    def clear_conflict(self) -> None:
        with self._lock:
            self._studio_active = False
            if self._state == "conflict" and not self._alive_locked():
                self._state = "stopped"
                self._last_error = None

    def stop(
        self,
        *,
        clear_wanted: bool = True,
        next_state: str = "stopped",
        error: str | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            if clear_wanted:
                self._wanted = False
            process = self._process
            if process is not None and process.poll() is None:
                logger.info("停止托管 tela serve：pid=%s", self._pid)
                try:
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except Exception:
                        process.kill()
                        try:
                            process.wait(timeout=3)
                        except Exception:
                            pass
                except Exception as exc:
                    logger.warning("停止 tela serve 失败：%s", exc)
            self._process = None
            self._pid = None
            self._remove_pid_file()
            self._state = next_state
            self._last_error = error
            return self.snapshot()

    def startup_cleanup(self) -> None:
        """清理上次代理异常退出留下的托管 tela serve 子进程。"""
        try:
            raw = json.loads(self.pid_path.read_text(encoding="utf-8"))
        except OSError:
            return
        except ValueError:
            self._remove_pid_file()
            return
        pid = raw.get("pid") if isinstance(raw, dict) else None
        if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
            self._remove_pid_file()
            return
        image = _process_image_name(pid).lower()
        if image in {"tela.exe", "tela"}:
            logger.warning("清理残留托管 tela serve 进程：pid=%s", pid)
            _terminate_pid(pid)
        self._remove_pid_file()
