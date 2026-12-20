from __future__ import annotations

import asyncio
import ipaddress
import itertools
import json
import logging
import math
import re
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote, urljoin, urlsplit

import httpx

import design_vibe
import storyboard
from proxy_logging import safe_log_detail


def default_tela_enabled(platform: str | None = None) -> bool:
    """tela 总开关未显式配置时的缺省：仅 Windows 默认开启，macOS 等无 tela 节点的平台默认关闭。"""
    return (platform or sys.platform) == "win32"


TELA_T2I_ROUTE = "image.t2i"
TELA_EDIT_ROUTE = "image.edit"
TELA_ENHANCE_ROUTE = "image.enhance"
TELA_T2V_ROUTE = "video.t2v"
TELA_KEYFRAME_ROUTE = "video.keyframes"
TELA_R2V_ROUTE = "video.r2v"
DEFAULT_TELA_BASE_URL = "http://127.0.0.1:8765"
DEFAULT_TELA_MODEL = "minimax-h3-image-int4.safetensors"
DEFAULT_TELA_VIDEO_MODEL = "minimax-h3-fl2va-int4.safetensors"
DEFAULT_TELA_VIDEO_REF_MODEL = "minimax-h3-ref2va-int4.safetensors"
DEFAULT_TELA_UPSCALER = "seedvr2_3b_int8_convrot.safetensors"
TELA_MAX_EDIT_REFERENCES = 16
TELA_MAX_REQUEST_BODY_BYTES = 64 * 1024 * 1024
TELA_MAX_EDIT_REFERENCE_BYTES = 48 * 1024 * 1024
TELA_MAX_VIDEO_REQUEST_BODY_BYTES = 256 * 1024 * 1024
TELA_VIDEO_IMAGE_MEDIA_TYPES = frozenset(
    {"image/png", "image/jpeg", "image/webp", "image/bmp"}
)
TELA_VIDEO_AUDIO_MEDIA_TYPES = frozenset(
    {
        "audio/wav",
        "audio/x-wav",
        "audio/wave",
        "audio/mpeg",
        "audio/mp3",
        "audio/flac",
        "audio/x-flac",
        "audio/ogg",
    }
)
DEFAULT_PREFLIGHT_TIMEOUT_SECONDS = 10.0
DEFAULT_MAX_OUTPUT_BYTES = 512 * 1024 * 1024
DEFAULT_MAX_OUTPUT_FILES = 32
DEFAULT_MAX_TOTAL_OUTPUT_BYTES = 1024 * 1024 * 1024
logger = logging.getLogger(__name__)


class TelaError(RuntimeError):
    pass


class TelaPreflightError(TelaError):
    pass


class TelaSubmissionUnknown(TelaError):
    pass


@dataclass(slots=True)
class TelaImage:
    image_id: str
    url: str
    actual_size: str | None


@dataclass(slots=True)
class TelaOutputFile:
    path: Path
    filename: str
    media_type: str = "image/png"


def _is_storyboard_request(
    payload: dict[str, Any], vibe_dag_id: str | None
) -> bool:
    return (
        vibe_dag_id == storyboard.DAG_ID
        and isinstance(payload.get("_storyboard"), dict)
    )


def _is_multi_shot_request(
    payload: dict[str, Any], vibe_dag_id: str | None
) -> bool:
    """精确 Multi-shot DAG 且带自身 camera_prompt 标记的转换结果。

    Qwen 多角度分支由通用 workflow_provider 检查排除，不在此豁免。
    """
    camera_prompt = payload.get("camera_prompt")
    return (
        vibe_dag_id == design_vibe.DAG_ID
        and isinstance(camera_prompt, str)
        and bool(camera_prompt.strip())
    )


def _is_relight_request(
    payload: dict[str, Any], vibe_dag_id: str | None
) -> bool:
    """精确 Relight DAG 且带 H3 转换产物标记的请求。

    Qwen-Image-Edit-2509 分支由通用 workflow_provider 检查排除，不在此豁免。
    """
    return (
        vibe_dag_id == design_vibe.RELIGHT_DAG_ID
        and type(payload.get("relight_light_count")) is int
        and payload.get("relight_background") in ("default", "black", "white")
    )


