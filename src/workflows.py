from __future__ import annotations

import copy
import json
import logging
import math
import re
import secrets
from collections import OrderedDict
from pathlib import Path
from typing import Any, Awaitable, Callable

import yaml

logger = logging.getLogger(__name__)

_TOP_LEVEL_CONFIG_KEYS = frozenset(
    {
        "comfyui",
        "tela",
        "cloud",
        "server",
        "storage",
        "value_maps",
        "workflows",
        "desktop",
    }
)
_CONFIG_SECTION_KEYS = {
    "tela": frozenset(
        {
            "enabled",
            "root_dir",
            "mode",
            "port",
            "idle_stop_seconds",
            "start_timeout_seconds",
            "base_urls",
            "api_key",
            "model",
            "video_model",
            "video_ref_model",
            "upscaler",
            "quant",
            "preflight_cache_seconds",
        }
    ),
    "comfyui": frozenset(
        {
            "base_url",
            "base_urls",
            "poll_interval_seconds",
            "poll_error_grace_seconds",
            "missing_prompt_seconds",
            "max_wait_seconds",
            "video_max_wait_seconds",
            "image_max_wait_seconds",
            "request_timeout_seconds",
            "submission_reconcile_seconds",
            "unknown_retry_seconds",
            "reconcile_timeout_seconds",
            "allowed_input_hosts",
            "allow_comfyui_input_host",
            "allow_private_inputs",
            "preflight_cache_seconds",
            "preflight_failure_cache_seconds",
            "max_image_bytes",
            "max_video_bytes",
            "max_audio_bytes",
            "max_total_asset_bytes",
            "max_output_bytes",
            "max_output_files",
            "max_total_output_bytes",
            "input_download_retries",
            "input_download_retry_backoff_seconds",
            "output_download_retries",
            "output_download_retry_backoff_seconds",
        }
    ),
    "cloud": frozenset({
        "base_url", "vibe_base_url", "timeout_seconds", "max_concurrent_requests",
    }),
    "server": frozenset(
        {
            "host",
            "port",
            "allow_remote",
            "access_token",
            "shutdown_grace_seconds",
            "public_base_url",
            "allowed_hosts",
            "allowed_origins",
            "max_request_body_bytes",
            "max_active_tasks",
        }
    ),
    "storage": frozenset(
        {
            "output_dir",
            "state_db",
            "retention_days",
            "retention_check_interval_seconds",
            "cleanup_orphan_files",
        }
    ),
    "desktop": frozenset(
        {
            "auto_start",
            "multi_shot_local",
            "relight_local",
            "storyboard_local",
            "redraw_local",
            "erase_local",
            "outpaint_local",
            "enhance_local",
            "remove_background_local",
            "panorama_local",
            "layer_local",
        }
    ),
}
_WORKFLOW_SPEC_KEYS = frozenset(
    {
        "template",
        "fps",
        "resolution_megapixels",
        "min_reference_images",
        "max_reference_images",
        "max_reference_audios",
        "min_reference_videos",
        "max_reference_videos",
        "bindings",
        "optional_inputs",
        "optional_nodes",
        "value_maps",
        "frames_offset",
        "ratio_crop",
        "ratio_dimensions",
        "ratio_mode",
        "ratio_pad_color",
        "ratio_node",
    }
)

_SIZE_PATTERN = re.compile(r"\s*(\d+)\s*[xX*]\s*(\d+)\s*")
_RATIO_PATTERN = re.compile(r"\s*(\d+(?:\.\d+)?)\s*[:：]\s*(\d+(?:\.\d+)?)\s*")
_PIXEL_MULTIPLE = 32
_TEMPLATE_CACHE_LIMIT = 32
_REFERENCE_FIELDS = (
    "reference_images",
    "image_paths",
    "image_urls",
    "images",
    "reference_image_urls",
    "image_url",
    "image",
)
_ADAPTIVE_RATIO = "adaptive"
_ADAPTIVE_RATIO_FALLBACK = "16:9"
_DEFAULT_RATIO_PRESETS = ("1:1", "4:3", "3:4", "3:2", "2:3", "16:9", "9:16", "21:9")


def _is_adaptive_ratio(value: Any) -> bool:
    return isinstance(value, str) and value.strip().lower() == _ADAPTIVE_RATIO


def _ratio_value(value: Any) -> float | None:
    if value is None:
        return None
    match = _RATIO_PATTERN.fullmatch(str(value).strip())
    if not match:
        return None
    try:
        numerator = float(match.group(1))
        denominator = float(match.group(2))
    except ValueError:
        return None
    if numerator <= 0 or denominator <= 0:
        return None
    return numerator / denominator


def _ratio_candidates(value_maps: dict[str, Any]) -> list[tuple[str, float]]:
    """从 ratio 映射的可解析键中取候选预设；配置缺失时退回内置预设。"""
    ratio_map = value_maps.get("ratio")
    candidates: list[tuple[str, float]] = []
    if isinstance(ratio_map, dict):
        for key in ratio_map:
            if _is_adaptive_ratio(key):
                continue
            parsed = _ratio_value(key)
            if parsed is not None:
                candidates.append((str(key).strip(), parsed))
    if candidates:
        return candidates
    presets: list[tuple[str, float]] = []
    for key in _DEFAULT_RATIO_PRESETS:
        parsed = _ratio_value(key)
        if parsed is not None:
            presets.append((key, parsed))
    return presets


def _nearest_ratio(candidates: list[tuple[str, float]], target: float | None) -> str:
    if target is None or not math.isfinite(target) or target <= 0:
        target = 16 / 9
    best_key = _ADAPTIVE_RATIO_FALLBACK
    best_score = math.inf
    for key, candidate in candidates:
        if candidate <= 0:
            continue
        score = abs(math.log(candidate) - math.log(target))
        if score < best_score:
            best_score = score
            best_key = key
    return best_key


