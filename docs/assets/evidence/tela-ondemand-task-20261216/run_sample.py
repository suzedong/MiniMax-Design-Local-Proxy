"""经隔离配置的生产代理提交真实图片/视频任务，验证托管 tela serve 的按需启动与空闲停止。

前置：
- 使用仓库根目录的 `config.tela-ondemand-test.yaml`（由 config.yaml 派生：ComfyUI 地址改为本机
  不可达端口 18000-18002 以触发 tela 兜底、tela 固定 on_demand 且 idle_stop_seconds=12、
  监听 8788、数据/输出写入临时目录），启动命令见本目录 README 或 VERIFICATION-WINDOWS.md。
- 环境变量 PROXY_BASE 默认 http://127.0.0.1:8787；本样本通过环境变量指定 8788。
- 环境变量 EVIDENCE_DB 指向隔离任务库（只读查询）。
"""

from __future__ import annotations

import hashlib
import json
import os
import socket
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parent
BASE = os.environ.get("PROXY_BASE", "http://127.0.0.1:8787").rstrip("/")
DB_PATH = Path(os.environ["EVIDENCE_DB"]) if os.environ.get("EVIDENCE_DB") else None
TELA_PORT = 8765

REQUESTS: dict[str, dict[str, Any]] = {
    "image": {
        "endpoint": "/api/v2/image/minimax/generate",
        "poll": "/api/v2/image/minimax/tasks/{task_id}",
        "payload": {
            "prompt": (
                "写实摄影，一只橘猫坐在窗边的木桌上，午后柔和阳光透过白纱帘，"
                "旁边有一杯热茶和一盆绿植，毛发细节清晰，自然色彩，浅景深，画面干净，无文字无水印。"
            ),
            "ratio": "16:9",
            "resolution": "1K",
            "seed": 20261216,
            "n": 1,
        },
        "output": "output-image.png",
    },
    "video": {
        "endpoint": "/api/v1/video/minimax-v3/generate",
        "poll": "/api/v1/video/minimax-v3/tasks/{task_id}",
        "payload": {
            "prompt": "a white ball rolls steadily from the left side to the right side across a clear sky, camera static",
            "model": "minimax-h3",
            "width": 512,
            "height": 288,
            "ratio": "16:9",
            "duration": 1,
            "generate_audio": False,
            "seed": 20261217,
        },
        "output": "output-video.mp4",
    },
}


def iso_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def port_open(port: int) -> bool:
    with socket.socket() as sock:
        sock.settimeout(0.3)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def health_sample() -> dict[str, Any]:
    try:
        body = httpx.get(f"{BASE}/__proxy/health", timeout=3).json()
    except Exception as exc:  # noqa: BLE001
        return {"error": f"{type(exc).__name__}: {exc}"}
    tela = body.get("tela") or {}
    service = dict(tela.get("service") or {})
    return {
        "proxy_status": body.get("status"),
        "proxy_pid": body.get("pid"),
        "tasks": body.get("tasks"),
        "active_tasks": body.get("active_tasks"),
        "active_workers": body.get("active_workers"),
        "accepting_new": body.get("accepting_new"),
        "tela_enabled": tela.get("enabled"),
        "tela_instances": tela.get("instances"),
        "service": service,
        "port_8765_open": port_open(TELA_PORT),
    }


def db_row(task_id: str) -> dict[str, Any] | None:
    if DB_PATH is None:
        return None
    conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if row is None:
            return None
        executor = conn.execute(
            "SELECT executor FROM task_executors WHERE task_id = ?", (task_id,)
        ).fetchone()
        files = conn.execute(
            "SELECT id, path, filename, media_type, position FROM files WHERE task_id = ? ORDER BY position",
            (task_id,),
        ).fetchall()
        result = dict(row)
        result["executor"] = executor["executor"] if executor else None
        result["files"] = [dict(item) for item in files]
        return result
    finally:
        conn.close()


def event_from(health: dict[str, Any], status: str | None, elapsed: float) -> dict[str, Any]:
    service = health.get("service") or {}
    return {
        "elapsed": round(elapsed, 3),
        "task_status": status,
        "service_state": service.get("state"),
        "service_pid": service.get("pid"),
        "service_mode": service.get("mode"),
        "studio_active": service.get("studio_active"),
        "last_error": service.get("last_error"),
        "port_8765_open": health.get("port_8765_open"),
        "active_tasks": health.get("active_tasks"),
        "tela_instances": health.get("tela_instances"),
    }


