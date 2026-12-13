"""Design Vibe DAG 输入到 H3 图片编辑请求的转换。"""

from __future__ import annotations

import json
import math
from collections.abc import Sequence
from typing import Any

DAG_ID = "522773312714575872"
RELIGHT_DAG_ID = "510954878823452675"
RELIGHT_OUTPUT_KEY = "relight_image_v4"
RELIGHT_LIGHT_TYPES = {"spotlight", "rectAreaLight", "directionalLight"}
RELIGHT_BACKGROUNDS = {"default", "black", "white"}
# Qwen-Image-Edit-2511 多角度 LoRA 要求的触发词；H3 路径继续使用不带前缀的视角短语。
MULTI_ANGLE_LORA_TRIGGER = "<sks>"
# 官方 image_qwen_image_edit_2509_relight 模板用 StringConcatenate 拼接的中文触发词。
RELIGHT_QWEN_TRIGGER = "重新照明,"

_HORIZONTAL_VIEWS = (
    "front view",
    "front-right quarter view",
    "right side view",
    "back-right quarter view",
    "back view",
    "back-left quarter view",
    "left side view",
    "front-left quarter view",
)


class VibeRequestError(ValueError):
    pass


def _number(inputs: dict[str, Any], key: str, default: float) -> float:
    value = inputs.get(key, default)
    if isinstance(value, bool):
        raise VibeRequestError(f"{key} 必须是数字。")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise VibeRequestError(f"{key} 必须是数字。") from exc
    if not math.isfinite(number):
        raise VibeRequestError(f"{key} 必须是有限数字。")
    return number


def _integer(inputs: dict[str, Any], key: str, default: int) -> int:
    number = _number(inputs, key, default)
    if not number.is_integer():
        raise VibeRequestError(f"{key} 必须是整数。")
    return int(number)