def _payload_dimensions(payload: dict[str, Any]) -> tuple[int, int] | None:
    """从 size、顶层宽高或 enhance 目标宽高推导请求像素尺寸。"""
    context = dict(payload)
    size = payload.get("size")
    if isinstance(size, dict):
        context.setdefault("width", size.get("width"))
        context.setdefault("height", size.get("height"))
    elif isinstance(size, str):
        match = _SIZE_PATTERN.fullmatch(size)
        if match:
            context.setdefault("width", int(match.group(1)))
            context.setdefault("height", int(match.group(2)))
    width = context.get("width")
    height = context.get("height")
    if not width or not height:
        width = payload.get("target_width")
        height = payload.get("target_height")
    if not width or not height:
        return None
    width, height = int(width), int(height)
    if width <= 0 or height <= 0:
        return None
    return width, height


def _ratio_dimensions(ratio: str, megapixels: object) -> tuple[int, int] | None:
    """按请求比例和像素面积计算 32 倍数目标尺寸，供带裁剪的缩放节点使用。"""
    match = _RATIO_PATTERN.fullmatch(ratio)
    if not match:
        return None
    try:
        numerator = float(match.group(1))
        denominator = float(match.group(2))
        area = float(megapixels) * 1_000_000
    except (TypeError, ValueError):
        return None
    if numerator <= 0 or denominator <= 0 or area <= 0:
        return None
    target = numerator / denominator
    base_width = math.sqrt(area * target)
    candidates: list[tuple[float, float, int, int]] = []
    for delta in range(-6, 7):
        width = max(
            _PIXEL_MULTIPLE,
            round(base_width / _PIXEL_MULTIPLE + delta) * _PIXEL_MULTIPLE,
        )
        height = max(
            _PIXEL_MULTIPLE,
            round(width / target / _PIXEL_MULTIPLE) * _PIXEL_MULTIPLE,
        )
        ratio_error = abs(width / height - target) / target
        area_error = abs(width * height - area) / area
        candidates.append((round(ratio_error, 6), area_error, width, height))
    _, _, width, height = min(candidates)
    return int(width), int(height)


def _reference_values(payload: dict[str, Any]) -> list[Any]:
    value = payload.get("reference_images")
    if value is None:
        for key in _REFERENCE_FIELDS[1:]:
            if payload.get(key) is not None:
                value = payload[key]
                break
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def request_parameters(kind: str, payload: dict[str, Any]) -> str:
    """生成最近任务使用的紧凑参数摘要，例如“3:4 · 1776×2368 · 4.2MP · 1 图”。"""
    parts: list[str] = []
    try:
        dimensions = _payload_dimensions(payload)
    except (TypeError, ValueError):
        dimensions = None
    ratio = payload.get("aspect_ratio") or payload.get("ratio")
    megapixels: float | None = None
    if dimensions:
        width, height = dimensions
        divisor = math.gcd(width, height)
        if ratio is None:
            ratio = f"{width // divisor}:{height // divisor}"
        megapixels = round(width * height / 1_000_000, 2)
        parts.append(f"{width}×{height}")
    if ratio is not None and str(ratio).strip():
        parts.insert(0, str(ratio).strip())
    resolution = payload.get("resolution")
    if isinstance(resolution, str) and resolution.strip():
        parts.append(resolution.strip().upper())
    elif megapixels:
        parts.append(f"{megapixels:g}MP")
    references = _reference_values(payload)
    if references:
        parts.append(f"{len(references)} 图")
    seed = payload.get("seed")
    if isinstance(seed, (int, str)) and not isinstance(seed, bool):
        parts.append(f"seed {seed}")
    if all(key in payload for key in ("horizontal_angle", "vertical_angle", "zoom")):
        parts.append(
            f"H{payload['horizontal_angle']}° / V{payload['vertical_angle']}° "
            f"/ Z{payload['zoom']}"
        )
    if isinstance(payload.get("relight_light_count"), int):
        parts.append(f"重打光 · {payload['relight_light_count']} 灯")
        if payload.get("relight_background") not in (None, "default"):
            parts.append(str(payload["relight_background"]))
    if kind == "video":
        if payload.get("duration") is not None:
            parts.append(f"{payload['duration']}s")
        if payload.get("fps") is not None:
            parts.append(f"{payload['fps']}fps")
    return " · ".join(parts)


class WorkflowError(RuntimeError):
    pass


