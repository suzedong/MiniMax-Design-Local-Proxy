"""第七批抽样：B 类剩余边界（轮询持续失败转 unknown 与恢复、下载中断/超限/空/404、强杀代理重启恢复）。"""
from __future__ import annotations

import hashlib
import io
import json
import re
import sqlite3
import subprocess
import sys
import threading
import time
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
        self.poll_fail_until = 0.0
        self.video_content: str | None = None
        self.image_content: str | None = None
        self.events: list[dict] = []
        self._t0 = time.monotonic()

    def configure(self, *, poll_for: float = 0.0, video_content: str | None = None, image_content: str | None = None):
        with self.lock:
            self.poll_fail_until = (time.monotonic() + poll_for) if poll_for > 0 else 0.0
            self.video_content = video_content
            self.image_content = image_content
            self._t0_rule = time.monotonic()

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
                active = self.poll_fail_until > 0 and time.monotonic() < self.poll_fail_until
            if active:
                self.record(method, path, "poll_503", 503, "persistent until deadline")
                return {"kind": "status", "code": 503, "body": b'{"detail":"injected poll 503"}', "ctype": "application/json"}
            return None
        if re.fullmatch(r"/v1/videos/[^/]+/content", path):
            with self.lock:
                mode = self.video_content
            if mode == "truncate":
                self.record(method, path, "content_truncate", 200, "declared full length, body ~1/3")
                return {"kind": "truncate"}
            if mode == "oversize":
                self.record(method, path, "content_oversize_header", 200, "declared 600000000")
                return {"kind": "oversize"}
            if mode == "empty":
                self.record(method, path, "content_empty", 200, "content-length 0")
                return {"kind": "status", "code": 200, "body": b"", "ctype": "video/mp4"}
            if mode == "404":
                self.record(method, path, "content_404", 404, "video")
                return {"kind": "status", "code": 404, "body": b'{"detail":"injected video content 404"}', "ctype": "application/json"}
            if mode == "500":
                self.record(method, path, "content_500", 500, "video")
                return {"kind": "status", "code": 500, "body": b'{"detail":"injected video content 500"}', "ctype": "application/json"}
            return None
        if re.fullmatch(r"/v1/images/[^/]+/content", path):
            with self.lock:
                mode = self.image_content
            if mode == "404":
                self.record(method, path, "content_404", 404, "image")
                return {"kind": "status", "code": 404, "body": b'{"detail":"injected image content 404"}', "ctype": "application/json"}
            if mode == "500":
                self.record(method, path, "content_500", 500, "image")
                return {"kind": "status", "code": 500, "body": b'{"detail":"injected image content 500"}', "ctype": "application/json"}
            return None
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
            kind = fault["kind"]
            if kind == "status":
                self._send(fault["code"], fault["body"], fault.get("ctype", "application/json"))
                return
            if kind == "oversize":
                try:
                    self.send_response(200)
                    self.send_header("Content-Type", "video/mp4")
                    self.send_header("Content-Length", "600000000")
                    self.end_headers()
                    self.wfile.write(b"\x00" * 1024)
                    self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError):
                    pass
                self.close_connection = True
                return
            if kind == "truncate":
                headers = {
                    k: v for k, v in self.headers.items()
                    if k.lower() not in ("host", "content-length", "connection", "accept-encoding")
                }
                try:
                    with httpx.Client(timeout=300.0) as client:
                        resp = client.get(TELA + self.path, headers=headers)
                except Exception as exc:
                    relay.record(self.command, path_only, "relay_error", 502, f"{type(exc).__name__}: {exc}")
                    self._send(502, b'{"detail":"relay error"}', "application/json")
                    return
                full = resp.content
                cut = max(1, len(full) // 3)
                try:
                    self.send_response(200)
                    self.send_header("Content-Type", "video/mp4")
                    self.send_header("Content-Length", str(len(full)))
                    self.end_headers()
                    self.wfile.write(full[:cut])
                    self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError):
                    pass
                self.close_connection = True
                relay.record(self.command, path_only, "truncate_sent", 200, f"sent {cut}/{len(full)}")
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
def poll_task(task_id: str, query_path: str | None, timeout: float = 900.0, interval: float = 0.3) -> dict:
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


def run_async_task(name: str, path: str, payload: dict, query_path: str | None, timeout: float = 300.0, interval: float = 0.3) -> dict:
    write_json(ROOT / f"request-{name}.json", payload)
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


VIDEO_BODY = {
    "prompt": "一个青色六边形在浅色桌面上缓慢自转，柔和顶光，画面干净，无文字无水印。",
    "model": "minimax-h3",
    "width": 512,
    "height": 288,
    "duration": 1,
    "generate_audio": False,
}
VIDEO_QUERY = "/api/v1/video/minimax-v3/tasks/{task_id}"


