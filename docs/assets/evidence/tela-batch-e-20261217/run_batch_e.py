"""2026-12-17 tela A 类剩余边界续抽样（批次 E）脚本。

用法（需先启动隔离代理）：
  python run_batch_e.py main        # 会话 1：1080p 视频、15 秒视频、9 图 3 音 R2V、16 图编辑、48/64 MiB 两次拒绝、6 连短稳、33MP 文生图
  python run_batch_e.py concurrency # 会话 2（max_active_tasks=24）：25 个并发小视频请求上限行为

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
        if prev.get("submit") and not prev.get("task_id") and prev.get("submit", {}).get("http_status"):
            print(f"[{name}] skip (already rejected)", flush=True)
            return prev
    return None


def finish_result(name: str, result: dict, files: list | None) -> dict:
    result["gpu_after"] = gpu_mem()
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
    res = {"name": name, "started_at": iso(), "endpoint": path,
           "gpu_before": gpu_mem(), "health_before": health(), "tela_before": tela_health()}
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
        res["gpu_after"] = gpu_mem()
        res["health_after"] = health()
        res["tela_after"] = tela_health()
        write_json(ROOT / f"result-{name}.json", res)
        print(f"[{name}] rejected http={r.status_code} body={str(res['submit']['body'])[:200]}", flush=True)
        return res
    res["poll"] = poll_task(task_id, query_path, timeout, interval=interval)
    files = (res["poll"]["final_row"] or {}).get("files") or []
    return finish_result(name, res, files)


# ---------- large padded PNGs ----------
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


def all_inputs():
    out = []
    for i in range(1, 17):
        name = {
            1: "input-1-red-circle.png", 2: "input-2-blue-triangle.png", 3: "input-3-green-square.png",
            4: "input-4-yellow-diamond.png", 5: "input-5-purple-star.png", 6: "input-6-cyan-hexagon.png",
        }.get(i, f"input-{i}-ref.png")
        out.append(data_url(ROOT / "inputs" / name, "image/png"))
    return out


def main_batch_e() -> None:
    write_inputs_manifest((ROOT / "inputs" / "nano-outpaint-prompt.txt").read_text(encoding="utf-8"))
    p = all_inputs()  # p[0]..p[15] -> input-1..input-16
    a1 = data_url(ROOT / "inputs" / "tone-440.wav", "audio/wav")
    a2 = data_url(ROOT / "inputs" / "tone-660.wav", "audio/wav")
    a3 = data_url(ROOT / "inputs" / "tone-880.wav", "audio/wav")

    # 1) 视频更大尺寸：1920×1080（16:9，>1536×864）
    run_async_task(
        "video-1920x1080-1s",
        "/api/v1/video/minimax-v3/generate",
        {
            "prompt": "一个青色六边形在浅色桌面上缓慢自转，柔和顶光，画面干净，无文字无水印。",
            "model": "minimax-h3",
            "width": 1920,
            "height": 1080,
            "duration": 1,
            "generate_audio": False,
            "seed": 20261501,
        },
        "/api/v1/video/minimax-v3/tasks/{task_id}",
        timeout=1200,
    )

    # 2) 视频更长时长 >10 秒：512×288 / 15 秒，带音频生成
    run_async_task(
        "video-512x288-15s",
        "/api/v1/video/minimax-v3/generate",
        {
            "prompt": "一个紫色五角星在浅色桌面上缓慢左右摆动，柔和顶光，画面干净，无文字无水印。",
            "model": "minimax-h3",
            "width": 512,
            "height": 288,
            "duration": 15,
            "generate_audio": True,
            "seed": 20261502,
        },
        "/api/v1/video/minimax-v3/tasks/{task_id}",
        timeout=1200,
    )

    # 3) R2V 达到工作流上限：9 图 + 3 音，乱序引用提示
    run_async_task(
        "r2v-9p3a-order",
        "/api/v1/video/minimax-v3/generate",
        {
            "prompt": "按顺序参考 <Picture 9> 的轮廓、<Audio 3> 的音高、<Picture 5> 的配色、<Audio 1> 的起音、<Picture 2> 的形状与 <Audio 2> 的节奏，生成短片段，无文字无水印。",
            "model": "minimax-h3",
            "reference_images": p[:9],
            "reference_audios": [a1, a2, a3],
            "width": 512,
            "height": 288,
            "duration": 1,
            "generate_audio": True,
            "seed": 20261503,
        },
        "/api/v1/video/minimax-v3/tasks/{task_id}",
        timeout=600,
    )

    # 4) 图片编辑 16 张参考图（工作流与 tela 的 16 张上限）
    run_async_task(
        "edit-16refs-max",
        "/api/v2/image/minimax/generate",
        {
            "prompt": "综合 <Picture 1> 至 <Picture 16> 十六张色块参考图的配色与几何元素，生成干净的 1:1 拼贴插画，无文字无水印。",
            "reference_images": p,
            "size": "1024x1024",
            "seed": 20261504,
            "n": 1,
        },
        "/api/v2/image/minimax/tasks/{task_id}",
        timeout=900,
    )

    # 5) 拒绝边界：参考图原始总大小超过 48 MiB（50,500,000 B）
    over = [
        sized_big_data_url(320, 480, 9_000_000),
        sized_big_data_url(1024, 768, 12_000_000),
        sized_big_data_url(2048, 512, 14_500_000),
        sized_big_data_url(640, 1280, 15_000_000),
    ]
    assert sum(len(base64.b64decode(x.split(",", 1)[1])) for x in over) > 48 * 1024 * 1024
    run_async_task(
        "edit-refs-over-48mib-reject",
        "/api/v2/image/minimax/generate",
        {
            "prompt": "综合参考图的形状与配色，生成干净的 1:1 插画，无文字无水印。",
            "reference_images": over,
            "size": "1024x1024",
            "seed": 20261505,
            "n": 1,
        },
        "/api/v2/image/minimax/tasks/{task_id}",
        timeout=120,
    )

    # 6) 拒绝边界：原始合计略小于 48 MiB，但 base64 后的 JSON 请求体超过 64 MiB
    under = [
        sized_big_data_url(320, 480, 9_000_000),
        sized_big_data_url(1024, 768, 12_000_000),
        sized_big_data_url(2048, 512, 14_000_000),
        sized_big_data_url(640, 1280, 15_331_600),
    ]
    raw_total = sum(len(base64.b64decode(x.split(",", 1)[1])) for x in under)
    assert raw_total <= 48 * 1024 * 1024
    encoded_total = sum(len(x) for x in under)
    print(f"[edit-under48-json-over64] raw_total={raw_total} data_url_chars={encoded_total}", flush=True)
    run_async_task(
        "edit-under48-json-over64mib-reject",
        "/api/v2/image/minimax/generate",
        {
            "prompt": "综合参考图的形状与配色，生成干净的 1:1 插画，无文字无水印。",
            "reference_images": under,
            "size": "1024x1024",
            "seed": 20261506,
            "n": 1,
        },
        "/api/v2/image/minimax/tasks/{task_id}",
        timeout=120,
    )

    # 7) 短时长稳：6 个连续小任务（t2i / edit / video 交替），记录每步显存与 tela 计数
    soak_names = [
        ("soak-1-t2i", "/api/v2/image/minimax/generate",
         {"prompt": "一只橘猫坐在窗边木桌上，午后柔和阳光，干净背景，无文字无水印。", "size": "512x512", "seed": 20261601, "n": 1},
         "/api/v2/image/minimax/tasks/{task_id}"),
        ("soak-2-edit", "/api/v2/image/minimax/generate",
         {"prompt": "参考 <Picture 1> 的红色圆形配色，生成 1:1 简洁插画，无文字无水印。", "reference_images": p[:2], "size": "512x512", "seed": 20261602, "n": 1},
         "/api/v2/image/minimax/tasks/{task_id}"),
        ("soak-3-video", "/api/v1/video/minimax-v3/generate",
         {"prompt": "一个红色圆形在浅色桌面上轻微移动，柔和顶光，无文字无水印。", "model": "minimax-h3", "width": 512, "height": 288, "duration": 1, "generate_audio": False, "seed": 20261603},
         "/api/v1/video/minimax-v3/tasks/{task_id}"),
        ("soak-4-t2i", "/api/v2/image/minimax/generate",
         {"prompt": "一只柯基犬在草地上奔跑，明亮自然光，干净背景，无文字无水印。", "size": "512x512", "seed": 20261604, "n": 1},
         "/api/v2/image/minimax/tasks/{task_id}"),
        ("soak-5-edit", "/api/v2/image/minimax/generate",
         {"prompt": "参考 <Picture 1> 与 <Picture 3> 的配色，生成 1:1 几何海报，无文字无水印。", "reference_images": [p[0], p[2]], "size": "512x512", "seed": 20261605, "n": 1},
         "/api/v2/image/minimax/tasks/{task_id}"),
        ("soak-6-video", "/api/v1/video/minimax-v3/generate",
         {"prompt": "一个黄色菱形在浅色桌面上缓慢旋转，柔和顶光，干净背景，无文字无水印。", "model": "minimax-h3", "width": 512, "height": 288, "duration": 1, "generate_audio": True, "seed": 20261606},
         "/api/v1/video/minimax-v3/tasks/{task_id}"),
    ]
    soak_steps = []
    for name, path, payload, qpath in soak_names:
        res = run_async_task(name, path, payload, qpath, timeout=600)
        soak_steps.append({
            "name": name,
            "task_id": res.get("task_id"),
            "http_status": (res.get("submit") or {}).get("http_status"),
            "status": ((res.get("final_row") or res.get("poll", {}).get("final_row") or {}) or {}).get("status"),
            "error": ((res.get("final_row") or res.get("poll", {}).get("final_row") or {}) or {}).get("error"),
            "elapsed": (res.get("poll") or {}).get("elapsed"),
            "gpu_before": res.get("gpu_before"),
            "gpu_after": res.get("gpu_after"),
            "tela_before": res.get("tela_before"),
            "tela_after": res.get("tela_after"),
            "health_after": res.get("health_after"),
        })
    soak_first = soak_steps[0].get("tela_before") or {}
    soak_last = soak_steps[-1].get("tela_after") or {}
    renders_before = soak_first.get("renders")
    renders_after = soak_last.get("renders")
    soak = {
        "name": "soak-6seq",
        "started_at": soak_steps[0].get("tela_before") and iso(),
        "steps": soak_steps,
        "renders_before": renders_before,
        "renders_after": renders_after,
        "renders_delta": (renders_after - renders_before) if isinstance(renders_before, int) and isinstance(renders_after, int) else None,
        "tela_after_final": tela_health(),
        "health_after_final": health(),
        "gpu_after_final": gpu_mem(),
    }
    write_json(ROOT / "result-soak-6seq.json", soak)
    print("[soak-6seq] done renders_delta=%s" % soak["renders_delta"], flush=True)

    # 8) 超过 23.89MP 的显式尺寸：7680×4320（16:9，33.18MP）
    run_async_task(
        "t2i-7680x4320-33mp",
        "/api/v2/image/minimax/generate",
        {
            "prompt": "一只橘猫坐在窗边木桌上，午后柔和阳光，干净背景，无文字无水印。",
            "size": "7680x4320",
            "seed": 20261507,
            "n": 1,
        },
        "/api/v2/image/minimax/tasks/{task_id}",
        timeout=1200,
    )


def concurrency_high() -> None:
    import concurrent.futures
    import threading

    out = ROOT / "result-concurrency-24.json"
    if out.exists():
        print("[concurrency-24] skip (exists)", flush=True)
        return
    base = {"name": "concurrency-24", "started_at": iso(), "health_before": health(), "tela_before": tela_health(), "gpu_before": gpu_mem()}
    n = 25
    barrier = threading.Barrier(n)

    def submit(i: int):
        payload = {
            "prompt": "一个红色圆形在浅色桌面上轻微移动，柔和顶光，无文字无水印。",
            "model": "minimax-h3",
            "width": 512,
            "height": 288,
            "duration": 1,
            "generate_audio": False,
            "seed": 20261510 + i,
        }
        barrier.wait(timeout=30)
        t0 = time.monotonic()
        try:
            r = httpx.post(f"{BASE}/api/v1/video/minimax-v3/generate", json=payload, timeout=60)
            try:
                body = r.json()
            except Exception:
                body = r.text[:1000]
            return {
                "i": i,
                "seed": 20261510 + i,
                "http_status": r.status_code,
                "elapsed": round(time.monotonic() - t0, 2),
                "task_id": find_key(body, "task_id"),
                "body": body,
            }
        except Exception as exc:
            return {"i": i, "seed": 20261510 + i, "error": f"{type(exc).__name__}: {exc}"}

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
        files = (poll["final_row"] or {}).get("files") or []
        if files:
            item["outputs"] = download_outputs(f"concurrency-24-{item['i']}", files)
    base["gpu_after"] = gpu_mem()
    base["health_after"] = health()
    base["tela_after"] = tela_health()
    write_json(out, base)
    print("[concurrency-24] done", flush=True)


def main() -> None:
    mode = sys.argv[1] if len(sys.argv) > 1 else "main"
    if mode == "main":
        main_batch_e()
    elif mode == "concurrency":
        concurrency_high()
    else:
        raise SystemExit(f"unknown mode {mode}")


if __name__ == "__main__":
    main()
