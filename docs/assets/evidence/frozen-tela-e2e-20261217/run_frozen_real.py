#!/usr/bin/env python3
"""Run real image generation and 4K through the frozen Windows proxy with tela."""

from __future__ import annotations

import hashlib
import io
import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import yaml
from PIL import Image

WORK_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_DIR = Path(__file__).resolve().parent
EXE = WORK_ROOT / "dist" / "MiniMaxDesignLocalProxy" / "MiniMaxDesignLocalProxy.exe"
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def http_json(method: str, url: str, payload=None, *, timeout=30, headers=None):
    data = None
    hdrs = dict(headers or {})
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        hdrs["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=hdrs)
    try:
        with OPENER.open(req, timeout=timeout) as resp:
            body = resp.read()
            return resp.status, json.loads(body.decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")
        return exc.code, {"_http_error_body": body[:2000]}


def rewrite_templates(obj, root: Path) -> None:
    if isinstance(obj, dict):
        for key, value in obj.items():
            if key == "template" and isinstance(value, str):
                target = (root / value).resolve()
                if not target.is_file():
                    raise RuntimeError(f"missing template {target}")
                obj[key] = str(target)
            else:
                rewrite_templates(value, root)
    elif isinstance(obj, list):
        for child in obj:
            rewrite_templates(child, root)


def healthy(base: str) -> dict | None:
    try:
        status, payload = http_json("GET", f"{base}/__proxy/health", timeout=2)
    except OSError:
        return None
    if status == 200 and payload.get("status") == "ok":
        return payload
    return None


def wait_health(base: str, proc: subprocess.Popen, timeout=60) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"frozen proxy exited early: {proc.returncode}")
        health = healthy(base)
        if health:
            return health
        time.sleep(0.25)
    raise RuntimeError("frozen proxy health timeout")


def task_poll(base: str, provider: str, task_id: str, timeout_s: float) -> tuple[list, dict]:
    started = time.monotonic()
    polls = []
    last = None
    while time.monotonic() - started < timeout_s:
        status, payload = http_json("GET", f"{base}/api/v2/image/{provider}/tasks/{task_id}", timeout=10)
        state = payload.get("status")
        polls.append({"t": round(time.monotonic() - started, 2), "http": status, "status": state})
        last = payload
        if state in {"success", "failed"}:
            return polls, payload
        time.sleep(2)
    raise RuntimeError(f"task {task_id} timeout after {timeout_s}s; last={last}")


def run_task(base: str, name: str, payload: dict, out_dir: Path, timeout_s: float,
             health_snapshots: list) -> dict:
    t0 = time.monotonic()
    status, submit = http_json("POST", f"{base}/api/v2/image/minimax/generate", payload, timeout=30)
    if status != 200 or "task_id" not in submit:
        raise RuntimeError(f"{name} submit failed: {status} {submit}")
    task_id = submit["task_id"]
    polls, final = task_poll(base, "minimax", task_id, timeout_s)
    elapsed = round(time.monotonic() - t0, 2)
    result = {
        "name": name,
        "request": payload,
        "submit_http": status,
        "submit_response": submit,
        "task_id": task_id,
        "polls": polls,
        "final": final,
        "elapsed_seconds": elapsed,
    }
    if final.get("status") == "success":
        url = final.get("image_urls", [""])[0]
        req = urllib.request.Request(url, headers={"Accept": "image/*"})
        with OPENER.open(req, timeout=180) as resp:
            raw = resp.read()
            ctype = resp.headers.get("Content-Type")
        path = out_dir / f"{name}.png"
        path.write_bytes(raw)
        with Image.open(io.BytesIO(raw)) as img:
            img.load()
            width, height = img.size
            fmt = img.format
            mode = img.mode
        result["downloaded"] = {
            "url": url,
            "content_type": ctype,
            "bytes": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(),
            "format": fmt,
            "mode": mode,
            "width": width,
            "height": height,
            "path": str(path),
        }
    health = healthy(base)
    if health:
        health_snapshots.append({"t": utc_now(), "task": name, "service": health.get("service")})
        result["health_service_after"] = health.get("service")
    return result


def main() -> int:
    if not EXE.is_file():
        print(f"missing exe: {EXE}", file=sys.stderr)
        return 2
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    work = SCRIPT_DIR / f"real-{stamp}"
    work.mkdir(parents=True, exist_ok=False)
    out_dir = work / "outputs"
    out_dir.mkdir()
    data_dir = work / "data"
    data_dir.mkdir()
    port = free_port()
    base = f"http://127.0.0.1:{port}"

    config = yaml.safe_load((WORK_ROOT / "config.yaml").read_text(encoding="utf-8"))
    rewrite_templates(config, WORK_ROOT)
    server = config.setdefault("server", {})
    server.update({"host": "127.0.0.1", "port": port, "public_base_url": base})
    config.setdefault("comfyui", {})["base_urls"] = ["http://127.0.0.1:9"]
    config.setdefault("cloud", {})["base_url"] = "http://127.0.0.1:9"
    config["cloud"]["vibe_base_url"] = "http://127.0.0.1:9"
    config.setdefault("storage", {})["output_dir"] = str(out_dir)
    config["storage"]["state_db"] = str(data_dir / "state.sqlite3")
    config.setdefault("tela", {})["enabled"] = True
    config["tela"]["root_dir"] = "auto"
    config["tela"]["mode"] = "on_demand"
    config_path = work / "config.yaml"
    config_path.write_text(yaml.safe_dump(config, allow_unicode=True, sort_keys=False), encoding="utf-8")

    env = os.environ.copy()
    env.update({
        "H3_PROXY_CONFIG": str(config_path),
        "H3_PROXY_USER_CONFIG": str(work / "config.user.yaml"),
        "H3_PROXY_DATA_DIR": str(data_dir),
        "PYTHONUTF8": "1",
        "PYTHONIOENCODING": "utf-8",
        "QT_QPA_PLATFORM": "offscreen",
        "QT_QUICK_BACKEND": "software",
    })
    env.pop("ELECTRON_RUN_AS_NODE", None)
    log_path = work / "proxy.log"
    log_file = log_path.open("wb")
    proc = subprocess.Popen(
        [str(EXE), "--proxy-child"], cwd=str(WORK_ROOT), env=env,
        stdin=subprocess.DEVNULL, stdout=log_file, stderr=subprocess.STDOUT,
    )
    health_snapshots = []
    report = {
        "exe": str(EXE),
        "exe_bytes": EXE.stat().st_size,
        "started_at": utc_now(),
        "base": base,
        "work_dir": str(work),
        "config_path": str(config_path),
        "comfyui_base_urls": ["http://127.0.0.1:9"],
        "cloud_base_url": "http://127.0.0.1:9",
        "version_expected": None,
        "tasks": [],
    }
    shutdown = {"requested": False}
    try:
        health = wait_health(base, proc, 90)
        report["health_initial"] = health
        report["version_expected"] = health.get("version")
        # Task 1: ordinary 2K T2I
        tasks = [
            ("t2i-2k", {
                "prompt": "一只戴眼镜的橘猫，坐在窗台上晒太阳，写实摄影",
                "model": "MiniMax-H3-Image",
                "image_paths": [],
                "resolution": "2k",
                "aspect_ratio": "1:1",
            }, 300),
            ("t2i-4k", {
                "prompt": "一只戴眼镜的橘猫，坐在窗台上晒太阳，写实摄影",
                "model": "MiniMax-H3-Image",
                "image_paths": [],
                "resolution": "4k",
                "aspect_ratio": "1:1",
            }, 480),
        ]
        for name, payload, timeout_s in tasks:
            report["tasks"].append(run_task(base, name, payload, out_dir, timeout_s, health_snapshots))
            (work / "result.json").write_text(
                json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        report["health_final"] = healthy(base)
        report["health_snapshots"] = health_snapshots
    finally:
        # Graceful shutdown using health token.
        health = healthy(base)
        if proc.poll() is None and health and health.get("process_start_token"):
            try:
                req = urllib.request.Request(
                    f"{base}/__proxy/shutdown", data=b"{}", method="POST",
                    headers={"Content-Type": "application/json",
                             "X-Proxy-Process-Token": str(health["process_start_token"])},
                )
                with OPENER.open(req, timeout=10) as resp:
                    report["shutdown"] = {"http": resp.status, "body": resp.read().decode()[:300]}
                    shutdown["requested"] = True
            except Exception as exc:  # noqa: BLE001
                report["shutdown"] = {"error": repr(exc)}
        try:
            rc = proc.wait(timeout=45)
        except subprocess.TimeoutExpired:
            proc.terminate()
            try:
                rc = proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                rc = proc.wait(timeout=5)
        report["process_returncode"] = rc
        log_file.flush()
        log_file.close()
        time.sleep(1)
        # Check tela endpoint after shutdown.
        try:
            with OPENER.open("http://127.0.0.1:8765/health", timeout=2) as resp:
                report["tela_after_shutdown"] = {"http": resp.status}
        except Exception as exc:  # noqa: BLE001
            report["tela_after_shutdown"] = {"error": type(exc).__name__, "detail": str(exc)[:150]}
        report["finished_at"] = utc_now()
        (work / "result.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    print(json.dumps({
        "work_dir": str(work),
        "result_json": str(work / "result.json"),
        "tasks": [
            {"name": t["name"], "task_id": t.get("task_id"), "elapsed": t.get("elapsed_seconds"),
             "final_status": t.get("final", {}).get("status"),
             "downloaded": t.get("downloaded"),
             "final_error": t.get("final", {}).get("base") or t.get("final", {}).get("base_resp")}
            for t in report.get("tasks", [])
        ],
        "shutdown": report.get("shutdown"),
        "exit": report.get("process_returncode"),
        "tela_after_shutdown": report.get("tela_after_shutdown"),
    }, ensure_ascii=False, indent=2))
    return 0 if all(t.get("final", {}).get("status") == "success" for t in report.get("tasks", [])) and report.get("tasks") else 1


if __name__ == "__main__":
    raise SystemExit(main())
