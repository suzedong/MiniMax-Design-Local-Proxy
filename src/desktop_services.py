from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import os
import queue
import re
import secrets
import socket
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import yaml

from process_identity import process_start_token
from runtime_paths import PROJECT_ID, RuntimePaths
from tela import default_tela_enabled


class DesktopError(RuntimeError):
    pass


class InvalidUserConfig(DesktopError):
    """用户配置无法解析或未通过桌面字段校验，可在备份后修复。"""


class ConfigRebuildConfirmationRequired(DesktopError):
    """完整重建无法解析的配置前，需要用户明确确认丢失高级键。"""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class DesktopSettings:
    comfyui_urls: tuple[str, ...]
    output_dir: str
    auto_start: bool
    multi_shot_local: bool = True
    relight_local: bool = True
    storyboard_local: bool = True
    redraw_local: bool = True
    erase_local: bool = True
    outpaint_local: bool = True
    enhance_local: bool = True
    remove_background_local: bool = True
    panorama_local: bool = True
    layer_local: bool = True
    tela_enabled: bool = False
    tela_root_dir: str = ""
    tela_mode: str = "on_demand"


def default_desktop_settings(packaged: bool) -> DesktopSettings:
    return DesktopSettings(
        ("http://127.0.0.1:8188",),
        "generated_files",
        packaged,
        tela_enabled=default_tela_enabled(),
    )


def validate_http_urls(
    values: list[str] | tuple[str, ...], label: str
) -> tuple[str, ...]:
    urls = tuple(dict.fromkeys(value.strip().rstrip("/") for value in values if value.strip()))
    if not urls:
        raise DesktopError(f"至少填写一个 {label} 地址。")
    for url in urls:
        try:
            parsed = urlsplit(url)
            _ = parsed.port
        except ValueError as exc:
            raise DesktopError(f"{label} 地址无效：{url}") from exc
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.query
            or parsed.fragment
        ):
            raise DesktopError(f"{label} 地址仅支持无账号、查询或片段的 HTTP/HTTPS URL：{url}")
    return urls


def _read_user_config(path: Path) -> dict[str, Any]:
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return {}
    except OSError as exc:
        raise DesktopError(f"无法读取用户配置 {path}：{exc}") from exc
    try:
        data = yaml.safe_load(raw.decode("utf-8")) or {}
    except (UnicodeDecodeError, yaml.YAMLError) as exc:
        raise InvalidUserConfig(f"用户配置不是有效的 UTF-8 YAML：{path}；{exc}") from exc
    if not isinstance(data, dict):
        raise InvalidUserConfig(f"用户配置顶层必须是映射：{path}")
    return data