def t2i_route_key(
    *,
    enabled: bool,
    kind: str,
    provider: str,
    payload: dict[str, Any],
    vibe_dag_id: str | None,
    workflow_provider: str | None,
    is_t2i: bool,
) -> str | None:
    is_panorama_t2i = provider == "openai" and workflow_provider == "panorama"
    if (
        not enabled
        or kind != "image"
        or (provider != "minimax" and not is_panorama_t2i)
    ):
        return None
    is_storyboard = _is_storyboard_request(payload, vibe_dag_id)
    if (
        (workflow_provider is not None and not is_storyboard and not is_panorama_t2i)
        or (vibe_dag_id is not None and not is_storyboard)
        or not is_t2i
    ):
        return None
    excluded_keys = ["erase_mask", "inpaint_canvas", "panorama_reference"]
    if not is_storyboard:
        excluded_keys.append("_storyboard")
    if any(key in payload for key in excluded_keys):
        return None
    if payload.get("n") not in (None, 1):
        return None
    prompt = payload.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        return None
    return TELA_T2I_ROUTE


def has_payload_value(payload: dict[str, Any], key: str) -> bool:
    return payload.get(key) not in (None, "", [], {})


def video_route_key(
    *,
    enabled: bool,
    kind: str,
    provider: str,
    payload: dict[str, Any],
    workflow_provider: str | None,
    workflow_mode: str,
    reference_count: int,
) -> str | None:
    if (
        not enabled
        or kind != "video"
        or provider != "minimax_v3"
        or workflow_provider is not None
    ):
        return None
    prompt = payload.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        return None
    model = payload.get("model")
    if model is not None:
        normalized = str(model).strip().lower().replace("_", "-")
        if normalized not in ("", "minimax-h3"):
            return None
    if (
        has_payload_value(payload, "reference_videos")
        or has_payload_value(payload, "video_url")
        or has_payload_value(payload, "videoContinuationPath")
    ):
        return None
    if workflow_mode == "multiframe_reference":
        return None
    if workflow_mode == "reference_to_video":
        if (
            reference_count <= 0
            or has_payload_value(payload, "first_frame_image")
            or has_payload_value(payload, "last_frame_image")
        ):
            return None
        return TELA_R2V_ROUTE
    if workflow_mode not in (
        "text_to_video",
        "image_to_video",
        "image_to_video_first_last",
    ) or reference_count:
        return None
    has_audio_refs = has_payload_value(payload, "reference_audios")
    has_first_frame = has_payload_value(payload, "first_frame_image")
    has_last_frame = has_payload_value(payload, "last_frame_image")
    if has_audio_refs:
        return None
    if has_first_frame or has_last_frame:
        return TELA_KEYFRAME_ROUTE
    return TELA_T2V_ROUTE


def edit_route_key(
    *,
    enabled: bool,
    kind: str,
    provider: str,
    payload: dict[str, Any],
    vibe_dag_id: str | None,
    workflow_provider: str | None,
    is_t2i: bool,
    reference_count: int,
) -> str | None:
    if (
        not enabled
        or kind != "image"
        or provider not in ("minimax", "nano_banana")
    ):
        return None
    is_storyboard = _is_storyboard_request(payload, vibe_dag_id)
    is_multi_shot = _is_multi_shot_request(payload, vibe_dag_id)
    is_relight = _is_relight_request(payload, vibe_dag_id)
    if (
        (workflow_provider is not None and not is_storyboard)
        or (
            vibe_dag_id is not None
            and not is_storyboard
            and not is_multi_shot
            and not is_relight
        )
        or is_t2i
    ):
        return None
    if not 1 <= reference_count <= TELA_MAX_EDIT_REFERENCES:
        return None
    excluded_keys = [
        "erase_mask",
        "inpaint_canvas",
        "panorama_reference",
        "mask",
        "mask_image",
    ]
    # 未进入 Qwen 多角度分支的 H3 引擎请求使用 H3 默认图片编辑工作流，
    # camera_prompt 只是转换器自身标记，不作为专用排除键。
    if not is_multi_shot:
        excluded_keys.append("camera_prompt")
    # H3 形态的重打光同样按普通参考图编辑进入 tela；其转换产物的灯数和背景
    # 只在本能力内放行，Qwen-2509 分支已由 workflow_provider 检查排除。
    if not is_relight:
        excluded_keys.extend(["relight_light_count", "relight_background"])
    # 未进入 Qwen 扩图分支的已放行 Nano Banana 扩图请求使用 H3 默认图片编辑工作流，
    # org_input 只是扩图分析输入，不作为专用标记排除；Qwen 分支带有
    # workflow_provider="nano_outpaint"，已由上方 workflow_provider 检查挡在 tela 之外。
    if provider != "nano_banana":
        excluded_keys.append("org_input")
    if not is_storyboard:
        excluded_keys.append("_storyboard")
    if any(key in payload for key in excluded_keys):
        return None
    if payload.get("n") not in (None, 1):
        return None
    prompt = payload.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        return None
    return TELA_EDIT_ROUTE


