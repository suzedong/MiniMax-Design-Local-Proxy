from __future__ import annotations

import base64
import re
import struct
import zlib
from typing import Any

BBox = tuple[int, int, int, int]

ERASE_PROMPT_PREFIX = "请编辑图1，仅擦除"
MASK_SIZE = 1000
MAX_ERASE_BOXES = 100
BBOX_TAG_RE = re.compile(r"<bbox>\s*(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s*</bbox>")


def parse_bboxes(
    prompt: object, *, erase_only: bool = False, max_boxes: int | None = None
) -> list[BBox] | None:
    if not isinstance(prompt, str):
        return None
    if erase_only and not prompt.startswith(ERASE_PROMPT_PREFIX):
        return None
    matches = list(BBOX_TAG_RE.finditer(prompt))
    if not matches or prompt.count("<bbox>") != len(matches):
        return None
    if max_boxes is not None and not 1 <= len(matches) <= max_boxes:
        return None
    boxes: list[BBox] = []
    for match in matches:
        x1, y1, x2, y2 = (int(value) for value in match.groups())
        if not (0 <= x1 < x2 <= MASK_SIZE and 0 <= y1 < y2 <= MASK_SIZE):
            return None
        boxes.append((x1, y1, x2, y2))
    return boxes


def _png_chunk(chunk_type: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(chunk_type + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + chunk_type + data + struct.pack(">I", crc)


def grayscale_mask_data_url(width: int, height: int, pixels: bytes | bytearray) -> str:
    """生成 8 位灰度 PNG，像素按行连续排列，白色表示待编辑区域。"""
    if width <= 0 or height <= 0 or len(pixels) != width * height:
        raise ValueError("灰度 mask 尺寸或像素长度无效")
    stride = width + 1
    scanlines = bytearray(stride * height)
    for y in range(height):
        source_start = y * width
        target_start = y * stride + 1
        scanlines[target_start : target_start + width] = pixels[
            source_start : source_start + width
        ]

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    png = b"".join(
        (
            b"\x89PNG\r\n\x1a\n",
            _png_chunk(b"IHDR", ihdr),
            _png_chunk(b"IDAT", zlib.compress(bytes(scanlines), level=6)),
            _png_chunk(b"IEND", b""),
        )
    )
    return "data:image/png;base64," + base64.b64encode(png).decode("ascii")


def erase_mask_data_url(boxes: list[BBox]) -> str:
    """生成坐标范围为 0..1000 的多框并集 mask。"""
    pixels = bytearray(MASK_SIZE * MASK_SIZE)
    for x1, y1, x2, y2 in boxes:
        width = x2 - x1
        rectangle = b"\xff" * width
        for y in range(y1, y2):
            start = y * MASK_SIZE + x1
            pixels[start : start + width] = rectangle
    return grayscale_mask_data_url(MASK_SIZE, MASK_SIZE, pixels)


def _inpaint_render_payload(
    payload: dict[str, Any], boxes: list[BBox]
) -> dict[str, Any]:
    prompt = BBOX_TAG_RE.sub("", payload["prompt"])
    return {
        **payload,
        "prompt": re.sub(r"\s+", " ", prompt).strip(),
        "erase_mask": erase_mask_data_url(boxes),
    }


def erase_render_payload(payload: dict[str, Any]) -> dict[str, Any]:
    boxes = parse_bboxes(
        payload.get("prompt"), erase_only=True, max_boxes=MAX_ERASE_BOXES
    )
    if boxes is None:
        raise ValueError("无效的擦除提示词或 bbox 坐标")
    return _inpaint_render_payload(payload, boxes)


def redraw_render_payload(payload: dict[str, Any]) -> dict[str, Any]:
    prompt = payload.get("prompt")
    if not isinstance(prompt, str) or prompt.startswith(ERASE_PROMPT_PREFIX):
        raise ValueError("无效的重绘提示词")
    boxes = parse_bboxes(prompt)
    if boxes is None:
        raise ValueError("无效的重绘 bbox 或坐标")
    return _inpaint_render_payload(payload, boxes)