def load_desktop_settings(path: Path, packaged: bool) -> DesktopSettings:
    data = _read_user_config(path)
    defaults = default_desktop_settings(packaged)
    try:
        comfyui = data.get("comfyui", {})
        storage = data.get("storage", {})
        desktop = data.get("desktop", {})
        tela = data.get("tela", {})
        if not all(
            isinstance(value, dict) for value in (comfyui, storage, desktop, tela)
        ):
            raise DesktopError("用户配置中的 comfyui、storage、desktop 和 tela 必须是映射。")
        raw_urls = comfyui.get("base_urls", list(defaults.comfyui_urls))
        if not isinstance(raw_urls, list) or not all(isinstance(value, str) for value in raw_urls):
            raise DesktopError("comfyui.base_urls 必须是字符串数组。")
        output_dir = storage.get("output_dir", defaults.output_dir)
        auto_start = desktop.get("auto_start", defaults.auto_start)
        multi_shot_local = desktop.get("multi_shot_local", defaults.multi_shot_local)
        relight_local = desktop.get("relight_local", defaults.relight_local)
        storyboard_local = desktop.get("storyboard_local", defaults.storyboard_local)
        redraw_local = desktop.get("redraw_local", defaults.redraw_local)
        erase_local = desktop.get("erase_local", defaults.erase_local)
        outpaint_local = desktop.get("outpaint_local", defaults.outpaint_local)
        enhance_local = desktop.get("enhance_local", defaults.enhance_local)
        remove_background_local = desktop.get(
            "remove_background_local", defaults.remove_background_local
        )
        panorama_local = desktop.get("panorama_local", defaults.panorama_local)
        layer_local = desktop.get("layer_local", defaults.layer_local)
        if not isinstance(output_dir, str) or not output_dir.strip() or "\x00" in output_dir:
            raise DesktopError("storage.output_dir 必须是非空路径。")
        if not isinstance(auto_start, bool):
            raise DesktopError("desktop.auto_start 必须是布尔值。")
        if not isinstance(multi_shot_local, bool):
            raise DesktopError("desktop.multi_shot_local 必须是布尔值。")
        if not isinstance(relight_local, bool):
            raise DesktopError("desktop.relight_local 必须是布尔值。")
        if not isinstance(storyboard_local, bool):
            raise DesktopError("desktop.storyboard_local 必须是布尔值。")
        if not isinstance(redraw_local, bool):
            raise DesktopError("desktop.redraw_local 必须是布尔值。")
        if not isinstance(erase_local, bool):
            raise DesktopError("desktop.erase_local 必须是布尔值。")
        if not isinstance(outpaint_local, bool):
            raise DesktopError("desktop.outpaint_local 必须是布尔值。")
        if not isinstance(enhance_local, bool):
            raise DesktopError("desktop.enhance_local 必须是布尔值。")
        if not isinstance(remove_background_local, bool):
            raise DesktopError("desktop.remove_background_local 必须是布尔值。")
        if not isinstance(panorama_local, bool):
            raise DesktopError("desktop.panorama_local 必须是布尔值。")
        if not isinstance(layer_local, bool):
            raise DesktopError("desktop.layer_local 必须是布尔值。")
        tela_enabled = tela.get("enabled", defaults.tela_enabled)
        tela_root_dir = tela.get("root_dir", defaults.tela_root_dir)
        tela_mode = tela.get("mode", defaults.tela_mode)
        if not isinstance(tela_enabled, bool):
            raise DesktopError("tela.enabled 必须是布尔值。")
        if tela_root_dir is None:
            tela_root_dir = ""
        if not isinstance(tela_root_dir, str) or "\x00" in tela_root_dir:
            raise DesktopError("tela.root_dir 必须是字符串或 null。")
        if not isinstance(tela_mode, str) or tela_mode not in {"on_demand", "resident"}:
            raise DesktopError("tela.mode 必须是 on_demand 或 resident。")
        return DesktopSettings(
            validate_http_urls(raw_urls, "ComfyUI"),
            output_dir.strip(),
            auto_start,
            multi_shot_local,
            relight_local,
            storyboard_local,
            redraw_local,
            erase_local,
            outpaint_local,
            enhance_local,
            remove_background_local,
            panorama_local,
            layer_local,
            tela_enabled,
            tela_root_dir.strip(),
            tela_mode,
        )
    except InvalidUserConfig:
        raise
    except DesktopError as exc:
        raise InvalidUserConfig(f"用户配置字段无效：{exc}") from exc


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        if os.name != "nt":
            os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise


def _backup_invalid_config(path: Path) -> Path | None:
    try:
        original = path.read_bytes()
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise DesktopError(f"无法备份无效用户配置，已拒绝覆盖 {path}：{exc}") from exc
    backup = path.with_name(f"{path.name}.invalid-{time.time_ns()}")
    try:
        _atomic_write(backup, original)
    except OSError as exc:
        raise DesktopError(f"无法备份无效用户配置，已拒绝覆盖 {path}：{exc}") from exc
    return backup


