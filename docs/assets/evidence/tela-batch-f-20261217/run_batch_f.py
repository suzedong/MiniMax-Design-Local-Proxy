"""第六批抽样：超限参考拒绝边界 + 真实 tela 轮询/下载故障注入（经本地透明中继）。"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import re
import sqlite3
import subprocess
import threading
import time
import wave
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from PIL import Image

ROOT = Path(__file__).resolve().parent
BASE = "http://127.0.0.1:8790"
TELA = "http://127.0.0.1:8765"
RELAY_HOST = "127.0.0.1"
RELAY_PORT = 8799
RELAY = f"http://{RELAY_HOST}:{RELAY_PORT}"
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
        return {k: b.get(k) for k in ("status", "pid", "tasks", "active_tasks")}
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


# ---------------- 透明中继与故障注入 ----------------
class RelayState:
    def __init__(self):
        self.lock = threading.Lock()
        self.poll_fail_remaining = 0
        self.fail_video_content = False
        self.fail_image_content = False
        self.events: list[dict] = []
        self._t0 = time.monotonic()

    def configure(self, *, poll_fail: int = 0, video_content: bool = False, image_content: bool = False):
        with self.lock:
            self.poll_fail_remaining = int(poll_fail)
            self.fail_video_content = bool(video_content)
            self.fail_image_content = bool(image_content)

    def record(self, method: str, path: str, action: str, status: int, extra: str = ""):
        with self.lock:
            self.events.append({
                "t": round(time.monotonic() - self._t0, 3),
                "method": method,
                "path": path,
                "action": action,
                "status": status,
                "extra": extra,
            })

    def intercept(self, method: str, path: str):
        if method != "GET":
            return None
        if re.fullmatch(r"/v1/videos/[^/]+", path):
            with self.lock:
                if self.poll_fail_remaining > 0:
                    self.poll_fail_remaining -= 1
                    left = self.poll_fail_remaining
                    self.events.append({
                        "t": round(time.monotonic() - self._t0, 3),
                        "method": method,
                        "path": path,
                        "action": "poll_503",
                        "status": 503,
                        "extra": f"remaining={left}",
                    })
                    return 503, b'{"detail":"injected poll 503"}'
        if re.fullmatch(r"/v1/videos/[^/]+/content", path):
            with self.lock:
                if self.fail_video_content:
                    self.events.append({
                        "t": round(time.monotonic() - self._t0, 3),
                        "method": method,
                        "path": path,
                        "action": "content_500",
                        "status": 500,
                        "extra": "video",
                    })
                    return 500, b'{"detail":"injected video content 500"}'
        if re.fullmatch(r"/v1/images/[^/]+/content", path):
            with self.lock:
                if self.fail_image_content:
                    self.events.append({
                        "t": round(time.monotonic() - self._t0, 3),
                        "method": method,
                        "path": path,
                        "action": "content_500",
                        "status": 500,
                        "extra": "image",
                    })
                    return 500, b'{"detail":"injected image content 500"}'
        return None

    def snapshot(self) -> list[dict]:
        with self.lock:
            return list(self.events)


class RelayHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, fmt, *args):
        return

    def _handle(self):
        relay: RelayState = self.server.relay  # type: ignore[attr-defined]
        path_only = urlsplit(self.path).path
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else None
        fault = relay.intercept(self.command, path_only)
        if fault is not None:
            code, payload = fault
            self._send(code, payload, "application/json")
            return
        headers = {
            k: v for k, v in self.headers.items()
            if k.lower() not in ("host", "content-length", "connection", "accept-encoding")
        }
        url = TELA + self.path
        try:
            with httpx.Client(timeout=300.0) as client:
                resp = client.request(self.command, url, headers=headers, content=body)
        except Exception as exc:
            relay.record(self.command, path_only, "relay_error", 502, f"{type(exc).__name__}: {exc}")
            self._send(502, f'{{"detail":"relay error: {type(exc).__name__}"}}'.encode(), "application/json")
            return
        content = resp.content
        content_type = resp.headers.get("content-type", "")
        if "json" in content_type and b"127.0.0.1:8765" in content:
            content = content.replace(b"http://127.0.0.1:8765", RELAY.encode())
        relay.record(self.command, path_only, "passthrough", resp.status_code, content_type[:60])
        self._send(resp.status_code, content, content_type)

    def _send(self, code: int, payload: bytes, content_type: str):
        try:
            self.send_response(code)
            if content_type:
                self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(payload)
        except (BrokenPipeError, ConnectionResetError):
            pass

    do_GET = _handle
    do_POST = _handle
    do_PUT = _handle
    do_DELETE = _handle


def start_relay(relay: RelayState) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer((RELAY_HOST, RELAY_PORT), RelayHandler)
    server.relay = relay  # type: ignore[attr-defined]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    for _ in range(50):
        try:
            r = httpx.get(f"{RELAY}/health", timeout=1)
            if r.status_code == 200:
                return server
        except Exception:
            time.sleep(0.1)
    raise RuntimeError("relay not ready")


# ---------------- 任务工具 ----------------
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


def post_reject(name: str, path: str, payload: dict) -> dict:
    write_json(ROOT / f"request-{name}.json", sanitize(payload))
    res = {"name": name, "started_at": iso(), "endpoint": path,
           "gpu_before": gpu_mem(), "health_before": health(), "tela_before": tela_health()}
    t0 = time.monotonic()
    r = httpx.post(f"{BASE}{path}", json=payload, timeout=120)
    try:
        body = r.json()
    except Exception:
        body = r.text[:1000]
    res["submit"] = {"http_status": r.status_code, "elapsed": round(time.monotonic() - t0, 2), "body": body}
    res["task_id"] = find_key(body, "task_id")
    res["gpu_after"] = gpu_mem()
    res["health_after"] = health()
    res["tela_after"] = tela_health()
    write_json(ROOT / f"result-{name}.json", res)
    print(f"[{name}] http={r.status_code} body={str(body)[:200]}", flush=True)
    return res


def write_inputs_manifest() -> None:
    entries = []
    for p in sorted((ROOT / "inputs").iterdir()):
        entry = {"file": f"inputs/{p.name}", "bytes": p.stat().st_size, "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}
        if p.suffix == ".png":
            with Image.open(p) as im:
                entry["size"] = list(im.size)
        elif p.suffix == ".wav":
            with wave.open(str(p), "rb") as w:
                entry["audio"] = {"channels": w.getnchannels(), "rate": w.getframerate(), "seconds": round(w.getnframes() / w.getframerate(), 3)}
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


def main() -> None:
    write_inputs_manifest()
    relay = RelayState()
    server = start_relay(relay)
    try:
        p = all_inputs()
        a = {
            440: data_url(ROOT / "inputs" / "tone-440.wav", "audio/wav"),
            660: data_url(ROOT / "inputs" / "tone-660.wav", "audio/wav"),
            880: data_url(ROOT / "inputs" / "tone-880.wav", "audio/wav"),
            990: data_url(ROOT / "inputs" / "tone-990.wav", "audio/wav"),
        }

        # 1-3) 超过工作流参考数量上限：应在进入 tela / 任务入库前以 503 workflow_spec 拒绝
        post_reject(
            "edit-17refs-over-limit",
            "/api/v2/image/minimax/generate",
            {
                "prompt": "综合 <Picture 1> 至 <Picture 17> 参考图的配色与几何元素，生成 1:1 插画，无文字无水印。",
                "reference_images": p + [p[0]],
                "size": "1024x1024",
                "seed": 20261701,
                "n": 1,
            },
        )
        post_reject(
            "r2v-10images-over-limit",
            "/api/v1/video/minimax-v3/generate",
            {
                "prompt": "参考 <Picture 10> 的形状生成短片段，无文字无水印。",
                "model": "minimax-h3",
                "reference_images": p[:9] + [p[0]],
                "width": 512,
                "height": 288,
                "duration": 1,
                "generate_audio": False,
                "seed": 20261702,
            },
        )
        post_reject(
            "r2v-4audios-over-limit",
            "/api/v1/video/minimax-v3/generate",
            {
                "prompt": "参考 <Picture 1> 的形状与 <Audio 4> 的音高生成短片段，无文字无水印。",
                "model": "minimax-h3",
                "reference_images": p[:1],
                "reference_audios": [a[440], a[660], a[880], a[990]],
                "width": 512,
                "height": 288,
                "duration": 1,
                "generate_audio": True,
                "seed": 20261703,
            },
        )

        # 4) 真实轮询故障：前 3 次 GET /v1/videos/{id} 返回注入的 503，之后透传
        relay.configure(poll_fail=3)
        ev0 = len(relay.snapshot())
        r4 = run_async_task(
            "video-poll-503-retry-success",
            "/api/v1/video/minimax-v3/generate",
            {
                "prompt": "一个青色六边形在浅色桌面上缓慢自转，柔和顶光，画面干净，无文字无水印。",
                "model": "minimax-h3",
                "width": 512,
                "height": 288,
                "duration": 1,
                "generate_audio": False,
                "seed": 20261704,
            },
            "/api/v1/video/minimax-v3/tasks/{task_id}",
            timeout=300,
        )
        relay.configure()
        r4["relay_fault"] = "前 3 次轮询返回 503，其余透传"
        r4["relay_events"] = relay.snapshot()[ev0:]
        write_json(ROOT / "result-video-poll-503-retry-success.json", r4)

        # 5) 真实下载故障（视频）：渲染完成后 GET /v1/videos/{id}/content 注入 500
        relay.configure(video_content=True)
        ev1 = len(relay.snapshot())
        r5 = run_async_task(
            "video-download-500-failed",
            "/api/v1/video/minimax-v3/generate",
            {
                "prompt": "一个红色圆形在浅色桌面上轻微移动，柔和顶光，画面干净，无文字无水印。",
                "model": "minimax-h3",
                "width": 512,
                "height": 288,
                "duration": 1,
                "generate_audio": False,
                "seed": 20261705,
            },
            "/api/v1/video/minimax-v3/tasks/{task_id}",
            timeout=300,
        )
        relay.configure()
        r5["relay_fault"] = "GET /v1/videos/{id}/content 返回 500"
        r5["relay_events"] = relay.snapshot()[ev1:]
        write_json(ROOT / "result-video-download-500-failed.json", r5)

        # 6) 真实下载故障（图片）：渲染完成后 GET /v1/images/{id}/content 注入 500
        relay.configure(image_content=True)
        ev2 = len(relay.snapshot())
        r6 = run_async_task(
            "image-download-500-failed",
            "/api/v2/image/minimax/generate",
            {
                "prompt": "一只橘猫坐在窗边木桌上，午后柔和阳光，干净背景，无文字无水印。",
                "size": "512x512",
                "seed": 20261706,
                "n": 1,
            },
            "/api/v2/image/minimax/tasks/{task_id}",
            timeout=300,
        )
        relay.configure()
        r6["relay_fault"] = "GET /v1/images/{id}/content 返回 500"
        r6["relay_events"] = relay.snapshot()[ev2:]
        write_json(ROOT / "result-image-download-500-failed.json", r6)

        write_json(ROOT / "relay-events.json", {
            "recorded_at": iso(),
            "target": TELA,
            "relay": RELAY,
            "rules": {
                "video-poll-503-retry-success": "GET /v1/videos/{id} 前 3 次返回 503，其后透传",
                "video-download-500-failed": "GET /v1/videos/{id}/content 返回 500",
                "image-download-500-failed": "GET /v1/images/{id}/content 返回 500",
                "others": "全部透传；JSON 中绝对 8765 地址改写为 8799 以保持同源",
            },
            "events": relay.snapshot(),
        })
        print("batch-f done", flush=True)
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    main()
