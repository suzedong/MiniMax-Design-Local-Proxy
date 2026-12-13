from __future__ import annotations

import io
from dataclasses import dataclass
from typing import Any

from PIL import Image, ImageChops, ImageOps, ImageStat

MAX_IMAGE_PIXELS = 80_000_000
CONTENT_WHITE_THRESHOLD = 24
MIN_CONTENT_SIDE = 12
SCALE_RELATIVE_TOLERANCE = 0.05
MATCH_ERROR_THRESHOLD = 12.0
SEARCH_RADIUS = 2
MATCH_SIZE = (96, 96)
OUTPAINT_QWEN_PROMPT = (
    "Outpaint this photo {direction}: fill the white margins with a seamless continuation of "
    "the scene - matching surfaces, objects, perspective and lighting. "
    "No white areas, no borders, no text."
)


def _outpaint_direction(geometry: OutpaintGeometry, canvas: Image.Image) -> str:
    horizontal = geometry.x > 0 or geometry.x + geometry.width < canvas.width
    vertical = geometry.y > 0 or geometry.y + geometry.height < canvas.height
    if horizontal and vertical:
        return "horizontally and vertically"
    if horizontal:
        return "horizontally"
    if vertical:
        return "vertically"
    return "on all sides"


@dataclass(frozen=True)
class OutpaintGeometry:
    x: int
    y: int
    width: int
    height: int


def _load_rgb(data: bytes) -> Image.Image:
    with Image.open(io.BytesIO(data)) as source:
        if source.width * source.height > MAX_IMAGE_PIXELS:
            raise ValueError("图片像素超过 outpaint 处理上限")
        image = ImageOps.exif_transpose(source)
        if image.mode in {"RGBA", "LA"} or "transparency" in image.info:
            rgba = image.convert("RGBA")
            flattened = Image.new("RGB", rgba.size, "white")
            flattened.paste(rgba, mask=rgba.getchannel("A"))
            return flattened
        return image.convert("RGB")


def _content_bbox(image: Image.Image) -> tuple[int, int, int, int] | None:
    difference = ImageChops.difference(image, Image.new("RGB", image.size, "white"))
    red, green, blue = difference.split()
    strongest = ImageChops.lighter(ImageChops.lighter(red, green), blue)
    content = strongest.point(
        lambda value: 255 if value > CONTENT_WHITE_THRESHOLD else 0
    )
    return content.getbbox()


def _match_score(
    canvas: Image.Image,
    original_thumbnail: Image.Image,
    geometry: OutpaintGeometry,
    x: int,
    y: int,
) -> float:
    crop = canvas.crop((x, y, x + geometry.width, y + geometry.height))
    thumbnail = crop.resize(MATCH_SIZE, Image.Resampling.BILINEAR)
    difference = ImageChops.difference(thumbnail, original_thumbnail)
    return sum(ImageStat.Stat(difference).mean) / 3


def _refine_position(
    canvas: Image.Image,
    original: Image.Image,
    geometry: OutpaintGeometry,
) -> tuple[int, int] | None:
    original_thumbnail = original.resize(MATCH_SIZE, Image.Resampling.BILINEAR)
    base_x, base_y = geometry.x, geometry.y
    candidates: list[tuple[int, int]] = []
    for dx in range(-SEARCH_RADIUS, SEARCH_RADIUS + 1):
        for dy in range(-SEARCH_RADIUS, SEARCH_RADIUS + 1):
            x, y = base_x + dx, base_y + dy
            if (
                0 <= x
                and 0 <= y
                and x + geometry.width <= canvas.width
                and y + geometry.height <= canvas.height
            ):
                candidates.append((x, y))
    candidates.sort(
        key=lambda point: abs(point[0] - base_x) + abs(point[1] - base_y)
    )

    best_position: tuple[int, int] | None = None
    best_error = MATCH_ERROR_THRESHOLD
    for x, y in candidates:
        error = _match_score(canvas, original_thumbnail, geometry, x, y)
        if error < best_error:
            best_error = error
            best_position = (x, y)
        if error <= 5.0:
            return x, y
    return best_position


def recover_geometry(
    canvas: Image.Image, original: Image.Image
) -> OutpaintGeometry | None:
    """利用原图与白色画布的非白内容边界恢复平移和近似缩放。"""
    original_bbox = _content_bbox(original)
    canvas_bbox = _content_bbox(canvas)
    if original_bbox is None or canvas_bbox is None:
        return None

    original_content_width = original_bbox[2] - original_bbox[0]
    original_content_height = original_bbox[3] - original_bbox[1]
    canvas_content_width = canvas_bbox[2] - canvas_bbox[0]
    canvas_content_height = canvas_bbox[3] - canvas_bbox[1]
    if min(original_content_width, original_content_height) < MIN_CONTENT_SIDE:
        return None

    scale_x = canvas_content_width / original_content_width
    scale_y = canvas_content_height / original_content_height
    scale = (scale_x + scale_y) / 2
    if not 0.05 <= scale <= 8.0:
        return None
    if abs(scale_x - scale_y) > SCALE_RELATIVE_TOLERANCE * scale:
        return None

    geometry = OutpaintGeometry(
        x=round(canvas_bbox[0] - original_bbox[0] * scale),
        y=round(canvas_bbox[1] - original_bbox[1] * scale),
        width=round(original.width * scale),
        height=round(original.height * scale),
    )
    if geometry.width <= 0 or geometry.height <= 0:
        return None

    position = _refine_position(canvas, original, geometry)
    if position is None:
        return None
    return OutpaintGeometry(
        x=position[0], y=position[1], width=geometry.width, height=geometry.height
    )


def prepare_outpaint_payload(
    payload: dict[str, Any], canvas_bytes: bytes, original_bytes: bytes
) -> tuple[dict[str, Any], OutpaintGeometry] | None:
    canvas = _load_rgb(canvas_bytes)
    original = _load_rgb(original_bytes)
    geometry = recover_geometry(canvas, original)
    if geometry is None:
        return None

    if (
        geometry.x == 0
        and geometry.y == 0
        and geometry.width == canvas.width
        and geometry.height == canvas.height
    ):
        return None

    rendered = {
        **payload,
        "prompt": OUTPAINT_QWEN_PROMPT.format(
            direction=_outpaint_direction(geometry, canvas)
        ),
    }
    return rendered, geometry
