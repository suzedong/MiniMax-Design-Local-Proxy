"""第八批抽样：图片下载故障（截断/空体/声明超限）、输出目录不可写、tela 渲染中崩溃与优雅关闭恢复。"""
from __future__ import annotations

import hashlib
import io
import json
import os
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
DB4 = ROOT / "data-h4" / "proxy_state.sqlite3"
OUT_DIR = ROOT / "generated_files"
FFPROBE = r"D:\Tela-H3-Studio-v0.4.11\bin\ffprobe.exe"
TZ = timezone(timedelta(hours=8))


def iso() -> str:
    return datetime.now(TZ).isoformat(timespec="seconds")


def write_json(path: Path, data) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def db_row(task_id: str, db: Path = DB):
    try:
        conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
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


def health() -> dict:
    try:
        r = httpx.get(f"{BASE}/__proxy/health", timeout=5)
        b = r.json()
        return {k: b.get(k) for k in ("status", "pid", "tasks", "active_tasks", "active_workers", "inflight_requests", "accepting_new", "draining", "process_start_token")}
    except Exception as exc:
        return {"error": f"{type(exc).__name__}: {exc}"}


def health_short() -> dict:
    h = health()
    h.pop("process_start_token", None)
    return h


def tela_health(base: str = TELA) -> dict:
    try:
        r = httpx.get(f"{base}/health", timeout=5)
        b = r.json()
        return {k: b.get(k) for k in ("ok", "ready", "version", "renders", "jobs_in_progress", "jobs_queued", "vram_free_mb", "residency")}
    except Exception as exc:
        return {"error": f"{type(exc).__name__}: {exc}"}


def tela_admin(action: str = "check") -> dict:
    h = health()
    token = h.get("process_start_token")
    if not token:
        return {"error": "token unavailable"}
    try:
        r = httpx.post(f"{BASE}/__proxy/tela/action", json={"action": action}, headers={"x-proxy-process-token": token}, timeout=15)
        return {"http_status": r.status_code, "body": r.json()}
    except Exception as exc:
        return {"error": f"{type(exc).__name__}: {exc}"}


def tela_pids() -> list[int]:
    try:
        r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq tela.exe", "/FO", "CSV", "/NH"], capture_output=True, text=True, timeout=10)
        pids = []
        for line in r.stdout.splitlines():
            line = line.strip()
            if not line.startswith('"'):
                continue
            parts = [p.strip('"') for p in line.split('","')]
            if len(parts) >= 2 and parts[1].isdigit():
                pids.append(int(parts[1]))
        return pids
    except Exception:
        return []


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
        self.image_content: str | None = None
        self.events: list[dict] = []
        self._t0 = time.monotonic()

    def configure(self, *, image_content: str | None = None):
        with self.lock:
            self.image_content = image_content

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
        if re.fullmatch(r"/v1/images/[^/]+/content", path):
            with self.lock:
                mode = self.image_content
            if mode == "truncate":
                self.record(method, path, "content_truncate", 200, "declared full length, body ~1/3")
                return {"kind": "truncate", "ctype": "image/png"}
            if mode == "oversize":
                self.record(method, path, "content_oversize_header", 200, "declared 600000000")
                return {"kind": "oversize", "ctype": "image/png"}
            if mode == "empty":
                self.record(method, path, "content_empty", 200, "content-length 0")
                return {"kind": "status", "code": 200, "body": b"", "ctype": "image/png"}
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
                self._send(fault["code"], fault["body"], fault.get("ctype", "application/octet-stream"))
                return
            if kind == "oversize":
                try:
                    self.send_response(200)
                    self.send_header("Content-Type", fault.get("ctype", "application/octet-stream"))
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
                ctype = fault.get("ctype") or resp.headers.get("content-type") or "application/octet-stream"
                try:
                    self.send_response(200)
                    self.send_header("Content-Type", ctype)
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
def poll_task(task_id: str, query_path: str | None, timeout: float = 900.0, interval: float = 0.3, db: Path = DB) -> dict:
    t0 = time.monotonic()
    transitions = []
    last = None
    final = None
    while time.monotonic() - t0 < timeout:
        row = db_row(task_id, db)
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
    if isinstance(result.get("poll"), dict) and result["poll"].get("final_row"):
        result["final_row"] = result["poll"]["final_row"]
    result["gpu_after"] = gpu_mem()
    result["health_after"] = health_short()
    result["tela_after"] = tela_health()
    if files is not None:
        result["outputs"] = download_outputs(name, files)
    write_json(ROOT / f"result-{name}.json", result)
    status = (result.get("final_row") or {}).get("status")
    print(f"[{name}] done status={status} elapsed={result.get('poll', {}).get('elapsed')}s", flush=True)
    return result


