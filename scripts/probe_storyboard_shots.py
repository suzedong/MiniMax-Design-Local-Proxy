from __future__ import annotations

import argparse
import asyncio
import json
import secrets
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
SCRIPTS = ROOT / "scripts"
for path in (SRC, SCRIPTS):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import imageio_ffmpeg  # noqa: E402
import probe_h3_relight as relight  # noqa: E402

from comfy import ComfyUIClient, ComfyUIError  # noqa: E402
from workflows import WorkflowError, WorkflowManager  # noqa: E402

TOP_LEVEL_KEYS = {
    "reference_images",
    "prompt_prefix",
    "ratio",
    "resolution",
    "seed",
    "columns",
    "cell_width",
    "cell_height",
    "gap",
    "background",
    "fit",
    "shots",
}
SHOT_KEYS = {"id", "prompt", "seed"}
RATIOS = {"16:9", "9:16", "4:3", "3:4", "1:1"}
RESOLUTIONS = {"1K", "2K", "4K"}
BACKGROUNDS = {"white", "black"}
FIT_MODES = {"cover", "contain"}
MAX_SHOTS = 16
MAX_REFERENCES = 16
PROMPT_LIMIT = 5000


class ProbeError(RuntimeError):
    pass


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _integer(
    value: Any, name: str, minimum: int, maximum: int | None = None
) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} 必须是整数")
    if value < minimum or (maximum is not None and value > maximum):
        upper = f" 且不超过 {maximum}" if maximum is not None else ""
        raise ValueError(f"{name} 必须不小于 {minimum}{upper}")
    return value


def _reject_unknown(data: dict[str, Any], allowed: set[str], label: str) -> None:
    unknown = sorted(set(data) - allowed)
    if unknown:
        raise ValueError(f"{label} 包含未知字段：{', '.join(unknown)}")


def _references(value: Any, base_dir: Path) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > MAX_REFERENCES:
        raise ValueError(f"reference_images 必须是最多 {MAX_REFERENCES} 项的数组")
    result: list[str] = []
    for index, item in enumerate(value, start=1):
        if not isinstance(item, str) or not item.strip():
            raise ValueError(f"reference_images[{index}] 必须是非空字符串")
        source = item.strip()
        if source.startswith(("http://", "https://", "data:")):
            result.append(source)
            continue
        path = Path(source).expanduser()
        if not path.is_absolute():
            path = base_dir / path
        path = path.resolve()
        if not path.is_file():
            raise ValueError(
                f"reference_images[{index}] 既不是 HTTP(S)/data URL，"
                f"也不是存在的本地文件：{source}"
            )
        result.append(str(path))
    return result


