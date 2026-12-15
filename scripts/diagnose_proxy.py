#!/usr/bin/env python3
"""只读诊断本地代理的运行状态：配置、任务库、日志与后端可达性。

只读取配置文件、SQLite 数据库和日志文件，不启动代理、不修改任务状态、
不发起生成请求。后端探测使用短超时的只读 HTTP 调用，可用 --no-probe 关闭。
"""

from __future__ import annotations

import argparse
import copy
import json
import logging
import re
import sqlite3
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import yaml  # noqa: E402

from app_version import APP_VERSION  # noqa: E402
from runtime_paths import runtime_configuration  # noqa: E402

logger = logging.getLogger("proxy.diagnose")

ACTIVE_STATUSES = ("pending", "submitting", "running", "unknown")
SENSITIVE_KEYS = {
    "api_key",
    "access_token",
    "token",
    "password",
    "authorization",
    "secret",
}
LOG_ERROR_MARKERS = ("ERROR", "CRITICAL", "Traceback", "失败", "错误", "Exception")
# 日志文本里形如 api_key=xxx / token: xxx / Authorization Bearer xxx 的内联凭据。
_INLINE_SECRET_PATTERN = re.compile(
    rf"\b({'|'.join(sorted(SENSITIVE_KEYS, key=len, reverse=True))})"
    r"\b[\s:=]+(?:Bearer\s+)?([^\s,;]+)",
    re.IGNORECASE,
)
DEFAULT_PROBE_TIMEOUT = 2.0
DEFAULT_TAIL_LINES = 200
DEFAULT_ERROR_LIMIT = 20


def redact(value: Any) -> Any:
    """递归脱敏：把疑似凭据的键对应值替换为 <redacted>，URL 去掉查询串。"""
    if isinstance(value, dict):
        result: dict[str, Any] = {}
        for key, item in value.items():
            if str(key).lower() in SENSITIVE_KEYS:
                result[key] = "<redacted>" if item else item
            else:
                result[key] = redact(item)
        return result
    if isinstance(value, list):
        return [redact(item) for item in value]
    if isinstance(value, str):
        # 先剥离 URL 查询串，再脱敏文本里的内联凭据。
        if value.startswith(("http://", "https://")):
            try:
                parsed = urlsplit(value)
                value = f"{parsed.scheme}://{parsed.netloc}{parsed.path}"
            except ValueError:
                return "<invalid-url>"
        return _INLINE_SECRET_PATTERN.sub(r"\1=<redacted>", value)
    return value


def load_config(config_path: Path, user_config_path: Path | None) -> dict[str, Any]:
    """按与代理一致的方式读取基础配置并深度合并用户覆盖配置。"""
    base = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    if not isinstance(base, dict):
        raise ValueError(f"配置顶层必须是映射：{config_path}")
    if user_config_path and user_config_path.exists():
        override = yaml.safe_load(user_config_path.read_text(encoding="utf-8")) or {}
        if not isinstance(override, dict):
            raise ValueError(f"用户配置顶层必须是映射：{user_config_path}")
        base = _deep_merge(base, override)
    return base


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = copy.deepcopy(value)
    return merged