def run_async_task(name: str, path: str, payload: dict, query_path: str | None, timeout: float = 300.0, interval: float = 0.3, db: Path = DB) -> dict:
    write_json(ROOT / f"request-{name}.json", payload)
    res = {"name": name, "started_at": iso(), "endpoint": path,
           "gpu_before": gpu_mem(), "health_before": health_short(), "tela_before": tela_health()}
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
        res["health_after"] = health_short()
        res["tela_after"] = tela_health()
        write_json(ROOT / f"result-{name}.json", res)
        print(f"[{name}] rejected http={r.status_code} body={str(res['submit']['body'])[:200]}", flush=True)
        return res
    res["poll"] = poll_task(task_id, query_path, timeout, interval=interval, db=db)
    files = (res["poll"]["final_row"] or {}).get("files") or []
    return finish_result(name, res, files)


IMAGE_BODY = {
    "prompt": "一只橘猫坐在窗边木桌上，午后柔和阳光，干净背景，无文字无水印。",
    "size": "512x512",
    "n": 1,
}
IMAGE_ENDPOINT = "/api/v2/image/minimax/generate"
IMAGE_QUERY = "/api/v2/image/minimax/tasks/{task_id}"


def image_sample(name: str, relay: RelayState, mode: str, seed: int) -> dict:
    relay.configure(image_content=mode)
    ev0 = len(relay.snapshot())
    payload = {**IMAGE_BODY, "seed": seed}
    r = run_async_task(name, IMAGE_ENDPOINT, payload, IMAGE_QUERY, timeout=180)
    r["relay_fault"] = f"GET /v1/images/{{id}}/content 注入 {mode}"
    r["relay_events"] = relay.snapshot()[ev0:]
    r["download_tmp_leftovers"] = sorted(p.name for p in OUT_DIR.glob(".tela-download-*.tmp")) if OUT_DIR.is_dir() else []
    write_json(ROOT / f"result-{name}.json", r)
    return r


def acl_deny(path: Path, user: str) -> dict:
    p = subprocess.run(["icacls", str(path), "/deny", f"{user}:(OI)(CI)(W)"], capture_output=True, text=True, encoding="mbcs", errors="replace")
    return {"returncode": p.returncode, "stdout": (p.stdout or "").strip()[-400:], "stderr": (p.stderr or "").strip()[-400:]}


def acl_restore(path: Path, user: str) -> dict:
    p = subprocess.run(["icacls", str(path), "/remove:d", user], capture_output=True, text=True, encoding="mbcs", errors="replace")
    return {"returncode": p.returncode, "stdout": (p.stdout or "").strip()[-400:], "stderr": (p.stderr or "").strip()[-400:]}


def write_probe(path: Path) -> dict:
    probe = path / ".acl-write-probe.tmp"
    try:
        probe.write_bytes(b"ok")
        size = probe.stat().st_size
        probe.unlink()
        return {"writable": True, "bytes": size}
    except Exception as exc:
        return {"writable": False, "error": f"{type(exc).__name__}: {exc}"}


