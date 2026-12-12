from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any, Sequence

import imageio_ffmpeg

DAG_ID = "508770976364388360"
OUTPUT_KEY = "storyboard_image"
GRID_ROWS = 2
GRID_COLS = 2
SHOT_COUNT = 4
CELL_MAX_SIDE = 960
CELL_GAP = 0
RATIO_DIMENSIONS = {
    "16:9": (16, 9),
    "9:16": (9, 16),
    "4:3": (4, 3),
    "3:4": (3, 4),
    "1:1": (1, 1),
}


class StoryboardRequestError(ValueError):
    pass


def _cell_size(ratio: str) -> tuple[int, int]:
    ratio_width, ratio_height = RATIO_DIMENSIONS[ratio]
    if ratio_width >= ratio_height:
        width = CELL_MAX_SIDE
        height = round(width * ratio_height / ratio_width)
    else:
        height = CELL_MAX_SIDE
        width = round(height * ratio_width / ratio_height)
    return max(2, width - width % 2), max(2, height - height % 2)


def image_request(payload: object) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise StoryboardRequestError("请求顶层必须是 JSON 对象。")
    inputs = payload.get("inputs")
    if not isinstance(inputs, dict):
        raise StoryboardRequestError("inputs 必须是对象。")

    prompt = inputs.get("user_prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        raise StoryboardRequestError("inputs.user_prompt 必须是非空字符串。")
    prompt = prompt.strip()
    if len(prompt) > 5000:
        raise StoryboardRequestError("user_prompt 不能超过 5000 个字符。")

    references: list[str] = []
    for index in range(1, 5):
        value = inputs.get(f"reference_image_{index}")
        if value is None or (isinstance(value, str) and not value.strip()):
            continue
        if not isinstance(value, str) or not value.strip():
            raise StoryboardRequestError(
                f"reference_image_{index} 必须是非空图片 URL。"
            )
        references.append(value.strip())
    if not references:
        raise StoryboardRequestError("至少需要一张 Storyboard 参考图。")

    raw_grid = inputs.get("grid_setting")
    if not isinstance(raw_grid, str):
        raise StoryboardRequestError("grid_setting 必须是 JSON 字符串。")
    try:
        grid = json.loads(raw_grid)
    except json.JSONDecodeError as exc:
        raise StoryboardRequestError("grid_setting 不是有效 JSON。") from exc
    if not isinstance(grid, dict):
        raise StoryboardRequestError("grid_setting 必须是 JSON 对象。")

    rows = grid.get("rows")
    cols = grid.get("cols")
    if type(rows) is not int or type(cols) is not int:
        raise StoryboardRequestError("grid_setting.rows 和 cols 必须是整数。")
    if rows != GRID_ROWS or cols != GRID_COLS:
        raise StoryboardRequestError("当前实验性 Storyboard 接管仅支持 2×2。")
    cell_ratio = grid.get("cell_ratio")
    if not isinstance(cell_ratio, str) or cell_ratio not in RATIO_DIMENSIONS:
        supported = "、".join(RATIO_DIMENSIONS)
        raise StoryboardRequestError(f"cell_ratio 仅支持 {supported}。")

    cell_width, cell_height = _cell_size(cell_ratio)
    return {
        "prompt": prompt,
        "reference_images": references,
        "ratio": cell_ratio,
        "resolution": "1K",
        "_storyboard": {
            "rows": rows,
            "cols": cols,
            "cell_width": cell_width,
            "cell_height": cell_height,
            "gap": CELL_GAP,
        },
    }


def run_ffmpeg(arguments: Sequence[str], timeout: float = 120) -> None:
    try:
        result = subprocess.run(
            list(arguments),
            capture_output=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError(f"FFmpeg 执行失败：{exc}") from exc
    if result.returncode != 0:
        detail = result.stderr.decode("utf-8", errors="replace")[-1200:].strip()
        raise RuntimeError(f"FFmpeg 拼版失败：{detail or '未知错误'}")


def normalize_cell(source: Path, target: Path, plan: dict[str, Any]) -> None:
    width = plan["cell_width"]
    height = plan["cell_height"]
    target.parent.mkdir(parents=True, exist_ok=True)
    run_ffmpeg([
        imageio_ffmpeg.get_ffmpeg_exe(),
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-i",
        str(source),
        "-vf",
        f"scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height}",
        "-frames:v",
        "1",
        str(target),
    ])


def compose_cells(cells: Sequence[Path], target: Path, plan: dict[str, Any]) -> None:
    rows = plan["rows"]
    cols = plan["cols"]
    width = plan["cell_width"]
    height = plan["cell_height"]
    gap = plan["gap"]
    canvas_width = cols * width + (cols - 1) * gap
    canvas_height = rows * height + (rows - 1) * gap
    command = [
        imageio_ffmpeg.get_ffmpeg_exe(),
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"color=c=white:s={canvas_width}x{canvas_height}:r=1",
    ]
    for cell in cells:
        command.extend(["-i", str(cell)])

    filters: list[str] = []
    previous = "0:v"
    for index, _cell in enumerate(cells):
        column = index % cols
        row = index // cols
        x = column * (width + gap)
        y = row * (height + gap)
        filters.append(f"[{index + 1}:v]setpts=PTS-STARTPTS[cell{index}]")
        output = f"joined{index}"
        filters.append(
            f"[{previous}][cell{index}]overlay=x={x}:y={y}[{output}]"
        )
        previous = output
    command.extend([
        "-filter_complex",
        ";".join(filters),
        "-map",
        f"[{previous}]",
        "-frames:v",
        "1",
        str(target),
    ])
    run_ffmpeg(command)


def build_grid(
    sources: Sequence[Path], target: Path, plan: dict[str, Any]
) -> dict[str, int]:
    if len(sources) != SHOT_COUNT:
        raise RuntimeError(f"Storyboard 需要 {SHOT_COUNT} 张镜头图，实际为 {len(sources)}。")
    target.parent.mkdir(parents=True, exist_ok=True)
    cells_dir = target.parent / "cells"
    cells: list[Path] = []
    for index, source in enumerate(sources, start=1):
        cell = cells_dir / f"{index:03d}.png"
        normalize_cell(source, cell, plan)
        cells.append(cell)
    compose_cells(cells, target, plan)

    rows = plan["rows"]
    cols = plan["cols"]
    width = plan["cell_width"]
    height = plan["cell_height"]
    gap = plan["gap"]
    return {
        "rows": rows,
        "cols": cols,
        "width": cols * width + (cols - 1) * gap,
        "height": rows * height + (rows - 1) * gap,
    }
