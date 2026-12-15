"""验证 tela 单节点容量在图片与视频之间共用、满载时回退 ComfyUI 且结束后释放。

样本流程：
1. 提交一个 T2V 视频任务，占住唯一的 tela 节点（容量固定为 1）。
2. 在视频仍在运行时提交一个 T2I 图片任务，观察它是否跳过 tela 回退 ComfyUI。
3. 等待两者结束，核对 tela 活动计数归零。
4. 再提交一个 T2I 图片任务，确认容量已释放、重新命中 tela。
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parent
REPO_ROOT = ROOT.parents[3]
BASE = "http://127.0.0.1:8787"
TELA_BASE = "http://127.0.0.1:8765"
DB_PATH = REPO_ROOT / "data" / "proxy_state.sqlite3"

VIDEO_PROMPT = "a calm blue sky with slow drifting clouds, static camera"
IMAGE_PROMPT = (
    "写实摄影，一只橘猫坐在窗边的木桌上，午后柔和阳光透过白纱帘，"
    "旁边有一杯热茶和一盆绿植，毛发细节清晰，自然色彩，浅景深，画面干净，无文字无水印。"
)


def iso_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def proxy_health() -> dict[str, Any]:
    try:
        body = httpx.get(f"{BASE}/__proxy/health", timeout=10).json()
    except Exception as exc:  # noqa: BLE001 - 证据脚本保留原始失败
        return {"error": f"{type(exc).__name__}: {exc}"}
    tela = body.get("tela") or {}
    instances = tela.get("instances") or {}
    return {
        "status": body.get("status"),
        "pid": body.get("pid"),
        "tasks": body.get("tasks"),
        "active_tasks": body.get("active_tasks"),
        "active_workers": body.get("active_workers"),
        "instances": body.get("instances"),
        "tela_enabled": tela.get("enabled"),
        "tela_instances": instances,
        "tela_active": sum(
            int(item.get("active") or 0)
            for item in instances.values()
            if isinstance(item, dict)
        ),
        "tela_capacity": sum(
            int(item.get("capacity") or 0)
            for item in instances.values()
            if isinstance(item, dict)
        ),
    }


def tela_health() -> dict[str, Any]:
    try:
        body = httpx.get(f"{TELA_BASE}/health", timeout=10).json()
    except Exception as exc:  # noqa: BLE001
        return {"error": f"{type(exc).__name__}: {exc}"}
    return {
        "ok": body.get("ok"),
        "renders": body.get("renders"),
        "jobs_in_progress": body.get("jobs_in_progress"),
        "jobs_queued": body.get("jobs_queued"),
        "degraded_reason": (body.get("residency") or {}).get("degraded_reason"),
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


def submit_video(seed: int) -> dict[str, Any]:
    payload = {
        "prompt": VIDEO_PROMPT,
        "model": "minimax-h3",
        "duration": 1,
        "ratio": "16:9",
        "width": 512,
        "height": 288,
        "generate_audio": False,
        "seed": seed,
    }
    started = time.monotonic()
    response = httpx.post(
        f"{BASE}/api/v1/video/minimax-v3/generate", json=payload, timeout=60
    )
    elapsed = round(time.monotonic() - started, 3)
    body = response.json()
    return {
        "payload": payload,
        "elapsed_seconds": elapsed,
        "status_code": response.status_code,
        "body": body,
        "task_id": body.get("task_id") if isinstance(body, dict) else None,
    }


def submit_image(seed: int) -> dict[str, Any]:
    payload = {
        "prompt": IMAGE_PROMPT,
        "ratio": "16:9",
        "resolution": "1K",
        "seed": seed,
        "n": 1,
    }
    started = time.monotonic()
    response = httpx.post(
        f"{BASE}/api/v2/image/minimax/generate", json=payload, timeout=60
    )
    elapsed = round(time.monotonic() - started, 3)
    body = response.json()
    return {
        "payload": payload,
        "elapsed_seconds": elapsed,
        "status_code": response.status_code,
        "body": body,
        "task_id": body.get("task_id") if isinstance(body, dict) else None,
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
            time.sleep(0.5)
            continue
        status = body.get("status") if isinstance(body, dict) else None
        if status != last_status:
            transitions.append({"elapsed": elapsed, "status": status})
            last_status = status
        if status in {"success", "failed"}:
            break
        time.sleep(0.5)
    return {
        "transitions": transitions,
        "total_elapsed_s": round(time.monotonic() - started, 3),
        "final_query": body,
    }


def wait_video(task_id: str, deadline_seconds: float = 900) -> dict[str, Any]:
    started = time.monotonic()
    deadline = started + deadline_seconds
    transitions: list[dict[str, Any]] = []
    last_status: str | None = None
    body: dict[str, Any] = {}
    while time.monotonic() < deadline:
        elapsed = round(time.monotonic() - started, 3)
        try:
            query = httpx.get(
                f"{BASE}/api/v1/video/minimax-v3/tasks/{task_id}", timeout=15
            )
            body = query.json()
        except Exception:  # noqa: BLE001
            time.sleep(0.5)
            continue
        status = body.get("status") if isinstance(body, dict) else None
        if status != last_status:
            transitions.append({"elapsed": elapsed, "status": status})
            last_status = status
        if status in {"success", "failed"}:
            break
        time.sleep(0.5)
    return {
        "transitions": transitions,
        "total_elapsed_s": round(time.monotonic() - started, 3),
        "final_query": body,
    }


def collect_output(row: dict[str, Any] | None, label: str) -> dict[str, Any] | None:
    if not row or not row.get("files"):
        return None
    file_row = row["files"][0]
    source = Path(str(file_row["path"]))
    if not source.exists():
        return {"missing": str(source)}
    suffix = source.suffix or ".bin"
    target = ROOT / f"output-{label}{suffix}"
    target.write_bytes(source.read_bytes())
    return {
        "file": target.name,
        "bytes": target.stat().st_size,
        "sha256": sha256_file(target),
        "task_file_id": file_row["id"],
        "task_file_filename": file_row["filename"],
        "source_path": str(source),
    }


def main() -> int:
    result: dict[str, Any] = {
        "sample": "tela 单节点容量在图片与视频之间共用、满载跳过与释放",
        "recorded_at": iso_now(),
        "health_before": {"proxy": proxy_health(), "tela": tela_health()},
    }

    video = submit_video(20261221)
    result["video_submit"] = video
    video_task_id = video.get("task_id")
    if not video_task_id:
        (ROOT / "result.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 1

    # 等待视频真正占用 tela 节点（写入 instance_url 指向 tela 才算占位）。
    occupy_deadline = time.monotonic() + 60
    video_row: dict[str, Any] | None = None
    while time.monotonic() < occupy_deadline:
        video_row = db_row(video_task_id)
        if video_row and str(video_row.get("instance_url") or "").startswith(TELA_BASE):
            break
        time.sleep(0.2)
    result["video_row_while_occupying"] = video_row
    result["health_video_occupying"] = {
        "proxy": proxy_health(),
        "tela": tela_health(),
    }

    # 视频仍在跑时提交图片任务：应跳过 tela 回退 ComfyUI。
    image = submit_image(20261222)
    result["image_submit_during_video"] = image
    image_task_id = image.get("task_id")
    result["image_row_soon_after_submit"] = (
        db_row(image_task_id) if image_task_id else None
    )
    result["health_image_just_submitted"] = {
        "proxy": proxy_health(),
        "tela": tela_health(),
    }

    if image_task_id:
        result["image_wait"] = wait_image(image_task_id)
        result["image_final_row"] = db_row(image_task_id)
        result["image_output"] = collect_output(result["image_final_row"], "image-busy")

    result["video_wait"] = wait_video(video_task_id)
    result["video_final_row"] = db_row(video_task_id)
    result["video_output"] = collect_output(result["video_final_row"], "video")
    result["health_after_both"] = {"proxy": proxy_health(), "tela": tela_health()}

    # 容量应已释放：再提交一个图片任务，应重新命中 tela。
    image2 = submit_image(20261223)
    result["image2_submit_after_release"] = image2
    image2_task_id = image2.get("task_id")
    if image2_task_id:
        result["image2_wait"] = wait_image(image2_task_id)
        result["image2_final_row"] = db_row(image2_task_id)
        result["image2_output"] = collect_output(result["image2_final_row"], "image-free")

    result["health_after_all"] = {"proxy": proxy_health(), "tela": tela_health()}
    (ROOT / "result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2, default=str) + "\n",
        encoding="utf-8",
    )

    def brief(row: dict[str, Any] | None) -> dict[str, Any]:
        if not row:
            return {}
        return {
            "id": row.get("id"),
            "status": row.get("status"),
            "executor": row.get("executor"),
            "instance_url": row.get("instance_url"),
            "provider_task_id": row.get("provider_task_id"),
        }

    summary = {
        "video": brief(result.get("video_final_row")),
        "image_during_video": brief(result.get("image_final_row")),
        "image_after_release": brief(result.get("image2_final_row")),
        "tela_active_while_video": result["health_video_occupying"]["proxy"].get(
            "tela_active"
        ),
        "tela_active_after_both": result["health_after_both"]["proxy"].get("tela_active"),
        "tela_active_end": result["health_after_all"]["proxy"].get("tela_active"),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