def save_desktop_settings(
    path: Path, settings: DesktopSettings, *, allow_full_rebuild: bool = True
) -> Path | None:
    urls = validate_http_urls(settings.comfyui_urls, "ComfyUI")
    tela_root_dir = settings.tela_root_dir.strip()
    if "\x00" in tela_root_dir:
        raise DesktopError("tela.root_dir 不能包含空字符。")
    tela_mode = settings.tela_mode
    if tela_mode not in {"on_demand", "resident"}:
        raise DesktopError("tela.mode 必须是 on_demand 或 resident。")
    output_dir = settings.output_dir.strip()
    if not output_dir or "\x00" in output_dir:
        raise DesktopError("输出目录不能为空。")

    backup: Path | None = None
    try:
        load_desktop_settings(path, packaged=False)
    except InvalidUserConfig:
        try:
            data = _read_user_config(path)
        except InvalidUserConfig as exc:
            if not allow_full_rebuild:
                raise ConfigRebuildConfirmationRequired(str(exc)) from exc
            # 只有无法解析、无法保留高级键时才完整重建；字段无效仍保留其余键。
            backup = _backup_invalid_config(path)
            data = {}
        else:
            backup = _backup_invalid_config(path)
    else:
        data = _read_user_config(path)

    for section in ("comfyui", "storage", "desktop", "tela"):
        if not isinstance(data.get(section), dict):
            data[section] = {}
    data["comfyui"]["base_urls"] = list(urls)
    data["storage"]["output_dir"] = output_dir
    data["desktop"]["auto_start"] = bool(settings.auto_start)
    data["desktop"]["multi_shot_local"] = bool(settings.multi_shot_local)
    data["desktop"]["relight_local"] = bool(settings.relight_local)
    data["desktop"]["storyboard_local"] = bool(settings.storyboard_local)
    data["desktop"]["redraw_local"] = bool(settings.redraw_local)
    data["desktop"]["erase_local"] = bool(settings.erase_local)
    data["desktop"]["outpaint_local"] = bool(settings.outpaint_local)
    data["desktop"]["enhance_local"] = bool(settings.enhance_local)
    data["desktop"]["remove_background_local"] = bool(settings.remove_background_local)
    data["desktop"]["panorama_local"] = bool(settings.panorama_local)
    data["desktop"]["layer_local"] = bool(settings.layer_local)
    data["tela"]["enabled"] = bool(settings.tela_enabled)
    # 旧版桌面面板写入的独立能力开关、节点地址与模型标识已取消，保存时清理残留键。
    for obsolete_key in (
        "image_edit_enabled",
        "enhance_enabled",
        "video_enabled",
        "base_urls",
        "api_key",
        "model",
        "video_model",
        "video_ref_model",
        "upscaler",
        "quant",
        "preflight_cache_seconds",
    ):
        data["tela"].pop(obsolete_key, None)
    if tela_root_dir:
        data["tela"]["root_dir"] = tela_root_dir
    else:
        # 留空时删除覆盖，使 config.yaml 的 auto 自动探测生效。
        data["tela"].pop("root_dir", None)
    data["tela"]["mode"] = tela_mode
    serialized = yaml.safe_dump(data, allow_unicode=True, sort_keys=False).encode("utf-8")
    try:
        _atomic_write(path, serialized)
    except OSError as exc:
        raise DesktopError(f"无法保存用户配置 {path}：{exc}") from exc
    return backup