def normalize_plan(data: Any, base_dir: Path) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise ValueError("镜头清单顶层必须是 JSON 对象")
    _reject_unknown(data, TOP_LEVEL_KEYS, "镜头清单")

    raw_shots = data.get("shots")
    if not isinstance(raw_shots, list) or not 1 <= len(raw_shots) <= MAX_SHOTS:
        raise ValueError(f"shots 必须是包含 1–{MAX_SHOTS} 个镜头的数组")

    ratio = data.get("ratio", "16:9")
    if not isinstance(ratio, str) or ratio not in RATIOS:
        raise ValueError(f"ratio 必须是以下值之一：{', '.join(sorted(RATIOS))}")
    resolution = data.get("resolution", "1K")
    if not isinstance(resolution, str) or resolution not in RESOLUTIONS:
        raise ValueError(
            f"resolution 必须是以下值之一：{', '.join(sorted(RESOLUTIONS))}"
        )

    prompt_prefix = data.get("prompt_prefix", "")
    if not isinstance(prompt_prefix, str):
        raise ValueError("prompt_prefix 必须是字符串")
    prompt_prefix = prompt_prefix.strip()

    raw_seed = data.get("seed")
    base_seed = (
        secrets.randbelow(2**31)
        if raw_seed is None
        else _integer(raw_seed, "seed", 0, 2**31 - 1)
    )
    columns = _integer(data.get("columns", 3), "columns", 1, 4)
    cell_width = _integer(data.get("cell_width", 960), "cell_width", 64, 4096)
    cell_height = _integer(data.get("cell_height", 540), "cell_height", 64, 4096)
    gap = _integer(data.get("gap", 8), "gap", 0, 64)
    background = data.get("background", "white")
    if not isinstance(background, str) or background not in BACKGROUNDS:
        raise ValueError("background 必须是 white 或 black")
    fit = data.get("fit", "cover")
    if not isinstance(fit, str) or fit not in FIT_MODES:
        raise ValueError("fit 必须是 cover 或 contain")

    shots: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for index, raw_shot in enumerate(raw_shots, start=1):
        if not isinstance(raw_shot, dict):
            raise ValueError(f"shots[{index}] 必须是对象")
        _reject_unknown(raw_shot, SHOT_KEYS, f"shots[{index}]")
        prompt = raw_shot.get("prompt")
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError(f"shots[{index}].prompt 必须是非空字符串")
        prompt = prompt.strip()
        separator_length = 2 if prompt_prefix else 0
        combined_length = len(prompt_prefix) + len(prompt) + separator_length
        if combined_length > PROMPT_LIMIT:
            raise ValueError(
                f"shots[{index}] 与 prompt_prefix 合计超过 {PROMPT_LIMIT} 字符"
            )
        shot_id = raw_shot.get("id", f"shot-{index:03d}")
        if not isinstance(shot_id, str) or not 1 <= len(shot_id.strip()) <= 80:
            raise ValueError(f"shots[{index}].id 必须是 1–80 字符的非空字符串")
        shot_id = shot_id.strip()
        if shot_id in seen_ids:
            raise ValueError(f"镜头 id 重复：{shot_id}")
        seen_ids.add(shot_id)
        seed = raw_shot.get("seed", (base_seed + index - 1) % 2**31)
        seed = _integer(seed, f"shots[{index}].seed", 0, 2**31 - 1)
        shots.append(
            {
                "index": index,
                "id": shot_id,
                "prompt": prompt,
                "seed": seed,
            }
        )

    return {
        "reference_images": _references(data.get("reference_images", []), base_dir),
        "prompt_prefix": prompt_prefix,
        "ratio": ratio,
        "resolution": resolution,
        "seed": base_seed,
        "columns": columns,
        "cell_width": cell_width,
        "cell_height": cell_height,
        "gap": gap,
        "background": background,
        "fit": fit,
        "shots": shots,
    }


def load_plan(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"无法解析镜头清单 {path}：{exc}") from exc
    return normalize_plan(data, path.resolve().parent)


def selected_plan(plan: dict[str, Any], limit: int | None) -> dict[str, Any]:
    if limit is None:
        return plan
    if limit < 1:
        raise ValueError("--limit 必须大于 0")
    selected = dict(plan)
    selected["shots"] = plan["shots"][:limit]
    return selected


def build_payload(
    plan: dict[str, Any], shot: dict[str, Any], references: list[str]
) -> dict[str, Any]:
    prompt = "\n\n".join(
        part for part in (plan["prompt_prefix"], shot["prompt"]) if part
    )
    payload: dict[str, Any] = {
        "prompt": prompt,
        "seed": shot["seed"],
        "ratio": plan["ratio"],
        "resolution": plan["resolution"],
    }
    if references:
        payload["reference_images"] = references
    return payload


def grid_layout(plan: dict[str, Any], count: int) -> dict[str, Any]:
    if count < 1:
        raise ValueError("拼版至少需要一个镜头")
    columns = plan["columns"]
    rows = (count + columns - 1) // columns
    width = columns * plan["cell_width"] + (columns - 1) * plan["gap"]
    height = rows * plan["cell_height"] + (rows - 1) * plan["gap"]
    return {
        "shot_count": count,
        "columns": columns,
        "rows": rows,
        "cell_width": plan["cell_width"],
        "cell_height": plan["cell_height"],
        "gap": plan["gap"],
        "background": plan["background"],
        "fit": plan["fit"],
        "width": width,
        "height": height,
    }


def ffmpeg_exe() -> str:
    return imageio_ffmpeg.get_ffmpeg_exe()


def run_ffmpeg(arguments: Sequence[str], timeout: float = 120) -> None:
    command = [ffmpeg_exe(), "-hide_banner", "-loglevel", "error", *arguments]
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ProbeError(f"FFmpeg 超过 {timeout:.0f} 秒未完成") from exc
    except OSError as exc:
        raise ProbeError(f"无法启动 FFmpeg：{exc}") from exc
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip()[-1800:]
        raise ProbeError(f"FFmpeg 退出码 {completed.returncode}：{detail}")