def main1() -> None:
    relay = RelayState()
    server = start_relay(relay)
    try:
        image_sample("image-download-truncated-failed", relay, "truncate", 20261901)
        image_sample("image-download-empty-failed", relay, "empty", 20261902)
        image_sample("image-download-oversize-failed", relay, "oversize", 20261903)

        # 输出目录不可写：授权拒绝当前用户写入，任务完成远端渲染后落盘失败
        relay.configure(image_content=None)
        user = os.environ.get("USERNAME", "")
        res = {"name": "disk-write-failed", "started_at": iso(),
               "gpu_before": gpu_mem(), "health_before": health_short(), "tela_before": tela_health(),
               "output_dir": str(OUT_DIR), "user": user}
        deny = acl_deny(OUT_DIR, user)
        res["acl_deny"] = deny
        res["probe_after_deny"] = write_probe(OUT_DIR)
        try:
            if res["probe_after_deny"].get("writable"):
                res["skip"] = "deny did not block write"
                write_json(ROOT / "result-disk-write-failed.json", res)
            else:
                payload = {**IMAGE_BODY, "seed": 20261904}
                r = run_async_task("disk-write-failed", IMAGE_ENDPOINT, payload, IMAGE_QUERY, timeout=180)
                r.update({"output_dir": str(OUT_DIR), "user": user, "acl_deny": deny,
                          "probe_after_deny": res["probe_after_deny"]})
                r["fault"] = "对输出目录 icacls /deny 当前用户 (OI)(CI)(W)，让渲染成功后的临时文件落盘失败"
                write_json(ROOT / "result-disk-write-failed.json", r)
        finally:
            restore = acl_restore(OUT_DIR, user)
            restore["probe_after_restore"] = write_probe(OUT_DIR)
            p = ROOT / "result-disk-write-failed.json"
            d = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"name": "disk-write-failed", "started_at": iso()}
            d["acl_restore"] = restore
            try:
                d["tmp_contents_after"] = sorted(x.name for x in OUT_DIR.iterdir()) if OUT_DIR.is_dir() else []
            except Exception as exc:
                d["tmp_contents_after_error"] = f"{type(exc).__name__}: {exc}"
            if d.get("submit"):
                d["health_after"] = health_short()
                d["tela_after"] = tela_health()
            write_json(p, d)
            print(f"[disk-write] restore={restore}", flush=True)

        write_json(ROOT / "relay-events.json", {
            "recorded_at": iso(), "target": TELA, "relay": RELAY,
            "rules": {
                "image-download-truncated-failed": "GET /v1/images/{id}/content 返回 200 并声明完整 Content-Length，仅发送约 1/3 后断开",
                "image-download-empty-failed": "GET /v1/images/{id}/content 返回 200 且 Content-Length 0",
                "image-download-oversize-failed": "GET /v1/images/{id}/content 返回 200、Content-Length: 600000000",
                "disk-write-failed": "无中继故障；改为对输出目录 icacls /deny 当前用户写权限",
                "others": "全部透传；JSON 中绝对 8765 地址改写为 8799 保持同源",
            },
            "events": relay.snapshot(),
        })
        print("batch-h main1 done", flush=True)
    finally:
        server.shutdown()
        server.server_close()


VIDEO_BODY = {
    "prompt": "一个青色六边形在浅色桌面上缓慢自转，柔和顶光，画面干净，无文字无水印。",
    "model": "minimax-h3",
    "width": 512,
    "height": 288,
    "duration": 3,
    "generate_audio": False,
}
VIDEO_QUERY = "/api/v1/video/minimax-v3/tasks/{task_id}"


def wait_running_and_busy(task_id: str, timeout: float = 90.0, db: Path = DB) -> dict:
    t0 = time.monotonic()
    snapshots = []
    running_at = None
    busy_at = None
    while time.monotonic() - t0 < timeout:
        row = db_row(task_id, db) or {}
        th = tela_health()
        status = row.get("status")
        busy = isinstance(th.get("jobs_in_progress"), int) and th.get("jobs_in_progress") > 0
        snapshots.append({"t": round(time.monotonic() - t0, 2), "status": status,
                          "jobs_in_progress": th.get("jobs_in_progress"), "jobs_queued": th.get("jobs_queued"),
                          "renders": th.get("renders")})
        if status == "running" and running_at is None:
            running_at = time.monotonic()
        if busy and busy_at is None:
            busy_at = time.monotonic()
        if status == "running" and row.get("provider_task_id") and (busy or (time.monotonic() - (running_at or time.monotonic())) >= 2.5):
            break
        if status in ("success", "failed"):
            break
        time.sleep(0.3)
    return {"running_at": running_at, "busy_at": busy_at, "t0": t0, "snapshots": snapshots}


