"""准备 5–16 图编辑抽样用的 16 张合成参考图（640x480 PNG）。

1–4 号沿用既有 1/2/3/4 图样本的输入（按字节复制），5–16 号新画；
每张图的文件名、主色与描述写入 inputs.json，供采样脚本与产物核验使用。
"""

from __future__ import annotations

import hashlib
import json
import math
import shutil
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
INPUTS = ROOT / "inputs"
REFERENCE_INPUTS = ROOT.parent / "tela-edit-counts-20261215" / "inputs"


def star_points(cx: float, cy: float, outer: float, inner: float) -> list[tuple[float, float]]:
    points: list[tuple[float, float]] = []
    for index in range(10):
        radius = outer if index % 2 == 0 else inner
        angle = -math.pi / 2 + index * math.pi / 5
        points.append((cx + radius * math.cos(angle), cy + radius * math.sin(angle)))
    return points


def polygon_points(cx: float, cy: float, radius: float, sides: int) -> list[tuple[float, float]]:
    return [
        (
            cx + radius * math.cos(-math.pi / 2 + index * 2 * math.pi / sides),
            cy + radius * math.sin(-math.pi / 2 + index * 2 * math.pi / sides),
        )
        for index in range(sides)
    ]


def new_items() -> list[tuple[str, str, str, tuple[int, int, int], str]]:
    """返回 (file, description, shape, rgb, layout)；layout 仅作生成记录，不参与断言。"""
    return [
        ("input-5-orange-triangle.png", "橙色三角形", "triangle", (245, 140, 20), "triangle"),
        ("input-6-cyan-square.png", "青色正方形", "square", (20, 190, 210), "square"),
        ("input-7-magenta-triangle.png", "洋红色三角形", "triangle", (230, 60, 170), "triangle"),
        ("input-8-lime-diamond.png", "亮绿色菱形", "diamond", (130, 220, 50), "diamond"),
        ("input-9-brown-star.png", "棕色五角星", "star", (140, 85, 45), "star"),
        ("input-10-pink-pentagon.png", "浅粉色五边形", "pentagon", (250, 170, 190), "pentagon"),
        ("input-11-darkgreen-rect.png", "深绿色长方形", "rect", (20, 110, 60), "rect"),
        ("input-12-skyblue-hexagon.png", "天蓝色六边形", "hexagon", (90, 170, 240), "hexagon"),
        ("input-13-gray-square.png", "灰色正方形", "square", (110, 115, 125), "square"),
        ("input-14-gold-star.png", "金色五角星", "star", (230, 180, 30), "star"),
        ("input-15-violet-pentagon.png", "紫罗兰色五边形", "pentagon", (150, 80, 220), "pentagon"),
        ("input-16-indigo-square.png", "靛蓝色正方形", "square", (50, 60, 160), "square"),
    ]


def draw_shape(draw: ImageDraw.ImageDraw, shape: str, color: tuple[int, int, int]) -> None:
    cx, cy = 320, 240
    if shape == "triangle":
        draw.polygon([(cx, 90), (cx - 165, 385), (cx + 165, 385)], fill=color)
    elif shape == "square":
        draw.rectangle((cx - 150, cy - 150, cx + 150, cy + 150), fill=color)
    elif shape == "diamond":
        draw.polygon([(cx, 95), (cx + 175, cy), (cx, 385), (cx - 175, cy)], fill=color)
    elif shape == "star":
        draw.polygon(star_points(cx, cy, 175, 75), fill=color)
    elif shape == "pentagon":
        draw.polygon(polygon_points(cx, cy, 170, 5), fill=color)
    elif shape == "rect":
        draw.rectangle((cx - 200, cy - 115, cx + 200, cy + 115), fill=color)
    elif shape == "hexagon":
        draw.polygon(polygon_points(cx, cy, 170, 6), fill=color)
    else:  # pragma: no cover - 仅生成脚本自用
        raise ValueError(shape)


EXISTING = [
    ("input-1-red-circle.png", "红色实心圆", "circle", (220, 20, 20), "白底；既有 1 图样本"),
    ("input-2-blue-triangle.png", "深蓝色背景上的黄色三角形", "triangle", (240, 200, 20), "既有 2 图样本背景图"),
    ("input-3-green-square.png", "浅绿色背景上的紫色正方形", "square", (120, 30, 180), "既有 3 图样本"),
    ("input-4-purple-hexagon.png", "深紫色六边形", "hexagon", (58, 42, 120), "白底；既有 4 图样本"),
]


def build() -> list[dict[str, object]]:
    INPUTS.mkdir(parents=True, exist_ok=True)
    meta: list[dict[str, object]] = []

    for name, description, shape, rgb, note in EXISTING:
        source = REFERENCE_INPUTS / name
        target = INPUTS / name
        shutil.copyfile(source, target)
        data = target.read_bytes()
        with Image.open(target) as image:
            width, height = image.size
        meta.append(
            {
                "index": len(meta) + 1,
                "file": f"inputs/{name}",
                "description": description,
                "shape": shape,
                "color_rgb": list(rgb),
                "note": note,
                "width": width,
                "height": height,
                "bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
            }
        )

    for name, description, shape, rgb, layout in new_items():
        image = Image.new("RGB", (640, 480), (255, 255, 255))
        draw = ImageDraw.Draw(image)
        draw_shape(draw, layout, rgb)
        target = INPUTS / name
        image.save(target, format="PNG", optimize=False)
        data = target.read_bytes()
        meta.append(
            {
                "index": len(meta) + 1,
                "file": f"inputs/{name}",
                "description": description,
                "shape": shape,
                "color_rgb": list(rgb),
                "note": "白底；本脚本生成",
                "width": image.width,
                "height": image.height,
                "bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
            }
        )

    (ROOT / "inputs.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return meta


if __name__ == "__main__":
    print(json.dumps(build(), ensure_ascii=False, indent=2))