class WorkflowManager:
    def __init__(
        self,
        config_path: Path,
        *,
        user_config_path: Path | None = None,
        storage_base_dir: Path | None = None,
    ):
        self.config_path = config_path.resolve()
        self.base_dir = self.config_path.parent
        self.user_config_path = user_config_path.resolve() if user_config_path else None
        self.storage_base_dir = (
            storage_base_dir.resolve() if storage_base_dir else self.base_dir
        )
        self._template_cache: OrderedDict[
            Path, tuple[tuple[int, int], dict[str, Any]]
        ] = OrderedDict()
        self.config = self._read_config(self.config_path, "配置")
        if self.user_config_path and self.user_config_path.exists():
            override = self._read_config(
                self.user_config_path, "用户配置", override=True
            )
            self.config = self._merge_config(self.config, override)

    @staticmethod
    def _read_config(path: Path, label: str, *, override: bool = False) -> dict[str, Any]:
        try:
            config = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except FileNotFoundError as exc:
            raise WorkflowError(f"找不到{label}文件：{path}") from exc
        except yaml.YAMLError as exc:
            raise WorkflowError(f"{label}文件 YAML 格式错误：{exc}") from exc
        if not isinstance(config, dict):
            raise WorkflowError(f"{label}文件顶层必须是映射：{path}")
        WorkflowManager._warn_unknown_config_keys(
            config, path, "用户覆盖配置" if override else "基础配置"
        )
        return config

    @staticmethod
    def _unknown_config_paths(config: dict[str, Any]) -> list[str]:
        unknown = [str(key) for key in config if key not in _TOP_LEVEL_CONFIG_KEYS]
        for section, allowed in _CONFIG_SECTION_KEYS.items():
            values = config.get(section)
            if isinstance(values, dict):
                unknown.extend(
                    f"{section}.{key}" for key in values if key not in allowed
                )

        workflows = config.get("workflows")
        if isinstance(workflows, dict):
            for kind, providers in workflows.items():
                if not isinstance(providers, dict):
                    continue
                for provider, group in providers.items():
                    if not isinstance(group, dict):
                        continue
                    prefix = f"workflows.{kind}.{provider}"
                    if "template" in group or "bindings" in group:
                        WorkflowManager._collect_unknown_spec_keys(group, prefix, unknown)
                        continue
                    for mode, spec in group.items():
                        if isinstance(spec, dict):
                            WorkflowManager._collect_unknown_spec_keys(
                                spec, f"{prefix}.{mode}", unknown
                            )
        return unknown

    @staticmethod
    def _collect_unknown_spec_keys(
        spec: dict[str, Any], prefix: str, unknown: list[str]
    ) -> None:
        unknown.extend(
            f"{prefix}.{key}" for key in spec if key not in _WORKFLOW_SPEC_KEYS
        )

    @staticmethod
    def _warn_unknown_config_keys(
        config: dict[str, Any], path: Path, source: str
    ) -> None:
        unknown = WorkflowManager._unknown_config_paths(config)
        regular = [item for item in unknown if not item.startswith("workflows.")]
        workflow = [item for item in unknown if item.startswith("workflows.")]
        if regular:
            logger.warning(
                "%s %s 存在未知配置键：%s。请检查拼写或确认该键是否仍受支持；"
                "本次仍按原规则读取和合并，日志不输出配置值。",
                source,
                path,
                ", ".join(regular),
            )
        if workflow:
            logger.warning(
                "%s %s 的工作流绑定存在未知配置键：%s。请检查拼写或确认该键是否仍受支持；"
                "本次仍按原规则读取和合并，日志不输出配置值。",
                source,
                path,
                ", ".join(workflow),
            )

    @staticmethod
    def _merge_config(
        base: dict[str, Any], override: dict[str, Any]
    ) -> dict[str, Any]:
        merged = copy.deepcopy(base)
        for key, value in override.items():
            if isinstance(value, dict) and isinstance(merged.get(key), dict):
                merged[key] = WorkflowManager._merge_config(merged[key], value)
            else:
                merged[key] = copy.deepcopy(value)
        return merged

    def storage_path(self, name: str, default: str) -> Path:
        path = Path(self.config.get("storage", {}).get(name, default)).expanduser()
        return (path if path.is_absolute() else self.storage_base_dir / path).resolve()

    def template_path(self, spec: dict[str, Any]) -> Path:
        template = spec.get("template")
        if not isinstance(template, str) or not template:
            raise WorkflowError("工作流配置缺少有效的 template")
        return (self.base_dir / template).resolve()

    def load_template(self, spec: dict[str, Any]) -> dict[str, Any]:
        template_path = self.template_path(spec)
        try:
            stat_result = template_path.stat()
        except FileNotFoundError:
            self._template_cache.pop(template_path, None)
            stat_result = None
        signature = (
            (stat_result.st_mtime_ns, stat_result.st_size)
            if stat_result is not None
            else None
        )
        if signature is not None:
            cached = self._template_cache.get(template_path)
            if cached is not None and cached[0] == signature:
                self._template_cache.move_to_end(template_path)
                return copy.deepcopy(cached[1])
            self._template_cache.pop(template_path, None)

        try:
            workflow = json.loads(template_path.read_text(encoding="utf-8"))
        except FileNotFoundError as exc:
            raise WorkflowError(f"找不到工作流模板：{template_path}") from exc
        except json.JSONDecodeError as exc:
            raise WorkflowError(f"工作流模板不是有效 JSON：{template_path}：{exc}") from exc
        if not isinstance(workflow, dict):
            raise WorkflowError("工作流必须使用 ComfyUI 的 API 格式（节点 ID 为顶层键）")
        for node_id, node in workflow.items():
            if (
                not isinstance(node, dict)
                or not isinstance(node.get("class_type"), str)
                or not node["class_type"]
                or not isinstance(node.get("inputs"), dict)
            ):
                raise WorkflowError(f"模板 {template_path} 的节点 {node_id} 不是有效 API Format 节点")
        if signature is not None:
            self._template_cache[template_path] = (signature, workflow)
            while len(self._template_cache) > _TEMPLATE_CACHE_LIMIT:
                self._template_cache.popitem(last=False)
        return copy.deepcopy(workflow)

    def production_specs(self) -> list[tuple[str, str, dict[str, Any]]]:
        result: list[tuple[str, str, dict[str, Any]]] = []

        def collect(kind: str, path: tuple[str, ...], value: Any) -> None:
            if not isinstance(value, dict):
                return
            if value.get("template"):
                result.append((kind, ".".join(path), value))
                return
            for name, child in value.items():
                collect(kind, (*path, str(name)), child)

        for kind, group in self.config.get("workflows", {}).items():
            collect(str(kind), (), group)
        return result

    def spec_key(self, kind: str, spec: dict[str, Any]) -> str:
        return f"{kind}:{self.template_path(spec)}"

    def compatibility_errors(
        self, kind: str, spec: dict[str, Any], object_info: dict[str, Any]
    ) -> list[str]:
        template_path = self.template_path(spec)
        try:
            workflow = self.load_template(spec)
        except WorkflowError as exc:
            return [str(exc)]
        if not isinstance(object_info, dict):
            return [f"{template_path}：ComfyUI /object_info 响应必须是对象"]

        errors: list[str] = []
        class_types: set[str] = set()
        model_fields = {
            "unet_name",
            "clip_name",
            "clip_name1",
            "clip_name2",
            "clip_name3",
            "clip_name4",
            "vae_name",
            "lora_name",
        }
        for node_id, node in workflow.items():
            class_type = node["class_type"]
            class_types.add(class_type)
            node_info = object_info.get(class_type)
            if node_info is None:
                errors.append(f"{template_path} 节点 {node_id}：实例缺少节点 {class_type}")
                continue
            if not isinstance(node_info, dict):
                errors.append(f"{template_path} 节点 {node_id}：{class_type} 的 object_info 结构无效")
                continue
            inputs_schema = node_info.get("input")
            if not isinstance(inputs_schema, dict):
                continue
            schemas: dict[str, Any] = {}
            for group in ("required", "optional"):
                group_schema = inputs_schema.get(group)
                if isinstance(group_schema, dict):
                    schemas.update(group_schema)
            for field in model_fields.intersection(node["inputs"]):
                value = node["inputs"][field]
                if not isinstance(value, str):
                    continue
                schema = schemas.get(field)
                if not isinstance(schema, (list, tuple)) or not schema:
                    continue
                choices = schema[0]
                if not isinstance(choices, (list, tuple)) or not all(
                    isinstance(choice, str) for choice in choices
                ):
                    continue
                if value not in choices:
                    errors.append(
                        f"{template_path} 节点 {node_id}：{class_type}.{field} "
                        f"引用的模型 {value!r} 不在实例可用列表中"
                    )

        output_type = (
            "SaveImage"
            if kind == "image"
            else "SaveAudioAdvanced"
            if kind == "audio"
            else "SaveVideo"
        )
        if output_type not in class_types:
            errors.append(f"{template_path}：{kind} 工作流缺少 {output_type} 输出节点")
        return errors

    def video_workflow_mode(
        self, payload: dict[str, Any], references: list[Any] | None = None
    ) -> str:
        if references is None:
            references = self.reference_sources(payload)
        if payload.get("reference_videos"):
            videos = self._as_list(payload.get("reference_videos"))
            if references or payload.get("first_frame_image"):
                raise WorkflowError("控制视频模板不支持同时使用首帧或参考图片")
            reference_mode = payload.get("reference_mode", "auto")
            if reference_mode not in {
                "auto",
                "control_video",
                "reference_video_to_video",
            }:
                raise WorkflowError(
                    "reference_mode 仅支持 auto、control_video 或 reference_video_to_video"
                )
            if reference_mode == "auto":
                return "reference_video_to_video" if len(videos) > 1 else "control_video"
            return reference_mode
        if references:
            if payload.get("first_frame_image"):
                raise WorkflowError("参考生视频模板不支持同时使用 first_frame_image")
            reference_mode = payload.get("reference_mode", "auto")
            if reference_mode not in {
                "auto",
                "reference_to_video",
                "multiframe_reference",
            }:
                raise WorkflowError(
                    "reference_mode 仅支持 auto、reference_to_video 或 multiframe_reference"
                )
            if reference_mode == "auto":
                return (
                    "multiframe_reference"
                    if len(references) == 4 and not self.audio_sources(payload)
                    else "reference_to_video"
                )
            return reference_mode
        has_frames = bool(
            payload.get("first_frame_image") or payload.get("last_frame_image")
        )
        if not has_frames:
            return "text_to_video"
        if payload.get("last_frame_image"):
            return "image_to_video_first_last"
        return "image_to_video"

    def spec_for(
        self, kind: str, provider: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        group = self.config.get("workflows", {}).get(kind, {})
        spec = group.get(provider) or group.get("default")
        references = self.reference_sources(payload)
        if isinstance(spec, dict) and not spec.get("template"):
            if kind == "video":
                mode = self.video_workflow_mode(payload, references)
            elif kind == "image":
                mode = "edit" if references else "t2i"
            elif kind == "audio":
                mode = "music"
            else:
                mode = ""
            spec = spec.get(mode)
        if not isinstance(spec, dict) or not spec.get("template"):
            raise WorkflowError(f"config.yaml 未配置 {kind}/{provider} 对应模式的工作流模板")
        selected = copy.deepcopy(spec)
        self._validate_reference_support(selected, references)
        self._validate_audio_support(selected, self.audio_sources(payload))
        self._validate_video_support(selected, self._as_list(payload.get("reference_videos") or []))
        return selected

    @staticmethod
    def _validate_video_support(spec: dict[str, Any], videos: list[Any]) -> None:
        if not videos:
            return
        minimum = spec.get("min_reference_videos")
        maximum = spec.get("max_reference_videos")
        if minimum is not None and len(videos) < int(minimum):
            raise WorkflowError(f"所选工作流至少需要 {minimum} 个参考视频，当前为 {len(videos)} 个")
        if maximum is not None and len(videos) > int(maximum):
            raise WorkflowError(f"所选工作流最多支持 {maximum} 个参考视频，当前为 {len(videos)} 个")
        bindings = spec.get("bindings", {})
        destination = bindings.get("reference_videos") if isinstance(bindings, dict) else None
        if isinstance(destination, list) and len(videos) > len(destination):
            raise WorkflowError(
                f"所选工作流最多支持 {len(destination)} 个控制视频，当前为 {len(videos)} 个"
            )

    @staticmethod
    def _validate_reference_support(spec: dict[str, Any], references: list[Any]) -> None:
        minimum = spec.get("min_reference_images")
        maximum = spec.get("max_reference_images")
        if minimum is not None and len(references) < int(minimum):
            raise WorkflowError(f"所选工作流至少需要 {minimum} 张参考图片，当前为 {len(references)} 张")
        if maximum is not None and len(references) > int(maximum):
            raise WorkflowError(f"所选工作流最多支持 {maximum} 张参考图片，当前为 {len(references)} 张")

    @staticmethod
    def _validate_audio_support(spec: dict[str, Any], audios: list[Any]) -> None:
        if not audios:
            return
        maximum = spec.get("max_reference_audios")
        bindings = spec.get("bindings", {})
        if maximum is None or not isinstance(bindings, dict) or "reference_audios" not in bindings:
            raise WorkflowError("参考音频仅支持至少包含 1 张参考图的 H3 R2V 工作流")
        if len(audios) > int(maximum):
            raise WorkflowError(
                f"所选工作流最多支持 {maximum} 个参考音频，当前为 {len(audios)} 个"
            )
        destination = bindings["reference_audios"]
        capacity = len(destination) if isinstance(destination, list) else 1
        if len(audios) > capacity:
            raise WorkflowError(
                f"所选工作流只配置了 {capacity} 个参考音频节点，当前为 {len(audios)} 个"
            )

    async def render(
        self,
        spec: dict[str, Any],
        payload: dict[str, Any],
        upload_image: Callable[[Any], Awaitable[str]],
        upload_video: Callable[[Any], Awaitable[str]] | None = None,
        upload_audio: Callable[[Any], Awaitable[str]] | None = None,
        *,
        probe_image_dimensions: Callable[[Any], Awaitable[tuple[int, int] | None]]
        | None = None,
        probe_video_dimensions: Callable[[Any], Awaitable[tuple[int, int] | None]]
        | None = None,
    ) -> dict[str, Any]:
        workflow = self.load_template(spec)

        bindings = spec.get("bindings", {})
        if not isinstance(bindings, dict):
            raise WorkflowError("工作流配置的 bindings 必须是映射")
        value_maps = {
            **self.config.get("value_maps", {}),
            **spec.get("value_maps", {}),
        }
        context = self._context(spec, payload, bindings)

        references = self.reference_sources(payload)
        self._validate_reference_support(spec, references)
        reference_audios = self.audio_sources(payload)
        self._validate_audio_support(spec, reference_audios)
        self._validate_audio_uploader(reference_audios, upload_audio)
        videos = self._populate_media_context(
            payload, bindings, context, references, reference_audios
        )

        self._validate_binding_capacities(bindings, context, value_maps)
        await self._resolve_adaptive_ratio(
            spec,
            payload,
            context,
            value_maps,
            probe_image_dimensions,
            probe_video_dimensions,
        )
        await self._upload_images(context, bindings, references, upload_image)
        await self._upload_audios(context, reference_audios, upload_audio)
        await self._upload_videos(
            context, bindings, videos, upload_video, upload_image
        )
        self._apply_bindings(workflow, bindings, context, value_maps)
        self._apply_direct_ratio_dimensions(workflow, spec, context, value_maps)
        self._apply_ratio_mode(workflow, spec, context)
        self._prune_optional_inputs(workflow, spec, context)
        self._prune_optional_nodes(workflow, spec, context)
        return workflow

    async def _resolve_adaptive_ratio(
        self,
        spec: dict[str, Any],
        payload: dict[str, Any],
        context: dict[str, Any],
        value_maps: dict[str, Any],
        probe_image_dimensions: Callable[[Any], Awaitable[tuple[int, int] | None]]
        | None,
        probe_video_dimensions: Callable[[Any], Awaitable[tuple[int, int] | None]]
        | None,
    ) -> None:
        """把 adaptive 比例解析为最接近的允许预设，供 ResolutionSelector 使用。"""
        raw_ratio = context.get("ratio")
        if raw_ratio in (None, ""):
            raw_ratio = context.get("aspect_ratio")
        if not _is_adaptive_ratio(raw_ratio):
            return
        target = await self._adaptive_target_ratio(
            payload, probe_image_dimensions, probe_video_dimensions
        )
        resolved = _nearest_ratio(_ratio_candidates(value_maps), target)
        context["ratio"] = resolved
        if "aspect_ratio" in context:
            context["aspect_ratio"] = resolved
        ratio_dimensions = spec.get("ratio_dimensions")
        if spec.get("ratio_crop") or isinstance(ratio_dimensions, dict):
            megapixels = context.get("megapixels")
            if megapixels is None and isinstance(ratio_dimensions, dict):
                megapixels = ratio_dimensions.get("default_megapixels")
            dimensions = _ratio_dimensions(resolved, megapixels)
            if dimensions:
                if spec.get("ratio_crop"):
                    context["image_resize"] = "scale dimensions"
                context["image_width"], context["image_height"] = dimensions

    @staticmethod
    async def _adaptive_target_ratio(
        payload: dict[str, Any],
        probe_image_dimensions: Callable[[Any], Awaitable[tuple[int, int] | None]]
        | None,
        probe_video_dimensions: Callable[[Any], Awaitable[tuple[int, int] | None]]
        | None,
    ) -> float | None:
        """优先用显式像素尺寸，其次从首张参考图、首帧、末帧、参考视频末帧探测宽高比。"""
        try:
            explicit = _payload_dimensions(payload)
        except (TypeError, ValueError):
            explicit = None
        if explicit and explicit[0] > 0 and explicit[1] > 0:
            return float(explicit[0]) / float(explicit[1])
        references = _reference_values(payload)
        candidates: list[tuple[Any, Callable[..., Any] | None]] = []
        if references:
            candidates.append((references[0], probe_image_dimensions))
        for key in ("first_frame_image", "last_frame_image"):
            if payload.get(key):
                candidates.append((payload[key], probe_image_dimensions))
        videos = payload.get("reference_videos")
        if videos:
            video_items = videos if isinstance(videos, list) else [videos]
            if video_items:
                candidates.append((video_items[0], probe_video_dimensions))
        for source, probe in candidates:
            if probe is None:
                continue
            try:
                dimensions = await probe(source)
            except Exception as exc:
                logger.debug("探测参考素材尺寸失败：%s", exc)
                continue
            if not dimensions:
                continue
            width, height = dimensions
            if width <= 0 or height <= 0:
                continue
            return float(width) / float(height)
        return None

    @staticmethod
    def _apply_direct_ratio_dimensions(
        workflow: dict[str, Any],
        spec: dict[str, Any],
        context: dict[str, Any],
        value_maps: dict[str, Any],
    ) -> None:
        settings = spec.get("ratio_dimensions")
        if not isinstance(settings, dict):
            return
        ratio = context.get("ratio")
        if ratio is None:
            return
        ratio_map = value_maps.get("ratio", {})
        if isinstance(ratio_map, dict) and str(ratio) in ratio_map:
            return
        width = context.get("image_width")
        height = context.get("image_height")
        if width is None or height is None:
            return
        width_path = settings.get("width_binding")
        height_path = settings.get("height_binding")
        if not isinstance(width_path, str) or not isinstance(height_path, str):
            raise WorkflowError("ratio_dimensions 必须配置 width_binding 和 height_binding")
        WorkflowManager._set_value(workflow, width_path, int(width))
        WorkflowManager._set_value(workflow, height_path, int(height))

        selector = settings.get("selector_node")
        if selector is None:
            return
        selector_id = str(selector)
        references = []
        for node_id, node in workflow.items():
            inputs = node.get("inputs") if isinstance(node, dict) else None
            if not isinstance(inputs, dict):
                continue
            for input_name, value in inputs.items():
                if (
                    isinstance(value, list)
                    and len(value) >= 2
                    and str(value[0]) == selector_id
                ):
                    references.append(f"{node_id}.inputs.{input_name}")
        if references:
            raise WorkflowError(
                f"比例选择节点 {selector_id} 仍被其他输入引用：{', '.join(references)}"
            )
        workflow.pop(selector_id, None)

    @staticmethod
    def _apply_ratio_mode(
        workflow: dict[str, Any], spec: dict[str, Any], context: dict[str, Any]
    ) -> None:
        """留边模式把首图节点换成 ImageResizeKJv2，按比例等比缩放并留边。"""
        mode = str(spec.get("ratio_mode") or "center")
        pad_modes = ("pad", "pad_edge", "pillarbox_blur")
        if mode != "center" and mode not in pad_modes:
            raise WorkflowError("ratio_mode 只支持 center、pad、pad_edge 或 pillarbox_blur")
        if mode == "center" or context.get("image_width") is None:
            return
        node_id = str(spec.get("ratio_node") or "")
        node = workflow.get(node_id)
        if not node_id or not isinstance(node, dict):
            raise WorkflowError(f"工作流缺少比例处理节点 {node_id or '?'}")
        inputs = node.get("inputs") or {}
        image_link = next(
            (value for value in inputs.values() if isinstance(value, list)), None
        )
        if image_link is None:
            raise WorkflowError(f"比例处理节点 {node_id} 缺少图片输入")
        padding_color = str(spec.get("ratio_pad_color") or "white")
        if padding_color not in ("white", "black"):
            raise WorkflowError("ratio_pad_color 只支持 white 或 black")
        node["class_type"] = "ImageResizeKJv2"
        node["inputs"] = {
            "image": image_link,
            "width": int(context["image_width"]),
            "height": int(context["image_height"]),
            "upscale_method": "area",
            "keep_proportion": mode,
            "pad_color": "255, 255, 255" if padding_color == "white" else "0, 0, 0",
            "crop_position": "center",
            "divisible_by": 32,
        }

    @staticmethod
    def _as_list(value: Any) -> list[Any]:
        return value if isinstance(value, list) else [value]

    @staticmethod
    def _validate_audio_uploader(
        reference_audios: list[Any],
        upload_audio: Callable[[Any], Awaitable[str]] | None,
    ) -> None:
        if reference_audios and not isinstance(upload_audio, Callable):
            raise WorkflowError("所选工作流缺少音频上传器")

    def _populate_media_context(
        self,
        payload: dict[str, Any],
        bindings: dict[str, Any],
        context: dict[str, Any],
        references: list[Any],
        reference_audios: list[Any],
    ) -> list[Any]:
        videos = self._as_list(payload.get("reference_videos") or [])
        if references:
            context["reference_images"] = references
            for index, source in enumerate(references, 1):
                context[f"reference_image_{index}"] = source
        if reference_audios:
            context["reference_audios"] = reference_audios
        if videos:
            context["reference_videos"] = videos
            for index, source in enumerate(videos, 1):
                context[f"reference_video_{index}"] = source
            if "reference_videos" not in bindings:
                capacity = sum(key.startswith("reference_video_") for key in bindings)
                if capacity and len(videos) > capacity:
                    raise WorkflowError(
                        f"所选工作流最多支持 {capacity} 个控制视频，当前为 {len(videos)} 个"
                    )
        return videos

    @staticmethod
    def _mapped_value(value_maps: dict[str, Any], key: str, value: Any) -> Any:
        mapping = value_maps.get(key, {})
        if isinstance(value, list):
            return [mapping.get(str(item), item) for item in value]
        return mapping.get(str(value), value)

    def _ensure_binding_capacity(
        self, key: str, values: list[Any], destination: list[Any]
    ) -> None:
        if len(values) > len(destination):
            raise WorkflowError(
                f"{key} 有 {len(values)} 个值，但只配置了 {len(destination)} 个节点路径"
            )

    def _validate_binding_capacities(
        self,
        bindings: dict[str, Any],
        context: dict[str, Any],
        value_maps: dict[str, Any],
    ) -> None:
        for key, destination in bindings.items():
            value = context.get(key)
            if value is None or not isinstance(destination, list):
                continue
            value = self._mapped_value(value_maps, key, value)
            values = self._as_list(value)
            self._ensure_binding_capacity(key, values, destination)

    async def _upload_images(
        self,
        context: dict[str, Any],
        bindings: dict[str, Any],
        references: list[Any],
        upload_image: Callable[[Any], Awaitable[str]],
    ) -> None:
        for key in ("first_frame_image", "last_frame_image", "erase_mask", "inpaint_canvas"):
            if not context.get(key):
                continue
            if key not in bindings:
                raise WorkflowError(f"请求包含 {key}，但工作流未配置对应节点绑定")
            context[key] = await upload_image(context[key])

        if references:
            has_binding = "reference_images" in bindings or any(
                key.startswith("reference_image_") for key in bindings
            )
            if not has_binding:
                raise WorkflowError(
                    "请求包含参考图片，但工作流未配置 reference_images 节点绑定"
                )
            uploaded = [await upload_image(source) for source in references]
            context["reference_images"] = uploaded
            for index, name in enumerate(uploaded, 1):
                context[f"reference_image_{index}"] = name

    async def _upload_audios(
        self,
        context: dict[str, Any],
        reference_audios: list[Any],
        upload_audio: Callable[[Any], Awaitable[str]] | None,
    ) -> None:
        if reference_audios:
            context["reference_audios"] = [
                await upload_audio(source) for source in reference_audios
            ]

    async def _upload_videos(
        self,
        context: dict[str, Any],
        bindings: dict[str, Any],
        videos: list[Any],
        upload_video: Callable[[Any], Awaitable[str]] | None,
        upload_image: Callable[[Any], Awaitable[str]],
    ) -> None:
        if videos:
            if "reference_videos" not in bindings and not any(
                key.startswith("reference_video_") for key in bindings
            ):
                raise WorkflowError(
                    "请求包含控制视频，但工作流未配置 reference_videos 节点绑定"
                )
            video_uploader = upload_video or upload_image
            uploaded_videos = [await video_uploader(source) for source in videos]
            context["reference_videos"] = uploaded_videos
            for index, name in enumerate(uploaded_videos, 1):
                context[f"reference_video_{index}"] = name

    def _apply_bindings(
        self,
        workflow: dict[str, Any],
        bindings: dict[str, Any],
        context: dict[str, Any],
        value_maps: dict[str, Any],
    ) -> None:
        for key, destination in bindings.items():
            value = context.get(key)
            if value is None:
                continue
            value = self._mapped_value(value_maps, key, value)
            if isinstance(destination, list):
                self._apply_list_binding(workflow, key, destination, value)
            else:
                self._set_value(workflow, str(destination), value)

    def _apply_list_binding(
        self,
        workflow: dict[str, Any],
        key: str,
        destination: list[Any],
        value: Any,
    ) -> None:
        values = self._as_list(value)
        self._ensure_binding_capacity(key, values, destination)
        if isinstance(value, list):
            for item, path in zip(value, destination):
                self._set_value(workflow, str(path), item)
        else:
            for path in destination:
                self._set_value(workflow, str(path), value)

    def _prune_optional_inputs(
        self, workflow: dict[str, Any], spec: dict[str, Any], context: dict[str, Any]
    ) -> None:
        for key, path_groups in spec.get("optional_inputs", {}).items():
            values = self._as_list(context.get(key) or [])
            for path_group in list(path_groups)[len(values):]:
                for path in self._as_list(path_group):
                    self._remove_value(workflow, str(path))

    def _prune_optional_nodes(
        self, workflow: dict[str, Any], spec: dict[str, Any], context: dict[str, Any]
    ) -> None:
        for key, node_groups in spec.get("optional_nodes", {}).items():
            values = self._as_list(context.get(key) or [])
            for node_group in list(node_groups)[len(values):]:
                for node_id in self._as_list(node_group):
                    if workflow.pop(str(node_id), None) is None:
                        raise WorkflowError(f"可选节点路径不存在：{node_id}")

    @staticmethod
    def _context(
        spec: dict[str, Any], payload: dict[str, Any], bindings: dict[str, Any]
    ) -> dict[str, Any]:
        context = dict(payload)
        if "ratio" not in context and "aspect_ratio" in payload:
            context["ratio"] = payload["aspect_ratio"]

        dimensions = _payload_dimensions(payload)
        if dimensions:
            width, height = dimensions
            divisor = math.gcd(width, height)
            context.setdefault("ratio", f"{width // divisor}:{height // divisor}")
            context["megapixels"] = round(width * height / 1_000_000, 2)
        resolution_sizes = spec.get("resolution_megapixels", {})
        resolution = context.get("resolution")
        if isinstance(resolution, str):
            resolution = resolution.upper()
        if resolution in resolution_sizes:
            context["megapixels"] = resolution_sizes[resolution]
        ratio_dimensions = spec.get("ratio_dimensions")
        if (spec.get("ratio_crop") or isinstance(ratio_dimensions, dict)) and context.get(
            "ratio"
        ) is not None:
            megapixels = context.get("megapixels")
            if megapixels is None and isinstance(ratio_dimensions, dict):
                megapixels = ratio_dimensions.get("default_megapixels")
            target = _ratio_dimensions(str(context["ratio"]), megapixels)
            if target:
                if spec.get("ratio_crop"):
                    context["image_resize"] = "scale dimensions"
                context["image_width"], context["image_height"] = target

        if "target_width" in bindings and "multiple" in bindings:
            if (
                context.get("target_width") is not None
                and context.get("target_height") is not None
            ):
                context["image_resize"] = "scale dimensions"
                context.pop("multiple", None)
            elif context.get("multiple") is not None:
                context["image_resize"] = "scale by multiplier"
                context.pop("target_width", None)
                context.pop("target_height", None)
            else:
                raise WorkflowError(
                    "高清增强需要同时提供 target_width/target_height，或提供 multiple"
                )

        fps = payload.get("fps", spec.get("fps"))
        if fps is not None:
            context["fps"] = int(fps)
        if context.get("duration") is not None and context.get("frames") is None and fps:
            frames = int(round(float(context["duration"]) * float(fps)))
            context["frames"] = max(1, frames + int(spec.get("frames_offset", 0)))
        if "seed" in bindings and context.get("seed") is None:
            context["seed"] = secrets.randbelow(2**31)
        return context

    def is_text_to_image(self, payload: dict[str, Any]) -> bool:
        return not self.reference_sources(payload)

    def tela_t2i_parameters(
        self, spec: dict[str, Any], payload: dict[str, Any]
    ) -> tuple[int, int, int] | None:
        """只读复用 H3 的尺寸与 seed 规则，为 tela 构造独立参数。"""
        context_payload = dict(payload)
        ratio = payload.get("ratio")
        if ratio is None:
            ratio = payload.get("aspect_ratio")
        if ratio is None or ratio == "":
            if _payload_dimensions(payload) is None and any(
                payload.get(key) not in (None, "")
                for key in ("size", "width", "height", "target_width", "target_height")
            ):
                return None
            if _payload_dimensions(payload) is None:
                context_payload["ratio"] = "16:9"
                if context_payload.get("megapixels") is None:
                    context_payload["megapixels"] = 4

        bindings = spec.get("bindings")
        if not isinstance(bindings, dict):
            return None
        context = self._context(spec, context_payload, bindings)
        width = context.get("image_width")
        height = context.get("image_height")
        if type(width) is not int or type(height) is not int or width <= 0 or height <= 0:
            return None
        seed = context.get("seed")
        if seed is None:
            seed = secrets.randbelow(2**31)
        try:
            seed = int(seed)
        except (TypeError, ValueError):
            return None
        return width, height, seed

    def tela_enhance_parameters(
        self, payload: dict[str, Any]
    ) -> tuple[int | None, int | None, float | None]:
        target_width = payload.get("target_width")
        target_height = payload.get("target_height")
        if target_width is not None and target_height is not None:
            return int(target_width), int(target_height), None
        multiple = payload.get("multiple")
        if multiple is not None:
            return None, None, float(multiple)
        return None, None, None

    def tela_edit_parameters(
        self, spec: dict[str, Any], payload: dict[str, Any]
    ) -> tuple[int | None, int | None, int] | None:
        """复用 H3 尺寸和 seed；无法确定目标尺寸时不向 tela 发送 size。"""
        context_payload = dict(payload)
        ratio = payload.get("ratio")
        if ratio is None:
            ratio = payload.get("aspect_ratio")
        has_ratio = ratio not in (None, "")
        dimensions = _payload_dimensions(payload)
        if not has_ratio and dimensions is None:
            if any(
                payload.get(key) not in (None, "")
                for key in ("size", "width", "height", "target_width", "target_height")
            ):
                return None
            if any(
                payload.get(key) not in (None, "")
                for key in ("resolution", "megapixels")
            ):
                return None

        bindings = spec.get("bindings")
        if not isinstance(bindings, dict):
            return None
        context = self._context(spec, context_payload, bindings)
        width = context.get("image_width")
        height = context.get("image_height")
        if width is None and height is None and not has_ratio and dimensions is None:
            target_width = target_height = None
        else:
            if (
                type(width) is not int
                or type(height) is not int
                or width <= 0
                or height <= 0
            ):
                return None
            target_width, target_height = width, height
        seed = context.get("seed")
        if seed is None:
            seed = secrets.randbelow(2**31)
        try:
            seed = int(seed)
        except (TypeError, ValueError):
            return None
        return target_width, target_height, seed

    def tela_video_parameters(
        self, spec: dict[str, Any], payload: dict[str, Any]
    ) -> tuple[int, int, int, int] | None:
        """把 Design 的比例、分辨率、时长和 seed 转为 tela 视频参数。"""
        context_payload = dict(payload)
        if context_payload.get("ratio") in (None, "") and context_payload.get(
            "aspect_ratio"
        ) in (None, ""):
            context_payload["ratio"] = "16:9"
        video_spec = dict(spec)
        ratio_dimensions = dict(spec.get("ratio_dimensions") or {})
        ratio_dimensions.setdefault("default_megapixels", 1)
        video_spec["ratio_dimensions"] = ratio_dimensions
        bindings = spec.get("bindings")
        if not isinstance(bindings, dict):
            return None
        context = self._context(video_spec, context_payload, bindings)
        width = context.get("image_width")
        height = context.get("image_height")
        frames = context.get("frames")
        if (
            type(width) is not int
            or type(height) is not int
            or width <= 0
            or height <= 0
            or type(frames) is not int
            or frames <= 1
        ):
            return None
        seed = context.get("seed")
        if seed is None:
            seed = secrets.randbelow(2**31)
        try:
            seed = int(seed)
        except (TypeError, ValueError):
            return None
        return width, height, frames, seed

    @staticmethod
    def reference_sources(payload: dict[str, Any]) -> list[Any]:
        return _reference_values(payload)

    @staticmethod
    def audio_sources(payload: dict[str, Any]) -> list[Any]:
        value = payload.get("reference_audios")
        if value is None:
            return []
        values = value if isinstance(value, list) else [value]
        for index, item in enumerate(values, 1):
            candidate = item
            if isinstance(item, dict):
                candidate = item.get("url") or item.get("download_url")
            if not isinstance(candidate, str) or not candidate.strip():
                raise WorkflowError(
                    f"第 {index} 个参考音频必须是非空 URL 或包含 url/download_url 的对象"
                )
        return values

    @staticmethod
    def _set_value(workflow: dict[str, Any], path: str, value: Any) -> None:
        parts = path.split(".")
        if len(parts) < 3 or parts[1] != "inputs":
            raise WorkflowError(f"节点路径格式应为 节点ID.inputs.字段，实际为：{path}")
        node = workflow.get(parts[0])
        if not isinstance(node, dict):
            raise WorkflowError(f"工作流中不存在节点 {parts[0]}（绑定路径：{path}）")
        inputs = node.get("inputs")
        if not isinstance(inputs, dict):
            raise WorkflowError(f"工作流节点路径不可写入：{path}")
        # ComfyUI 的输入名本身可以包含点号，例如 ref_images.ref_image_0。
        inputs[".".join(parts[2:])] = value

    @staticmethod
    def _remove_value(workflow: dict[str, Any], path: str) -> None:
        parts = path.split(".")
        node = workflow.get(parts[0]) if len(parts) >= 3 and parts[1] == "inputs" else None
        if not isinstance(node, dict):
            raise WorkflowError(f"工作流中不存在节点 {parts[0]}（裁剪路径：{path}）")
        inputs = node.get("inputs")
        if isinstance(inputs, dict):
            inputs.pop(".".join(parts[2:]), None)
