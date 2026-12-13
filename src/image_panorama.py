from __future__ import annotations

import base64
import io
import math
import re
from typing import Any

from PIL import Image, ImageOps

MAX_IMAGE_PIXELS = 80_000_000
# 输出画布固定为 2:1 ERP；模型原生尺寸低于请求尺寸，随后由 SeedVR2 放大到请求宽高。
CANVAS_WIDTH = 2048
CANVAS_HEIGHT = 1024
# 参考图默认占画布一半宽度并居中，其余区域涂成纯绿供 outpaint 补全。
PLACEMENT_WIDTH_RATIO = 0.5
CANVAS_FILL = (0, 255, 0)
PANORAMA_FILL_PROMPT = (
    "Fill the green areas to complete a seamless 360-degree equirectangular "
    "panorama. Match the reference content, perspective, horizon and lighting, "
    "keep the left and right edges continuous, and cover the zenith and nadir "
    "without green areas, borders or text."
)
PANORAMA_PROMPT_MARKERS = ("equirectangular", "360-degree panorama", "360 degree panorama")
# 输出后处理：在环绕接缝两侧做镜像交叉混合，带宽按宽度比例取并有上下限。
SEAM_BLEND_RATIO = 0.04
SEAM_BLEND_MIN_BAND = 8
SEAM_BLEND_MAX_BAND = 160
_SIZE_PATTERN = re.compile(r"\s*(\d+)\s*[xX*]\s*(\d+)\s*")
_TARGET_RATIO = 2.0
_RATIO_TOLERANCE = 0.02


def is_panorama_prompt(prompt: object) -> bool:
    if not isinstance(prompt, str):
        return False
    lowered = prompt.lower()
    return any(marker in lowered for marker in PANORAMA_PROMPT_MARKERS)


def panorama_target_size(size: object) -> tuple[int, int] | None:
    """解析 2:1 视口尺寸；非 2:1 或不可解析时返回 None。"""
    if not isinstance(size, str):
        return None
    match = _SIZE_PATTERN.fullmatch(size)
    if not match:
        return None
    width, height = int(match.group(1)), int(match.group(2))
    if width <= 0 or height <= 0:
        return None
    if abs(width / height - _TARGET_RATIO) > _RATIO_TOLERANCE:
        return None
    return width, height


def _load_rgb(data: bytes) -> Image.Image:
    with Image.open(io.BytesIO(data)) as source:
        if source.width * source.height > MAX_IMAGE_PIXELS:
            raise ValueError("图片像素超过全景画布处理上限")
        image = ImageOps.exif_transpose(source)
        if image.mode in {"RGBA", "LA"} or "transparency" in image.info:
            rgba = image.convert("RGBA")
            flattened = Image.new("RGB", rgba.size, "white")
            flattened.paste(rgba, mask=rgba.getchannel("A"))
            return flattened
        return image.convert("RGB")


def _is_equirectangular(image: Image.Image) -> bool:
    return abs(image.width / image.height - _TARGET_RATIO) <= _RATIO_TOLERANCE