def config_summary(config: dict[str, Any]) -> dict[str, Any]:
    """抽取与排障相关、且不含凭据的配置摘要。"""
    comfy = config.get("comfyui") or {}
    tela = config.get("tela") or {}
    server = config.get("server") or {}
    storage = config.get("storage") or {}
    cloud = config.get("cloud") or {}
    return {
        "version": APP_VERSION,
        "server": {
            "listen": f"{server.get('host', '127.0.0.1')}:{server.get('port', 8787)}",
            "allow_remote": bool(server.get("allow_remote", False)),
            "max_active_tasks": server.get("max_active_tasks", 3),
        },
        "comfyui": {
            "base_urls": comfy.get("base_urls") or [],
            "max_wait_seconds": comfy.get("max_wait_seconds"),
            "image_max_wait_seconds": comfy.get("image_max_wait_seconds"),
            "video_max_wait_seconds": comfy.get("video_max_wait_seconds"),
        },
        "tela": {
            "enabled": bool(tela.get("enabled", False)),
            "image_edit_enabled": bool(tela.get("image_edit_enabled", False)),
            "enhance_enabled": bool(tela.get("enhance_enabled", True)),
            "video_enabled": bool(tela.get("video_enabled", False)),
            "base_urls": tela.get("base_urls") or [],
            "model": tela.get("model"),
        },
        "cloud": {"base_url": cloud.get("base_url")},
        "storage": {
            "state_db": storage.get("state_db"),
            "output_dir": storage.get("output_dir"),
            "retention_days": storage.get("retention_days"),
        },
    }


def collect_task_stats(
    state_db: Path, *, recent_limit: int = 5
) -> dict[str, Any]:
    """用只读连接统计任务状态；库不存在或损坏时返回 error 而非抛异常。"""
    result: dict[str, Any] = {
        "state_db": str(state_db),
        "available": False,
        "by_status": {},
        "active_count": 0,
        "recent_failures": [],
    }
    if not state_db.is_file():
        result["error"] = "任务库文件不存在"
        return result
    try:
        # mode=ro 确保诊断不会创建表、目录或触发 WAL 写入。
        uri = f"file:{state_db.as_posix()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=1)
        try:
            conn.row_factory = sqlite3.Row
            rows = conn.execute("SELECT status, COUNT(*) AS n FROM tasks GROUP BY status")
            by_status = {row["status"]: int(row["n"]) for row in rows}
            active = sum(int(by_status.get(status, 0)) for status in ACTIVE_STATUSES)
            failures = conn.execute(
                "SELECT id, kind, provider, error, updated_at FROM tasks "
                "WHERE status='failed' ORDER BY updated_at DESC LIMIT ?",
                (max(0, int(recent_limit)),),
            ).fetchall()
            recent = [
                {
                    "task_id": row["id"],
                    "kind": row["kind"],
                    "provider": row["provider"],
                    "error": _one_line(row["error"], 200),
                    "updated_at": row["updated_at"],
                }
                for row in failures
            ]
        finally:
            conn.close()
    except (sqlite3.Error, OSError) as exc:
        result["error"] = f"任务库读取失败：{exc}"
        return result
    result.update(
        available=True,
        by_status=by_status,
        active_count=active,
        recent_failures=recent,
    )
    return result


def _one_line(value: Any, limit: int) -> str | None:
    if value is None:
        return None
    text = " ".join(str(value).split())
    return text[:limit] + "..." if len(text) > limit else text


def collect_log_errors(
    logs_dir: Path,
    *,
    tail_lines: int = DEFAULT_TAIL_LINES,
    error_limit: int = DEFAULT_ERROR_LIMIT,
) -> dict[str, Any]:
    """读取日志尾部的错误行摘要，只保留脱敏后的单行片段。"""
    result: dict[str, Any] = {
        "logs_dir": str(logs_dir),
        "files": {},
        "samples": [],
    }
    if not logs_dir.is_dir():
        result["error"] = "日志目录不存在"
        return result
    samples: list[dict[str, str]] = []
    for path in sorted(logs_dir.glob("minimax_h3_proxy.*.log")):
        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError as exc:
            result["files"][path.name] = {"error": str(exc)}
            continue
        window = lines[-max(0, tail_lines) :] if tail_lines else lines
        matched = [
            line for line in window if any(mark in line for mark in LOG_ERROR_MARKERS)
        ]
        result["files"][path.name] = {
            "tail_lines": len(window),
            "error_lines": len(matched),
        }
        for line in matched:
            if len(samples) >= error_limit:
                break
            samples.append({"file": path.name, "line": redact(_one_line(line, 240) or "")})
    result["samples"] = samples
    return result


