from __future__ import annotations

import base64
import io
import re
from typing import Any

from PIL import Image, ImageChops, ImageDraw, ImageOps, ImageStat

BBox = tuple[int, int, int, int]

ERASE_PROMPT_PREFIX = "请编辑图1，仅擦除"
MASK_SIZE = 1000
MAX_ERASE_BOXES = 100
MAX_IMAGE_PIXELS = 80_000_000
CANVAS_FILL = (0, 0, 0)
# 擦除结果自检：框内输出仍与涂黑画布几乎逐像素一致，说明模型没有重绘该区域。
UNTOUCHED_CANVAS_MEAN = 8.0
UNTOUCHED_PIXEL_DIFF = 8
UNTOUCHED_SHARE = 0.95
# Qwen 只看到框内被涂黑的画布，无法知道框里原本是什么物体；通用指令必须明确要求
# 延续相邻背景的纹理与几何关系，否则 4-step Lightning 容易把框内填成整块纯色平面。
ERASE_INSTRUCTION = (
    "把区域内的物体完整移除，露出被它遮挡的背景；"
    "补全时顺着方块四周紧邻的地面、墙面或家具的纹理、材质和颜色自然延续，"
    "地面与墙面的交界线、透视线、光照方向和阴影都与画面其他部分对齐；"
    "不要留下纯色、模糊或渐变的色块，不要保留原物体的轮廓或残影，也不要新增物体"
)
INPAINT_CONSTRAINT = "只修改画面中黑色方块区域：{instruction}。区域外的其他画面内容保持不变。"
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


def _load_rgb(data: bytes) -> Image.Image:
    """按 ComfyUI LoadImage 的方式解码：应用 EXIF 方向并转为 RGB。"""
    with Image.open(io.BytesIO(data)) as source:
        if source.width * source.height > MAX_IMAGE_PIXELS:
            raise ValueError("图片像素超过重绘/擦除处理上限")
        return ImageOps.exif_transpose(source).convert("RGB")


def _box_pixels(box: BBox, width: int, height: int) -> tuple[int, int, int, int]:
    """把 0..1000 归一化框换算为原图像素排他矩形，至少保留 1 像素。"""
    x1, y1, x2, y2 = box
    left = x1 * width // MASK_SIZE
    top = y1 * height // MASK_SIZE
    right = min(width, max(left + 1, (x2 * width + MASK_SIZE - 1) // MASK_SIZE))
    bottom = min(height, max(top + 1, (y2 * height + MASK_SIZE - 1) // MASK_SIZE))
    return left, top, right, bottom


def _png_data_url(image: Image.Image) -> str:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


def _build_mask(width: int, height: int, boxes: list[BBox]) -> Image.Image:
    """原图尺寸的灰度 mask，白色为待重绘区域；矩形右下边界排他。"""
    mask = Image.new("L", (width, height), 0)
    draw = ImageDraw.Draw(mask)
    for box in boxes:
        left, top, right, bottom = _box_pixels(box, width, height)
        draw.rectangle((left, top, right - 1, bottom - 1), fill=255)
    return mask


def _build_canvas(image: Image.Image, boxes: list[BBox]) -> Image.Image:
    """把框选区域涂黑得到的画布，作为 Qwen 图1 只在该区域创作。"""
    canvas = image.copy()
    draw = ImageDraw.Draw(canvas)
    for box in boxes:
        left, top, right, bottom = _box_pixels(box, image.width, image.height)
        draw.rectangle((left, top, right - 1, bottom - 1), fill=CANVAS_FILL)
    return canvas


def _constraint_prompt(instruction: str) -> str:
    return INPAINT_CONSTRAINT.format(instruction=instruction).strip()


def _max_channel_diff(left: Image.Image, right: Image.Image) -> Image.Image:
    channels = [
        ImageChops.difference(a, b) for a, b in zip(left.split(), right.split())
    ]
    return ImageChops.lighter(ImageChops.lighter(channels[0], channels[1]), channels[2])


def _share_at_most(diff: Image.Image, threshold: int) -> float:
    total = diff.width * diff.height
    if not total:
        return 0.0
    return sum(diff.histogram()[: threshold + 1]) / total


def erase_untouched_boxes(
    output_bytes: bytes, canvas_bytes: bytes, prompt: object
) -> list[BBox]:
    """找出输出中仍与涂黑画布几乎一致的擦除框。

    用于提交后的质量兜底：框内输出若仍是画布的纯黑区域，说明模型没有重绘。
    输出/画布无法解码、尺寸不一致或框内画布本就不接近纯黑时返回空列表。
    """
    boxes = parse_bboxes(prompt, erase_only=True, max_boxes=MAX_ERASE_BOXES)
    if boxes is None:
        return []
    try:
        output = _load_rgb(output_bytes)
        canvas = _load_rgb(canvas_bytes)
    except Exception:  # noqa: BLE001 - 解码失败只跳过自检，不改变任务结果
        return []
    if output.size != canvas.size:
        return []
    untouched: list[BBox] = []
    for box in boxes:
        rect = _box_pixels(box, output.width, output.height)
        canvas_crop = canvas.crop(rect)
        if sum(ImageStat.Stat(canvas_crop).mean) / 3 > UNTOUCHED_CANVAS_MEAN:
            continue
        diff = _max_channel_diff(output.crop(rect), canvas_crop)
        if _share_at_most(diff, UNTOUCHED_PIXEL_DIFF) >= UNTOUCHED_SHARE:
            untouched.append(box)
    return untouched


def prepare_inpaint_payload(
    payload: dict[str, Any], image_bytes: bytes, *, erase: bool
) -> dict[str, Any]:
    """生成 Qwen 局部重绘所需内部素材：黑块画布、原图尺寸 mask 与约束提示词。"""
    prompt = payload.get("prompt")
    if erase:
        boxes = parse_bboxes(
            prompt, erase_only=True, max_boxes=MAX_ERASE_BOXES
        )
        if boxes is None:
            raise ValueError("无效的擦除提示词或 bbox 坐标")
        instruction = ERASE_INSTRUCTION
    else:
        if not isinstance(prompt, str) or prompt.startswith(ERASE_PROMPT_PREFIX):
            raise ValueError("无效的重绘提示词")
        boxes = parse_bboxes(prompt)
        if boxes is None:
            raise ValueError("无效的重绘 bbox 或坐标")
        instruction = re.sub(r"\s+", " ", BBOX_TAG_RE.sub("", prompt)).strip()

    image = _load_rgb(image_bytes)
    return {
        **payload,
        "prompt": _constraint_prompt(instruction),
        "erase_mask": _png_data_url(_build_mask(image.width, image.height, boxes)),
        "inpaint_canvas": _png_data_url(_build_canvas(image, boxes)),
    }