def normalize_cell(source: Path, target: Path, plan: dict[str, Any]) -> None:
    width = plan["cell_width"]
    height = plan["cell_height"]
    if plan["fit"] == "cover":
        filter_graph = (
            f"scale={width}:{height}:force_original_aspect_ratio=increase,"
            f"crop={width}:{height},setsar=1"
        )
    else:
        filter_graph = (
            f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:"
            f"color={plan['background']},setsar=1"
        )
    target.parent.mkdir(parents=True, exist_ok=True)
    run_ffmpeg(
        [
            "-y",
            "-i",
            str(source),
            "-vf",
            filter_graph,
            "-frames:v",
            "1",
            str(target),
        ]
    )
    if not target.is_file() or target.stat().st_size == 0:
        raise ProbeError(f"FFmpeg 未生成镜头单元格：{target}")


def compose_storyboard(
    cells: Sequence[Path], target: Path, plan: dict[str, Any]
) -> dict[str, Any]:
    layout = grid_layout(plan, len(cells))
    columns = layout["columns"]
    cell_width = layout["cell_width"]
    cell_height = layout["cell_height"]
    gap = layout["gap"]
    command = [
        "-y",
        "-f",
        "lavfi",
        "-i",
        (
            f"color=c={layout['background']}:s={layout['width']}x"
            f"{layout['height']}:r=1"
        ),
    ]
    for cell in cells:
        command.extend(["-i", str(cell)])

    filters: list[str] = []
    previous = "0:v"
    for index, _ in enumerate(cells):
        column = index % columns
        row = index // columns
        x = column * (cell_width + gap)
        y = row * (cell_height + gap)
        label = f"base{index + 1}"
        filters.append(
            f"[{previous}][{index + 1}:v]overlay=x={x}:y={y}[{label}]"
        )
        previous = label

    target.parent.mkdir(parents=True, exist_ok=True)
    command.extend(
        [
            "-filter_complex",
            ";".join(filters),
            "-map",
            f"[{previous}]",
            "-frames:v",
            "1",
            "-pix_fmt",
            "rgb24",
            str(target),
        ]
    )
    run_ffmpeg(command)
    if not target.is_file() or target.stat().st_size == 0:
        raise ProbeError(f"FFmpeg 未生成拼版图片：{target}")
    return layout


def relative_path(path: Path, run_dir: Path) -> str:
    return path.resolve().relative_to(run_dir.resolve()).as_posix()


def manifest_snapshot(
    plan: dict[str, Any], base_url: str | None
) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "created_at": now_iso(),
        "status": "running",
        "base_url": base_url,
        "ratio": plan["ratio"],
        "resolution": plan["resolution"],
        "base_seed": plan["seed"],
        "prompt_prefix": plan["prompt_prefix"],
        "reference_images": [
            relight.describe_asset(item) for item in plan["reference_images"]
        ],
        "layout": grid_layout(plan, len(plan["shots"])),
        "approximation": (
            "Explicit independent shot prompts through the production H3 image "
            "workflow, followed by deterministic local scaling/cropping and "
            "overlay. No automatic shot splitting, identity guarantee, Design "
            "Storyboard DAG mapping, or production task scheduling."
        ),
        "shots": [
            {
                **shot,
                "status": "pending",
                "prompt_id": None,
                "outputs": [],
                "cell": None,
            }
            for shot in plan["shots"]
        ],
    }


async def dry_run(
    manager: WorkflowManager, plan: dict[str, Any]
) -> None:
    async def placeholder_upload(_: Any) -> str:
        return "dry-run-reference.png"

    template = None
    for shot in plan["shots"]:
        payload = build_payload(plan, shot, plan["reference_images"])
        spec = manager.spec_for("image", "minimax", payload)
        template = spec["template"]
        workflow = await manager.render(spec, payload, placeholder_upload)
        print(
            f"SHOT {shot['index']}/{len(plan['shots'])} id={shot['id']} "
            f"seed={shot['seed']} nodes={len(workflow)}"
        )
    layout = grid_layout(plan, len(plan["shots"]))
    print(
        "DRY-RUN OK: "
        f"shots={len(plan['shots'])}, grid={layout['rows']}x{layout['columns']}, "
        f"canvas={layout['width']}x{layout['height']}, template={template}"
    )