class SingleInstance:
    def __init__(self, paths: RuntimePaths):
        self.paths = paths
        self.endpoint_path = paths.data_dir / "desktop-instance.json"
        self.lock_path = paths.data_dir / "desktop-instance.lock"
        self._handle: int | None = None
        self._lock_stream = None
        self._listener: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self._token = ""
        self._activations: queue.Queue[None] = queue.Queue()

    def acquire(self) -> bool:
        if sys.platform == "win32":
            import ctypes

            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
            kernel32.CreateMutexW.restype = ctypes.c_void_p
            kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
            kernel32.CloseHandle.restype = ctypes.c_bool
            self._kernel32 = kernel32
            suffix = hashlib.sha256(self.paths.instance_id.encode("utf-8")).hexdigest()[:24]
            handle = kernel32.CreateMutexW(None, False, f"Local\\MiniMaxDesignProxy_{suffix}")
            if not handle:
                raise ctypes.WinError(ctypes.get_last_error())
            if ctypes.get_last_error() == 183:
                kernel32.CloseHandle(handle)
                return False
            self._handle = handle
        elif sys.platform == "darwin":
            import fcntl

            self.paths.data_dir.mkdir(parents=True, exist_ok=True)
            self._lock_stream = self.lock_path.open("a+b")
            try:
                fcntl.flock(self._lock_stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                self._lock_stream.close()
                self._lock_stream = None
                return False
        else:
            raise DesktopError(f"当前平台不支持桌面单实例：{sys.platform}")
        try:
            self._start_activation_server()
        except Exception:
            self._release_lock()
            raise
        return True

    def _start_activation_server(self) -> None:
        self.paths.data_dir.mkdir(parents=True, exist_ok=True)
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            listener.bind(("127.0.0.1", 0))
            listener.listen(4)
            listener.settimeout(0.5)
            self._token = secrets.token_urlsafe(32)
            token = process_start_token(os.getpid())
            record = {
                "schema": 1,
                "project_id": PROJECT_ID,
                "instance_id": self.paths.instance_id,
                "pid": os.getpid(),
                "process_start_token": token,
                "port": listener.getsockname()[1],
                "token": self._token,
            }
            _atomic_write(self.endpoint_path, json.dumps(record, ensure_ascii=False).encode("utf-8"))
            self._listener = listener
            self._thread = threading.Thread(target=self._serve, name="desktop-instance", daemon=True)
            self._thread.start()
        except Exception:
            listener.close()
            raise

    def _serve(self) -> None:
        assert self._listener is not None
        while self._listener is not None:
            try:
                connection, address = self._listener.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            with connection:
                connection.settimeout(2)
                try:
                    if address[0] != "127.0.0.1":
                        continue
                    data = connection.recv(4096)
                    request = json.loads(data)
                    if (
                        not isinstance(request, dict)
                        or request.get("action") != "activate"
                        or not hmac.compare_digest(str(request.get("token", "")), self._token)
                    ):
                        connection.sendall(b'{"ok":false}')
                        continue
                    self._activations.put(None)
                    connection.sendall(b'{"ok":true}')
                except (OSError, ValueError, TypeError):
                    continue

    def activate_existing(self) -> None:
        try:
            record = json.loads(self.endpoint_path.read_text(encoding="utf-8"))
            if (
                record.get("project_id") != PROJECT_ID
                or record.get("instance_id") != self.paths.instance_id
                or not isinstance(record.get("token"), str)
                or not record["token"]
            ):
                raise DesktopError("已有控制台实例身份不符。")
            pid = int(record["pid"])
            port = int(record["port"])
            if not 1 <= port <= 65535:
                raise ValueError("invalid port")
            if process_start_token(pid) != record.get("process_start_token"):
                raise DesktopError("已有控制台进程身份或启动时间不符。")
            request = json.dumps({"action": "activate", "token": record["token"]}).encode("utf-8")
            with socket.create_connection(("127.0.0.1", port), timeout=2) as connection:
                connection.sendall(request)
                response = json.loads(connection.recv(4096))
            if response != {"ok": True}:
                raise DesktopError("已有控制台拒绝了激活请求。")
        except DesktopError:
            raise
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
            raise DesktopError(f"无法激活已有控制台；如刚发生异常退出，请稍后重试：{exc}") from exc

    def poll_activation(self) -> bool:
        try:
            self._activations.get_nowait()
            return True
        except queue.Empty:
            return False

    def _release_lock(self) -> None:
        if self._handle is not None:
            self._kernel32.CloseHandle(self._handle)
            self._handle = None
        if self._lock_stream is not None:
            import fcntl

            fcntl.flock(self._lock_stream.fileno(), fcntl.LOCK_UN)
            self._lock_stream.close()
            self._lock_stream = None

    def close(self) -> None:
        listener = self._listener
        self._listener = None
        if listener is not None:
            listener.close()
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None
        try:
            record = json.loads(self.endpoint_path.read_text(encoding="utf-8"))
            if hmac.compare_digest(str(record.get("token", "")), self._token):
                self.endpoint_path.unlink(missing_ok=True)
        except (OSError, ValueError, TypeError):
            pass
        self._release_lock()


_SENSITIVE_KEY_TOKENS = {
    "token",
    "secret",
    "password",
    "passwd",
    "authorization",
    "apikey",
    "api_key",
    "cookie",
    "credential",
    "credentials",
    "access_key",
    "private_key",
}
_SENSITIVE_KEY_SUFFIXES = ("token", "secret", "password", "apikey", "api_key")
_WINDOWS_USER_DIR = re.compile(
    r"(?i)(?P<drive>[A-Z]:)(?P<sep>(?:\\\\|\\|/)+)Users"
    r"(?P<sep2>(?:\\\\|\\|/)+)[^\\/\s\"']+"
)
_UNIX_USER_DIR = re.compile(r"(?<![\w.])(?:/Users|/home)/[^/\s\"']+")
_SENSITIVE_VALUE = re.compile(
    r"(?i)((?:access|refresh)[_-]?token|token|secret|password|passwd|"
    r"api[_-]?key|apikey|cookie|credentials?)"
    r"([\"'\s:=]+)(?!<redacted>)[^\s,\"'}&]+"
)


def _is_sensitive_key(key: str) -> bool:
    normalized = re.sub(r"[^a-z0-9]+", "_", key.casefold()).strip("_")
    if normalized in _SENSITIVE_KEY_TOKENS:
        return True
    return any(
        normalized.startswith(f"{token}_") or normalized.endswith(f"_{token}")
        for token in _SENSITIVE_KEY_SUFFIXES
    )


def is_internal_host(host: str) -> bool:
    """判断主机是否属于需要隐藏的内网/本机范围；回环地址保留以便诊断。"""
    name = host.casefold().strip("[]")
    if not name or name in {"localhost", "127.0.0.1", "::1"}:
        return False
    if name.endswith((".local", ".lan", ".internal", ".home", ".localdomain")):
        return True
    try:
        address = ipaddress.ip_address(name)
    except ValueError:
        return "." not in name
    return address.is_private or address.is_link_local or address.is_reserved


def _netloc(parsed: Any) -> str:
    host = parsed.hostname or ""
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    if parsed.port is not None:
        host += f":{parsed.port}"
    return host


class _DiagnosticRedactor:
    """一次导出内共享主机别名，保证结构化键替换后仍可区分、可解析。"""

    def __init__(self, sensitive_hosts: Any = (), sensitive_paths: Any = ()) -> None:
        self._explicit = {
            str(host).casefold()
            for host in sensitive_hosts
            if host and str(host).strip()
        }
        self._aliases: dict[str, str] = {}
        self._path_patterns: list[tuple[re.Pattern[str], str, int]] = []
        seen_paths: set[str] = set()
        for raw_path in sensitive_paths:
            if raw_path is None or not str(raw_path).strip():
                continue
            path = Path(raw_path)
            key = os.path.normcase(str(path))
            if key in seen_paths:
                continue
            seen_paths.add(key)
            alias = f"<path-{len(seen_paths)}>"
            variants = {str(path), path.as_posix()}
            for variant in list(variants):
                variants.add(json.dumps(variant)[1:-1])
            for candidate in variants:
                if len(candidate) <= 1:
                    continue
                flags = re.IGNORECASE if sys.platform == "win32" else 0
                self._path_patterns.append(
                    (re.compile(re.escape(candidate), flags), alias, len(candidate))
                )
        self._path_patterns.sort(key=lambda item: -item[2])

    def _alias(self, host: str) -> str | None:
        name = host.casefold().strip("[]")
        if not name:
            return None
        if name not in self._explicit and not is_internal_host(name):
            return None
        alias = self._aliases.get(name)
        if alias is None:
            alias = f"<host-{len(self._aliases) + 1}>"
            self._aliases[name] = alias
        return alias

    def redact_text(self, text: str) -> str:
        for pattern, alias, _ in self._path_patterns:
            text = pattern.sub(alias, text)
        home = str(Path.home())
        for candidate in (home, json.dumps(home)[1:-1]):
            if candidate and len(candidate) > 1:
                text = text.replace(candidate, "~")

        def redact_user_dir(match: re.Match[str]) -> str:
            original = match.group(0)
            return original.rsplit("/", 1)[0] + "/<user>"

        def redact_windows_dir(match: re.Match[str]) -> str:
            return (
                f"{match.group('drive')}{match.group('sep')}Users"
                f"{match.group('sep2')}<user>"
            )

        text = _WINDOWS_USER_DIR.sub(redact_windows_dir, text)
        text = _UNIX_USER_DIR.sub(redact_user_dir, text)
        text = re.sub(
            r"(?i)(authorization[\"'\s:=]+bearer\s+)[^\s,\"'}]+",
            r"\1<redacted>",
            text,
        )
        text = _SENSITIVE_VALUE.sub(r"\1\2<redacted>", text)

        def redact_url(match: re.Match[str]) -> str:
            try:
                parsed = urlsplit(match.group(0))
                hostname = parsed.hostname or ""
                port = parsed.port
            except ValueError:
                # 日志中的损坏 URL 不能让整份诊断导出失败，也不保留其中的主机名。
                return "<invalid-url>"
            alias = self._alias(hostname)
            if alias is None:
                netloc = _netloc(parsed)
            else:
                netloc = alias
                if port is not None:
                    netloc = f"{alias}:{port}"
            return urlunsplit((parsed.scheme, netloc, parsed.path, "", ""))

        text = re.sub(r"https?://[^\s\"'<>]+", redact_url, text)
        for name in sorted(self._explicit):
            self._alias(name)
        for name, alias in sorted(self._aliases.items(), key=lambda item: -len(item[0])):
            text = re.sub(
                r"(?i)(?<![\w.-])" + re.escape(name) + r"(?![\w.-])", alias, text
            )
        return text

    def redact(self, value: Any) -> Any:
        if isinstance(value, dict):
            result: dict[str, Any] = {}
            for index, (key, item) in enumerate(value.items()):
                new_key = self.redact_text(str(key))
                if new_key in result:
                    new_key = f"{new_key}#{index}"
                result[new_key] = (
                    "<redacted>" if _is_sensitive_key(str(key)) else self.redact(item)
                )
            return result
        if isinstance(value, (list, tuple)):
            return [self.redact(item) for item in value]
        if isinstance(value, str):
            return self.redact_text(value)
        return value


def redact_diagnostic_text(
    text: str, sensitive_hosts: Any = (), sensitive_paths: Any = ()
) -> str:
    return _DiagnosticRedactor(sensitive_hosts, sensitive_paths).redact_text(text)


def redact_diagnostic_value(
    value: Any, sensitive_hosts: Any = (), sensitive_paths: Any = ()
) -> Any:
    return _DiagnosticRedactor(sensitive_hosts, sensitive_paths).redact(value)