def build_panorama_canvas(
    reference: bytes,
    width: int = CANVAS_WIDTH,
    height: int = CANVAS_HEIGHT,
) -> bytes:
    """把参考图投影放置到 2:1 画布中央，其余区域填纯绿，返回 PNG 字节。"""
    source = _load_rgb(reference)
    canvas = Image.new("RGB", (width, height), CANVAS_FILL)
    if _is_equirectangular(source):
        # 参考图本身已是 2:1 ERP，直接铺满画布，不再留绿边。
        canvas.paste(source.resize((width, height), Image.Resampling.LANCZOS), (0, 0))
    else:
        scale = min(
            width * PLACEMENT_WIDTH_RATIO / source.width,
            height * 0.95 / source.height,
        )
        target_width = max(1, round(source.width * scale))
        target_height = max(1, round(source.height * scale))
        target_width = min(target_width, width)
        target_height = min(target_height, height)
        resized = source.resize((target_width, target_height), Image.Resampling.LANCZOS)
        canvas.paste(
            resized,
            ((width - target_width) // 2, (height - target_height) // 2),
        )
    buffer = io.BytesIO()
    canvas.save(buffer, format="PNG")
    return buffer.getvalue()


def _data_url(payload: bytes) -> str:
    encoded = base64.b64encode(payload).decode("ascii")
    return f"data:image/png;base64,{encoded}"


def prepare_panorama_payload(
    payload: dict[str, Any], reference: bytes
) -> dict[str, Any]:
    """构造本地全景请求：绿色 2:1 画布作为参考图，提示词改为补全绿区。"""
    canvas = build_panorama_canvas(reference)
    prepared = {
        **payload,
        "prompt": PANORAMA_FILL_PROMPT,
        "reference_images": [_data_url(canvas)],
    }
    prepared.pop("image_paths", None)
    return prepared


def panorama_seam_band(width: int) -> int:
    """按输出宽度确定接缝混合带宽，钳制在上下限并保留画布四分之一的安全边界。"""
    band = round(width * SEAM_BLEND_RATIO)
    band = max(SEAM_BLEND_MIN_BAND, min(SEAM_BLEND_MAX_BAND, band))
    return max(1, min(band, width // 4))


def _seam_weight_mask(band: int, height: int) -> Image.Image:
    """返回从左接缝（255，完全取镜像均值）到带宽内侧（0，保留原图）的余弦权重。"""
    ramp = [
        0.5 + 0.5 * math.cos(math.pi * index / max(1, band - 1))
        for index in range(band)
    ]
    row = Image.new("L", (band, 1))
    row.putdata([max(0, min(255, round(value * 255))) for value in ramp])
    return row.resize((band, height), Image.Resampling.NEAREST)


def blend_panorama_seam(image: Image.Image, band: int | None = None) -> Image.Image:
    """把左右两侧条带按镜像对做余弦混合，使首末列趋同并保持画布尺寸。

    左右条带各自与对侧的镜像按同一权重向均值靠拢：接缝列权重为 1，
    首末列因此完全相同；权重向带宽内侧衰减到 0，主体内容除接缝带外不受影响。
    """
    if image.mode not in {"RGB", "RGBA"}:
        image = image.convert("RGB")
    width, height = image.size
    if width < 4 or height < 1:
        return image.copy()
    if band is None:
        band = panorama_seam_band(width)
    band = max(1, min(band, width // 2))
    left = image.crop((0, 0, band, height))
    right = image.crop((width - band, 0, width, height))
    left_average = Image.blend(left, ImageOps.mirror(right), 0.5)
    right_average = Image.blend(right, ImageOps.mirror(left), 0.5)
    mask = _seam_weight_mask(band, height)
    blended = image.copy()
    blended.paste(Image.composite(left_average, left, mask), (0, 0))
    blended.paste(
        Image.composite(right_average, right, ImageOps.mirror(mask)),
        (width - band, 0),
    )
    return blended


def blend_panorama_seam_bytes(data: bytes, band: int | None = None) -> bytes:
    """对已编码的全景输出做接缝混合，保持原编码格式返回新字节。"""
    with Image.open(io.BytesIO(data)) as source:
        if source.width * source.height > MAX_IMAGE_PIXELS:
            raise ValueError("图片像素超过全景接缝处理上限")
        image = source.copy()
        image_format = source.format or "PNG"
    blended = blend_panorama_seam(image, band)
    buffer = io.BytesIO()
    if image_format.upper() in {"JPEG", "JPG"}:
        blended.convert("RGB").save(buffer, format="JPEG", quality=95)
    elif image_format.upper() == "PNG":
        blended.save(buffer, format="PNG")
    else:
        blended.save(buffer, format=image_format)
    return buffer.getvalue()