def probe_url(url: str, timeout: float) -> dict[str, Any]:
    """对单个 URL 做只读 GET 探测；不发凭据、不解析响应体。"""
    entry: dict[str, Any] = {"url": redact(url)}
    if not url.startswith(("http://", "https://")):
        entry.update(reachable=False, error="非法 URL")
        return entry
    try:
        request = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(request, timeout=timeout) as response:
            response.read(1)
            entry.update(reachable=True, status=response.status)
    except urllib.error.HTTPError as exc:
        # HTTP 状态码本身说明服务可达。
        entry.update(reachable=True, status=exc.code)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        entry.update(reachable=False, error=_one_line(getattr(exc, "reason", exc), 160))
    return entry


def probe_backends(
    config: dict[str, Any], *, timeout: float = DEFAULT_PROBE_TIMEOUT
) -> dict[str, Any]:
    """探测后端可达性：ComfyUI 用根路径，tela 用真实健康端点 /health。

    tela serve 不在根路径注册 handler（GET / 返回 404），但 GET /health 返回
    ok/ready/status；因此 tela 必须探测 /health，否则可达性会被误报成 404。
    拼接方式与 src/tela.py 的生产预检一致（base_url.rstrip('/') + '/health'）。
    """
    comfy = config.get("comfyui") or {}
    tela = config.get("tela") or {}
    endpoints: dict[str, list[str]] = {
        "comfyui": [str(url) for url in comfy.get("base_urls") or []],
        "tela": [str(url).rstrip("/") + "/health" for url in tela.get("base_urls") or []],
    }
    result: dict[str, Any] = {}
    for group, urls in endpoints.items():
        result[group] = [probe_url(url, timeout) for url in urls]
    return result


def resolve_state_db(
    config: dict[str, Any], config_path: Path, data_dir: Path
) -> Path:
    """按与代理一致的优先级解析任务库路径。"""
    configured = (config.get("storage") or {}).get("state_db")
    if configured:
        path = Path(str(configured)).expanduser()
    else:
        path = Path("data/proxy_state.sqlite3")
    if not path.is_absolute():
        path = config_path.parent / path
    if not path.is_file():
        fallback = data_dir / "data" / "proxy_state.sqlite3"
        if fallback.is_file():
            return fallback
    return path.resolve()


def build_report(args: argparse.Namespace) -> dict[str, Any]:
    """组装完整诊断报告；每个子系统独立捕获异常，避免一处失败中断全局。"""
    runtime = runtime_configuration()
    config_path = Path(args.config).expanduser().resolve() if args.config else runtime.config_path
    user_config = (
        Path(args.user_config).expanduser().resolve()
        if args.user_config
        else runtime.user_config_path
    )
    data_dir = Path(args.data_dir).expanduser().resolve() if args.data_dir else runtime.paths.data_dir
    logs_dir = Path(args.logs_dir).expanduser().resolve() if args.logs_dir else runtime.paths.logs_dir

    report: dict[str, Any] = {
        "app_version": APP_VERSION,
        "paths": {
            "config": str(config_path),
            "user_config": str(user_config) if user_config else None,
            "data_dir": str(data_dir),
            "logs_dir": str(logs_dir),
        },
    }

    try:
        config = load_config(config_path, user_config)
        report["config"] = config_summary(config)
    except (OSError, ValueError, yaml.YAMLError) as exc:
        config = {}
        report["config"] = {"error": _one_line(exc, 300)}

    state_db = (
        Path(args.state_db).expanduser().resolve()
        if args.state_db
        else resolve_state_db(config, config_path, data_dir)
    )
    report["paths"]["state_db"] = str(state_db)
    report["tasks"] = collect_task_stats(state_db)
    report["logs"] = collect_log_errors(
        logs_dir,
        tail_lines=args.tail,
        error_limit=args.error_limit,
    )
    if args.no_probe:
        report["probe"] = {"skipped": True}
    else:
        report["probe"] = probe_backends(config, timeout=args.timeout)
    return report


