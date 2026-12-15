"""经生产代理提交一次 tela 图片编辑抽样（1 图或 3 图），记录请求、轮询、任务行与输出。"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx
from PIL import Image

ROOT = Path(__file__).resolve().parent
REPO_ROOT = ROOT.parents[3]
BASE = "http://127.0.0.1:8787"
TELA_BASE = "http://127.0.0.1:8765"
DB_PATH = REPO_ROOT / "data" / "proxy_state.sqlite3"

SAMPLES: dict[str, dict[str, object]] = {
    "one": {
        "seed": 20261219,
        "size": "1024x1024",
        "inputs": ["input-1-red-circle.png"],
        "prompt": (
            "保持 <Picture 1> 中的红色实心圆主体与位置基本不变，"
            "只把背景从白色改为浅蓝色。"
        ),
    },
    "three": {
        "seed": 20261220,
        "size": "1536x864",
        "inputs": [
            "input-1-red-circle.png",
            "input-2-blue-triangle.png",
            "input-3-green-square.png",
        ],
        "prompt": (
            "以 <Picture 1> 的红色实心圆为主体，背景使用 <Picture 2> 的深蓝色，"
            "并在画面右上角放置 <Picture 3> 的紫色正方形；保持三个元素的颜色和形状。"
        ),
    },
}


def iso_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def data_url(name: str) -> str:
    raw = (ROOT / "inputs" / name).read_bytes()
    return "data:image/png;base64," + base64.b64encode(raw).decode("ascii")


def tela_health() -> dict[str, object]:
    try:
        response = httpx.get(f"{TELA_BASE}/health", timeout=10)
        body = response.json()
        return {
            "status": response.status_code,
            "ok": body.get("ok"),
            "version": body.get("version"),
            "renders": body.get("renders"),
            "jobs_in_progress": body.get("jobs_in_progress"),
            "residency": body.get("residency"),
        }
    except Exception as exc:  # noqa: BLE001 - 证据脚本保留原始失败
        return {"error": f"{type(exc).__name__}: {exc}"}


def proxy_health() -> dict[str, object]:
    response = httpx.get(f"{BASE}/__proxy/health", timeout=10)
    body = response.json()
    return {
        "status": body.get("status"),
        "pid": body.get("pid"),
        "tasks": body.get("tasks"),
        "active_tasks": body.get("active_tasks"),
        "active_workers": body.get("active_workers"),
        "accepting_new": body.get("accepting_new"),
        "process_start_token": body.get("process_start_token"),
        "tela": body.get("tela"),
    }


def db_row(task_id: str) -> dict[str, object] | None:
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
        task_count = conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
        result = dict(row)
        result["executor"] = executor["executor"] if executor else None
        result["files"] = [dict(item) for item in files]
        result["task_count"] = task_count
        return result
    finally:
        conn.close()


def run(name: str) -> dict[str, object]:
    spec = SAMPLES[name]
    payload = {
        "prompt": spec["prompt"],
        "reference_images": [data_url(item) for item in spec["inputs"]],
        "size": spec["size"],
        "seed": spec["seed"],
        "n": 1,
    }
    (ROOT / f"request-{name}.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    health_before = {"proxy": proxy_health(), "tela": tela_health()}
    started_at = iso_now()
    submit_started = time.monotonic()
    with httpx.Client(timeout=30) as client:
        response = client.post(f"{BASE}/api/v2/image/minimax/generate", json=payload)
    submit_elapsed = round(time.monotonic() - submit_started, 3)
    submit = {
        "elapsed_seconds": submit_elapsed,
        "status_code": response.status_code,
        "body": response.json(),
    }
    task_id = submit["body"].get("task_id") if isinstance(submit["body"], dict) else None
    result: dict[str, object] = {
        "sample": f"real tela image.edit {name}-reference via production proxy",
        "recorded_at": iso_now(),
        "started_at": started_at,
        "inputs": [
            {
                "file": f"inputs/{item}",
                "sha256": sha256_file(ROOT / "inputs" / item),
            }
            for item in spec["inputs"]
        ],
        "health_before": health_before,
        "submit": submit,
        "task_id": task_id,
        "transitions": [],
        "poll_errors": [],
    }
    if response.status_code != 200 or not task_id:
        result["final_row"] = None
        result["health_after"] = {"proxy": proxy_health(), "tela": tela_health()}
        (ROOT / f"result-{name}.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        return result

    initial_row = db_row(task_id)
    result["running_row"] = initial_row
    last_status = None
    final_body: dict[str, object] | None = None
    deadline = time.monotonic() + 900
    while time.monotonic() < deadline:
        elapsed = round(time.monotonic() - submit_started, 3)
        try:
            query = httpx.get(f"{BASE}/api/v2/image/minimax/tasks/{task_id}", timeout=15)
            body = query.json()
        except Exception as exc:  # noqa: BLE001
            result["poll_errors"].append({"elapsed": elapsed, "error": f"{type(exc).__name__}: {exc}"})
            time.sleep(1)
            continue
        status = body.get("status") if isinstance(body, dict) else None
        if status != last_status:
            result["transitions"].append(
                {
                    "elapsed": elapsed,
                    "http_status": query.status_code,
                    "status": status,
                    "base_resp": body.get("base_resp") if isinstance(body, dict) else None,
                    "image_urls": body.get("image_urls") if isinstance(body, dict) else None,
                }
            )
            last_status = status
        final_body = body
        if status in {"success", "failed"}:
            break
        time.sleep(0.5)

    total_elapsed = round(time.monotonic() - submit_started, 3)
    result["total_elapsed_s"] = total_elapsed
    result["final_query"] = final_body
    final_row = db_row(task_id)
    result["final_row"] = final_row
    result["health_after"] = {"proxy": proxy_health(), "tela": tela_health()}

    if final_row and final_row.get("status") == "success" and final_row.get("files"):
        file_row = final_row["files"][0]
        output_path = Path(str(file_row["path"]))
        target = ROOT / f"output-{name}.png"
        target.write_bytes(output_path.read_bytes())
        with Image.open(target) as image:
            image.load()
            output_meta = {
                "file": target.name,
                "bytes": target.stat().st_size,
                "sha256": sha256_file(target),
                "format": image.format,
                "mode": image.mode,
                "width": image.width,
                "height": image.height,
                "task_file_id": file_row["id"],
                "task_file_filename": file_row["filename"],
                "source_path": str(output_path),
            }
        result["output"] = output_meta
    elif final_row and final_row.get("files"):
        result["output_missing"] = "task not success or no files"
    (ROOT / f"result-{name}.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("sample", choices=sorted(SAMPLES))
    args = parser.parse_args()
    data = run(args.sample)
    summary = {
        "task_id": data.get("task_id"),
        "transitions": data.get("transitions"),
        "total_elapsed_s": data.get("total_elapsed_s"),
        "final_status": (data.get("final_row") or {}).get("status"),
        "executor": (data.get("final_row") or {}).get("executor"),
        "provider_task_id": (data.get("final_row") or {}).get("provider_task_id"),
        "output": data.get("output"),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    sys.exit(0 if summary["final_status"] == "success" else 1)
