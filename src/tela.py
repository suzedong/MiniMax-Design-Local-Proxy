from __future__ import annotations

import ipaddress
import itertools
import json
import logging
import re
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote, urljoin, urlsplit

import httpx

TELA_T2I_ROUTE = "image.t2i"
TELA_EDIT_ROUTE = "image.edit"
TELA_MAX_EDIT_REFERENCES = 16
TELA_MAX_REQUEST_BODY_BYTES = 64 * 1024 * 1024
TELA_MAX_EDIT_REFERENCE_BYTES = 48 * 1024 * 1024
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
    if not enabled or kind != "image" or provider != "minimax":
        return None
    if workflow_provider is not None or vibe_dag_id is not None or not is_t2i:
        return None
    if any(
        key in payload
        for key in ("_storyboard", "erase_mask", "inpaint_canvas", "panorama_reference")
    ):
        return None
    if payload.get("n") not in (None, 1):
        return None
    prompt = payload.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        return None
    return TELA_T2I_ROUTE


def edit_route_key(
    *,
    enabled: bool,
    image_edit_enabled: bool,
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
        or not image_edit_enabled
        or kind != "image"
        or provider != "minimax"
    ):
        return None
    if workflow_provider is not None or vibe_dag_id is not None or is_t2i:
        return None
    if not 1 <= reference_count <= TELA_MAX_EDIT_REFERENCES:
        return None
    if any(
        key in payload
        for key in (
            "_storyboard",
            "erase_mask",
            "inpaint_canvas",
            "panorama_reference",
            "mask",
            "mask_image",
            "org_input",
        )
    ):
        return None
    if payload.get("n") not in (None, 1):
        return None
    prompt = payload.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        return None
    return TELA_EDIT_ROUTE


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
        self.enabled = settings.get("enabled") is True
        self.image_edit_enabled = settings.get("image_edit_enabled") is True
        urls = settings.get("base_urls")
        if not isinstance(urls, list):
            urls = []
        self.urls = [str(url).rstrip("/") for url in urls if str(url)]
        self._counter = itertools.count()
        self._lock = threading.Lock()
        self._active = {url: 0 for url in self.urls}
        self._preflight: dict[str, tuple[float, str | None]] = {}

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

    def cached_preflight(self, base_url: str) -> tuple[bool, str | None]:
        with self._lock:
            entry = self._preflight.get(base_url)
        if entry is None or entry[0] <= time.monotonic():
            return False, None
        return True, entry[1]

    def cache_preflight(self, base_url: str, error: str | None) -> None:
        try:
            seconds = max(0.0, float(self.settings.get("preflight_cache_seconds", 30)))
        except (TypeError, ValueError):
            seconds = 30.0
        if seconds <= 0:
            return
        with self._lock:
            self._preflight[base_url] = (time.monotonic() + seconds, error)


class TelaClient:
    def __init__(self, base_url: str, settings: dict[str, Any], output_dir: Path):
        self.base_url = base_url.rstrip("/")
        self.settings = settings
        self.output_dir = output_dir
        self.api_key = settings.get("api_key")
        self.model = settings.get("model")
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
        self._client = httpx.AsyncClient(timeout=timeout, follow_redirects=False)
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

    async def preflight(self) -> None:
        if not isinstance(self.model, str) or not self.model.strip():
            raise TelaPreflightError("启用 tela 时必须配置 model")
        try:
            health = await self.client.get(
                f"{self.base_url}/health", headers=self._headers()
            )
            health.raise_for_status()
            response = await self.client.get(
                f"{self.base_url}/v1/models", headers=self._headers()
            )
            response.raise_for_status()
            body = response.json()
            models = body.get("data") if isinstance(body, dict) else None
            ids = {
                item.get("id")
                for item in models
                if isinstance(item, dict) and isinstance(item.get("id"), str)
            } if isinstance(models, list) else set()
            if self.model not in ids:
                raise TelaPreflightError(
                    f"tela /v1/models 未列出配置的 model={self.model}"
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

    async def download(
        self, image: TelaImage, deadline: float
    ) -> TelaOutputFile:
        if self.max_total_output_bytes < 1:
            raise TelaError("tela 输出总大小限制小于 1")
        temp_path: Path | None = None
        try:
            async with self.client.stream(
                "GET",
                image.url,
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
                    if declared > min(
                        self.max_output_bytes, self.max_total_output_bytes
                    ):
                        raise TelaError("tela 图片超过输出大小限制")
                with open(
                    self.output_dir / f".tela-download-{time.time_ns()}.tmp", "wb"
                ) as handle:
                    temp_path = Path(handle.name)
                    total = 0
                    async for chunk in response.aiter_bytes():
                        total += len(chunk)
                        if total > min(
                            self.max_output_bytes, self.max_total_output_bytes
                        ):
                            raise TelaError("tela 图片超过输出大小限制")
                        handle.write(chunk)
                    if total == 0:
                        raise TelaError("tela 下载到空图片")
            final_path = temp_path.with_suffix(".png")
            temp_path.replace(final_path)
            temp_path = None
            return TelaOutputFile(path=final_path, filename=f"tela-{image.image_id}.png")
        except httpx.HTTPError as exc:
            raise TelaError(f"tela 图片下载失败：{exc}") from exc
        finally:
            if temp_path is not None:
                try:
                    temp_path.unlink(missing_ok=True)
                except OSError:
                    logger.warning("清理未完成的 tela 下载失败：%s", temp_path)