def camera_prompt(horizontal: int, vertical: int, zoom: float) -> str:
    horizontal = horizontal % 360
    view = _HORIZONTAL_VIEWS[int((horizontal + 22.5) // 45) % 8]
    if vertical < -15:
        elevation = "low-angle shot"
    elif vertical < 15:
        elevation = "eye-level shot"
    elif vertical < 45:
        elevation = "elevated shot"
    else:
        elevation = "high-angle shot"
    if zoom < 2:
        distance = "wide shot"
    elif zoom < 6:
        distance = "medium shot"
    else:
        distance = "close-up"
    return f"{view} {elevation} {distance}"


def success(data: dict[str, Any]) -> dict[str, Any]:
    return {"base_resp": {"status_code": 0, "status_msg": ""}, "data": data}


def error(message: str, status_code: int = 500) -> dict[str, Any]:
    return {
        "base_resp": {"status_code": status_code, "status_msg": message},
        "data": {},
    }


def multi_shot_image_request(payload: object) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise VibeRequestError("请求顶层必须是 JSON 对象。")
    inputs = payload.get("inputs")
    if not isinstance(inputs, dict):
        raise VibeRequestError("inputs 必须是对象。")
    image_url = inputs.get("image_url")
    if not isinstance(image_url, str) or not image_url.strip():
        raise VibeRequestError("inputs.image_url 必须是非空字符串。")

    horizontal = _integer(inputs, "horizontal_angle", 0)
    vertical = _integer(inputs, "vertical_angle", 0)
    zoom = _number(inputs, "zoom", 5)
    if not -180 <= horizontal <= 360:
        raise VibeRequestError("horizontal_angle 必须在 -180 到 360 度之间。")
    if not -30 <= vertical <= 60:
        raise VibeRequestError("vertical_angle 必须在 -30 到 60 度之间。")
    if not 0 <= zoom <= 10:
        raise VibeRequestError("zoom 必须在 0 到 10 之间。")

    prompt = camera_prompt(horizontal, vertical, zoom)
    return {
        "prompt": prompt,
        "camera_prompt": f"{MULTI_ANGLE_LORA_TRIGGER} {prompt}",
        "image_url": image_url.strip(),
        "horizontal_angle": horizontal,
        "vertical_angle": vertical,
        "zoom": int(zoom) if zoom.is_integer() else zoom,
    }


def parse_relight_lights(values: Sequence[Any]) -> list[tuple[int, dict[str, Any]]]:
    if len(values) > 3:
        raise VibeRequestError("最多支持 light1、light2、light3 三路灯参数。")
    lights: list[tuple[int, dict[str, Any]]] = []
    for index, raw in enumerate(values, start=1):
        if raw is None or (isinstance(raw, str) and not raw.strip()):
            continue
        if not isinstance(raw, str):
            raise VibeRequestError(f"light{index} 必须是 JSON 字符串或空字符串。")
        try:
            light = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise VibeRequestError(f"light{index} 不是有效 JSON：{exc.msg}") from exc
        if not isinstance(light, dict):
            raise VibeRequestError(f"light{index} 必须是 JSON 对象。")
        if light.get("lightType") not in RELIGHT_LIGHT_TYPES:
            raise VibeRequestError(f"light{index}.lightType 不受支持。")
        for field in ("lightness", "azimuth", "elevation"):
            if not isinstance(light.get(field), str):
                raise VibeRequestError(f"light{index}.{field} 必须是字符串。")
        lights.append((index, light))
    return lights


def relight_prompt(
    lights: list[tuple[int, dict[str, Any]]],
    *,
    has_reference: bool,
    background: str,
    effect: str,
    intent: str,
) -> str:
    lines = [
        "Use <Picture 1> as the source image. Relight only its illumination and shadows.",
        "Preserve the subject identity, geometry, camera angle, framing, layout, material "
        "colors and unchanged details. Do not add or remove objects, split the image into "
        "panels, or create a contact sheet.",
    ]
    if has_reference:
        lines.append(
            "<Picture 2> is a 3D lighting-setup reference only. Use it to infer light "
            "direction, color and shadow behavior; do not copy unrelated objects, camera "
            "composition or its background."
        )
    else:
        lines.append(
            "No lighting reference image is provided; infer the setup from the following "
            "coarse light parameters only."
        )
    for index, light in lights:
        details = [
            f"type={light['lightType']}",
            f"intensity={light['lightness']}",
            f"azimuth={light['azimuth']}",
            f"elevation={light['elevation']}",
        ]
        if light.get("kelvin"):
            details.append(f"kelvin={light['kelvin']}")
        if light.get("color"):
            details.append(f"color={light['color']}")
        lines.append(f"Light {index}: " + ", ".join(details) + ".")
    if background == "default":
        lines.append("Background: keep the source background unless instructed otherwise.")
    else:
        lines.append(f"Background: use a solid {background} background.")
    if effect != "default":
        lines.append(f"Additional effect style: {effect}.")
    lines.append(f"User intent: {intent}")
    return "\n".join(lines)


_RELIGHT_DIRECTIONS = (
    "from the front",
    "from the front-right",
    "from the right",
    "from the back-right",
    "from behind",
    "from the back-left",
    "from the left",
    "from the front-left",
)


def _relight_color_phrase(kelvin: object) -> str:
    try:
        value = float(str(kelvin))
    except (TypeError, ValueError):
        return "neutral white"
    if not math.isfinite(value):
        return "neutral white"
    if value < 3200:
        return "very warm amber"
    if value < 4200:
        return "warm"
    if value < 5600:
        return "neutral white"
    if value < 7000:
        return "cool white"
    return "cool blue"


def _relight_direction_phrase(azimuth: object) -> str:
    try:
        value = float(str(azimuth))
    except (TypeError, ValueError):
        return "from the side"
    if not math.isfinite(value):
        return "from the side"
    return _RELIGHT_DIRECTIONS[int(round((value % 360) / 45.0)) % 8]


def _relight_elevation_phrase(elevation: object) -> str:
    try:
        value = float(str(elevation))
    except (TypeError, ValueError):
        return ""
    if not math.isfinite(value):
        return ""
    if value <= 15:
        return "low down"
    if value <= 45:
        return "at mid height"
    if value <= 75:
        return "high above"
    return "almost directly overhead"


def _relight_shadow_phrase(light_type: str) -> str:
    if light_type == "rectAreaLight":
        return "soft, blurred"
    if light_type == "directionalLight":
        return "hard, clearly defined"
    return "crisp"


def relight_qwen_prompt(
    lights: list[tuple[int, dict[str, Any]]],
    *,
    has_reference: bool,
    background: str,
    effect: str,
    intent: str,
) -> str:
    """Qwen-Image-Edit-2509 Relight LoRA 使用的描述式提示词。

    该 LoRA 只对描述式光照措辞有明显响应，参数清单式提示几乎不改变光照；
    因此把灯参数翻译成色温、光源类型、方向、高度和阴影软硬的英文短句。
    """
    descriptions: list[str] = []
    for _index, light in lights:
        light_type = light["lightType"]
        if light_type == "rectAreaLight":
            kind = "soft area light"
        elif light_type == "directionalLight":
            kind = "hard directional light"
        else:
            kind = "spotlight"
        parts = [
            _relight_color_phrase(light.get("kelvin")),
            kind,
            _relight_direction_phrase(light.get("azimuth")),
        ]
        elevation = _relight_elevation_phrase(light.get("elevation"))
        if elevation:
            parts.append(elevation)
        descriptions.append(
            " ".join(parts) + f" with {_relight_shadow_phrase(light_type)} shadows"
        )
    setup = "; and ".join(descriptions) if descriptions else "soft neutral studio light"
    lines = [
        f"{RELIGHT_QWEN_TRIGGER} relight the image using {setup}.",
        "Keep the subject, geometry, camera angle, framing, materials and all unchanged "
        "details; do not add or remove objects.",
    ]
    if has_reference:
        lines.append(
            "Use the lighting reference image for light direction, color and shadow "
            "behavior only."
        )
    if background == "default":
        lines.append("Keep the source background.")
    else:
        lines.append(f"Use a solid {background} background.")
    if effect != "default":
        lines.append(f"Additional effect style: {effect}.")
    lines.append(f"User intent: {intent}")
    return "\n".join(lines)


def relight_image_request(payload: object, *, engine: str = "h3") -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise VibeRequestError("请求顶层必须是 JSON 对象。")
    inputs = payload.get("inputs")
    if not isinstance(inputs, dict):
        raise VibeRequestError("inputs 必须是对象。")

    source = inputs.get("input_img")
    if not isinstance(source, str) or not source.strip():
        raise VibeRequestError("inputs.input_img 必须是非空字符串。")
    reference = inputs.get("reference_img")
    if reference is not None and not isinstance(reference, str):
        raise VibeRequestError("inputs.reference_img 必须是图片 URL 字符串。")
    if isinstance(reference, str):
        reference = reference.strip()

    lights = parse_relight_lights(
        [inputs.get(f"light{index}", "") for index in range(1, 4)]
    )
    background = inputs.get("background", "default")
    if background is None:
        background = "default"
    if not isinstance(background, str) or background not in RELIGHT_BACKGROUNDS:
        raise VibeRequestError("background 必须是 default、black 或 white。")
    effect = inputs.get("effect", "default")
    if effect is None:
        effect = "default"
    if not isinstance(effect, str):
        raise VibeRequestError("effect 必须是字符串。")
    effect = effect.strip() or "default"

    params = payload.get("params") or {}
    if not isinstance(params, dict):
        raise VibeRequestError("params 必须是对象。")
    intent = (
        params.get("user_intent")
        or inputs.get("user_intent")
        or payload.get("prompt")
        or inputs.get("prompt")
        or params.get("prompt")
        or "Relight"
    )
    if not isinstance(intent, str):
        raise VibeRequestError("user_intent/prompt 必须是字符串。")
    intent = intent.strip() or "Relight"

    references = [source.strip()]
    if reference:
        references.append(reference)
    builder = relight_qwen_prompt if engine == "qwen2509" else relight_prompt
    return {
        "prompt": builder(
            lights,
            has_reference=bool(reference),
            background=background,
            effect=effect,
            intent=intent,
        ),
        "reference_images": references,
        "relight_light_count": len(lights),
        "relight_background": background,
    }
