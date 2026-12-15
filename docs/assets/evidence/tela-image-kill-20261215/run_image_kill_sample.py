"""在图片任务处于 running 阶段时强杀代理，重启后核对恢复分流。

预期（依据 src/proxy.py 的 recover_task）：
- 任务执行器为 tela、kind=image、无 provider_task_id；
- 重启后该任务直接 failed，错误提示缺少远端任务 ID、不可自动恢复；
- 不重提、不回退 ComfyUI，tela 活动计数归零。
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parent
REPO_ROOT = ROOT.parents[3]
BASE = "http://127.0.0.1:8787"
DB_PATH = REPO_ROOT / "data" / "proxy_state.sqlite3"
PROMPT = (
    "写实摄影，一只橘猫坐在窗边的木桌上，午后柔和阳光透过白纱帘，"
    "旁边有一杯热茶和一盆绿植，毛发细节清晰，自然色彩，浅景深，画面干净，无文字无水印。"
)


def iso_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def proxy_health() -> dict[str, Any]:
    try:
        body = httpx.get(f"{BASE}/__proxy/health", timeout=10).json()
    except Exception as exc:  # noqa: BLE001
        return {"error": f"{type(exc).__name__}: {exc}"}
    tela = body.get("tela") or {}
    instances = tela.get("instances") or {}
    return {
        "status": body.get("status"),
        "pid": body.get("pid"),
        "process_start_token": body.get("process_start_token"),
        "tasks": body.get("tasks"),
        "active_tasks": body.get("active_tasks"),
        "active_workers": body.get("active_workers"),
        "tela_instances": instances,
        "tela_active": sum(
            int(item.get("active") or 0)
            for item in instances.values()
            if isinstance(item, dict)
        ),
    }


def db_row(task_id: str) -> dict[str, Any] | None:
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
            "SELECT id, path, filename, media_type, position FROM files "
            "WHERE task_id = ? ORDER BY position",
            (task_id,),
        ).fetchall()
        result = dict(row)
        result["executor"] = executor["executor"] if executor else None
        result["files"] = [dict(item) for item in files]
        return result
    finally:
        conn.close()


def kill_proxy(pid: int) -> dict[str, Any]:
    started = time.monotonic()
    completed = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-Command",
            f"Stop-Process -Id {pid} -Force -ErrorAction Stop; "
            f"'killed={pid}'",
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    return {
        "pid": pid,
        "returncode": completed.returncode,
        "stdout": completed.stdout.strip(),
        "stderr": completed.stderr.strip(),
        "elapsed_seconds": round(time.monotonic() - started, 3),
    }


def wait_image(task_id: str, deadline_seconds: float = 900) -> dict[str, Any]:
    started = time.monotonic()
    deadline = started + deadline_seconds
    transitions: list[dict[str, Any]] = []
    last_status: str | None = None
    body: dict[str, Any] = {}
    while time.monotonic() < deadline:
        elapsed = round(time.monotonic() - started, 3)
        try:
            query = httpx.get(f"{BASE}/api/v2/image/minimax/tasks/{task_id}", timeout=15)
            body = query.json()
        except Exception:  # noqa: BLE001
            time.sleep(0.3)
            continue
        status = body.get("status") if isinstance(body, dict) else None
        if status != last_status:
            transitions.append({"elapsed": elapsed, "status": status})
            last_status = status
        if status in {"success", "failed"}:
            break
        time.sleep(0.3)
    return {
        "transitions": transitions,
        "total_elapsed_s": round(time.monotonic() - started, 3),
        "final_query": body,
    }


def main() -> int:
    result: dict[str, Any] = {
        "sample": "图片任务 running 阶段强杀代理后的重启恢复分流",
        "recorded_at": iso_now(),
        "health_before": proxy_health(),
    }

    payload = {"prompt": PROMPT, "ratio": "16:9", "resolution": "1K", "seed": 20261226, "n": 1}
    result["request"] = payload
    started = time.monotonic()
    response = httpx.post(
        f"{BASE}/api/v2/image/minimax/generate", json=payload, timeout=60
    )
    body = response.json()
    task_id = body.get("task_id")
    result["submit"] = {
        "status_code": response.status_code,
        "elapsed_seconds": round(time.monotonic() - started, 3),
        "body": body,
    }
    result["task_id"] = task_id
    if not task_id:
        (ROOT / "result-image-kill.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 1

    # 等待任务进入 running（tela 同步接口：提交阶段即 writing 实例_url）。
    deadline = time.monotonic() + 120
    running_row: dict[str, Any] | None = None
    while time.monotonic() < deadline:
        running_row = db_row(task_id)
        if running_row and running_row.get("status") in {"submitting", "running"}:
            break
        time.sleep(0.1)
    result["row_before_kill"] = running_row
    result["health_before_kill"] = proxy_health()

    pid = int(result["health_before_kill"].get("pid") or 0)
    result["kill"] = kill_proxy(pid)
    result["health_after_kill"] = proxy_health()
    result["row_after_kill"] = db_row(task_id)

    # 等待端口释放，确认进程确实退出。
    for _ in range(60):
        time.sleep(0.5)
        try:
            httpx.get(f"{BASE}/__proxy/health", timeout=1)
        except Exception:
            result["port_closed"] = True
            break
    else:
        result["port_closed"] = False

    (ROOT / "result-image-kill.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2, default=str) + "\n",
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "task_id": task_id,
                "row_before_kill": {
                    k: (running_row or {}).get(k)
                    for k in ["status", "executor", "instance_url", "provider_task_id"]
                },
                "kill": result["kill"],
                "row_after_kill": {
                    k: (result["row_after_kill"] or {}).get(k)
                    for k in ["status", "executor", "instance_url", "provider_task_id"]
                },
                "port_closed": result.get("port_closed"),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
