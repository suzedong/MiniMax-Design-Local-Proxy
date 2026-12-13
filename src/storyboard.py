from __future__ import annotations

import json
import math
import random
import re
from typing import Any

DAG_ID = "508770976364388360"
OUTPUT_KEY = "storyboard_image"
MIN_GRID_SIDE = 1
MAX_GRID_SIDE = 5
SEED_LIMIT = 2**31 - 1
# 整张图按最大边长选分辨率：≤2 用 1K，3 用 2K，4–5 用 4K；单格约 0.25–1 MP。
RESOLUTION_BY_SIDE = ("1K", "1K", "2K", "4K", "4K")
CONTINUITY_RULE = (
    "所有格子保持同一角色形象、服装、场景、光线与画风，格与格可直接衔接；"
    "各格构图要有变化，避免重复同一个画面；画面中不要文字、不要序号、不要水印。"
)
PROMPT_MAX_CHARS = 2000
CLAUSE_PATTERN = re.compile(r"[。！？；!?;\n]+")
RATIO_DIMENSIONS = {
    "16:9": (16, 9),
    "9:16": (9, 16),
    "4:3": (4, 3),
    "3:4": (3, 4),
    "1:1": (1, 1),
}


class StoryboardRequestError(ValueError):
    pass


def grid_resolution(rows: int, cols: int) -> str:
    side = max(rows, cols)
    if not MIN_GRID_SIDE <= side <= MAX_GRID_SIDE:
        raise StoryboardRequestError(
            f"当前实验性 Storyboard 接管仅支持 {MIN_GRID_SIDE}–{MAX_GRID_SIDE} 行列。"
        )
    return RESOLUTION_BY_SIDE[side - 1]


def grid_ratio(rows: int, cols: int, cell_ratio: str) -> str:
    """整图比例等于行列数乘单元格比例；与单元格同比例时自动约成原比例。"""
    ratio_width, ratio_height = RATIO_DIMENSIONS[cell_ratio]
    width = cols * ratio_width
    height = rows * ratio_height
    divisor = math.gcd(width, height)
    return f"{width // divisor}:{height // divisor}"


def panel_actions(prompt: str, count: int) -> list[str]:
    """把故事按句拆开依次分给各格，超出部分并入最后一格，不足的格子留空。"""
    clauses = [clause.strip() for clause in CLAUSE_PATTERN.split(prompt) if clause.strip()]
    if len(clauses) <= 1:
        return []
    if len(clauses) > count:
        return clauses[: count - 1] + ["，".join(clauses[count - 1:])]
    return clauses


def panel_directive(index: int, count: int) -> str:
    if count == 1:
        return "完整画面"
    if index == 0:
        return "远景建立镜头，交代环境与人物位置"
    if index == count - 1:
        return "收尾细节镜头，呼应第一格"
    return "中景镜头，同一角色执行主要动作" if index % 2 else "特写镜头，突出关键对象与情绪细节"


def layout_rule(rows: int, cols: int) -> str:
    """行列与分隔必须写得足够强硬，否则 H3 在大网格上会退回 2×2 排版。"""
    count = rows * cols
    return (
        f"一张 {rows}×{cols} 分镜排版图，精确 {rows} 行 {cols} 列，共 {count} 个等大画格，"
        "格与格之间是清晰细窄的白色分隔线，绝不合并画格；"
        "按从左到右、从上到下的顺序讲述同一个连续故事。"
    )


def single_prompt(prompt: str, rows: int, cols: int) -> str:
    """组装单张多格提示：排版与连续性在前、逐格内容在后，超长时先截断末尾格子。"""
    count = rows * cols
    lines = [layout_rule(rows, cols), CONTINUITY_RULE]
    actions = panel_actions(prompt, count)
    if actions:
        for index in range(count):
            directive = panel_directive(index, count)
            action = actions[index] if index < len(actions) else ""
            detail = f"{directive}，{action}" if action else directive
            lines.append(f"第 {index + 1} 格：{detail}。")
    else:
        lines.append(f"故事：{prompt}")
        for index in range(count):
            lines.append(f"第 {index + 1} 格：{panel_directive(index, count)}。")
    return "\n".join(lines)[:PROMPT_MAX_CHARS]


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
    if not (
        MIN_GRID_SIDE <= rows <= MAX_GRID_SIDE
        and MIN_GRID_SIDE <= cols <= MAX_GRID_SIDE
    ):
        raise StoryboardRequestError(
            f"当前实验性 Storyboard 接管仅支持 {MIN_GRID_SIDE}–{MAX_GRID_SIDE} 行列。"
        )
    if rows * cols < 2:
        raise StoryboardRequestError("Storyboard 至少需要两格。")
    cell_ratio = grid.get("cell_ratio")
    if not isinstance(cell_ratio, str) or cell_ratio not in RATIO_DIMENSIONS:
        supported = "、".join(RATIO_DIMENSIONS)
        raise StoryboardRequestError(f"cell_ratio 仅支持 {supported}。")

    return {
        "prompt": single_prompt(prompt, rows, cols),
        "reference_images": references,
        "ratio": grid_ratio(rows, cols, cell_ratio),
        "resolution": grid_resolution(rows, cols),
        "seed": random.randrange(1, SEED_LIMIT),
        "_storyboard": {"rows": rows, "cols": cols},
    }