async def run(args: argparse.Namespace, plan: dict[str, Any]) -> None:
    manager = WorkflowManager(args.config)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_dir = (
        args.output_dir.resolve()
        / f"{stamp}-seed{plan['seed']}-{uuid.uuid4().hex[:8]}"
    )
    run_dir.mkdir(parents=True, exist_ok=False)
    settings = relight.comfy_settings(manager, args.base_url)
    manifest = manifest_snapshot(plan, settings.get("base_url"))
    relight.write_json(run_dir / "manifest.json", manifest)
    print(f"RUN_DIR {run_dir}", flush=True)

    current: dict[str, Any] | None = None
    try:
        references = [relight.asset_source(item) for item in plan["reference_images"]]
        for shot, shot_state in zip(plan["shots"], manifest["shots"], strict=True):
            current = shot_state
            shot_dir = run_dir / "shots" / f"{shot['index']:03d}"
            shot_dir.mkdir(parents=True, exist_ok=True)
            print(
                f"SHOT {shot['index']}/{len(plan['shots'])} id={shot['id']} "
                f"seed={shot['seed']}",
                flush=True,
            )
            payload = build_payload(plan, shot, references)
            spec = manager.spec_for("image", "minimax", payload)
            manifest["production_template"] = spec["template"]
            shot_state["status"] = "submitting"
            relight.write_json(run_dir / "manifest.json", manifest)

            async with ComfyUIClient(settings) as client:
                workflow = await manager.render(spec, payload, client.upload_image)
                relight.write_json(shot_dir / "workflow.json", workflow)
                deadline = time.monotonic() + client.max_wait
                if shot["index"] == 1:
                    print(f"COMFY {client.base_url}", flush=True)
                prompt_id = await client.submit(
                    workflow,
                    client_id=f"h3-storyboard-shots-{uuid.uuid4().hex}",
                    deadline=deadline,
                )
                shot_state.update(status="running", prompt_id=prompt_id)
                relight.write_json(run_dir / "manifest.json", manifest)
                print(f"SUBMITTED {prompt_id}", flush=True)

                def observe(phase: str, outcome: str, elapsed: float) -> None:
                    print(
                        f"SHOT {shot['index']} {phase} {outcome} ({elapsed:.1f}s)",
                        flush=True,
                    )

                files = await client.wait_for_result(
                    prompt_id,
                    "image",
                    shot_dir,
                    deadline=deadline,
                    phase_observer=observe,
                )

            relight.finalize_outputs(files, shot_dir)
            if not files:
                raise ComfyUIError(f"镜头 {shot['id']} 未返回图片")
            shot_state["outputs"] = [
                {
                    "filename": file.filename,
                    "path": relative_path(file.path, run_dir),
                    "media_type": file.media_type,
                }
                for file in files
            ]
            source = files[0].path
            cell = run_dir / "cells" / f"{shot['index']:03d}.png"
            await asyncio.to_thread(normalize_cell, source, cell, plan)
            shot_state["cell"] = relative_path(cell, run_dir)
            shot_state["status"] = "succeeded"
            relight.write_json(run_dir / "manifest.json", manifest)
            print(f"CELL {cell}", flush=True)

        cells = [run_dir / item["cell"] for item in manifest["shots"]]
        storyboard = run_dir / "storyboard.png"
        layout = await asyncio.to_thread(compose_storyboard, cells, storyboard, plan)
        manifest["layout"] = layout
        manifest["storyboard"] = relative_path(storyboard, run_dir)
        manifest["status"] = "succeeded"
        manifest["finished_at"] = now_iso()
        relight.write_json(run_dir / "manifest.json", manifest)
        print(f"STORYBOARD {storyboard}", flush=True)
    except Exception as exc:
        if current is not None and current["status"] != "succeeded":
            current["status"] = "failed"
            current["error"] = f"{type(exc).__name__}: {exc}"
        manifest["status"] = "failed"
        manifest["finished_at"] = now_iso()
        manifest["error"] = f"{type(exc).__name__}: {exc}"
        relight.write_json(run_dir / "manifest.json", manifest)
        raise
    print(f"MANIFEST {run_dir / 'manifest.json'}", flush=True)


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "H3 逐镜生成并在本地拼版的最小原型；每个 shot 是一次独立图片任务。"
        )
    )
    parser.add_argument("plan", type=Path, help="显式镜头 JSON 清单")
    parser.add_argument(
        "--config", type=Path, default=ROOT / "config.yaml", help="代理配置文件"
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=ROOT / "generated_files" / "storyboard-shots-probe",
        help="运行产物根目录",
    )
    parser.add_argument("--base-url", help="覆盖 ComfyUI 地址，默认使用第一个实例")
    parser.add_argument(
        "--limit", type=int, help="只提交清单前 N 个镜头，便于先做单镜真实冒烟"
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="只校验清单并渲染工作流，不访问 ComfyUI"
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        plan = selected_plan(load_plan(args.plan), args.limit)
        if args.dry_run:
            asyncio.run(dry_run(WorkflowManager(args.config), plan))
        else:
            asyncio.run(run(args, plan))
    except (ValueError, OSError, WorkflowError, ComfyUIError, ProbeError) as exc:
        print(f"ERROR {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
