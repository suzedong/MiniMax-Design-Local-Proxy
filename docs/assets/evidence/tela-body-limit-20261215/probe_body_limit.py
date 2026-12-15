"""256 MiB 请求体边界实测脚本（tela 127.0.0.1:8765 与代理 127.0.0.1:8787）。

用法：python probe_body_limit.py
结果写到同目录 result.json。请求体使用小前缀 + 1 MiB 空格块流式发送，避免客户端持有 256 MiB 大对象。
不提交真实生成任务：tela 使用不存在的 model 触发校验失败，代理使用非 JSON 请求体触发 400。
"""

from __future__ import annotations

import json
import pathlib
import socket
import time
from datetime import datetime, timezone

import httpx

HERE = pathlib.Path(__file__).resolve().parent
LIMIT = 256 * 1024 * 1024
HOST = "127.0.0.1"
TELA_PORT = 8765
PROXY_PORT = 8787


def tela_health() -> dict:
    try:
        data = httpx.get(f"http://{HOST}:{TELA_PORT}/health", timeout=3).json()
        return {
            "ok": data.get("ok"),
            "version": data.get("version"),
            "renders": data.get("renders"),
            "jobs_in_progress": data.get("jobs_in_progress"),
            "jobs_queued": data.get("jobs_queued"),
            "degraded_reason": (data.get("residency") or {}).get("degraded_reason"),
            "host_resident_bytes": (data.get("residency") or {}).get("host_resident_bytes"),
        }
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc)}


def proxy_health() -> dict:
    try:
        data = httpx.get(f"http://{HOST}:{PROXY_PORT}/__proxy/health", timeout=3).json()
        return {
            "status": data.get("status"),
            "pid": data.get("pid"),
            "tasks": data.get("tasks"),
            "active_tasks": data.get("active_tasks"),
            "accepting_new": data.get("accepting_new"),
            "max_request_body_bytes": (data.get("limits") or {}).get(
                "max_request_body_bytes"
            ),
        }
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc)}


def read_response(sock: socket.socket, deadline_s: float) -> tuple[bytes, str | None]:
    sock.settimeout(deadline_s)
    data = bytearray()
    err = None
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
    except socket.timeout:
        err = "timeout"
    except OSError as exc:
        err = f"{type(exc).__name__}: {exc}"
    return bytes(data), err


def parse_http(raw: bytes) -> dict:
    head, _, body = raw.partition(b"\r\n\r\n")
    lines = head.split(b"\r\n") if head else []
    status = None
    if lines and lines[0].startswith(b"HTTP/"):
        parts = lines[0].split(b" ", 2)
        status = int(parts[1])
    return {
        "status": status,
        "body": body.decode("utf-8", "replace")[:500],
    }


def post_headers_only(port: int, path: str, content_length: int, wait_s: float) -> dict:
    sock = socket.create_connection((HOST, port), timeout=5)
    header = (
        f"POST {path} HTTP/1.1\r\n"
        f"Host: {HOST}:{port}\r\n"
        "Content-Type: application/json\r\n"
        f"Content-Length: {content_length}\r\n"
        "Connection: close\r\n\r\n"
    ).encode()
    started = time.perf_counter()
    sock.sendall(header)
    raw, err = read_response(sock, wait_s)
    elapsed = time.perf_counter() - started
    sock.close()
    parsed = parse_http(raw)
    return {
        "content_length": content_length,
        "waited_s": round(elapsed, 3),
        "got_response": bool(raw),
        "read_note": err,
        "status": parsed["status"],
        "body": parsed["body"],
    }