def crash1() -> None:
    name = "tela-crash-mid-render"
    payload = {**VIDEO_BODY, "seed": 20261910,
               "prompt": "一个蓝色球体在米色平面上缓慢滚动，柔和顶光，画面干净，无文字无水印。"}
    write_json(ROOT / f"request-{name}.json", payload)
    res = {"name": name, "started_at": iso(),
           "gpu_before": gpu_mem(), "health_before": health_short(), "tela_before": tela_health(),
           "tela_pids_before": tela_pids()}
    t0 = time.monotonic()
    r = httpx.post(f"{BASE}/api/v1/video/minimax-v3/generate", json=payload, timeout=120)
    body = r.json()
    res["submit"] = {"http_status": r.status_code, "elapsed": round(time.monotonic() - t0, 2), "body": body}
    task_id = find_key(body, "task_id")
    res["task_id"] = task_id
    print("submitted", task_id, flush=True)

    wait = wait_running_and_busy(task_id)
    pre = {"at": iso(), "db": db_row(task_id), "tela": tela_health(), "tela_pids": tela_pids(),
           "tela_admin": tela_admin("check"), "running_for_sec": round(time.monotonic() - wait["running_at"], 2) if wait["running_at"] else None,
           "tela_busy_for_sec": round(time.monotonic() - wait["busy_at"], 2) if wait["busy_at"] else None,
           "snapshots": wait["snapshots"][-8:]}
    res["pre_kill"] = pre
    # 取托管 tela 的 pid（pre_kill 的 tela_admin 快照或 tasklist）
    pid = None
    try:
        pid = (pre["tela_admin"].get("body") or {}).get("tela", {}).get("pid")
    except Exception:
        pid = None
    if not isinstance(pid, int) and pre["tela_pids"]:
        pid = pre["tela_pids"][0]
    kill_t = time.monotonic()
    if isinstance(pid, int):
        p = subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True, text=True)
        res["taskkill"] = {"pid": pid, "returncode": p.returncode, "stdout": (p.stdout or "").strip(), "stderr": (p.stderr or "").strip()}
    else:
        res["taskkill"] = {"error": "pid unavailable"}

    # 观察任务：running → unknown，以及 tela 是否被自动拉起
    transitions = []
    last_status = None
    auto_restart_snapshots = []
    unknown_at = None
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        row = db_row(task_id) or {}
        st = row.get("status")
        if st != last_status:
            transitions.append({"t": round(time.monotonic() - kill_t, 2), "status": st,
                                "provider_task_id": row.get("provider_task_id"), "error": row.get("error")})
            last_status = st
        if st == "unknown" and unknown_at is None:
            unknown_at = time.monotonic()
            break
        if st in ("success", "failed"):
            break
        time.sleep(0.25)
    res["after_kill_transitions"] = transitions
    res["time_to_unknown_sec"] = round(unknown_at - kill_t, 2) if unknown_at else None
    res["db_at_unknown"] = db_row(task_id)
    res["tela_after_kill"] = tela_health()
    res["tela_pids_after_kill"] = tela_pids()
    res["tela_admin_after_kill"] = tela_admin("check")

    # 等待 8 秒确认常驻托管是否自行恢复 tela
    obs0 = time.monotonic()
    while time.monotonic() - obs0 < 8.0:
        auto_restart_snapshots.append({
            "t": round(time.monotonic() - kill_t, 2),
            "tela_pids": tela_pids(),
            "tela_health": tela_health(),
            "admin_state": ((tela_admin("check").get("body") or {}).get("tela") or {}).get("state"),
        })
        time.sleep(2.0)
    res["auto_restart_observation"] = auto_restart_snapshots
    res["auto_restarted"] = bool(tela_pids())
    res["db_before_trigger"] = db_row(task_id)
    write_json(ROOT / f"result-{name}.json", res)

    # 用新的图片请求触发托管 tela 重新启动
    trig_name = "trigger-start-after-crash"
    trig = run_async_task(trig_name, IMAGE_ENDPOINT, {**IMAGE_BODY, "seed": 20261911}, IMAGE_QUERY, timeout=240)
    res["trigger_after"] = {"task_id": trig.get("task_id"), "final_status": (trig.get("final_row") or {}).get("status"),
                            "error": (trig.get("final_row") or {}).get("error"), "elapsed": (trig.get("poll") or {}).get("elapsed")}
    res["tela_after_trigger"] = tela_health()
    res["tela_pids_after_trigger"] = tela_pids()
    res["tela_admin_after_trigger"] = tela_admin("check")

    # 原任务由恢复流程收尾
    poll = poll_task(task_id, VIDEO_QUERY, timeout=90, interval=0.25)
    row = poll.get("final_row") or {}
    res["recovery_poll"] = poll
    res["final_row"] = row
    res["gpu_after"] = gpu_mem()
    res["health_after"] = health_short()
    res["tela_after"] = tela_health()
    res["outputs"] = download_outputs(name, row.get("files") or [])
    write_json(ROOT / f"result-{name}.json", res)
    print(f"[{name}] final={row.get('status')} error={str(row.get('error'))[:160]}", flush=True)


def wait_proxy_down(timeout: float = 30.0) -> float | None:
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        try:
            httpx.get(f"{BASE}/__proxy/health", timeout=1)
        except Exception:
            return round(time.monotonic() - t0, 2)
        time.sleep(0.2)
    return None