def main() -> None:
    relay = RelayState()
    server = start_relay(relay)
    try:
        # 1) 持续轮询 503 至预算耗尽转 unknown，随后恢复成功
        relay.configure(poll_for=80)
        ev0 = len(relay.snapshot())
        r1 = run_async_task(
            "video-poll-503-unknown-recover-success",
            "/api/v1/video/minimax-v3/generate",
            {**VIDEO_BODY, "seed": 20261801},
            VIDEO_QUERY,
            timeout=300,
        )
        r1["relay_fault"] = "GET /v1/videos/{id} 在提交后 80 秒内持续返回 503，其后透传（video_max_wait_seconds=50、unknown_retry_seconds=6）"
        r1["relay_events"] = relay.snapshot()[ev0:]
        write_json(ROOT / "result-video-poll-503-unknown-recover-success.json", r1)

        # 2) 视频下载截断（Content-Length 声明完整长度，仅发送约 1/3 后断开）
        relay.configure(video_content="truncate")
        ev1 = len(relay.snapshot())
        r2 = run_async_task(
            "video-download-truncated-failed",
            "/api/v1/video/minimax-v3/generate",
            {**VIDEO_BODY, "seed": 20261802},
            VIDEO_QUERY,
        )
        r2["relay_fault"] = "GET /v1/videos/{id}/content 返回 200 并声明完整 Content-Length，但只发送约 1/3 字节后断开连接"
        r2["relay_events"] = relay.snapshot()[ev1:]
        r2["download_tmp_leftovers"] = sorted(p.name for p in (ROOT / "generated_files").glob(".tela-download-*.tmp")) if (ROOT / "generated_files").is_dir() else []
        write_json(ROOT / "result-video-download-truncated-failed.json", r2)

        # 3) 视频下载声明长度超上限（600,000,000 > 512 MiB）
        relay.configure(video_content="oversize")
        ev2 = len(relay.snapshot())
        r3 = run_async_task(
            "video-download-oversize-failed",
            "/api/v1/video/minimax-v3/generate",
            {**VIDEO_BODY, "seed": 20261803},
            VIDEO_QUERY,
        )
        r3["relay_fault"] = "GET /v1/videos/{id}/content 返回 200、Content-Length: 600000000（> max_output_bytes 536870912）"
        r3["relay_events"] = relay.snapshot()[ev2:]
        write_json(ROOT / "result-video-download-oversize-failed.json", r3)

        # 4) 视频下载空体（200，Content-Length 0）
        relay.configure(video_content="empty")
        ev3 = len(relay.snapshot())
        r4 = run_async_task(
            "video-download-empty-failed",
            "/api/v1/video/minimax-v3/generate",
            {**VIDEO_BODY, "seed": 20261804},
            VIDEO_QUERY,
        )
        r4["relay_fault"] = "GET /v1/videos/{id}/content 返回 200 且 Content-Length 0"
        r4["relay_events"] = relay.snapshot()[ev3:]
        write_json(ROOT / "result-video-download-empty-failed.json", r4)

        # 5) 图片下载 404（产物缺失）
        relay.configure(image_content="404")
        ev4 = len(relay.snapshot())
        r5 = run_async_task(
            "image-download-404-failed",
            "/api/v2/image/minimax/generate",
            {
                "prompt": "一只橘猫坐在窗边木桌上，午后柔和阳光，干净背景，无文字无水印。",
                "size": "512x512",
                "seed": 20261805,
                "n": 1,
            },
            "/api/v2/image/minimax/tasks/{task_id}",
        )
        r5["relay_fault"] = "GET /v1/images/{id}/content 返回 404"
        r5["relay_events"] = relay.snapshot()[ev4:]
        write_json(ROOT / "result-image-download-404-failed.json", r5)

        relay.configure()
        write_json(ROOT / "relay-events.json", {
            "recorded_at": iso(), "target": TELA, "relay": RELAY,
            "rules": {
                "video-poll-503-unknown-recover-success": "GET /v1/videos/{id} 提交后前 80 秒返回 503，其后透传",
                "video-download-truncated-failed": "GET /v1/videos/{id}/content 声明完整 Content-Length，仅发送 1/3 后断开",
                "video-download-oversize-failed": "GET /v1/videos/{id}/content 返回 Content-Length: 600000000",
                "video-download-empty-failed": "GET /v1/videos/{id}/content 返回 200 Content-Length 0",
                "image-download-404-failed": "GET /v1/images/{id}/content 返回 404",
                "others": "全部透传；JSON 中绝对 8765 地址改写为 8799 以保持同源",
            },
            "events": relay.snapshot(),
        })
        print("batch-g main done", flush=True)
    finally:
        server.shutdown()
        server.server_close()