def post_full_body(port: int, path: str, size: int, prefix: bytes) -> dict:
    assert len(prefix) <= size
    sock = socket.create_connection((HOST, port), timeout=5)
    header = (
        f"POST {path} HTTP/1.1\r\n"
        f"Host: {HOST}:{port}\r\n"
        "Content-Type: application/json\r\n"
        f"Content-Length: {size}\r\n"
        "Connection: close\r\n\r\n"
    ).encode()
    started = time.perf_counter()
    sock.sendall(header)
    if prefix:
        sock.sendall(prefix)
    remaining = size - len(prefix)
    block = b" " * (1024 * 1024)
    try:
        while remaining > 0:
            part = block if remaining >= len(block) else block[:remaining]
            sock.sendall(part)
            remaining -= len(part)
    except OSError as exc:
        send_error = f"{type(exc).__name__}: {exc}"
    else:
        send_error = None
    sent_elapsed = time.perf_counter() - started
    raw, err = read_response(sock, 30.0)
    elapsed = time.perf_counter() - started
    sock.close()
    parsed = parse_http(raw)
    return {
        "content_length": size,
        "send_elapsed_s": round(sent_elapsed, 3),
        "total_elapsed_s": round(elapsed, 3),
        "send_error": send_error,
        "read_note": err,
        "status": parsed["status"],
        "body": parsed["body"],
    }


def post_chunked(port: int, path: str, total_mib: int) -> dict:
    sock = socket.create_connection((HOST, port), timeout=5)
    header = (
        f"POST {path} HTTP/1.1\r\n"
        f"Host: {HOST}:{port}\r\n"
        "Content-Type: application/json\r\n"
        "Transfer-Encoding: chunked\r\n"
        "Connection: close\r\n\r\n"
    ).encode()
    started = time.perf_counter()
    sock.sendall(header)
    block = b" " * (1024 * 1024)
    framed = f"{len(block):x}\r\n".encode() + block + b"\r\n"
    sent_mib = 0
    send_error = None
    for _ in range(total_mib):
        try:
            sock.sendall(framed)
            sent_mib += 1
        except OSError as exc:
            send_error = f"at {sent_mib} MiB: {type(exc).__name__}: {exc}"
            break
    sent_elapsed = time.perf_counter() - started
    raw, err = read_response(sock, 30.0)
    elapsed = time.perf_counter() - started
    sock.close()
    parsed = parse_http(raw)
    return {
        "chunks_sent_mib": sent_mib,
        "send_elapsed_s": round(sent_elapsed, 3),
        "total_elapsed_s": round(elapsed, 3),
        "send_error": send_error,
        "read_note": err,
        "status": parsed["status"],
        "body": parsed["body"],
    }


def main() -> None:
    result: dict = {
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "limit_bytes": LIMIT,
        "health_before": {"tela": tela_health(), "proxy": proxy_health()},
        "cases": {},
    }
    cases = result["cases"]

    tela_path = "/v1/videos"
    cases["tela_declared_plus1_headers_only"] = post_headers_only(
        TELA_PORT, tela_path, LIMIT + 1, 3.0
    )
    cases["tela_exact_headers_only"] = post_headers_only(
        TELA_PORT, tela_path, LIMIT, 3.0
    )

    tela_oversize = post_full_body(TELA_PORT, tela_path, LIMIT + 1, b"")
    cases["tela_declared_plus1_full_body"] = tela_oversize

    prefix = (
        b'{"model":"no-such-model","prompt":"x","size":"1536x864",'
        b'"frames":107,"seed":1,"audio":"none"}'
    )
    cases["tela_exact_valid_json"] = post_full_body(
        TELA_PORT, tela_path, LIMIT, prefix
    )
    cases["tela_chunked_257mib"] = post_chunked(TELA_PORT, tela_path, 257)

    proxy_path = "/api/v1/video/minimax-v3/generate"
    cases["proxy_declared_plus1_headers_only"] = post_headers_only(
        PROXY_PORT, proxy_path, LIMIT + 1, 5.0
    )
    cases["proxy_exact_256mib_body"] = post_full_body(
        PROXY_PORT, proxy_path, LIMIT, b""
    )
    cases["proxy_chunked_257mib"] = post_chunked(PROXY_PORT, proxy_path, 257)

    result["health_after"] = {"tela": tela_health(), "proxy": proxy_health()}
    out = HERE / "result.json"
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
