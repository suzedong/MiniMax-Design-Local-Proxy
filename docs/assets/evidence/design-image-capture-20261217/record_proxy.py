"""Design 图片协议抓包记录代理（本地 8899）。

- 所有请求先落 capture.jsonl；目标生成/提交请求绝不转发到官方云端，落 raw/ 并返回本地模拟响应。
- 其余请求按路径透传到官方上游（/vibe* -> hailuoai.com，其余 -> design.minimax.cn）。
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import httpx

ROOT = Path(__file__).resolve().parent
RAW = ROOT / "raw"
RAW.mkdir(exist_ok=True)
CAPTURE = ROOT / "capture.jsonl"
LOG_LOCK = threading.Lock()
CLIENT = httpx.Client(timeout=httpx.Timeout(120.0, connect=15.0), follow_redirects=False, trust_env=False)

MOCK_PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082"
)
MOCK_URL = "http://127.0.0.1:8899/__capture/mock.png"

# 需要拦截、只记录不外发的生成/提交入口
TARGET_PATTERNS = [
    re.compile(r"^/api/v1/image/nano_banana/generate$"),
    re.compile(r"^/api/v1/image/seedream/layer-decompose$"),
    re.compile(r"^/api/v2/image/[a-z0-9_-]+/generate$"),
    re.compile(r"^/vibe/dag/[^/]+/run$"),
    re.compile(r"^/api/v[0-9]+/image/.+"),
    re.compile(r"^/api/v[0-9]+/video/.+"),
    re.compile(r"^/api/v[0-9]+/audio/.+"),
    re.compile(r"^/vibe/.*"),
]
# 目标生成后客户端轮询的路径也由本地模拟响应
POLL_PATTERNS = [
    re.compile(r"^/api/v2/image/[^/]+/tasks/[^/]+$"),
    re.compile(r"^/api/v2/audio/.+/tasks/[^/]+$"),
    re.compile(r"^/vibe/dag/run/[^/]+$"),
    re.compile(r"^/api/v1/image/.+/tasks/[^/]+$"),
]


def redact_headers(headers) -> dict:
    out = {}
    for k, v in headers.items():
        kl = k.lower()
        if kl in ("authorization", "cookie", "set-cookie", "x-api-key", "x-auth-token", "proxy-authorization"):
            out[kl] = f"<redacted len={len(v)}>"
        else:
            out[kl] = v
    return out


def log_event(ev: dict) -> None:
    ev["ts"] = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime()) + f".{int(time.time() % 1 * 1000):03d}"
    line = json.dumps(ev, ensure_ascii=False)
    with LOG_LOCK:
        with CAPTURE.open("a", encoding="utf-8") as f:
            f.write(line + "\n")


def mock_response(method: str, path: str, body: bytes) -> tuple[int, dict, bytes]:
    if path.startswith("/__capture/mock.png"):
        return 200, {"Content-Type": "image/png"}, MOCK_PNG
    if path.startswith("/__capture/"):
        return 404, {"Content-Type": "application/json"}, b'{"error":"not found"}'
    # 轮询：直接返回失败，避免客户端等待或继续
    if any(p.match(path) for p in POLL_PATTERNS) and method == "GET":
        msg = "协议抓包模拟：未向云端提交生成"
        if path.startswith("/vibe/dag/run/"):
            obj = {"base_resp": {"status_code": 0, "status_msg": ""}, "data": {"run_id": path.rsplit("/", 1)[-1], "status": "failed", "error_message": msg, "asset_outputs": []}}
        else:
            obj = {"status": "failed", "base_resp": {"status_code": 500, "status_msg": msg}, "base": {"message": msg, "user_message": msg}}
        return 200, {"Content-Type": "application/json"}, json.dumps(obj, ensure_ascii=False).encode()
    if path.startswith("/vibe/dag/") and path.endswith("/run"):
        obj = {"base_resp": {"status_code": 0, "status_msg": ""}, "data": {"run_id": "capture-run-%d" % int(time.time() * 1000)}}
        return 200, {"Content-Type": "application/json"}, json.dumps(obj, ensure_ascii=False).encode()
    if path.startswith("/api/v1/image/nano_banana/generate"):
        msg = "协议抓包模拟：未向云端提交生成"
        obj = {"status": "failed", "base_resp": {"status_code": 500, "status_msg": msg}, "base": {"message": msg, "user_message": msg}}
        return 200, {"Content-Type": "application/json"}, json.dumps(obj, ensure_ascii=False).encode()
    if path.startswith("/api/v2/image/") and path.endswith("/generate"):
        msg = "协议抓包模拟：未向云端提交生成"
        obj = {"task_id": "capture-task-%d" % int(time.time() * 1000), "status": "pending", "base_resp": {"status_code": 0, "status_msg": ""}}
        return 200, {"Content-Type": "application/json"}, json.dumps(obj, ensure_ascii=False).encode()
    msg = "协议抓包模拟：未向云端提交生成"
    obj = {"status": "failed", "base_resp": {"status_code": 500, "status_msg": msg}, "base": {"message": msg, "user_message": msg}}
    return 200, {"Content-Type": "application/json"}, json.dumps(obj, ensure_ascii=False).encode()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "DesignCaptureProxy/1.0"

    def log_message(self, fmt, *args):
        return

    def _handle(self):
        t0 = time.time()
        parsed = urlsplit(self.path)
        path = parsed.path
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b""
        is_target = any(p.match(path) for p in TARGET_PATTERNS) or path.startswith("/__capture/")
        is_poll = any(p.match(path) for p in POLL_PATTERNS)
        ev = {
            "method": self.command,
            "path": path,
            "query_keys": sorted(set(k.split("=")[0] for k in parsed.query.split("&") if k)),
            "req_bytes": len(body),
            "req_sha256": hashlib.sha256(body).hexdigest() if body else None,
            "content_type": self.headers.get("Content-Type"),
            "client_task_id": self.headers.get("X-Client-Task-Id"),
            "headers": redact_headers(self.headers),
            "intercepted": bool(is_target or is_poll),
        }
        if is_target or is_poll or path.startswith("/__capture/"):
            if is_target and self.command == "POST" and body:
                raw_name = f"{int(time.time()*1000)}-{re.sub(r'[^A-Za-z0-9_.-]+','_',path.strip('/'))[:80]}.body"
                (RAW / raw_name).write_bytes(body)
                ev["raw_file"] = raw_name
                try:
                    j = json.loads(body)
                    if isinstance(j, dict):
                        ev["json_keys"] = sorted(j.keys())
                except Exception:
                    pass
            status, headers, payload = mock_response(self.command, path, body)
            ev.update({"status": status, "action": "mock", "resp_bytes": len(payload)})
            log_event(ev)
            self._send(status, headers, payload)
            return
        upstream = "https://hailuoai.com" if (path == "/vibe" or path.startswith("/vibe/")) else "https://design.minimax.cn"
        url = upstream + self.path
        fwd_headers = {}
        for k, v in self.headers.items():
            if k.lower() in ("host", "content-length", "connection", "proxy-connection", "transfer-encoding", "accept-encoding"):
                continue
            fwd_headers[k] = v
        fwd_headers["Accept-Encoding"] = "identity"
        try:
            req = CLIENT.build_request(self.command, url, headers=fwd_headers, content=body if body else None)
            resp = CLIENT.send(req, stream=True)
            ev["status"] = resp.status_code
            ev["action"] = "forward"
            ev["upstream"] = upstream
            ev["resp_bytes"] = resp.headers.get("content-length")
            log_event(ev)
            # 透传响应
            self.send_response(resp.status_code)
            for k, v in resp.headers.items():
                if k.lower() in ("transfer-encoding", "connection", "content-encoding", "content-length"):
                    continue
                self.send_header(k, v)
            data = resp.read()
            resp.close()
            ev["resp_bytes_actual"] = len(data)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(data)
        except Exception as exc:
            ev["action"] = "forward_error"
            ev["error"] = f"{type(exc).__name__}: {exc}"
            log_event(ev)
            try:
                self._send(502, {"Content-Type": "application/json"}, json.dumps({"error": "capture proxy upstream error", "detail": str(exc)}, ensure_ascii=False).encode())
            except Exception:
                pass

    def _send(self, status, headers, payload):
        self.send_response(status)
        for k, v in headers.items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(payload)

    do_GET = _handle
    do_POST = _handle
    do_PUT = _handle
    do_PATCH = _handle
    do_DELETE = _handle
    do_OPTIONS = _handle
    do_HEAD = _handle


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8899
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