def format_text(report: dict[str, Any]) -> str:
    """把报告渲染成适合终端阅读的文本。"""
    lines: list[str] = ["MiniMax 本地生成代理 · 只读诊断", "=" * 40]
    lines.append(f"应用版本：{report['app_version']}")
    for key, value in report["paths"].items():
        lines.append(f"路径[{key}]：{value}")

    lines.append("")
    lines.append("[配置摘要]")
    config = report.get("config", {})
    if "error" in config:
        lines.append(f"  ! {config['error']}")
    else:
        server = config.get("server", {})
        lines.append(
            f"  监听 {server.get('listen')} | 远程访问 {server.get('allow_remote')} "
            f"| 活动上限 {server.get('max_active_tasks')}"
        )
        comfy = config.get("comfyui", {})
        lines.append(f"  ComfyUI 实例 {len(comfy.get('base_urls') or [])} 个：{comfy.get('base_urls')}")
        tela = config.get("tela", {})
        lines.append(
            f"  tela 启用={tela.get('enabled')} 编辑={tela.get('image_edit_enabled')} "
            f"视频={tela.get('video_enabled')} 节点 {len(tela.get('base_urls') or [])} 个"
        )

    lines.append("")
    lines.append("[任务库]")
    tasks = report.get("tasks", {})
    if not tasks.get("available"):
        lines.append(f"  ! {tasks.get('error', '不可用')}")
    else:
        lines.append(f"  任务总数 {sum(tasks['by_status'].values())} | 活动 {tasks['active_count']}")
        lines.append(f"  状态分布 {tasks['by_status']}")
        for item in tasks.get("recent_failures", []):
            lines.append(f"  - {item['task_id']} [{item['kind']}/{item['provider']}] {item['error']}")

    lines.append("")
    lines.append("[日志错误摘要]")
    logs = report.get("logs", {})
    if "error" in logs:
        lines.append(f"  ! {logs['error']}")
    else:
        for name, info in logs.get("files", {}).items():
            if "error" in info:
                lines.append(f"  {name}: ! {info['error']}")
            else:
                lines.append(f"  {name}: 扫描 {info['tail_lines']} 行，错误 {info['error_lines']} 行")
        for sample in logs.get("samples", []):
            lines.append(f"  - [{sample['file']}] {sample['line']}")

    lines.append("")
    lines.append("[后端探测]")
    probe = report.get("probe", {})
    if probe.get("skipped"):
        lines.append("  已跳过（--no-probe）")
    else:
        for group, entries in probe.items():
            for entry in entries:
                state = f"HTTP {entry.get('status')}" if entry.get("reachable") else f"不可达：{entry.get('error')}"
                lines.append(f"  {group}: {entry['url']} -> {state}")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="只读诊断本地代理状态：配置、任务库、日志与后端可达性。"
    )
    parser.add_argument("--config", help="基础配置文件路径（默认按运行环境解析）")
    parser.add_argument("--user-config", help="用户覆盖配置文件路径")
    parser.add_argument("--data-dir", help="数据目录（用于定位任务库）")
    parser.add_argument("--logs-dir", help="日志目录")
    parser.add_argument("--state-db", help="任务库文件绝对路径，覆盖自动解析")
    parser.add_argument("--tail", type=int, default=DEFAULT_TAIL_LINES, help="每个日志扫描的尾部行数")
    parser.add_argument("--error-limit", type=int, default=DEFAULT_ERROR_LIMIT, help="最多输出的错误样例数")
    parser.add_argument("--timeout", type=float, default=DEFAULT_PROBE_TIMEOUT, help="后端探测超时（秒）")
    parser.add_argument("--no-probe", action="store_true", help="跳过后端 HTTP 探测")
    parser.add_argument("--json", action="store_true", dest="as_json", help="输出结构化 JSON")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    report = build_report(args)
    if args.as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(format_text(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
