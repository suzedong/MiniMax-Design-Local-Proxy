"""在 host_ram_insufficient 降级状态下测量 tela 模型切换成本的一次性取样脚本。

用法：
  python measure_switch.py image <label>   # 经生产代理提交 1K/16:9 H3-Image T2I
  python measure_switch.py video <label>   # 经生产代理提交 768P/16:9/4s 标准 T2V

采样 tela /health、nvidia-smi 和代理任务状态，结果写到同目录 result-<label>.json。
"""

from __future__ import annotations

import json
import pathlib
import subprocess
import sys
import time

import httpx

PROXY = "http://127.0.0.1:8787"
TELA = "http://127.0.0.1:8765"
HERE = pathlib.Path(__file__).resolve().parent


def health() -> dict:
    try:
        return httpx.get(f"{TELA}/health", timeout=2).json()
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc)}


def gpu() -> dict:
    try:
        out = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=memory.used,utilization.gpu",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=5,
        ).stdout.strip()
        used, util = (part.strip() for part in out.split(","))
        return {"gpu_mem_mib": int(used), "gpu_util": int(util)}
    except Exception:  # noqa: BLE001
        return {}


def sample(t0: float) -> dict:
    h = health()
    res = h.get("residency") or {}
    row = {
        "t": round(time.perf_counter() - t0, 3),
        "vram_free": h.get("vram_free_mb"),
        "inprog": h.get("jobs_in_progress"),
        "queued": h.get("jobs_queued"),
        "renders": h.get("renders"),
        "heap_parks": res.get("heap_parks"),
        "spill_bytes": res.get("spill_bytes"),
        "aux_evictions": res.get("aux_evictions"),
        "host_resident_bytes": res.get("host_resident_bytes"),
        "degraded": res.get("degraded_reason"),
    }
    row.update(gpu())
    return row


def task_status(kind: str, task_id: str) -> str | None:
    if kind == "image":
        url = f"{PROXY}/api/v2/image/minimax/tasks/{task_id}"
    else:
        url = f"{PROXY}/api/v1/video/minimax-v3/tasks/{task_id}"
    try:
        data = httpx.get(url, timeout=5).json()
    except Exception:  # noqa: BLE001
        return None
    for candidate in (
        data.get("status"),
        (data.get("task") or {}).get("status") if isinstance(data.get("task"), dict) else None,
        (data.get("data") or {}).get("status") if isinstance(data.get("data"), dict) else None,
    ):
        if isinstance(candidate, str) and candidate:
            return candidate
    return None


def main() -> None:
    kind, label = sys.argv[1], sys.argv[2]
    if kind == "image":
        path = "/api/v2/image/minimax/generate"
        payload = {
            "prompt": "一只橘猫坐在窗边木桌上，午后柔和阳光透过白纱帘，旁边有一杯热茶和一盆绿植，画面干净，无文字无水印。",
            "ratio": "16:9",
            "resolution": "1K",
            "seed": 20261215,
        }
    else:
        path = "/api/v1/video/minimax-v3/generate"
        payload = {
            "prompt": "a calm blue sky with slow drifting clouds",
            "model": "minimax-h3",
            "duration": 4,
            "resolution": "768p",
            "ratio": "16:9",
            "generate_audio": True,
            "seed": 20261215,
        }

    samples: list[dict] = []
    t0 = time.perf_counter()
    for _ in range(3):
        samples.append(sample(t0))
        time.sleep(0.5)

    response = httpx.post(f"{PROXY}{path}", json=payload, timeout=30)
    t_post = round(time.perf_counter() - t0, 3)
    try:
        data = response.json()
    except Exception:  # noqa: BLE001
        data = {"raw": response.text[:400]}
    print("POST", response.status_code, json.dumps(data, ensure_ascii=False)[:300], flush=True)
    task_id = data.get("task_id") or (data.get("data") or {}).get("task_id")

    final_status = None
    polls = 0
    if isinstance(task_id, str) and task_id:
        while True:
            polls += 1
            status = task_status(kind, task_id)
            samples.append(sample(t0))
            if status in ("success", "failed", "cancelled", "canceled"):
                final_status = status
                break
            if polls > 2400:
                final_status = "poll-timeout"
                break
            time.sleep(0.5)

    result = {
        "kind": kind,
        "label": label,
        "payload": payload,
        "post_status_code": response.status_code,
        "post_elapsed_s": t_post,
        "task_id": task_id,
        "final_status": final_status,
        "total_elapsed_s": round(time.perf_counter() - t0, 3),
        "sample_count": len(samples),
        "samples": samples,
    }
    out = HERE / f"result-{label}.json"
    out.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("WROTE", out, "status", final_status, "total_s", result["total_elapsed_s"], flush=True)


if __name__ == "__main__":
    main()
