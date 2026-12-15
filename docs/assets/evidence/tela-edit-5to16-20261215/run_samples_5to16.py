"""经生产代理提交 5–16 图 tela 参考编辑抽样（每个数量一次）。

每次请求带齐 1..N 号合成参考图，提示词只点名 <Picture 1>、<Picture mid>、<Picture N>
三个锚点分别落位到左/中/右，用于在任意图数下核对首、中、尾编号与顺序。
"""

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
SIZE = "1024x1024"
SEED_BASE = 20261300


def iso_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_manifest() -> list[dict[str, object]]:
    return json.loads((ROOT / "inputs.json").read_text(encoding="utf-8"))


def data_url(item: dict[str, object]) -> str:
    raw = (ROOT / str(item["file"])).read_bytes()
    return "data:image/png;base64," + base64.b64encode(raw).decode("ascii")


def anchor_description(item: dict[str, object]) -> str:
    text = str(item["description"])
    for prefix in ("深蓝色背景上的", "浅绿色背景上的"):
        if text.startswith(prefix):
            return text[len(prefix) :]
    return text


def build_prompt(manifest: list[dict[str, object]], count: int) -> tuple[str, list[int]]:
    mid = (count + 1) // 2
    anchors = [1, mid, count]
    d1 = anchor_description(manifest[0])
    dm = anchor_description(manifest[mid - 1])
    dn = anchor_description(manifest[count - 1])
    prompt = (
        "把多张参考图重新排版成一张白色背景的方形图片："
        f"画面左侧区域放置 <Picture 1> 的{d1}，"
        f"画面正中央放置 <Picture {mid}> 的{dm}，"
        f"画面右侧区域放置 <Picture {count}> 的{dn}；"
        "保持三个图形各自的颜色和形状，不要添加文字或其他元素。"
    )
    return prompt, anchors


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


def run(count: int, manifest: list[dict[str, object]]) -> dict[str, object]:
    prompt, anchors = build_prompt(manifest, count)
    items = manifest[:count]
    payload = {
        "prompt": prompt,
        "reference_images": [data_url(item) for item in items],
        "size": SIZE,
        "seed": SEED_BASE + count,
        "n": 1,
    }
    (ROOT / f"request-{count}.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    health_before = {"proxy": proxy_health(), "tela": tela_health()}
    started_at = iso_now()
    submit_started = time.monotonic()
    with httpx.Client(timeout=60) as client:
        response = client.post(f"{BASE}/api/v2/image/minimax/generate", json=payload)
    submit_elapsed = round(time.monotonic() - submit_started, 3)
    try:
        submit_body = response.json()
    except Exception:  # noqa: BLE001
        submit_body = {"text": response.text[:500]}
    submit = {"elapsed_seconds": submit_elapsed, "status_code": response.status_code, "body": submit_body}
    task_id = submit_body.get("task_id") if isinstance(submit_body, dict) else None
    result: dict[str, object] = {
        "sample": f"real tela image.edit {count}-reference via production proxy",
        "recorded_at": iso_now(),
        "started_at": started_at,
        "reference_count": count,
        "anchor_indices": anchors,
        "anchors": [
            {
                "index": idx,
                "file": manifest[idx - 1]["file"],
                "description": manifest[idx - 1]["description"],
                "shape": manifest[idx - 1]["shape"],
                "color_rgb": manifest[idx - 1]["color_rgb"],
            }
            for idx in anchors
        ],
        "prompt": prompt,
        "size": SIZE,
        "seed": SEED_BASE + count,
        "inputs": [
            {"index": idx + 1, "file": item["file"], "sha256": item["sha256"]}
            for idx, item in enumerate(items)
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
        (ROOT / f"result-{count}.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        return result

    result["running_row"] = db_row(task_id)
    last_status = None
    final_body: dict[str, object] | None = None
    deadline = time.monotonic() + 1500
    while time.monotonic() < deadline:
        elapsed = round(time.monotonic() - submit_started, 3)
        try:
            query = httpx.get(f"{BASE}/api/v2/image/minimax/tasks/{task_id}", timeout=20)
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
        time.sleep(1)
    result["total_elapsed_s"] = round(time.monotonic() - submit_started, 3)
    result["final_query"] = final_body
    final_row = db_row(task_id)
    result["final_row"] = final_row
    result["health_after"] = {"proxy": proxy_health(), "tela": tela_health()}
    if final_row and final_row.get("status") == "success" and final_row.get("files"):
        file_row = final_row["files"][0]
        output_path = Path(str(file_row["path"]))
        target = ROOT / f"output-{count}.png"
        target.write_bytes(output_path.read_bytes())
        with Image.open(target) as image:
            image.load()
            result["output"] = {
                "file": target.name,
                "bytes": target.stat().st_size,
                "sha256": sha256_file(target),
                "format": image.format,
                "mode": image.mode,
                "width": image.width,
                "height": image.height,
                "task_file_id": file_row["id"],
                "task_file_filename": file_row["filename"],
            }
    (ROOT / f"result-{count}.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return result


def parse_counts(text: str | None) -> list[int]:
    if not text:
        return list(range(5, 17))
    return [int(part) for part in text.split(",") if part.strip()]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--counts", default=None, help="逗号分隔的 N 列表，缺省 5..16")
    parser.add_argument("--skip-done", action="store_true", help="已有 success 结果的数量跳过")
    args = parser.parse_args()
    manifest = load_manifest()
    counts = parse_counts(args.counts)
    failed: list[int] = []
    for count in counts:
        existing = ROOT / f"result-{count}.json"
        if args.skip_done and existing.exists():
            data = json.loads(existing.read_text(encoding="utf-8"))
            if (data.get("final_row") or {}).get("status") == "success":
                print(f"[skip] {count} already success", flush=True)
                continue
        print(f"[start] N={count} prompt={build_prompt(manifest, count)[0]}", flush=True)
        data = run(count, manifest)
        row = data.get("final_row") or {}
        print(
            f"[done] N={count} task={data.get('task_id')} status={row.get('status')} "
            f"executor={row.get('executor')} provider={row.get('provider_task_id')} "
            f"elapsed={data.get('total_elapsed_s')}s",
            flush=True,
        )
        if row.get("status") != "success":
            failed.append(count)
    print("FAILED:", failed, flush=True)
    sys.exit(1 if failed else 0)
