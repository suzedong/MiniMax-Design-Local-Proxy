"""2026-12-16 tela 未验证项批量真实抽样（隔离代理 8790，ComfyUI 18000-18002 不可达，tela resident）。

逐任务执行并落盘 result-<name>.json / request-<name>.json，支持断点续跑（已有终态结果的跳过）。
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
import threading
import time
import wave
import zlib
from datetime import datetime, timezone, timedelta
from pathlib import Path

import httpx
from PIL import Image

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


def db_find_by_prompt(prompt: str):
    conn = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        row = conn.execute(
            "SELECT id FROM tasks WHERE prompt = ? ORDER BY created_at DESC LIMIT 1", (prompt,)
        ).fetchone()
        return row["id"] if row else None
    finally:
        conn.close()


def health():
    try:
        r = httpx.get(f"{BASE}/__proxy/health", timeout=5)
        b = r.json()
        return {k: b.get(k) for k in ("status", "pid", "tasks", "active_tasks", "process_start_token")}
    except Exception as exc:
        return {"error": f"{type(exc).__name__}: {exc}"}


def tela_health():
    try:
        r = httpx.get(f"{TELA}/health", timeout=5)
        b = r.json()
        return {k: b.get(k) for k in ("ok", "ready", "renders", "jobs_in_progress", "jobs_queued", "vram_free_mb", "residency")}
    except Exception as exc:
        return {"error": f"{type(exc).__name__}: {exc}"}


def download_outputs(name: str, files: list, base: str) -> list:
    saved = []
    for f in files:
        fname = f.get("filename") or Path(f.get("path") or "").name or f["id"]
        dest = ROOT / "outputs" / f"{name}__{fname}"
        try:
            r = httpx.get(f"{base}/__proxy/files/{f['id']}", timeout=120)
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


def poll_task(name: str, base: str, task_id: str, query_path: str, timeout: float = 900.0) -> dict:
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
        time.sleep(0.5)
    http_final = None
    try:
        q = httpx.get(f"{base}{query_path.format(task_id=task_id)}", timeout=30)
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


def finish_result(name: str, result: dict, base: str, files: list | None) -> dict:
    result["health_after"] = health()
    result["tela_after"] = tela_health()
    if files:
        result["outputs"] = download_outputs(name, files, base)
    write_json(ROOT / f"result-{name}.json", result)
    status = (result.get("final_row") or {}).get("status")
    print(f"[{name}] done status={status} elapsed={result.get('poll', {}).get('elapsed')}s", flush=True)
    return result


def run_async_task(name: str, path: str, payload: dict, query_path: str, timeout: float = 900.0) -> dict:
    out = ROOT / f"result-{name}.json"
    if out.exists():
        prev = json.loads(out.read_text(encoding="utf-8"))
        if prev.get("final_row"):
            print(f"[{name}] skip (already exists)", flush=True)
            return prev
    write_json(ROOT / f"request-{name}.json", sanitize(payload))
    res = {"name": name, "started_at": iso(), "endpoint": path, "health_before": health(), "tela_before": tela_health()}
    t0 = time.monotonic()
    try:
        r = httpx.post(f"{BASE}{path}", json=payload, timeout=180)
        res["submit"] = {"http_status": r.status_code, "elapsed": round(time.monotonic() - t0, 2), "body": r.json()}
    except Exception as exc:
        res["submit"] = {"error": f"{type(exc).__name__}: {exc}"}
        write_json(out, res)
        print(f"[{name}] submit error", flush=True)
        return res
    task_id = find_key(res["submit"]["body"], "task_id")
    res["task_id"] = task_id
    if r.status_code != 200 or not task_id:
        write_json(out, res)
        print(f"[{name}] rejected http={r.status_code} body={str(res['submit']['body'])[:160]}", flush=True)
        return res
    res["poll"] = poll_task(name, BASE, task_id, query_path, timeout)
    files = (res["poll"]["final_row"] or {}).get("files") or []
    return finish_result(name, res, BASE, files)


def run_sync(name: str, path: str, payload: dict, timeout: float = 900.0) -> dict:
    out = ROOT / f"result-{name}.json"
    if out.exists():
        prev = json.loads(out.read_text(encoding="utf-8"))
        if prev.get("final_row") or prev.get("sync_http", {}).get("status_code"):
            print(f"[{name}] skip (already exists)", flush=True)
            return prev
    write_json(ROOT / f"request-{name}.json", sanitize(payload))
    res = {"name": name, "started_at": iso(), "endpoint": path, "health_before": health(), "tela_before": tela_health()}
    t0 = time.monotonic()
    try:
        r = httpx.post(f"{BASE}{path}", json=payload, timeout=timeout)
        body = None
        try:
            body = r.json()
        except Exception:
            body = r.text[:1000]
        res["sync_http"] = {"status_code": r.status_code, "elapsed": round(time.monotonic() - t0, 2), "body": body}
    except Exception as exc:
        res["sync_http"] = {"error": f"{type(exc).__name__}: {exc}"}
        write_json(out, res)
        print(f"[{name}] sync error", flush=True)
        return res
    task_id = find_key(res["sync_http"]["body"], "task_id")
    res["task_id"] = task_id
    if task_id:
        res["final_row"] = db_row(task_id)
        files = (res["final_row"] or {}).get("files") or []
    else:
        files = []
    return finish_result(name, res, BASE, files)


def run_vibe(name: str, dag_id: str, payload: dict, timeout: float = 900.0) -> dict:
    out = ROOT / f"result-{name}.json"
    if out.exists():
        prev = json.loads(out.read_text(encoding="utf-8"))
        if prev.get("final_row"):
            print(f"[{name}] skip (already exists)", flush=True)
            return prev
    write_json(ROOT / f"request-{name}.json", sanitize(payload))
    res = {"name": name, "started_at": iso(), "endpoint": f"/vibe/dag/{dag_id}/run",
           "health_before": health(), "tela_before": tela_health()}
    t0 = time.monotonic()
    try:
        r = httpx.post(f"{BASE}/vibe/dag/{dag_id}/run", json=payload, timeout=180)
        res["submit"] = {"http_status": r.status_code, "elapsed": round(time.monotonic() - t0, 2), "body": r.json()}
    except Exception as exc:
        res["submit"] = {"error": f"{type(exc).__name__}: {exc}"}
        write_json(out, res)
        return res
    run_id = find_key(res["submit"]["body"], "run_id")
    res["task_id"] = run_id
    if r.status_code != 200 or not run_id:
        write_json(out, res)
        print(f"[{name}] submit rejected http={r.status_code}", flush=True)
        return res
    transitions = []
    last = None
    final = None
    while time.monotonic() - t0 < timeout:
        row = db_row(run_id)
        status = row.get("status") if row else None
        if status != last:
            transitions.append({"t": round(time.monotonic() - t0, 2), "status": status,
                                "provider_task_id": row.get("provider_task_id") if row else None,
                                "error": row.get("error") if row else None})
            last = status
        if row and status in ("success", "failed"):
            final = row
            break
        time.sleep(0.5)
    http_final = None
    try:
        q = httpx.get(f"{BASE}/vibe/dag/run/{run_id}", timeout=30)
        http_final = {"status_code": q.status_code, "body": q.json()}
    except Exception as exc:
        http_final = {"error": f"{type(exc).__name__}: {exc}"}
    res["poll"] = {"task_id": run_id, "elapsed": round(time.monotonic() - t0, 2), "transitions": transitions, "final_row": final}
    res["http_final"] = http_final
    files = (final or {}).get("files") or []
    return finish_result(name, res, BASE, files)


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


def main() -> None:
    # 输入清单
    inputs = []
    for p in sorted((ROOT / "inputs").iterdir()):
        entry = {"file": f"inputs/{p.name}", "bytes": p.stat().st_size, "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}
        if p.suffix == ".png":
            with Image.open(p) as im:
                entry["size"] = list(im.size)
        elif p.suffix == ".wav":
            with wave.open(str(p), "rb") as w:
                entry["audio"] = {"channels": w.getnchannels(), "rate": w.getframerate(), "seconds": round(w.getnframes() / w.getframerate(), 3)}
        inputs.append(entry)
    write_json(ROOT / "inputs.json", inputs)

    p1 = data_url(ROOT / "inputs" / "input-1-red-circle.png", "image/png")
    p2 = data_url(ROOT / "inputs" / "input-2-blue-triangle.png", "image/png")
    p3 = data_url(ROOT / "inputs" / "input-3-green-square.png", "image/png")
    a1 = data_url(ROOT / "inputs" / "tone-440.wav", "audio/wav")
    a2 = data_url(ROOT / "inputs" / "tone-660.wav", "audio/wav")

    # 1/2: 边界拒绝（48 MiB 原图上限 / 64 MiB JSON 请求体上限），无 GPU
    big4 = [make_big_data_url(12_600_000) for _ in range(4)]
    run_async_task("reject-48mib-refs", "/api/v2/image/minimax/generate", {
        "prompt": "保持 <Picture 1> 主体不变，背景改为浅蓝色。", "reference_images": big4,
        "size": "1024x1024", "seed": 20261230, "n": 1,
    }, "/api/v2/image/minimax/tasks/{task_id}", timeout=120)
    per = 16_777_212  # 3 × 16,777,212 = 48 MiB - 12 bytes
    big3 = [make_big_data_url(per) for _ in range(3)]
    run_async_task("reject-64mib-body", "/api/v2/image/minimax/generate", {
        "prompt": "保持 <Picture 1> 主体不变，背景改为浅蓝色。", "reference_images": big3,
        "size": "1024x1024", "seed": 20261231, "n": 1,
    }, "/api/v2/image/minimax/tasks/{task_id}", timeout=120)

    # 3: T2I 其他比例（1K）
    for name, ratio, seed in [
        ("t2i-ratio-1x1", "1:1", 20261232),
        ("t2i-ratio-4x3", "4:3", 20261233),
        ("t2i-ratio-3x4", "3:4", 20261234),
    ]:
        run_async_task(name, "/api/v2/image/minimax/generate", {
            "prompt": "一只橘猫坐在窗边木桌上，午后柔和阳光，干净背景，无文字无水印。",
            "ratio": ratio, "resolution": "1K", "seed": seed,
        }, "/api/v2/image/minimax/tasks/{task_id}")

    # 4: 连续两次高分辨率（4MP，2K）
    for name, seed in [("t2i-4mp-a", 20261235), ("t2i-4mp-b", 20261236)]:
        run_async_task(name, "/api/v2/image/minimax/generate", {
            "prompt": "一只橘猫坐在窗边木桌上，午后柔和阳光，干净背景，无文字无水印。",
            "ratio": "16:9", "resolution": "2K", "seed": seed,
        }, "/api/v2/image/minimax/tasks/{task_id}")

    # 5: 无参考全景 T2I（openai 同步接口，2:1 2880x1440）
    run_sync("panorama-t2i-noref", "/api/v2/image/openai/generate", {
        "prompt": "Generate a 360-degree equirectangular panorama with seamless left and right edges, soft daylight, clean sky and distant hills.",
        "model": "gpt-image-2", "size": "2880x1440", "n": 1,
    })

    # 6: 独立 upscaler 高清（enhance 同步接口，2x）
    run_sync("enhance-upscale-2x", "/api/v2/image/enhance/generate", {
        "image_url": p1, "multiple": 2,
    })

    # 7: 精确 Storyboard 转换图（2x2 1:1）
    run_vibe("storyboard-2x2", "508770976364388360", {
        "inputs": {
            "user_prompt": "同一房间、同一人物的四个连续镜头：女孩推门进入书店。她抬头望向书架。一本旧书发出蓝光。她伸手触碰书脊。",
            "reference_image_1": p1,
            "reference_image_2": p2,
            "grid_setting": json.dumps({"rows": 2, "cols": 2, "cell_ratio": "1:1"}),
        },
        "asset_keys": [],
    })

    # 8: Relight H3 形态（带灯光参考图 → 2 图 H3 编辑）
    run_vibe("relight-h3-ref", "510954878823452675", {
        "inputs": {
            "input_img": p1,
            "reference_img": p2,
            "light1": json.dumps({"lightType": "spotlight", "lightness": "1.2", "azimuth": "45", "elevation": "30"}),
            "background": "default",
            "effect": "default",
            "user_intent": "Relight the red circle with warm side light; keep the subject unchanged.",
        },
        "asset_keys": [],
    })

    # 9/10/11: 参考图编辑：乱序+重复+1:1；越界 Picture 3；真实大参考图（HTTPS）
    run_async_task("edit-order-dup", "/api/v2/image/minimax/generate", {
        "prompt": "以 <Picture 2> 的深蓝色背景作为整幅背景，把 <Picture 1> 的红色圆放在画面中央，并在右上角再放一个较小的 <Picture 1> 红色圆；保持颜色与形状。",
        "reference_images": [p1, p2], "size": "1024x1024", "seed": 20261237, "n": 1,
    }, "/api/v2/image/minimax/tasks/{task_id}")
    run_async_task("edit-out-of-bounds-ref", "/api/v2/image/minimax/generate", {
        "prompt": "将 <Picture 1> 的红色圆放在 <Picture 2> 的深蓝色背景中央，再把 <Picture 3> 的紫色六边形放在右上角；保持其余不变。",
        "reference_images": [p1, p2], "size": "1536x864", "seed": 20261238, "n": 1,
    }, "/api/v2/image/minimax/tasks/{task_id}")
    run_async_task("edit-large-https-ref", "/api/v2/image/minimax/generate", {
        "prompt": "把参考图的主体（黑狗）转为柔和水彩插画，保留原有构图和主要颜色，画面干净无文字。",
        "reference_images": ["https://picsum.photos/id/237/2048/2048"], "size": "1344x768", "seed": 20261239, "n": 1,
    }, "/api/v2/image/minimax/tasks/{task_id}")

    # 12: 在途编辑请求客户端 RST 断连
    rst_name = "edit-disconnect-rst"
    if not (ROOT / f"result-{rst_name}.json").exists():
        rst_prompt = "把 <Picture 1> 的红色圆放在 <Picture 2> 的深蓝色背景中央，做成柔和插画，client-rst-sample。"
        payload = {"prompt": rst_prompt, "reference_images": [p1, p2], "size": "1024x1024", "seed": 20261240, "n": 1}
        write_json(ROOT / f"request-{rst_name}.json", sanitize(payload))
        body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        req = (
            f"POST /api/v2/image/minimax/generate HTTP/1.1\r\nHost: 127.0.0.1:8790\r\n"
            f"Content-Type: application/json\r\nContent-Length: {len(body)}\r\nConnection: close\r\n\r\n"
        ).encode("ascii") + body
        s = socket.create_connection(("127.0.0.1", 8790), timeout=10)
        s.sendall(req)
        time.sleep(0.15)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
        s.close()
        res = {"name": rst_name, "started_at": iso(), "note": "发送完整请求后约 0.15s 以 SO_LINGER=(1,0) RST 关闭连接", "health_before": health()}
        t0 = time.monotonic()
        task_id = None
        deadlines = time.monotonic() + 20
        while time.monotonic() < deadlines:
            try:
                task_id = db_find_by_prompt(rst_prompt)
            except sqlite3.Error:
                task_id = None
            if task_id:
                break
            time.sleep(0.3)
        res["task_id"] = task_id
        if task_id:
            res["poll"] = poll_task(rst_name, BASE, task_id, "/api/v2/image/minimax/tasks/{task_id}", 600)
            res["final_row"] = res["poll"]["final_row"]
            files = (res["final_row"] or {}).get("files") or []
            finish_result(rst_name, res, BASE, files)
        else:
            res["error"] = "未在 20s 内找到对应任务"
            res["tela_after"] = tela_health()
            write_json(ROOT / f"result-{rst_name}.json", res)
            print(f"[{rst_name}] no task found", flush=True)

    # 13/14: 视频其他尺寸/时长/帧数与音频
    run_async_task("video-640x360-2s", "/api/v1/video/minimax-v3/generate", {
        "prompt": "a calm blue sky with slow drifting clouds and gentle birds", "model": "minimax-h3",
        "width": 640, "height": 360, "duration": 2, "generate_audio": False, "seed": 20261241,
    }, "/api/v1/video/minimax-v3/tasks/{task_id}", timeout=900)
    run_async_task("video-384x384-3s-audio", "/api/v1/video/minimax-v3/generate", {
        "prompt": "a calm blue sky with slow drifting clouds, soft wind sound", "model": "minimax-h3",
        "width": 384, "height": 384, "duration": 3, "generate_audio": True, "seed": 20261242,
    }, "/api/v1/video/minimax-v3/tasks/{task_id}", timeout=900)

    # 15: R2V 3 图 2 音，乱序/重复与 Audio 2 引用
    run_async_task("r2v-3p2a", "/api/v1/video/minimax-v3/generate", {
        "prompt": "A red circle inspired by <Picture 3> floats slowly over the deep blue scene from <Picture 1>, with a green accent from <Picture 2> and steady tone from <Audio 2>, static camera",
        "model": "minimax-h3", "width": 512, "height": 288, "duration": 1,
        "generate_audio": True, "seed": 20261243,
        "reference_images": [p1, p2, p3], "reference_audios": [a1, a2],
    }, "/api/v1/video/minimax-v3/tasks/{task_id}", timeout=900)

    # 16: 在途编辑请求下的正常关闭（最后一个任务）
    close_name = "edit-inflight-shutdown"
    if not (ROOT / f"result-{close_name}.json").exists():
        h = health()
        token = h.get("process_start_token")
        prompt = "把 <Picture 1> 的红色圆放在 <Picture 2> 的深蓝色背景中央，做成柔和插画，inflight-shutdown-sample。"
        payload = {"prompt": prompt, "reference_images": [p1, p2], "size": "1024x1024", "seed": 20261244, "n": 1}
        write_json(ROOT / f"request-{close_name}.json", sanitize(payload))
        res = {"name": close_name, "started_at": iso(), "health_before": h, "health_before_shutdown": h}
        holder = {}

        def worker():
            try:
                r = httpx.post(f"{BASE}/api/v2/image/minimax/generate", json=payload, timeout=180)
                holder["http_status"] = r.status_code
                try:
                    holder["body"] = r.json()
                except Exception:
                    holder["body"] = r.text[:500]
            except Exception as exc:
                holder["error"] = f"{type(exc).__name__}: {exc}"

        th = threading.Thread(target=worker, daemon=True)
        th.start()
        task_id = None
        t0 = time.monotonic()
        while time.monotonic() - t0 < 30:
            try:
                task_id = db_find_by_prompt(prompt)
            except sqlite3.Error:
                task_id = None
            if task_id:
                row = db_row(task_id)
                if row and row.get("status") in ("submitting", "running"):
                    break
            time.sleep(0.2)
        res["task_id"] = task_id
        res["status_at_shutdown"] = (db_row(task_id) or {}).get("status") if task_id else None
        try:
            sd = httpx.post(f"{BASE}/__proxy/shutdown", headers={"x-proxy-process-token": token or ""}, timeout=15)
            res["shutdown_response"] = {"http_status": sd.status_code, "body": sd.text[:300], "elapsed": round(time.monotonic() - t0, 2)}
        except Exception as exc:
            res["shutdown_response"] = {"error": f"{type(exc).__name__}: {exc}"}
        th.join(timeout=180)
        res["client_outcome"] = holder
        res["client_joined"] = not th.is_alive()
        # 等端口关闭后从 sqlite 读取最终态
        for _ in range(60):
            try:
                if not httpx.get(f"{TELA}/health", timeout=1).is_success:
                    pass
            except Exception:
                pass
            time.sleep(0.5)
            try:
                if db_row(task_id) and (db_row(task_id) or {}).get("status") in ("success", "failed"):
                    break
            except sqlite3.Error:
                pass
        final = db_row(task_id) if task_id else None
        res["final_row"] = final
        res["elapsed"] = round(time.monotonic() - t0, 2)
        res["health_after_shutdown"] = health()
        res["tela_after_shutdown"] = tela_health()
        if final and final.get("files"):
            res["outputs"] = download_outputs(close_name, final["files"], BASE)
        write_json(ROOT / f"result-{close_name}.json", res)
        print(f"[{close_name}] done final={((final or {}).get('status'))} client={holder.get('http_status', holder.get('error'))}", flush=True)

    print("BATCH COMPLETE", flush=True)


if __name__ == "__main__":
    main()