def run(kind: str) -> dict[str, Any]:
    spec = REQUESTS[kind]
    payload = spec["payload"]
    request_file = ROOT / f"request-{kind}.json"
    request_file.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    initial = health_sample()
    result: dict[str, Any] = {
        "sample": f"真实{kind}任务经生产代理兜底触发托管 tela serve 按需启动与空闲停止",
        "recorded_at": iso_now(),
        "proxy_base": BASE,
        "initial_health": initial,
        "request_file": request_file.name,
        "request": payload,
        "timeline": [],
        "poll_errors": [],
    }
    assert initial["service"]["state"] == "stopped", initial
    assert initial["port_8765_open"] is False, initial

    started = time.monotonic()
    submit_started = time.monotonic()
    with httpx.Client(timeout=30) as client:
        response = client.post(f"{BASE}{spec['endpoint']}", json=payload)
    submit_elapsed = time.monotonic() - submit_started
    body = response.json()
    task_id = body.get("task_id") if isinstance(body, dict) else None
    result["submit"] = {
        "status_code": response.status_code,
        "elapsed": round(submit_elapsed, 3),
        "body": body,
    }
    if response.status_code != 200 or not task_id:
        result["final_row"] = None
        result["final_health"] = health_sample()
        return result

    result["task_id"] = task_id
    last_key: tuple[Any, ...] | None = None
    final_body: dict[str, Any] | None = None
    status: str | None = None
    deadline = time.monotonic() + 900
    while time.monotonic() < deadline:
        elapsed = time.monotonic() - started
        health = health_sample()
        try:
            query = httpx.get(f"{BASE}{spec['poll'].format(task_id=task_id)}", timeout=15)
            final_body = query.json()
            status = final_body.get("status") if isinstance(final_body, dict) else None
        except Exception as exc:  # noqa: BLE001
            result["poll_errors"].append({"elapsed": round(elapsed, 3), "error": f"{type(exc).__name__}: {exc}"})
        service = health.get("service") or {}
        key = (
            status,
            service.get("state"),
            service.get("pid"),
            health.get("port_8765_open"),
            service.get("studio_active"),
            (health.get("tela_instances") or {}).get("http://127.0.0.1:8765", {}).get("preflight"),
        )
        if key != last_key:
            result["timeline"].append(event_from(health, status, elapsed))
            last_key = key
        if status in {"success", "failed"}:
            break
        time.sleep(0.4)

    result["total_elapsed_s"] = round(time.monotonic() - started, 3)
    result["final_query"] = final_body
    final_row = db_row(task_id)
    result["final_row"] = final_row

    if final_row and final_row.get("status") == "success" and final_row.get("files"):
        file_row = final_row["files"][0]
        source = Path(str(file_row["path"]))
        target = ROOT / spec["output"]
        target.write_bytes(source.read_bytes())
        meta: dict[str, Any] = {
            "file": target.name,
            "bytes": target.stat().st_size,
            "sha256": sha256_file(target),
            "task_file_id": file_row["id"],
            "task_file_filename": file_row["filename"],
            "source_path": str(source),
        }
        if kind == "image":
            from PIL import Image

            with Image.open(target) as image:
                image.load()
                meta.update({"format": image.format, "mode": image.mode, "width": image.width, "height": image.height})
        else:
            probe = subprocess.run(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-print_format",
                    "json",
                    "-show_format",
                    "-show_streams",
                    str(target),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            meta["ffprobe_returncode"] = probe.returncode
            if probe.returncode == 0:
                (ROOT / "ffprobe.json").write_text(probe.stdout, encoding="utf-8")
                meta["ffprobe_file"] = "ffprobe.json"
            else:
                meta["ffprobe_error"] = probe.stderr.strip()[:500]
        result["output"] = meta

    # 等待空闲停止，记录服务状态变化直到 stopped 且 8765 关闭、pid 文件清理。
    idle_limit = float(initial["service"].get("idle_stop_seconds") or 12) + 30
    stop_deadline = time.monotonic() + idle_limit
    while time.monotonic() < stop_deadline:
        elapsed = time.monotonic() - started
        health = health_sample()
        service = health.get("service") or {}
        key = (
            status,
            service.get("state"),
            service.get("pid"),
            health.get("port_8765_open"),
            service.get("studio_active"),
            None,
        )
        if key != last_key:
            result["timeline"].append(event_from(health, status, elapsed))
            last_key = key
        if service.get("state") == "stopped":
            break
        time.sleep(0.4)

    result["final_health"] = health_sample()
    final_service = result["final_health"].get("service") or {}
    log_path = final_service.get("log_path")
    pid_path = str(Path(log_path).with_name("tela-serve.pid")) if log_path else None
    result["post_idle_checks"] = {
        "service_state": final_service.get("state"),
        "service_pid": final_service.get("pid"),
        "port_8765_open": result["final_health"].get("port_8765_open"),
        "pid_file_removed": (not Path(pid_path).exists()) if pid_path else None,
    }
    return result


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in REQUESTS:
        print(f"usage: {sys.argv[0]} image|video", file=sys.stderr)
        raise SystemExit(2)
    kind = sys.argv[1]
    data = run(kind)
    (ROOT / f"result-{kind}.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "task_id": data.get("task_id"),
                "submit": data.get("submit"),
                "final_status": (data.get("final_row") or {}).get("status"),
                "executor": (data.get("final_row") or {}).get("executor"),
                "total_elapsed_s": data.get("total_elapsed_s"),
                "timeline": data.get("timeline"),
                "post_idle_checks": data.get("post_idle_checks"),
                "output": data.get("output"),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    ok = (
        (data.get("final_row") or {}).get("status") == "success"
        and (data.get("final_row") or {}).get("executor") == "tela"
        and data.get("post_idle_checks", {}).get("service_state") == "stopped"
    )
    raise SystemExit(0 if ok else 1)