def _wait_proxy_down(timeout: float = 20.0) -> bool:
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        try:
            httpx.get(f"{BASE}/__proxy/health", timeout=1)
        except Exception:
            return True
        time.sleep(0.3)
    return False


def kill_proxy(label: str) -> None:
    seed = 20261810 if label == "managed" else 20261820
    name = f"{label}-kill-mid-video"
    payload = {**VIDEO_BODY, "prompt": "一个红色圆形在浅色桌面上缓慢移动，柔和顶光，画面干净，无文字无水印。", "seed": seed}
    write_json(ROOT / f"request-{name}.json", payload)
    res = {"name": name, "started_at": iso(),
           "gpu_before": gpu_mem(), "health_before": health(), "tela_before": tela_health()}
    t0 = time.monotonic()
    r = httpx.post(f"{BASE}/api/v1/video/minimax-v3/generate", json=payload, timeout=120)
    body = r.json()
    res["submit"] = {"http_status": r.status_code, "elapsed": round(time.monotonic() - t0, 2), "body": body}
    task_id = find_key(body, "task_id")
    res["task_id"] = task_id
    print("submitted", task_id, flush=True)

    # 等待任务进入 running 且 tela 正在渲染
    snapshots = []
    running_at = None
    busy_at = None
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        row = db_row(task_id) or {}
        th = tela_health()
        status = row.get("status")
        busy = isinstance(th.get("jobs_in_progress"), int) and th.get("jobs_in_progress") > 0
        snapshots.append({"t": round(time.monotonic() - t0, 2), "status": status, "jobs_in_progress": th.get("jobs_in_progress"),
                          "jobs_queued": th.get("jobs_queued"), "renders": th.get("renders")})
        if status == "running" and running_at is None:
            running_at = time.monotonic()
        if busy and busy_at is None:
            busy_at = time.monotonic()
        if status == "running" and row.get("provider_task_id") and (busy or (time.monotonic() - (running_at or time.monotonic())) >= 2.5):
            break
        if status in ("success", "failed"):
            break
        time.sleep(0.3)
    row = db_row(task_id) or {}
    h = health()
    pid = h.get("pid")
    res["pre_kill"] = {"at": iso(), "db": row, "health": h, "tela": tela_health(), "snapshots": snapshots[-8:],
                       "running_for_sec": round(time.monotonic() - running_at, 2) if running_at else None,
                       "tela_busy_for_sec": round(time.monotonic() - busy_at, 2) if busy_at else None}
    if isinstance(pid, int):
        p = subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True, text=True)
        res["taskkill"] = {"pid": pid, "returncode": p.returncode, "stdout": (p.stdout or "").strip(), "stderr": (p.stderr or "").strip()}
    else:
        res["taskkill"] = {"error": "pid unavailable"}
    res["proxy_down"] = _wait_proxy_down()
    res["down_at"] = iso()
    res["tela_after_kill"] = tela_health()
    res["db_after_kill"] = db_row(task_id)
    write_json(ROOT / f"result-{name}.json", res)
    print(f"killed proxy pid={pid} proxy_down={res['proxy_down']} tela_after={bool((res['tela_after_kill'] or {}).get('ok'))}", flush=True)


def observe_restart(label: str) -> None:
    seed = 20261810 if label == "managed" else 20261820
    kill_file = ROOT / f"result-{label}-kill-mid-video.json"
    kill = json.loads(kill_file.read_text(encoding="utf-8"))
    task_id = kill["task_id"]
    name = f"{label}-restart-recover"
    res = {"name": name, "task_id": task_id, "started_at": iso(),
           "gpu_before": gpu_mem(), "health_before": health(), "tela_before": tela_health()}
    poll = poll_task(task_id, VIDEO_QUERY, timeout=120, interval=0.25)
    row = poll.get("final_row") or {}
    res["poll"] = poll
    res["final_row"] = row
    res["gpu_after"] = gpu_mem()
    res["health_after"] = health()
    res["tela_after"] = tela_health()
    res["outputs"] = download_outputs(name, row.get("files") or [])
    write_json(ROOT / f"result-{name}.json", res)
    print(f"[{name}] final={row.get('status')} error={str(row.get('error'))[:160]}", flush=True)


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "main"
    if mode == "main":
        main()
    elif mode == "kill":
        kill_proxy(sys.argv[2])
    elif mode == "observe":
        observe_restart(sys.argv[2])
    else:
        raise SystemExit(f"unknown mode {mode}")
