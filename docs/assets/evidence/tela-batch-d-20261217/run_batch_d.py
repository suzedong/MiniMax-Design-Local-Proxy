"""2026-12-16 tela A 类剩余边界续抽样（批次 D）脚本。

用法（需先启动隔离代理）：
  python run_batch_d.py main         # 会话 1 主批次：几何边界 4 例、6 图 3 音 R2V、10 秒视频、1536x864 视频、6912x3456 超大图、异构大素材逼近上限
  python run_batch_d.py concurrency  # 会话 2（max_active_tasks=12）：13 个并发小视频请求上限行为

所有请求通过回环代理 127.0.0.1:8790；不经过 Design。
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import socket
import sqlite3
import struct
import subprocess
import sys
import time
import wave
import zlib
from datetime import datetime, timezone, timedelta
from pathlib import Path

import httpx
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parents[3]
BASE = "http://127.0.0.1:8790"
TELA = "http://127.0.0.1:8765"
TELA_STANDALONE = "http://127.0.0.1:8766"
DB = ROOT / "data" / "proxy_state.sqlite3"
FFPROBE = r"D:\Tela-H3-Studio-v0.4.11\bin\ffprobe.exe"
TZ = timezone(timedelta(hours=8))


def iso() -> str:
    return datetime.now(TZ).isoformat(timespec="seconds")


def data_url(path: Path, mime: str) -> str:
    return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode("ascii")


def sanitize(obj):
    if isinstance(obj, dict):
        return {k: sanitize(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [sanitize(v) for v in obj]
    if isinstance(obj, str) and obj.startswith("data:"):
        head, _, b64 = obj.partition(",")
        try:
            raw = base64.b64decode(b64)
            return {
                "$data_url": head,
                "bytes": len(raw),
                "sha256": hashlib.sha256(raw).hexdigest(),
            }
        except Exception:
            return {"$data_url": head, "chars": len(obj)}
    return obj


def write_json(path: Path, data) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def db_row(task_id: str):
    try:
        conn = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
    except sqlite3.Error:
        return None
    try:
        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if row is None:
            return None
        ex = conn.execute("SELECT executor FROM task_executors WHERE task_id = ?", (task_id,)).fetchone()
        files = conn.execute(
            "SELECT id, path, filename, media_type, position FROM files WHERE task_id = ? ORDER BY position",
            (task_id,),
        ).fetchall()
        out = dict(row)
        out["executor"] = ex["executor"] if ex else None
        out["files"] = [dict(f) for f in files]
        return out
    finally:
        conn.close()


def health():
    try:
        r = httpx.get(f"{BASE}/__proxy/health", timeout=5)
        b = r.json()
        return {k: b.get(k) for k in ("status", "pid", "tasks", "active_tasks", "process_start_token")}
    except Exception as exc:
        return {"error": f"{type(exc).__name__}: {exc}"}


def tela_health(base: str = TELA):
    try:
        r = httpx.get(f"{base}/health", timeout=5)
        b = r.json()
        return {k: b.get(k) for k in ("ok", "ready", "version", "renders", "jobs_in_progress", "jobs_queued", "vram_free_mb", "residency")}
    except Exception as exc:
        return {"error": f"{type(exc).__name__}: {exc}"}


def download_outputs(name: str, files: list, base: str = BASE) -> list:
    saved = []
    for f in files:
        fname = f.get("filename") or Path(f.get("path") or "").name or f["id"]
        dest = ROOT / "outputs" / f"{name}__{fname}"
        try:
            r = httpx.get(f"{base}/__proxy/files/{f['id']}", timeout=180)
            if r.status_code == 200:
                dest.write_bytes(r.content)
                info = {"file_id": f["id"], "path": str(dest.relative_to(ROOT)), "bytes": len(r.content),
                        "sha256": hashlib.sha256(r.content).hexdigest()}
                media = f.get("media_type") or ""
                if media.startswith("image") or dest.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
                    try:
                        with Image.open(io.BytesIO(r.content)) as im:
                            info["image_size"] = list(im.size)
                            info["image_format"] = im.format
                    except Exception as exc:
                        info["image_error"] = f"{type(exc).__name__}: {exc}"
                elif media.startswith("video") or dest.suffix.lower() in (".mp4", ".webm"):
                    try:
                        p = subprocess.run(
                            [FFPROBE, "-v", "error", "-show_format", "-show_streams", "-of", "json", str(dest)],
                            capture_output=True, text=True, timeout=60,
                        )
                        info["ffprobe"] = json.loads(p.stdout) if p.returncode == 0 else {"error": p.stderr[:500]}
                    except Exception as exc:
                        info["ffprobe_error"] = f"{type(exc).__name__}: {exc}"
                saved.append(info)
            else:
                saved.append({"file_id": f["id"], "download_http": r.status_code, "body": r.text[:300]})
        except Exception as exc:
            saved.append({"file_id": f["id"], "download_error": f"{type(exc).__name__}: {exc}"})
    return saved


def poll_task(task_id: str, query_path: str | None, timeout: float = 900.0, interval: float = 0.5) -> dict:
    t0 = time.monotonic()
    transitions = []
    last = None
    final = None
    while time.monotonic() - t0 < timeout:
        row = db_row(task_id)
        status = row.get("status") if row else None
        err = row.get("error") if row else None
        ptid = row.get("provider_task_id") if row else None
        if status != last:
            transitions.append({"t": round(time.monotonic() - t0, 2), "status": status, "provider_task_id": ptid, "error": err})
            last = status
        if row and status in ("success", "failed"):
            final = row
            break
        time.sleep(interval)
    http_final = None
    if query_path:
        try:
            q = httpx.get(f"{BASE}{query_path.format(task_id=task_id)}", timeout=30)
            http_final = {"status_code": q.status_code, "body": q.json()}
        except Exception as exc:
            http_final = {"error": f"{type(exc).__name__}: {exc}"}
    return {"task_id": task_id, "elapsed": round(time.monotonic() - t0, 2), "transitions": transitions,
            "final_row": final, "http_final": http_final}


def find_key(obj, key):
    if isinstance(obj, dict):
        if key in obj and obj[key] is not None:
            return obj[key]
        for v in obj.values():
            r = find_key(v, key)
            if r is not None:
                return r
    elif isinstance(obj, list):
        for v in obj:
            r = find_key(v, key)
            if r is not None:
                return r
    return None


def existing_terminal(name: str):
    out = ROOT / f"result-{name}.json"
    if out.exists():
        prev = json.loads(out.read_text(encoding="utf-8"))
        if prev.get("final_row") and (prev.get("final_row") or {}).get("status") in ("success", "failed"):
            print(f"[{name}] skip (already terminal)", flush=True)
            return prev
    return None


def finish_result(name: str, result: dict, files: list | None) -> dict:
    result["health_after"] = health()
    result["tela_after"] = tela_health()
    if files is not None:
        result["outputs"] = download_outputs(name, files)
    write_json(ROOT / f"result-{name}.json", result)
    status = (result.get("final_row") or {}).get("status")
    print(f"[{name}] done status={status} elapsed={result.get('poll', {}).get('elapsed')}s", flush=True)
    return result


def run_async_task(name: str, path: str, payload: dict, query_path: str | None, timeout: float = 900.0, interval: float = 0.5) -> dict:
    prev = existing_terminal(name)
    if prev:
        return prev
    write_json(ROOT / f"request-{name}.json", sanitize(payload))
    res = {"name": name, "started_at": iso(), "endpoint": path, "health_before": health(), "tela_before": tela_health()}
    t0 = time.monotonic()
    try:
        r = httpx.post(f"{BASE}{path}", json=payload, timeout=300)
        try:
            body = r.json()
        except Exception:
            body = r.text[:1000]
        res["submit"] = {"http_status": r.status_code, "elapsed": round(time.monotonic() - t0, 2), "body": body}
    except Exception as exc:
        res["submit"] = {"error": f"{type(exc).__name__}: {exc}"}
        write_json(ROOT / f"result-{name}.json", res)
        print(f"[{name}] submit error", flush=True)
        return res
    task_id = find_key(res["submit"]["body"], "task_id")
    res["task_id"] = task_id
    if r.status_code != 200 or not task_id:
        write_json(ROOT / f"result-{name}.json", res)
        print(f"[{name}] rejected http={r.status_code} body={str(res['submit']['body'])[:200]}", flush=True)
        return res
    res["poll"] = poll_task(task_id, query_path, timeout, interval=interval)
    files = (res["poll"]["final_row"] or {}).get("files") or []
    return finish_result(name, res, files)


def run_vibe(name: str, dag_id: str, payload: dict, timeout: float = 900.0) -> dict:
    prev = existing_terminal(name)
    if prev:
        return prev
    write_json(ROOT / f"request-{name}.json", sanitize(payload))
    res = {"name": name, "started_at": iso(), "endpoint": f"/vibe/dag/{dag_id}/run",
           "health_before": health(), "tela_before": tela_health()}
    t0 = time.monotonic()
    try:
        r = httpx.post(f"{BASE}/vibe/dag/{dag_id}/run", json=payload, timeout=300)
        try:
            body = r.json()
        except Exception:
            body = r.text[:1000]
        res["submit"] = {"http_status": r.status_code, "elapsed": round(time.monotonic() - t0, 2), "body": body}
    except Exception as exc:
        res["submit"] = {"error": f"{type(exc).__name__}: {exc}"}
        write_json(ROOT / f"result-{name}.json", res)
        return res
    run_id = find_key(res["submit"]["body"], "run_id")
    res["task_id"] = run_id
    if r.status_code != 200 or not run_id:
        write_json(ROOT / f"result-{name}.json", res)
        print(f"[{name}] submit rejected http={r.status_code}", flush=True)
        return res
    poll = poll_task(run_id, None, timeout)
    http_final = None
    try:
        q = httpx.get(f"{BASE}/vibe/dag/run/{run_id}", timeout=30)
        http_final = {"status_code": q.status_code, "body": q.json()}
    except Exception as exc:
        http_final = {"error": f"{type(exc).__name__}: {exc}"}
    res["poll"] = poll
    res["final_row"] = poll["final_row"]
    res["http_final"] = http_final
    files = (poll["final_row"] or {}).get("files") or []
    return finish_result(name, res, files)


# ---------- large padded PNGs ----------
def padded_png(target_bytes: int) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), (200, 40, 40)).save(buf, format="PNG")
    raw = buf.getvalue()
    body, iend = raw[:-12], raw[-12:]
    data_len = target_bytes - len(body) - 12 - len(iend)
    assert data_len >= 4, (target_bytes, len(body))
    data = b"pad\x00" + b"A" * (data_len - 4)
    crc = zlib.crc32(b"tEXt" + data) & 0xFFFFFFFF
    chunk = struct.pack(">I", len(data)) + b"tEXt" + data + struct.pack(">I", crc)
    out = body + chunk + iend
    assert len(out) == target_bytes, (len(out), target_bytes)
    return out


def make_big_data_url(nbytes: int, mime: str = "image/png") -> str:
    return f"data:{mime};base64," + base64.b64encode(padded_png(nbytes)).decode("ascii")


def sized_padded_png(width: int, height: int, target_bytes: int, color=(210, 70, 60)) -> bytes:
    """真实 width×height 像素 PNG，通过尾部 tEXt 块补齐到精确 target_bytes。"""
    buf = io.BytesIO()
    im = Image.new("RGB", (width, height), color)
    ImageDraw.Draw(im).ellipse((width // 4, height // 4, width * 3 // 4, height * 3 // 4), outline=(30, 30, 30), width=max(2, min(width, height) // 80))
    im.save(buf, format="PNG")
    raw = buf.getvalue()
    body, iend = raw[:-12], raw[-12:]
    data_len = target_bytes - len(body) - 12 - len(iend)
    assert data_len >= 4, (target_bytes, len(raw))
    data = b"pad\x00" + b"A" * (data_len - 4)
    crc = zlib.crc32(b"tEXt" + data) & 0xFFFFFFFF
    chunk = struct.pack(">I", len(data)) + b"tEXt" + data + struct.pack(">I", crc)
    out = body + chunk + iend
    assert len(out) == target_bytes, (len(out), target_bytes)
    return out


def sized_big_data_url(width: int, height: int, target_bytes: int) -> str:
    return "data:image/png;base64," + base64.b64encode(sized_padded_png(width, height, target_bytes)).decode("ascii")


def write_inputs_manifest(prompt_text: str) -> None:
    entries = []
    for p in sorted((ROOT / "inputs").iterdir()):
        entry = {"file": f"inputs/{p.name}", "bytes": p.stat().st_size, "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}
        if p.suffix == ".png":
            with Image.open(p) as im:
                entry["size"] = list(im.size)
        elif p.suffix == ".wav":
            with wave.open(str(p), "rb") as w:
                entry["audio"] = {"channels": w.getnchannels(), "rate": w.getframerate(), "seconds": round(w.getnframes() / w.getframerate(), 3)}
        elif p.suffix == ".txt":
            entry["chars"] = len(prompt_text)
        entries.append(entry)
    write_json(ROOT / "inputs.json", entries)


def small_inputs():
    p1 = data_url(ROOT / "inputs" / "input-1-red-circle.png", "image/png")
    p2 = data_url(ROOT / "inputs" / "input-2-blue-triangle.png", "image/png")
    p3 = data_url(ROOT / "inputs" / "input-3-green-square.png", "image/png")
    a1 = data_url(ROOT / "inputs" / "tone-440.wav", "audio/wav")
    a2 = data_url(ROOT / "inputs" / "tone-660.wav", "audio/wav")
    return p1, p2, p3, a1, a2


def main_batch() -> None:
    prompt_text = (ROOT / "inputs" / "nano-outpaint-prompt.txt").read_text(encoding="utf-8")
    assert hashlib.sha256(prompt_text.encode("utf-8")).hexdigest() == "2df5cecd0f2b7e620f2bc2d17128b34528fa07c74ea2266395c72eb151ec3e9d"
    write_inputs_manifest(prompt_text)
    p1, p2, p3, a1, a2 = small_inputs()

    # 1) Nano Banana 扩图 H3 形态：固定白名单提示词 + 1 张 image_paths、无 org_input，走 H3 编辑
    run_async_task(
        "nano-banana-h3",
        "/api/v1/image/nano_banana/generate",
        {
            "prompt": prompt_text,
            "model_name": "nano_banana_2",
            "image_paths": [p1],
            "aspect_ratio": "16:9",
            "resolution": "1K",
        },
        None,
        timeout=600,
    )

    # 2) Multi-shot H3 形态：Qwen 预检失败改出 H3（隔离配置 ComfyUI 不可达）
    run_vibe(
        "multi-shot-h3",
        "522773312714575872",
        {"inputs": {"image_url": p1, "horizontal_angle": 90, "vertical_angle": 20, "zoom": 5}},
        timeout=600,
    )

    # 3) 接近上限的真实大素材成功样本：4 × 12,000,000 B 原始（48,000,000 B < 48 MiB），
    #    base64+JSON 约 64,000,000 B < 64 MiB，端到端编辑成功
    big4 = [make_big_data_url(12_000_000) for _ in range(4)]
    run_async_task(
        "bigrefs-nearlimit-4x12mb",
        "/api/v2/image/minimax/generate",
        {
            "prompt": "保持 <Picture 1> 的主体构图，将画面整理为干净的 1:1 方形海报，无文字无水印。",
            "reference_images": big4,
            "size": "1024x1024",
            "seed": 20261270,
            "n": 1,
        },
        "/api/v2/image/minimax/tasks/{task_id}",
        timeout=900,
    )

    # 4) R2V 其他参考组合与顺序：1 图 + 2 音，提示引用 <Picture 1>/<Audio 2>
    run_async_task(
        "r2v-1p2a",
        "/api/v1/video/minimax-v3/generate",
        {
            "prompt": "<Picture 1> 中的红色圆形随 <Audio 2> 的节奏轻微移动，画面保持干净，无文字无水印。",
            "model": "minimax-h3",
            "reference_images": [p1],
            "reference_audios": [a1, a2],
            "width": 512,
            "height": 288,
            "duration": 1,
            "generate_audio": True,
            "seed": 20261271,
        },
        "/api/v1/video/minimax-v3/tasks/{task_id}",
        timeout=600,
    )

    # 5) 视频更大尺寸：16:9 / 768p（1MP 档）
    run_async_task(
        "video-16x9-768p-2s",
        "/api/v1/video/minimax-v3/generate",
        {
            "prompt": "一只橘猫在窗边缓慢抬头，柔和阳光，镜头轻微推进，无文字无水印。",
            "model": "minimax-h3",
            "ratio": "16:9",
            "resolution": "768p",
            "duration": 2,
            "generate_audio": False,
            "seed": 20261272,
        },
        "/api/v1/video/minimax-v3/tasks/{task_id}",
        timeout=900,
    )

    # 6) 视频更长时长与其他帧数：512x288 / 5 秒（未带 ratio，默认 16:9）
    run_async_task(
        "video-512x288-5s",
        "/api/v1/video/minimax-v3/generate",
        {
            "prompt": "一个蓝色三角形在浅色桌面上缓慢旋转一周，柔和顶光，无文字无水印。",
            "model": "minimax-h3",
            "width": 512,
            "height": 288,
            "duration": 5,
            "generate_audio": False,
            "seed": 20261273,
        },
        "/api/v1/video/minimax-v3/tasks/{task_id}",
        timeout=900,
    )

    # 7) 超过 16MP 档位：显式 4096×4096（16.78MP）
    run_async_task(
        "t2i-4096x4096-over16mp",
        "/api/v2/image/minimax/generate",
        {
            "prompt": "一只橘猫坐在窗边木桌上，午后柔和阳光，干净背景，无文字无水印。",
            "size": "4096x4096",
            "seed": 20261274,
            "n": 1,
        },
        "/api/v2/image/minimax/tasks/{task_id}",
        timeout=900,
    )

    # 8) 图片任务路由探针：使用已完成图片任务的 tela 图片 ID（provider_task_id）
    probe_image_routes()

    # 9) 普通 R2V 独立直接 tela GPU 样本（不经代理）
    direct_tela_r2v(p1, p2, a1, a2)


def probe_image_routes() -> None:
    out = ROOT / "route-probe.json"
    if out.exists():
        print("[route-probe] skip (exists)", flush=True)
        return
    image_id = None
    source_task = None
    for name in ("nano-banana-h3", "bigrefs-nearlimit-4x12mb", "multi-shot-h3"):
        f = ROOT / f"result-{name}.json"
        if f.exists():
            d = json.loads(f.read_text(encoding="utf-8"))
            fr = d.get("final_row") or (d.get("poll") or {}).get("final_row") or {}
            if fr.get("provider_task_id"):
                image_id = fr["provider_task_id"]
                source_task = name
                break
    res = {"recorded_at": iso(), "source_task": source_task, "image_id": image_id,
           "tela_health_before": tela_health(), "probes": []}
    if not image_id:
        write_json(out, res)
        print("[route-probe] no image id found", flush=True)
        return
    probes = [
        ("GET", f"/v1/images/{image_id}"),
        ("GET", f"/v1/images/{image_id}/content"),
        ("POST", f"/v1/images/{image_id}/cancel"),
        ("DELETE", f"/v1/images/{image_id}"),
        ("GET", f"/v1/images/{image_id}/content"),
    ]
    for method, path in probes:
        try:
            r = httpx.request(method, f"{TELA}{path}", timeout=30)
            body = r.text[:500]
            entry = {"method": method, "path": path, "status": r.status_code,
                     "content_type": r.headers.get("content-type"), "bytes": len(r.content)}
            if len(r.content) <= 600:
                entry["body"] = body
            res["probes"].append(entry)
        except Exception as exc:
            res["probes"].append({"method": method, "path": path, "error": f"{type(exc).__name__}: {exc}"})
    res["tela_health_after"] = tela_health()
    write_json(out, res)
    print("[route-probe] done", flush=True)


def direct_tela_r2v(p1: str, p2: str, a1: str, a2: str) -> None:
    out = ROOT / "result-direct-tela-r2v.json"
    if out.exists():
        print("[direct-tela-r2v] skip (exists)", flush=True)
        return
    prompt = "<Picture 1> 中的红色圆形与 <Picture 2> 的蓝色三角并列，背景随 <Audio 1> 轻微变化，无文字无水印。"
    body = {
        "model": "minimax-h3-ref2va-int4.safetensors",
        "prompt": prompt,
        "size": "512x288",
        "frames": 39,
        "seed": 20261275,
        "audio": "generate",
        "refs": [p1, p2, a1, a2],
    }
    write_json(ROOT / "request-direct-tela-r2v.json", sanitize(body))
    res = {"name": "direct-tela-r2v", "started_at": iso(), "endpoint": f"{TELA}/v1/videos",
           "tela_before": tela_health()}
    t0 = time.monotonic()
    try:
        r = httpx.post(f"{TELA}/v1/videos", json=body, timeout=60)
        res["submit"] = {"http_status": r.status_code, "elapsed": round(time.monotonic() - t0, 2), "body": r.json()}
    except Exception as exc:
        res["submit"] = {"error": f"{type(exc).__name__}: {exc}"}
        write_json(out, res)
        print("[direct-tela-r2v] submit error", flush=True)
        return
    vid = find_key(res["submit"]["body"], "id") or find_key(res["submit"]["body"], "task_id")
    res["video_id"] = vid
    statuses = []
    last = None
    final_obj = None
    if vid:
        while time.monotonic() - t0 < 300:
            try:
                q = httpx.get(f"{TELA}/v1/videos/{vid}", timeout=30)
                obj = q.json()
            except Exception as exc:
                obj = {"error": f"{type(exc).__name__}: {exc}"}
            st = obj.get("status") if isinstance(obj, dict) else None
            if st != last:
                statuses.append({"t": round(time.monotonic() - t0, 2), "status": st, "progress": obj.get("progress") if isinstance(obj, dict) else None})
                last = st
            final_obj = obj
            if st in ("completed", "succeeded", "success", "failed", "cancelled", "canceled"):
                break
            time.sleep(1.0)
    res["poll"] = {"elapsed": round(time.monotonic() - t0, 2), "transitions": statuses, "final": final_obj}
    if vid:
        try:
            d = httpx.get(f"{TELA}/v1/videos/{vid}/content", timeout=120)
            if d.status_code == 200:
                dest = ROOT / "outputs" / "direct-tela-r2v.mp4"
                dest.write_bytes(d.content)
                info = {"path": str(dest.relative_to(ROOT)), "bytes": len(d.content),
                        "sha256": hashlib.sha256(d.content).hexdigest()}
                try:
                    p = subprocess.run(
                        [FFPROBE, "-v", "error", "-show_format", "-show_streams", "-of", "json", str(dest)],
                        capture_output=True, text=True, timeout=60,
                    )
                    info["ffprobe"] = json.loads(p.stdout) if p.returncode == 0 else {"error": p.stderr[:500]}
                except Exception as exc:
                    info["ffprobe_error"] = f"{type(exc).__name__}: {exc}"
                res["output"] = info
            else:
                res["output"] = {"download_http": d.status_code, "body": d.text[:300]}
        except Exception as exc:
            res["output"] = {"download_error": f"{type(exc).__name__}: {exc}"}
        try:
            dl = httpx.delete(f"{TELA}/v1/videos/{vid}", timeout=30)
            res["delete"] = {"status": dl.status_code, "body": dl.text[:200]}
        except Exception as exc:
            res["delete"] = {"error": f"{type(exc).__name__}: {exc}"}
    res["tela_after"] = tela_health()
    write_json(out, res)
    print("[direct-tela-r2v] done", flush=True)


def queue_timeout() -> None:
    prompt_text = (ROOT / "inputs" / "nano-outpaint-prompt.txt").read_text(encoding="utf-8")
    write_inputs_manifest(prompt_text)
    p1, p2, p3, a1, a2 = small_inputs()

    video_payload = {
        "prompt": "一只橘猫在窗边缓慢抬头，柔和阳光，镜头轻微推进，无文字无水印。",
        "model": "minimax-h3",
        "width": 512,
        "height": 288,
        "duration": 2,
        "generate_audio": False,
        "seed": 20261260,
    }
    image_payload = {
        "prompt": "一只橘猫坐在窗边木桌上，午后柔和阳光，干净背景，无文字无水印。",
        "ratio": "16:9", "resolution": "1K", "seed": 20261261,
    }
    name_video = "queue-occupier-video"
    name_reject = "queue-limit-rejected-image"
    name_timeout = "image-wait-timeout"

    # 1) 占用唯一活动槽的视频任务
    prev = existing_terminal(name_video)
    if not prev:
        write_json(ROOT / f"request-{name_video}.json", sanitize(video_payload))
        res_video = {"name": name_video, "started_at": iso(), "endpoint": "/api/v1/video/minimax-v3/generate",
                     "health_before": health(), "tela_before": tela_health()}
        t0 = time.monotonic()
        r = httpx.post(f"{BASE}/api/v1/video/minimax-v3/generate", json=video_payload, timeout=60)
        try:
            body = r.json()
        except Exception:
            body = r.text[:1000]
        res_video["submit"] = {"http_status": r.status_code, "elapsed": round(time.monotonic() - t0, 2), "body": body}
        vid_task = find_key(body, "task_id")
        res_video["task_id"] = vid_task
        # 等到任务进入 submitting/running，让占位稳定
        for _ in range(30):
            row = db_row(vid_task) if vid_task else None
            if row and row.get("status") in ("submitting", "running"):
                break
            time.sleep(0.2)
        res_video["active_snapshot"] = db_row(vid_task) if vid_task else None
        # 2) 活动槽已满时提交图片 → 预期 503
        if not (ROOT / f"result-{name_reject}.json").exists():
            write_json(ROOT / f"request-{name_reject}.json", sanitize(image_payload))
            t1 = time.monotonic()
            rj = httpx.post(f"{BASE}/api/v2/image/minimax/generate", json=image_payload, timeout=60)
            try:
                jbody = rj.json()
            except Exception:
                jbody = rj.text[:1000]
            rej = {"name": name_reject, "recorded_at": iso(), "endpoint": "/api/v2/image/minimax/generate",
                   "active_task": vid_task, "active_status": db_row(vid_task),
                   "health": health(),
                   "submit": {"http_status": rj.status_code, "elapsed": round(time.monotonic() - t1, 2), "body": jbody}}
            write_json(ROOT / f"result-{name_reject}.json", rej)
            print(f"[{name_reject}] http={rj.status_code}", flush=True)
        # 等待视频完成
        poll = poll_task(vid_task, "/api/v1/video/minimax-v3/tasks/{task_id}", timeout=600)
        res_video["poll"] = poll
        res_video["final_row"] = poll["final_row"]
        finish_result(name_video, res_video, (poll["final_row"] or {}).get("files") or [])
    else:
        print("[queue_timeout] occupier video exists", flush=True)

    # 3) 活动槽空闲后提交图片：在 image_max_wait_seconds=1 配置下触发图片同步请求超时
    if not existing_terminal(name_timeout):
        write_json(ROOT / f"request-{name_timeout}.json", sanitize(image_payload))
        res = {"name": name_timeout, "started_at": iso(), "endpoint": "/api/v2/image/minimax/generate",
               "health_before": health(), "tela_before": tela_health()}
        t0 = time.monotonic()
        try:
            r = httpx.post(f"{BASE}/api/v2/image/minimax/generate", json=image_payload, timeout=60)
            try:
                body = r.json()
            except Exception:
                body = r.text[:1000]
            res["submit"] = {"http_status": r.status_code, "elapsed": round(time.monotonic() - t0, 2), "body": body}
        except Exception as exc:
            res["submit"] = {"error": f"{type(exc).__name__}: {exc}"}
        task_id = find_key(res.get("submit", {}).get("body"), "task_id")
        res["task_id"] = task_id
        if task_id:
            # 终态很快出现，用更细粒度轮询
            poll = poll_task(task_id, "/api/v2/image/minimax/tasks/{task_id}", timeout=120, interval=0.1)
            res["poll"] = poll
            res["final_row"] = poll["final_row"]
            files = (poll["final_row"] or {}).get("files") or []
            finish_result(name_timeout, res, files)
            # 观察超时后 tela 侧是否仍完成渲染（孤立渲染观测）
            observations = []
            for _ in range(40):
                th = tela_health()
                observations.append({"t": None, "health": th})
                if th.get("jobs_in_progress") == 0 and len(observations) > 3:
                    break
                time.sleep(1.0)
            ROOT.joinpath("timeout-tela-observations.json").write_text(
                json.dumps({"recorded_at": iso(), "task_id": task_id, "observations": observations}, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        else:
            write_json(ROOT / f"result-{name_timeout}.json", res)


def post_full_body(port: int, path: str, size: int, prefix: bytes) -> dict:
    host = "127.0.0.1"
    sock = socket.create_connection((host, port), timeout=5)
    header = (
        f"POST {path} HTTP/1.1\r\n"
        f"Host: {host}:{port}\r\n"
        "Content-Type: application/json\r\n"
        f"Content-Length: {size}\r\n"
        "Connection: close\r\n\r\n"
    ).encode()
    started = time.perf_counter()
    sock.sendall(header)
    if prefix:
        sock.sendall(prefix)
    remaining = size - len(prefix)
    block = b" " * (256 * 1024)
    send_error = None
    try:
        while remaining > 0:
            part = block if remaining >= len(block) else block[:remaining]
            sock.sendall(part)
            remaining -= len(part)
    except OSError as exc:
        send_error = f"{type(exc).__name__}: {exc}"
    sent_elapsed = time.perf_counter() - started
    sock.settimeout(30.0)
    data = bytearray()
    try:
        while True:
            chunk = sock.recv(4096)
            if not chunk:
                break
            data.extend(chunk)
            if b"\r\n\r\n" in data:
                head, _, body = bytes(data).partition(b"\r\n\r\n")
                length = None
                for line in head.split(b"\r\n")[1:]:
                    if line.lower().startswith(b"content-length:"):
                        length = int(line.split(b":", 1)[1].strip())
                if length is not None and len(body) >= length:
                    break
    except Exception as exc:
        if send_error is None:
            send_error = f"read: {type(exc).__name__}: {exc}"
    finally:
        sock.close()
    elapsed = time.perf_counter() - started
    raw = bytes(data)
    head, _, body = raw.partition(b"\r\n\r\n")
    lines = head.split(b"\r\n") if head else []
    status = None
    if lines and lines[0].startswith(b"HTTP/"):
        try:
            status = int(lines[0].split(b" ", 2)[1])
        except Exception:
            status = None
    return {
        "content_length": size,
        "send_elapsed_s": round(sent_elapsed, 3),
        "total_elapsed_s": round(elapsed, 3),
        "send_error": send_error,
        "status": status,
        "body": body.decode("utf-8", "replace")[:500],
    }


def body_limit() -> None:
    out = ROOT / "body-limit-result.json"
    limit = 1 * 1024 * 1024
    res = {"recorded_at": iso(), "limit_bytes": limit, "tela_health_before": tela_health(TELA_STANDALONE),
           "cases": {}}
    path = "/v1/videos"
    prefix = (
        b'{"model":"no-such-model","prompt":"x","size":"512x288",'
        b'"frames":39,"seed":1,"audio":"none"}'
    )
    res["cases"]["under_limit_valid_shape"] = post_full_body(8766, path, 1024, prefix)
    res["cases"]["exact_limit"] = post_full_body(8766, path, limit, prefix)
    res["cases"]["over_limit_1byte"] = post_full_body(8766, path, limit + 1, prefix)
    res["tela_health_after"] = tela_health(TELA_STANDALONE)
    write_json(out, res)
    print(json.dumps(res, ensure_ascii=False, indent=2)[:1500])



def gpu_mem():
    try:
        r = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.used,memory.total", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=10,
        )
        if r.returncode == 0:
            used, total = [x.strip() for x in r.stdout.strip().splitlines()[0].split(",")]
            return {"used_mib": int(used), "total_mib": int(total)}
        return {"error": r.stderr.strip()[:200]}
    except Exception as exc:
        return {"error": f"{type(exc).__name__}: {exc}"}


def main_batch_d() -> None:
    prompt_text = (ROOT / "inputs" / "nano-outpaint-prompt.txt").read_text(encoding="utf-8")
    assert hashlib.sha256(prompt_text.encode("utf-8")).hexdigest() == "2df5cecd0f2b7e620f2bc2d17128b34528fa07c74ea2266395c72eb151ec3e9d"
    write_inputs_manifest(prompt_text)
    p1, p2, p3, a1, a2 = small_inputs()
    p4 = data_url(ROOT / "inputs" / "input-4-yellow-diamond.png", "image/png")
    p5 = data_url(ROOT / "inputs" / "input-5-purple-star.png", "image/png")
    p6 = data_url(ROOT / "inputs" / "input-6-cyan-hexagon.png", "image/png")
    a3 = data_url(ROOT / "inputs" / "tone-880.wav", "audio/wav")
    white_canvas = data_url(ROOT / "inputs" / "geo-canvas-white-1024x768.png", "image/png")

    geo_cases = [
        ("nano-outpaint-geo-content-short-h3", "geo-orig-tiny-content.png", white_canvas),
        ("nano-outpaint-geo-scale-min-h3", "geo-orig-400.png", data_url(ROOT / "inputs" / "geo-canvas-12.png", "image/png")),
        ("nano-outpaint-geo-scale-max-h3", "geo-orig-20.png", data_url(ROOT / "inputs" / "geo-canvas-200.png", "image/png")),
        ("nano-outpaint-geo-refine-fail-h3", "geo-orig-200.png", data_url(ROOT / "inputs" / "geo-canvas-noise-200.png", "image/png")),
    ]
    for name, orig_name, canvas_url in geo_cases:
        run_async_task(
            name,
            "/api/v1/image/nano_banana/generate",
            {
                "prompt": prompt_text,
                "model_name": "nano_banana_2",
                "image_paths": [canvas_url],
                "org_input": data_url(ROOT / "inputs" / orig_name, "image/png"),
                "aspect_ratio": "16:9",
                "resolution": "1K",
            },
            None,
            timeout=600,
        )

    # 6 图 3 音 R2V 乱序引用
    run_async_task(
        "r2v-6p3a-order",
        "/api/v1/video/minimax-v3/generate",
        {
            "prompt": "按顺序参考 <Picture 6> 的轮廓、<Audio 3> 的音高、<Picture 4> 的配色、<Audio 2> 的节奏、<Picture 2> 的形状、<Audio 1> 的时长与 <Picture 1> 的位置，生成短片段，无文字无水印。",
            "model": "minimax-h3",
            "reference_images": [p1, p2, p3, p4, p5, p6],
            "reference_audios": [a1, a2, a3],
            "width": 512,
            "height": 288,
            "duration": 1,
            "generate_audio": True,
            "seed": 20261403,
        },
        "/api/v1/video/minimax-v3/tasks/{task_id}",
        timeout=600,
    )

    # 更长时长 >8 秒：512x288 / 10 秒无音频
    run_async_task(
        "video-512x288-10s",
        "/api/v1/video/minimax-v3/generate",
        {
            "prompt": "一个红色圆形在浅色桌面上平稳移动，柔和顶光，画面干净，无文字无水印。",
            "model": "minimax-h3",
            "width": 512,
            "height": 288,
            "duration": 10,
            "generate_audio": False,
            "seed": 20261404,
        },
        "/api/v1/video/minimax-v3/tasks/{task_id}",
        timeout=900,
    )

    # 更大尺寸 >1280x720：1536x864 / 3 秒无音频
    run_async_task(
        "video-1536x864-3s",
        "/api/v1/video/minimax-v3/generate",
        {
            "prompt": "一只黄色菱形在浅色桌面上缓慢旋转，柔和顶光，干净背景，无文字无水印。",
            "model": "minimax-h3",
            "width": 1536,
            "height": 864,
            "duration": 3,
            "generate_audio": False,
            "seed": 20261405,
        },
        "/api/v1/video/minimax-v3/tasks/{task_id}",
        timeout=1200,
    )

    # 超过 21.23MP 的显式尺寸：6912x3456（16:9，23.89MP）
    run_async_task(
        "t2i-6912x3456-24mp",
        "/api/v2/image/minimax/generate",
        {
            "prompt": "一只橘猫坐在窗边木桌上，午后柔和阳光，干净背景，无文字无水印。",
            "size": "6912x3456",
            "seed": 20261406,
            "n": 1,
        },
        "/api/v2/image/minimax/tasks/{task_id}",
        timeout=1200,
    )

    # 异构大素材逼近 48/64 MiB 双上限：4 张不同像素尺寸，原始合计 47,500,000 B（<48 MiB 余 2.8 MB）
    mixed_big = [
        sized_big_data_url(320, 480, 9_000_000),
        sized_big_data_url(1024, 768, 12_000_000),
        sized_big_data_url(2048, 512, 14_000_000),
        sized_big_data_url(640, 1280, 12_500_000),
    ]
    run_async_task(
        "edit-mixed-sizes-bigrefs-limit",
        "/api/v2/image/minimax/generate",
        {
            "prompt": "综合 <Picture 1> 至 <Picture 4> 四张不同尺寸参考图的形状与配色，生成干净的 1:1 插画，无文字无水印。",
            "reference_images": mixed_big,
            "size": "1024x1024",
            "seed": 20261407,
            "n": 1,
        },
        "/api/v2/image/minimax/tasks/{task_id}",
        timeout=900,
    )


def concurrency_high() -> None:
    import concurrent.futures
    import threading

    out = ROOT / "result-concurrency-high.json"
    if out.exists():
        print("[concurrency-high] skip (exists)", flush=True)
        return
    base = {"name": "concurrency-high", "started_at": iso(), "health_before": health(), "tela_before": tela_health()}
    n = 13
    barrier = threading.Barrier(n)

    def submit(i: int):
        payload = {
            "prompt": "一个红色圆形在浅色桌面上轻微移动，柔和顶光，无文字无水印。",
            "model": "minimax-h3",
            "width": 512,
            "height": 288,
            "duration": 1,
            "generate_audio": False,
            "seed": 20261410 + i,
        }
        barrier.wait(timeout=20)
        t0 = time.monotonic()
        try:
            r = httpx.post(f"{BASE}/api/v1/video/minimax-v3/generate", json=payload, timeout=60)
            try:
                body = r.json()
            except Exception:
                body = r.text[:1000]
            return {
                "i": i,
                "seed": 20261410 + i,
                "http_status": r.status_code,
                "elapsed": round(time.monotonic() - t0, 2),
                "task_id": find_key(body, "task_id"),
                "body": body,
            }
        except Exception as exc:
            return {"i": i, "seed": 20261410 + i, "error": f"{type(exc).__name__}: {exc}"}

    with concurrent.futures.ThreadPoolExecutor(max_workers=n) as pool:
        results = list(pool.map(submit, range(n)))
    base["submits"] = results
    for item in results:
        tid = item.get("task_id")
        if not tid:
            continue
        poll = poll_task(tid, "/api/v1/video/minimax-v3/tasks/{task_id}", timeout=300, interval=0.5)
        item["poll"] = poll
        item["final_row"] = poll["final_row"]
    base["health_after"] = health()
    base["tela_after"] = tela_health()
    write_json(out, base)
    print("[concurrency-high] done", flush=True)


def timeout_orphan() -> None:
    out = ROOT / "result-timeout-orphan.json"
    if out.exists():
        print("[timeout-orphan] skip (exists)", flush=True)
        return
    base_res = {
        "name": "timeout-orphan",
        "started_at": iso(),
        "health_before": health(),
        "tela_before": tela_health(),
        "gpu_before": gpu_mem(),
    }
    t0 = time.monotonic()
    image_payload = {
        "prompt": "一只橘猫坐在窗边木桌上，午后柔和阳光，干净背景，无文字无水印。",
        "ratio": "16:9",
        "resolution": "1K",
        "seed": 20261285,
    }
    write_json(ROOT / "request-timeout-orphan-image.json", sanitize(image_payload))
    r = httpx.post(f"{BASE}/api/v2/image/minimax/generate", json=image_payload, timeout=60)
    try:
        body = r.json()
    except Exception:
        body = r.text[:1000]
    base_res["image_submit"] = {"http_status": r.status_code, "elapsed": round(time.monotonic() - t0, 2), "body": body}
    tid = find_key(body, "task_id")
    base_res["image_task_id"] = tid
    if tid:
        poll = poll_task(tid, "/api/v2/image/minimax/tasks/{task_id}", timeout=120, interval=0.1)
        base_res["image_poll"] = poll
        base_res["image_final_row"] = poll["final_row"]
    # 紧随失败后提交 follow-up 视频，同时继续观测孤立渲染与资源
    video_payload = {
        "prompt": "一个蓝色三角形在浅色桌面上缓慢旋转，柔和顶光，无文字无水印。",
        "model": "minimax-h3",
        "width": 512,
        "height": 288,
        "duration": 1,
        "generate_audio": False,
        "seed": 20261286,
    }
    write_json(ROOT / "request-timeout-followup-video.json", sanitize(video_payload))
    tv = time.monotonic()
    rv = httpx.post(f"{BASE}/api/v1/video/minimax-v3/generate", json=video_payload, timeout=60)
    try:
        vbody = rv.json()
    except Exception:
        vbody = rv.text[:1000]
    base_res["video_submit"] = {"http_status": rv.status_code, "elapsed": round(time.monotonic() - tv, 2), "body": vbody}
    vtid = find_key(vbody, "task_id")
    base_res["video_task_id"] = vtid
    timeline = []
    stable = 0
    base_renders = int(base_res["tela_before"].get("renders") or 0)
    video_terminal = False
    while time.monotonic() - t0 < 300:
        th = tela_health()
        gm = gpu_mem()
        row = db_row(vtid) if vtid else None
        vstatus = row.get("status") if row else None
        timeline.append(
            {
                "t": round(time.monotonic() - t0, 2),
                "tela_renders": th.get("renders"),
                "tela_jobs_in_progress": th.get("jobs_in_progress"),
                "tela_jobs_queued": th.get("jobs_queued"),
                "tela_vram_free_mb": th.get("vram_free_mb"),
                "tela_degraded_reason": (th.get("residency") or {}).get("degraded_reason")
                if isinstance(th.get("residency"), dict)
                else None,
                "gpu": gm,
                "proxy_active_tasks": health().get("active_tasks"),
                "video_status": vstatus,
                "video_provider_task_id": row.get("provider_task_id") if row else None,
                "video_error": row.get("error") if row else None,
            }
        )
        if vstatus in ("success", "failed"):
            video_terminal = True
        renders_done = th.get("renders", 0) >= base_renders + 1 and th.get("jobs_in_progress", 0) == 0 and th.get("jobs_queued", 0) == 0
        stable = stable + 1 if renders_done else 0
        if video_terminal and stable >= 2:
            break
        time.sleep(1.0)
    base_res["timeline"] = timeline
    if vtid:
        vrow = db_row(vtid)
        base_res["video_final_row"] = vrow
        files = (vrow or {}).get("files") or []
        if files:
            base_res["video_outputs"] = download_outputs("timeout-followup-video", files)
    base_res["health_after"] = health()
    base_res["tela_after"] = tela_health()
    base_res["gpu_after"] = gpu_mem()
    base_res["elapsed"] = round(time.monotonic() - t0, 2)
    write_json(out, base_res)
    print("[timeout-orphan] done", flush=True)


def node_limit_e2e() -> None:
    global DB
    DB = ROOT / "data" / "proxy_state3.sqlite3"
    out = ROOT / "node-limit-end-to-end.json"
    if out.exists():
        print("[node-limit-e2e] skip (exists)", flush=True)
        return
    base = {
        "recorded_at": iso(),
        "tela_before": tela_health(),
        "proxy_before": health(),
    }
    p1, p2, p3, a1, a2 = small_inputs()
    small = {
        "prompt": "保持 <Picture 1> 的红色圆形，生成干净的 1024×1024 方形插画，无文字无水印。",
        "reference_images": [p1],
        "size": "1024x1024",
        "seed": 20261311,
        "n": 1,
    }
    small_res = run_async_task(
        "node-limit-small-edit",
        "/api/v2/image/minimax/generate",
        small,
        "/api/v2/image/minimax/tasks/{task_id}",
        timeout=300,
    )
    base["tela_after_small"] = tela_health()
    big = make_big_data_url(900_000)
    big_payload = {
        "prompt": "保持 <Picture 1> 的红色圆形，生成干净的 1024×1024 方形插画，无文字无水印。",
        "reference_images": [big],
        "size": "1024x1024",
        "seed": 20261312,
        "n": 1,
    }
    big_res = run_async_task(
        "node-limit-big-edit",
        "/api/v2/image/minimax/generate",
        big_payload,
        "/api/v2/image/minimax/tasks/{task_id}",
        timeout=180,
    )
    base["small_task_id"] = small_res.get("task_id")
    small_final = small_res.get("final_row") or small_res.get("poll", {}).get("final_row") or {}
    big_final = big_res.get("final_row") or big_res.get("poll", {}).get("final_row") or {}
    base["small_status"] = small_final.get("status")
    base["small_provider_task_id"] = small_final.get("provider_task_id")
    base["big_task_id"] = big_res.get("task_id")
    base["big_status"] = big_final.get("status")
    base["big_error"] = big_final.get("error")
    base["small_outputs"] = small_res.get("outputs")
    base["big_outputs"] = big_res.get("outputs")
    base["big_submit"] = big_res.get("submit")
    base["tela_after"] = tela_health()
    base["proxy_after"] = health()
    write_json(out, base)
    print("[node-limit-e2e] done", flush=True)


def main() -> None:
    mode = sys.argv[1] if len(sys.argv) > 1 else "main"
    if mode == "main":
        main_batch_d()
    elif mode == "concurrency":
        concurrency_high()
    else:
        raise SystemExit(f"unknown mode {mode}")


if __name__ == "__main__":
    main()