def enhance_route_key(
    *,
    enabled: bool,
    kind: str,
    provider: str,
    workflow_provider: str | None,
    is_t2i: bool,
    reference_count: int,
    payload: dict[str, Any],
) -> str | None:
    if (
        not enabled
        or kind != "image"
        or provider != "enhance"
        or workflow_provider is not None
        or is_t2i
        or reference_count != 1
        or payload.get("n") not in (None, 1)
    ):
        return None
    target_width = payload.get("target_width")
    target_height = payload.get("target_height")
    multiple = payload.get("multiple")
    if target_width is not None and target_height is not None:
        try:
            if int(target_width) <= 0 or int(target_height) <= 0:
                return None
        except (TypeError, ValueError, OverflowError):
            return None
    elif multiple is not None:
        try:
            if not math.isfinite(float(multiple)) or float(multiple) <= 0:
                return None
        except (TypeError, ValueError, OverflowError):
            return None
    else:
        return None
    return TELA_ENHANCE_ROUTE


def build_edit_body(
    *,
    model: Any,
    quant: Any,
    prompt: str,
    images: list[str],
    width: int | None,
    height: int | None,
    seed: int,
) -> dict[str, Any]:
    if not isinstance(model, str) or not model.strip():
        raise TelaError("tela.model 未配置")
    if not 1 <= len(images) <= TELA_MAX_EDIT_REFERENCES:
        raise TelaError("tela 图片编辑需要 1–16 张参考图")
    if (width is None) != (height is None):
        raise TelaError("tela 图片编辑宽高必须同时提供")
    body: dict[str, Any] = {
        "model": model,
        "prompt": prompt,
        "images": images,
        "seed": seed,
        "response_format": "url",
        "output_format": "png",
    }
    if width is not None and height is not None:
        body["size"] = f"{width}x{height}"
    if quant is not None:
        body["quant"] = quant
    serialized = json.dumps(
        body, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")
    if len(serialized) > TELA_MAX_REQUEST_BODY_BYTES:
        raise TelaError("tela 图片编辑请求体超过 64 MiB，请减少或压缩参考图")
    return body


def build_upscale_body(
    *,
    upscaler: Any,
    image: str,
    width: int | None,
    height: int | None,
    multiple: float | None,
) -> dict[str, Any]:
    if not isinstance(upscaler, str) or not upscaler.strip():
        raise TelaError("tela.upscaler 未配置")
    if (width is None) != (height is None):
        raise TelaError("tela 高清目标宽高必须同时提供")
    if width is not None and (width <= 0 or height is None or height <= 0):
        raise TelaError("tela 高清目标宽高无效")
    if width is None:
        if multiple is None or not math.isfinite(multiple) or multiple <= 0:
            raise TelaError("tela 高清倍数无效")
        upscaler = f"{upscaler}:x{multiple}"
    body: dict[str, Any] = {
        "images": [image],
        "upscaler": upscaler,
        "response_format": "url",
        "output_format": "png",
    }
    if width is not None and height is not None:
        body["size"] = f"{width}x{height}"
    serialized = json.dumps(
        body, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")
    if len(serialized) > TELA_MAX_REQUEST_BODY_BYTES:
        raise TelaError("tela 高清请求体超过 64 MiB，请压缩输入图")
    return body


def build_video_body(
    *,
    model: Any,
    prompt: str,
    width: int,
    height: int,
    frames: int,
    seed: int,
    audio: str,
    first_frame: str | None = None,
    last_frame: str | None = None,
    refs: list[str] | None = None,
) -> dict[str, Any]:
    if not isinstance(model, str) or not model.strip():
        raise TelaError("tela 视频模型未配置")
    if width <= 0 or height <= 0 or frames <= 1:
        raise TelaError("tela 视频尺寸或帧数无效")
    if audio not in ("generate", "none"):
        raise TelaError("tela 视频音频模式无效")
    body: dict[str, Any] = {
        "model": model,
        "prompt": prompt,
        "size": f"{width}x{height}",
        "frames": frames,
        "seed": seed,
        "audio": audio,
    }
    if first_frame is not None:
        body["first_frame"] = first_frame
    if last_frame is not None:
        body["last_frame"] = last_frame
    if refs:
        body["refs"] = refs
    try:
        serialized = json.dumps(
            body, ensure_ascii=False, separators=(",", ":"), allow_nan=False
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise TelaError("tela 视频请求体无法序列化") from exc
    if len(serialized) > TELA_MAX_VIDEO_REQUEST_BODY_BYTES:
        raise TelaError("tela 视频请求体超过 256 MiB，请压缩参考素材")
    return body


def validate_node_url(base_url: str, api_key: str | None) -> str:
    value = str(base_url).rstrip("/")
    try:
        parts = urlsplit(value)
        hostname = parts.hostname
        _ = parts.port
    except ValueError as exc:
        raise TelaPreflightError(
            "tela.base_urls 必须是有效的 http:// 或 https:// 地址"
        ) from exc
    if parts.scheme not in ("http", "https") or not hostname:
        raise TelaPreflightError("tela.base_urls 必须是有效的 http:// 或 https:// 地址")
    host = hostname.lower()
    loopback = host == "localhost"
    if not loopback:
        try:
            loopback = ipaddress.ip_address(host).is_loopback
        except ValueError:
            loopback = False
    if not loopback and not api_key:
        raise TelaPreflightError("tela 非回环地址必须配置 api_key")
    return value


def _origin(parts: Any) -> tuple[str, str, int]:
    scheme = parts.scheme.lower()
    port = parts.port or (443 if scheme == "https" else 80)
    return scheme, parts.hostname.lower(), port


class TelaPool:
    """每个 tela 进程串行执行，单节点活动容量固定为 1。"""

    def __init__(self, settings: dict[str, Any]):
        self.settings = dict(settings)
        self.enabled = settings.get("enabled", default_tela_enabled()) is True
        urls = settings.get("base_urls")
        if not isinstance(urls, list):
            urls = []
        cleaned_urls = [str(url).rstrip("/") for url in urls if str(url)]
        self.urls = cleaned_urls or [DEFAULT_TELA_BASE_URL]
        self._counter = itertools.count()
        self._lock = threading.Lock()
        self._active = {url: 0 for url in self.urls}
        self._preflight: dict[tuple[str, str], tuple[float, str | None]] = {}

    def candidates(self) -> list[str]:
        start = next(self._counter) % len(self.urls) if self.urls else 0
        ordered = self.urls[start:] + self.urls[:start]
        with self._lock:
            active = dict(self._active)
        ordered.sort(key=lambda url: active.get(url, 0))
        return ordered

    def try_acquire(self, base_url: str) -> bool:
        with self._lock:
            if self._active.get(base_url, 0) >= 1:
                return False
            self._active[base_url] = 1
            return True

    def release(self, base_url: str) -> None:
        with self._lock:
            self._active[base_url] = max(0, self._active.get(base_url, 0) - 1)

    def active_counts(self) -> dict[str, int]:
        with self._lock:
            return dict(self._active)

    def cached_preflight(
        self, base_url: str, capability: str = "image"
    ) -> tuple[bool, str | None]:
        with self._lock:
            entry = self._preflight.get((base_url, capability))
        if entry is None or entry[0] <= time.monotonic():
            return False, None
        return True, entry[1]

    def clear_preflight(self) -> None:
        with self._lock:
            self._preflight.clear()

    def cache_preflight(
        self, base_url: str, error: str | None, capability: str = "image"
    ) -> None:
        try:
            seconds = max(0.0, float(self.settings.get("preflight_cache_seconds", 30)))
        except (TypeError, ValueError):
            seconds = 30.0
        if seconds <= 0:
            return
        with self._lock:
            self._preflight[(base_url, capability)] = (
                time.monotonic() + seconds,
                error,
            )


class TelaClient:
    def __init__(self, base_url: str, settings: dict[str, Any], output_dir: Path):
        self.base_url = base_url.rstrip("/")
        self.settings = settings
        self.output_dir = output_dir
        self.api_key = settings.get("api_key")
        self.model = settings.get("model") or DEFAULT_TELA_MODEL
        self.video_model = settings.get("video_model") or DEFAULT_TELA_VIDEO_MODEL
        self.video_ref_model = (
            settings.get("video_ref_model") or DEFAULT_TELA_VIDEO_REF_MODEL
        )
        self.upscaler = settings.get("upscaler") or DEFAULT_TELA_UPSCALER
        self.quant = settings.get("quant")
        self.max_output_bytes = self._limit(
            "max_output_bytes", DEFAULT_MAX_OUTPUT_BYTES
        )
        self.max_output_files = self._limit(
            "max_output_files", DEFAULT_MAX_OUTPUT_FILES
        )
        self.max_total_output_bytes = self._limit(
            "max_total_output_bytes", DEFAULT_MAX_TOTAL_OUTPUT_BYTES
        )
        self._client: httpx.AsyncClient | None = None

    def _limit(self, key: str, default: int) -> int:
        try:
            value = int(self.settings.get(key, default))
        except (TypeError, ValueError):
            value = default
        return max(1, value)

    async def __aenter__(self) -> "TelaClient":
        timeout = httpx.Timeout(DEFAULT_PREFLIGHT_TIMEOUT_SECONDS)
        self._client = httpx.AsyncClient(
            timeout=timeout, follow_redirects=False, trust_env=False
        )
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, traceback: Any) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    @property
    def client(self) -> httpx.AsyncClient:
        if self._client is None:
            raise TelaError("tela HTTP 客户端尚未启动")
        return self._client

    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json"}
        if isinstance(self.api_key, str) and self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    async def preflight(self, capability: str = "image") -> None:
        if capability == "upscaler":
            model = self.upscaler
            setting = "upscaler"
        elif capability == "video":
            model = self.video_model
            setting = "video_model"
        elif capability == "video_ref":
            model = self.video_ref_model
            setting = "video_ref_model"
        else:
            model = self.model
            setting = "model"
        if not isinstance(model, str) or not model.strip():
            raise TelaPreflightError(f"启用 tela {capability} 接管时必须配置 {setting}")
        try:
            health = await self.client.get(
                f"{self.base_url}/health", headers=self._headers()
            )
            health.raise_for_status()
            # 加载权重期间 /health 仍返回 200（ready=false、status=loading）；
            # 旧版或精简响应可能没有这些字段，缺省时保持向后兼容。
            try:
                health_payload = health.json()
            except ValueError:
                health_payload = None
            if isinstance(health_payload, dict):
                ready_flag = health_payload.get("ready")
                status_flag = health_payload.get("status")
                if (
                    ready_flag is False
                    or health_payload.get("ok") is False
                    or (
                        isinstance(status_flag, str)
                        and status_flag not in ("ok", "ready")
                    )
                ):
                    raise TelaPreflightError(
                        f"tela /health 尚未就绪：{safe_log_detail(health_payload)}"
                    )
            response = await self.client.get(
                f"{self.base_url}/v1/models", headers=self._headers()
            )
            response.raise_for_status()
            body = response.json()
            models = body.get("data") if isinstance(body, dict) else None
            entries = {
                item["id"]: item
                for item in models
                if isinstance(item, dict) and isinstance(item.get("id"), str)
            } if isinstance(models, list) else {}
            entry = entries.get(model)
            if entry is None:
                raise TelaPreflightError(
                    f"tela /v1/models 未列出配置的 {setting}={model}"
                )
            if capability == "upscaler" and entry.get("upscaler") is not True:
                raise TelaPreflightError(
                    f"tela /v1/models 中的 {model} 不是独立 upscaler"
                )
        except TelaPreflightError:
            raise
        except (httpx.HTTPError, ValueError) as exc:
            raise TelaPreflightError(f"tela 预检失败：{exc}") from exc

    def _remaining(self, deadline: float) -> float:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TelaSubmissionUnknown("tela 生成与下载等待已超过总预算，结果未知")
        return remaining

    async def generate(
        self,
        *,
        prompt: str,
        width: int,
        height: int,
        seed: int,
        deadline: float,
    ) -> TelaImage:
        if not isinstance(self.model, str) or not self.model.strip():
            raise TelaError("tela.model 未配置")
        body: dict[str, Any] = {
            "model": self.model,
            "prompt": prompt,
            "size": f"{width}x{height}",
            "seed": seed,
            "response_format": "url",
            "output_format": "png",
        }
        if self.quant is not None:
            body["quant"] = self.quant
        return await self._create_image(
            "/v1/images/generations", body=body, deadline=deadline, operation="生成"
        )

    async def edit(
        self, *, body: dict[str, Any], deadline: float
    ) -> TelaImage:
        return await self._create_image(
            "/v1/images/edits", body=body, deadline=deadline, operation="编辑"
        )

    async def upscale(
        self, *, body: dict[str, Any], deadline: float
    ) -> TelaImage:
        return await self._create_image(
            "/v1/images/edits", body=body, deadline=deadline, operation="高清"
        )

    async def _create_image(
        self,
        endpoint: str,
        *,
        body: dict[str, Any],
        deadline: float,
        operation: str,
    ) -> TelaImage:
        try:
            response = await self.client.post(
                f"{self.base_url}{endpoint}",
                headers=self._headers(),
                json=body,
                timeout=self._remaining(deadline),
            )
        except httpx.RequestError as exc:
            raise TelaSubmissionUnknown(
                f"tela {operation}请求超时或连接中断，结果未知；不会自动重试，请检查 tela 后重新生成"
            ) from exc
        if response.status_code >= 400:
            detail = response.text[:300]
            raise TelaError(
                f"tela 图片{operation}失败（HTTP {response.status_code}）：{detail}"
            )
        try:
            payload = response.json()
            data = payload["data"]
            if not isinstance(data, list) or len(data) != 1:
                raise ValueError("data 必须恰好包含一项")
            item = data[0]
            if not isinstance(item, dict):
                raise ValueError("data[0] 必须是对象")
        except (KeyError, TypeError, ValueError) as exc:
            raise TelaError(f"tela 图片响应格式无效：{exc}") from exc

        image_url = item.get("url")
        image_id = item.get("id") or item.get("image_id")
        if image_url is not None:
            if not isinstance(image_url, str) or not image_url:
                raise TelaError("tela 图片响应 url 无效")
            if image_url.startswith("/"):
                image_url = urljoin(f"{self.base_url}/", image_url)
            parts = urlsplit(image_url)
            try:
                same_origin = _origin(parts) == _origin(urlsplit(self.base_url))
            except ValueError:
                same_origin = False
            if parts.scheme not in ("http", "https") or not same_origin:
                raise TelaError("tela 图片 URL 与配置节点不同源")
            if image_id is None:
                match = re.search(r"/v1/images/([^/]+)/content", parts.path)
                if match:
                    image_id = unquote(match.group(1))
        elif isinstance(image_id, str) and image_id:
            image_url = (
                f"{self.base_url}/v1/images/{quote(image_id, safe='')}/content"
            )
        else:
            raise TelaError("tela 图片响应缺少 url 或图片 ID")
        if not isinstance(image_id, str) or not image_id:
            raise TelaError("tela 图片响应缺少可识别的图片 ID")
        actual_size = item.get("size")
        if actual_size is None and isinstance(payload, dict):
            actual_size = payload.get("size")
        return TelaImage(
            image_id=image_id,
            url=image_url,
            actual_size=str(actual_size) if actual_size is not None else None,
        )

    async def create_video(self, body: dict[str, Any], deadline: float) -> str:
        try:
            response = await self.client.post(
                f"{self.base_url}/v1/videos",
                headers=self._headers(),
                json=body,
                timeout=self._remaining(deadline),
            )
        except httpx.RequestError as exc:
            raise TelaSubmissionUnknown(
                "tela 视频提交超时或连接中断，结果未知；不会自动重试，请检查 tela 任务"
            ) from exc
        if response.status_code >= 400:
            raise TelaError(
                f"tela 视频提交失败（HTTP {response.status_code}）：{response.text[:300]}"
            )
        try:
            payload = response.json()
            video_id = payload.get("id") or payload.get("video_id")
            if not isinstance(video_id, str) or not video_id:
                data = payload.get("data")
                if isinstance(data, dict):
                    video_id = data.get("id") or data.get("video_id")
            if not isinstance(video_id, str) or not video_id:
                raise ValueError("响应缺少视频 ID")
        except (AttributeError, TypeError, ValueError) as exc:
            raise TelaError(f"tela 视频提交响应格式无效：{exc}") from exc
        return video_id

    async def wait_video(self, video_id: str, deadline: float) -> dict[str, Any]:
        endpoint = f"{self.base_url}/v1/videos/{quote(video_id, safe='')}"
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TelaSubmissionUnknown(
                    f"tela 视频 {video_id} 等待超时，保留远端任务以便恢复"
                )
            try:
                response = await self.client.get(
                    endpoint,
                    headers=self._headers(),
                    timeout=min(10.0, remaining),
                )
            except httpx.RequestError as exc:
                logger.warning("查询 tela 视频 %s 失败，将重试：%s", video_id, exc)
            else:
                if response.status_code == 404:
                    raise TelaError(f"tela 视频任务 {video_id} 不存在或已过期")
                if response.status_code >= 400:
                    if response.status_code < 500:
                        raise TelaError(
                            f"tela 视频查询失败（HTTP {response.status_code}）："
                            f"{response.text[:300]}"
                        )
                    logger.warning(
                        "tela 视频 %s 查询返回 HTTP %s，将重试",
                        video_id,
                        response.status_code,
                    )
                else:
                    try:
                        job = response.json()
                        status = str(job.get("status", "")).strip().lower()
                    except (ValueError, AttributeError) as exc:
                        raise TelaError(f"tela 视频状态响应无效：{exc}") from exc
                    if status in ("completed", "succeeded", "success"):
                        return job
                    if status in ("failed", "cancelled", "canceled"):
                        error = job.get("error")
                        if isinstance(error, dict):
                            detail = (
                                error.get("message")
                                or error.get("detail")
                                or json.dumps(error, ensure_ascii=False)
                            )
                        else:
                            detail = str(error or job.get("message") or status)
                        raise TelaError(f"tela 视频生成失败：{detail[:500]}")
                    if status not in ("queued", "pending", "in_progress", "running"):
                        raise TelaError(f"tela 视频状态无法识别：{status or '<empty>'}")
            await asyncio.sleep(min(2.0, max(0.0, deadline - time.monotonic())))

    async def delete_video(self, video_id: str, deadline: float) -> None:
        response = await self.client.delete(
            f"{self.base_url}/v1/videos/{quote(video_id, safe='')}",
            headers=self._headers(),
            timeout=self._remaining(deadline),
        )
        if response.status_code >= 400 and response.status_code != 404:
            raise TelaError(
                f"tela 视频删除失败（HTTP {response.status_code}）：{response.text[:300]}"
            )

    async def download(
        self, image: TelaImage, deadline: float
    ) -> TelaOutputFile:
        return await self._download_output(
            image.url,
            deadline,
            resource="图片",
            suffix=".png",
            filename=f"tela-{image.image_id}.png",
        )

    async def download_video(
        self, video_id: str, deadline: float
    ) -> TelaOutputFile:
        return await self._download_output(
            f"{self.base_url}/v1/videos/{quote(video_id, safe='')}/content",
            deadline,
            resource="视频",
            suffix=".mp4",
            filename=f"tela-{video_id}.mp4",
            media_type="video/mp4",
        )

    async def _download_output(
        self,
        url: str,
        deadline: float,
        *,
        resource: str,
        suffix: str,
        filename: str,
        media_type: str = "image/png",
    ) -> TelaOutputFile:
        if self.max_total_output_bytes < 1:
            raise TelaError("tela 输出总大小限制小于 1")
        temp_path: Path | None = None
        limit = min(self.max_output_bytes, self.max_total_output_bytes)
        try:
            async with self.client.stream(
                "GET",
                url,
                headers=self._headers(),
                timeout=self._remaining(deadline),
            ) as response:
                response.raise_for_status()
                content_length = response.headers.get("content-length")
                if content_length:
                    try:
                        declared = int(content_length)
                    except ValueError:
                        declared = 0
                    if declared > limit:
                        raise TelaError(f"tela {resource}超过输出大小限制")
                with open(
                    self.output_dir / f".tela-download-{time.time_ns()}.tmp", "wb"
                ) as handle:
                    temp_path = Path(handle.name)
                    total = 0
                    async for chunk in response.aiter_bytes():
                        total += len(chunk)
                        if total > limit:
                            raise TelaError(f"tela {resource}超过输出大小限制")
                        handle.write(chunk)
                    if total == 0:
                        raise TelaError(f"tela 下载到空{resource}")
            final_path = temp_path.with_suffix(suffix)
            temp_path.replace(final_path)
            temp_path = None
            return TelaOutputFile(
                path=final_path, filename=filename, media_type=media_type
            )
        except httpx.HTTPError as exc:
            raise TelaError(f"tela {resource}下载失败：{exc}") from exc
        finally:
            if temp_path is not None:
                try:
                    temp_path.unlink(missing_ok=True)
                except OSError:
                    logger.warning("清理未完成的 tela 下载失败：%s", temp_path)