def shutdown1(label: str) -> None:
    db = DB if label == "managed" else DB4
    name = f"{label}-graceful-shutdown-inflight"
    payload = {**VIDEO_BODY, "duration": 5, "seed": 20261920 if label == "managed" else 20261930,
               "prompt": "一个绿色圆环在浅色桌面上缓慢旋转，柔和顶光，画面干净，无文字无水印。"}
    write_json(ROOT / f"request-{name}.json", payload)
    res = {"name": name, "label": label, "started_at": iso(), "db": str(db),
           "gpu_before": gpu_mem(), "health_before": health_short(), "tela_before": tela_health(),
           "tela_pids_before": tela_pids()}
    t0 = time.monotonic()
    r = httpx.post(f"{BASE}/api/v1/video/minimax-v3/generate", json=payload, timeout=120)
    body = r.json()
    res["submit"] = {"http_status": r.status_code, "elapsed": round(time.monotonic() - t0, 2), "body": body}
    task_id = find_key(body, "task_id")
    res["task_id"] = task_id
    print("submitted", task_id, flush=True)

    wait = wait_running_and_busy(task_id, db=db)
    pre = {"at": iso(), "db": db_row(task_id, db), "tela": tela_health(), "tela_pids": tela_pids(),
           "tela_admin": tela_admin("check"), "running_for_sec": round(time.monotonic() - wait["running_at"], 2) if wait["running_at"] else None,
           "tela_busy_for_sec": round(time.monotonic() - wait["busy_at"], 2) if wait["busy_at"] else None,
           "snapshots": wait["snapshots"][-8:]}
    res["pre_shutdown"] = pre
    h = health()
    token = h.get("process_start_token")
    admin_before = pre["tela_admin"]
    pid = None
    try:
        pid = (admin_before.get("body") or {}).get("tela", {}).get("pid")
    except Exception:
        pass
    if not isinstance(pid, int) and pre["tela_pids"]:
        pid = pre["tela_pids"][0]
    res["tela_pid"] = pid
    t_shutdown = time.monotonic()
    try:
        sr = httpx.post(f"{BASE}/__proxy/shutdown", headers={"x-proxy-process-token": str(token) if token is not None else ""}, timeout=30)
        res["shutdown_request"] = {"at": iso(), "http_status": sr.status_code, "body": sr.text[:500],
                                   "response_elapsed": round(time.monotonic() - t_shutdown, 2)}
    except Exception as exc:
        res["shutdown_request"] = {"at": iso(), "error": f"{type(exc).__name__}: {exc}",
                                   "response_elapsed": round(time.monotonic() - t_shutdown, 2)}
    down_after = wait_proxy_down()
    res["proxy_down_after_shutdown_sec"] = round(time.monotonic() - t_shutdown, 2)
    res["proxy_down_detected"] = down_after
    time.sleep(1.0)
    res["db_after_shutdown"] = db_row(task_id, db)
    res["tela_after_shutdown"] = tela_health()
    res["tela_pids_after_shutdown"] = tela_pids()
    vid = (res["db_after_shutdown"] or {}).get("provider_task_id")
    if label == "external" and vid:
        try:
            jr = httpx.get(f"{TELA}/v1/videos/{vid}", timeout=10)
            res["tela_job_after_shutdown"] = {"http_status": jr.status_code, "body": jr.json()}
        except Exception as exc:
            res["tela_job_after_shutdown"] = {"error": f"{type(exc).__name__}: {exc}"}
    write_json(ROOT / f"result-{name}.json", res)
    print(f"[{name}] down={res['proxy_down_after_shutdown_sec']}s db_status={(res['db_after_shutdown'] or {}).get('status')} tela_ok={res['tela_after_shutdown'].get('ok')}", flush=True)


def observe(label: str) -> None:
    db = DB if label == "managed" else DB4
    shutdown = json.loads((ROOT / f"result-{label}-graceful-shutdown-inflight.json").read_text(encoding="utf-8"))
    task_id = shutdown["task_id"]
    name = f"{label}-restart-recover"
    res = {"name": name, "label": label, "task_id": task_id, "started_at": iso(),
           "gpu_before": gpu_mem(), "health_before": health_short(), "tela_before": tela_health(),
           "tela_pids_before": tela_pids()}
    poll = poll_task(task_id, VIDEO_QUERY, timeout=180, interval=0.25, db=db)
    row = poll.get("final_row") or {}
    res["poll"] = poll
    res["final_row"] = row
    res["gpu_after"] = gpu_mem()
    res["health_after"] = health_short()
    res["tela_after"] = tela_health()
    res["tela_admin_after"] = tela_admin("check")
    res["outputs"] = download_outputs(name, row.get("files") or [])
    write_json(ROOT / f"result-{name}.json", res)
    print(f"[{name}] final={row.get('status')} error={str(row.get('error'))[:160]}", flush=True)


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "main1"
    if mode == "main1":
        main1()
    elif mode == "crash1":
        crash1()
    elif mode == "shutdown1":
        shutdown1(sys.argv[2])
    elif mode == "observe":
        observe(sys.argv[2])
    else:
        raise SystemExit(f"unknown mode {mode}")
