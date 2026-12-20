from __future__ import annotations

import asyncio
import base64
import io
import ipaddress
import itertools
import json
import logging
import mimetypes
import socket
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable
from urllib.parse import unquote, urljoin, urlparse

import httpx
import imageio_ffmpeg
from PIL import Image

from proxy_logging import safe_log_path

logger = logging.getLogger("h3-comfy-proxy.comfy")

INPUT_REDIRECT_STATUSES = {301, 302, 303, 307, 308}
MAX_INPUT_REDIRECTS = 5
OUTPUT_WRITE_BUFFER_BYTES = 1024 * 1024
ERROR_DETAIL_BYTES = 2000


async def _read_error_detail(response: httpx.Response) -> str:
    """只保留有限错误正文；调用方负责关闭流式响应。"""
    detail = bytearray()
    async for chunk in response.aiter_bytes():
        remaining = ERROR_DETAIL_BYTES - len(detail)
        if remaining <= 0:
            break
        detail.extend(chunk[:remaining])
        if len(detail) >= ERROR_DETAIL_BYTES:
            break
    return detail.decode("utf-8", errors="replace")


class ComfyUIError(RuntimeError):
    pass


class ComfyUIExecutionError(ComfyUIError):
    pass


class ComfyUIPreflightError(ComfyUIError):
    """实例空闲但兼容性/模型预检未通过；与实例全忙区分，用于非 H3 工作流降级 H3。"""
    pass


class ComfyUISubmissionUnknown(ComfyUIError):
    pass


class _ComfyBudgetExceeded(ComfyUIError):
    pass


def _exception_detail(exc: BaseException) -> str:
    return str(exc).strip() or type(exc).__name__


@dataclass(slots=True)
class ComfyFile:
    filename: str
    path: Path
    media_type: str


class ComfyUIInstancePool:
    """按实例活动任务数选择实例；同一任务始终使用同一个实例。"""

    def __init__(self, settings: dict[str, Any]):
        self.settings = dict(settings)
        urls = settings.get("base_urls")
        if urls is None:
            urls = [settings.get("base_url", "")]
        if not isinstance(urls, list) or not urls:
            raise ComfyUIError("config.yaml 的 comfyui.base_urls 至少要配置一个实例")
        self.urls = [str(url).rstrip("/") for url in urls]
        invalid = [
            url for url in self.urls if not url.startswith(("http://", "https://"))
        ]
        if invalid:
            raise ComfyUIError(
                "config.yaml 的 comfyui.base_urls 必须是 http:// 或 https:// 地址："
                + "、".join(invalid)
            )
        self._counter = itertools.count()
        self._lock = threading.Lock()
        self._active: dict[str, int] = {url: 0 for url in self.urls}

    def candidates(self) -> list[dict[str, Any]]:
        """按活动任务数升序返回实例候选，平局沿用轮询起点顺序；只推进一次轮询计数。"""
        start = next(self._counter) % len(self.urls)
        ordered = self.urls[start:] + self.urls[:start]
        with self._lock:
            active = dict(self._active)
        ordered.sort(key=lambda url: active.get(url, 0))
        result: list[dict[str, Any]] = []
        for base_url in ordered:
            settings = dict(self.settings)
            settings["base_url"] = base_url
            result.append(settings)
        return result

    def acquire(self, base_url: str) -> None:
        """登记任务占用某个实例，用于后续候选排序。"""
        key = str(base_url).rstrip("/")
        with self._lock:
            self._active[key] = self._active.get(key, 0) + 1

    def try_acquire_idle(self, base_url: str) -> bool:
        """仅当实例当前没有活动任务时原子占用；已有活动任务或未知实例返回 False。"""
        key = str(base_url).rstrip("/")
        with self._lock:
            if key not in self._active or self._active[key] != 0:
                return False
            self._active[key] = 1
            return True

    def release(self, base_url: str) -> None:
        """释放任务占用；重复释放不会让计数低于 0。"""
        key = str(base_url).rstrip("/")
        with self._lock:
            self._active[key] = max(0, self._active.get(key, 0) - 1)

    def active_counts(self) -> dict[str, int]:
        """返回各实例当前活动任务数快照，供健康检查观察负载分布。"""
        with self._lock:
            return dict(self._active)


async def extract_last_frame(source_path: Path) -> str:
    if source_path.stat().st_size == 0:
        raise ComfyUIError("续片源视频为空")

    command = [
        imageio_ffmpeg.get_ffmpeg_exe(),
        "-hide_banner",
        "-loglevel",
        "error",
        "-sseof",
        "-0.1",
        "-i",
        str(source_path),
        "-frames:v",
        "1",
        "-f",
        "image2pipe",
        "-vcodec",
        "png",
        "-",
    ]
    try:
        process = await asyncio.create_subprocess_exec(
            *command,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except OSError as exc:
        raise ComfyUIError(f"提取续片视频末帧失败：{exc}") from exc

    try:
        stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=120)
    except BaseException as exc:
        if process.returncode is None:
            try:
                process.kill()
            except ProcessLookupError:
                pass
        try:
            # kill/reap 清理不能被再次取消打断，否则可能留下僵尸进程。
            await asyncio.shield(process.communicate())
        except ProcessLookupError:
            pass
        if isinstance(exc, asyncio.TimeoutError):
            raise ComfyUIError("提取续片视频末帧失败：FFmpeg 超过 120 秒") from exc
        raise
    if process.returncode != 0 or not stdout:
        detail = stderr.decode("utf-8", errors="replace")[-1000:]
        raise ComfyUIError(f"提取续片视频末帧失败：{detail or 'FFmpeg 未输出图片'}")
    return "data:image/png;base64," + base64.b64encode(stdout).decode("ascii")


def image_dimensions_from_bytes(data: bytes) -> tuple[int, int] | None:
    """读取图片字节的显示宽高（应用 EXIF 方向），无法解析时返回 None。"""
    try:
        with Image.open(io.BytesIO(data)) as image:
            width, height = image.size
            orientation = image.getexif().get(0x0112)
    except Exception:
        return None
    if orientation in (5, 6, 7, 8):
        width, height = height, width
    if width <= 0 or height <= 0:
        return None
    return int(width), int(height)


def _dimensions_from_data_url(data_url: str) -> tuple[int, int] | None:
    if not isinstance(data_url, str) or not data_url.startswith("data:"):
        return None
    _, _, payload = data_url.partition(",")
    if not payload:
        return None
    try:
        data = base64.b64decode(payload)
    except Exception:
        return None
    return image_dimensions_from_bytes(data)


class ComfyUIClient:
    def __init__(self, settings: dict[str, Any]):
        self.task_id: str | None = None
        self.base_url = str(settings.get("base_url", "")).rstrip("/")
        if not self.base_url.startswith(("http://", "https://")):
            raise ComfyUIError("请先在 config.yaml 中填写有效的 ComfyUI 局域网地址")
        self.poll_interval = float(settings.get("poll_interval_seconds", 2))
        self.max_wait = float(settings.get("max_wait_seconds", 1800))
        self.max_image_bytes = int(settings.get("max_image_bytes", 33554432))
        self.max_video_bytes = int(settings.get("max_video_bytes", 134217728))
        self.max_audio_bytes = int(settings.get("max_audio_bytes", 33554432))
        self.max_total_asset_bytes = int(
            settings.get("max_total_asset_bytes", 201326592)
        )
        self.max_output_bytes = int(settings.get("max_output_bytes", 536870912))
        self.max_output_files = int(settings.get("max_output_files", 32))
        self.max_total_output_bytes = int(
            settings.get("max_total_output_bytes", 1073741824)
        )
        self.poll_error_grace = float(settings.get("poll_error_grace_seconds", 60))
        self.missing_prompt_seconds = float(
            settings.get("missing_prompt_seconds", 30)
        )
        self.input_download_retries = max(
            0, int(settings.get("input_download_retries", 2))
        )
        self.input_download_retry_backoff = float(
            settings.get("input_download_retry_backoff_seconds", 0.5)
        )
        self.allow_private_inputs = bool(settings.get("allow_private_inputs", False))
        self.allow_comfyui_input_host = bool(
            settings.get("allow_comfyui_input_host", True)
        )
        raw_allowed_hosts = settings.get("allowed_input_hosts", [])
        if not isinstance(raw_allowed_hosts, list) or not all(
            isinstance(item, str) and item.strip() for item in raw_allowed_hosts
        ):
            raise ComfyUIError("comfyui.allowed_input_hosts 必须是主机名字符串列表")
        self.allowed_input_hosts = {
            self._normalize_input_host(item) for item in raw_allowed_hosts
        }
        self.output_download_retries = max(
            0, int(settings.get("output_download_retries", 2))
        )
        self.output_download_retry_backoff = float(
            settings.get("output_download_retry_backoff_seconds", 0.5)
        )
        self._asset_bytes = 0
        self.request_timeout = float(settings.get("request_timeout_seconds", 60))
        self._client = httpx.AsyncClient(
            base_url=self.base_url,
            timeout=httpx.Timeout(self.request_timeout, connect=10),
            trust_env=False,
        )

    async def __aenter__(self) -> "ComfyUIClient":
        return self

    async def __aexit__(self, *_: Any) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        await self._client.aclose()

    @staticmethod
    def _normalize_input_host(value: str) -> str:
        raw = value.strip()
        try:
            return ipaddress.ip_address(
                raw.split("%", 1)[0].rstrip(".")
            ).compressed.lower()
        except ValueError:
            pass
        parsed = urlparse(raw if "://" in raw else "//" + raw.split("/", 1)[0])
        host = (parsed.hostname or "").rstrip(".").lower()
        if not host:
            raise ComfyUIError(f"无效的素材主机允许项：{value}")
        return host

    async def _validate_input_url(self, url: str) -> None:
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ComfyUIError("素材地址仅支持 HTTP/HTTPS")
        if parsed.username is not None or parsed.password is not None:
            raise ComfyUIError("素材地址不得包含用户名或密码")
        host = self._normalize_input_host(parsed.hostname)
        comfy_host = self._normalize_input_host(urlparse(self.base_url).hostname or "")
        if host in self.allowed_input_hosts:
            return
        if self.allowed_input_hosts and host != comfy_host:
            raise ComfyUIError(f"素材主机不在允许列表中：{host}")
        if self.allow_private_inputs:
            return
        if host == comfy_host and self.allow_comfyui_input_host:
            return

        try:
            address = ipaddress.ip_address(host.split("%", 1)[0])
            addresses = [address]
        except ValueError:
            try:
                infos = await asyncio.to_thread(
                    socket.getaddrinfo, host, None, 0, socket.SOCK_STREAM
                )
            except OSError as exc:
                raise ComfyUIError(f"无法解析素材主机 {host}：{exc}") from exc
            addresses = []
            for info in infos:
                try:
                    addresses.append(ipaddress.ip_address(info[4][0].split("%", 1)[0]))
                except ValueError:
                    continue
        if not addresses or any(not address.is_global for address in addresses):
            raise ComfyUIError(
                f"素材主机 {host} 解析到私网、回环或其他非公共地址；"
                "如确属可信素材，请显式配置 allowed_input_hosts 或 allow_private_inputs"
            )

    @staticmethod
    def _remaining(deadline: float) -> float:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise _ComfyBudgetExceeded("ComfyUI 任务总等待时间已超时")
        return remaining

    async def _with_deadline(
        self, operation: Callable[[], Any], deadline: float | None
    ) -> Any:
        if deadline is None:
            return await operation()
        remaining = self._remaining(deadline)
        try:
            return await asyncio.wait_for(operation(), timeout=remaining)
        except TimeoutError as exc:
            raise _ComfyBudgetExceeded("ComfyUI 任务总等待时间已超时") from exc

    async def _sleep_with_deadline(
        self, delay: float, deadline: float | None
    ) -> None:
        if deadline is None:
            await asyncio.sleep(delay)
            return
        await asyncio.sleep(min(delay, self._remaining(deadline)))
        self._remaining(deadline)

    def _log_api_result(
        self,
        method: str,
        url: str,
        duration_ms: int,
        *,
        status: int | None = None,
        error: str | None = None,
    ) -> None:
        path = safe_log_path(url)
        is_poll = method.upper() == "GET" and (
            path == "/queue" or path == "/history" or path.startswith("/history/")
        )
        level = logging.DEBUG if is_poll else logging.INFO
        if not is_poll and (error is not None or (status is not None and status >= 400)):
            level = logging.WARNING
        logger.log(
            level,
            "ComfyUI API task_id=%s instance=%s method=%s path=%s status=%s "
            "duration_ms=%d%s",
            self.task_id or "-",
            self.base_url,
            method.upper(),
            path,
            status if status is not None else "-",
            duration_ms,
            f" error={error}" if error else "",
        )

    async def _send_request(
        self,
        method: str,
        url: str,
        *,
        timeout: float | None = None,
        deadline: float | None = None,
        stream: bool = False,
        **kwargs: Any,
    ) -> httpx.Response:
        effective_timeout = self.request_timeout if timeout is None else timeout
        if deadline is not None:
            effective_timeout = min(effective_timeout, self._remaining(deadline))
        if timeout is not None or deadline is not None:
            kwargs["timeout"] = httpx.Timeout(
                effective_timeout, connect=min(10, effective_timeout)
            )
        started = time.monotonic()
        try:
            if stream:
                request = self._client.build_request(method, url, **kwargs)
                response = await self._with_deadline(
                    lambda: self._client.send(request, stream=True), deadline
                )
            else:
                response = await self._with_deadline(
                    lambda: self._client.request(method, url, **kwargs), deadline
                )
        except Exception as exc:
            self._log_api_result(
                method,
                url,
                round((time.monotonic() - started) * 1000),
                error=type(exc).__name__,
            )
            raise
        self._log_api_result(
            method,
            url,
            round((time.monotonic() - started) * 1000),
            status=response.status_code,
        )
        return response

    async def _request(
        self,
        method: str,
        url: str,
        *,
        timeout: float | None = None,
        deadline: float | None = None,
        **kwargs: Any,
    ) -> httpx.Response:
        try:
            response = await self._send_request(
                method,
                url,
                timeout=timeout,
                deadline=deadline,
                stream=True,
                **kwargs,
            )
            try:
                if response.is_error:
                    detail = await self._with_deadline(
                        lambda: _read_error_detail(response), deadline
                    )
                    raise ComfyUIError(
                        f"ComfyUI 返回 HTTP {response.status_code}"
                        f"（{method} {url}）：{detail}"
                    )
                await self._with_deadline(response.aread, deadline)
                return response
            finally:
                await response.aclose()
        except httpx.HTTPError as exc:
            raise ComfyUIError(
                f"请求 ComfyUI 失败（{self.base_url}）：{_exception_detail(exc)}"
            ) from exc

    async def object_info(self) -> dict[str, Any]:
        response = await self._request("GET", "/object_info")
        try:
            data = response.json()
        except ValueError as exc:
            raise ComfyUIError("ComfyUI /object_info 返回了非 JSON 响应") from exc
        if not isinstance(data, dict):
            raise ComfyUIError("ComfyUI /object_info 响应必须是 JSON 对象")
        return data

    def _asset_profile(self, asset_kind: str) -> tuple[str, str, str, int]:
        profiles = {
            "image": ("图片", "image/png", ".png", self.max_image_bytes),
            "video": ("视频", "video/mp4", ".mp4", self.max_video_bytes),
            "audio": ("音频", "audio/mpeg", ".mp3", self.max_audio_bytes),
        }
        try:
            return profiles[asset_kind]
        except KeyError as exc:
            raise ComfyUIError(f"不支持的输入资产类型：{asset_kind}") from exc

    def _check_asset_size(self, size: int, asset_kind: str) -> None:
        label, _, _, limit = self._asset_profile(asset_kind)
        if size > limit:
            raise ComfyUIError(
                f"{label}大小 {size} 字节，超过单文件上限 {limit} 字节"
            )
        if self._asset_bytes + size > self.max_total_asset_bytes:
            raise ComfyUIError(
                f"任务输入资产累计超过 {self.max_total_asset_bytes} 字节上限"
            )

    @staticmethod
    def _check_audio_media_type(asset_kind: str, media_type: str) -> None:
        if asset_kind != "audio":
            return
        normalized = media_type.split(";", 1)[0].strip().lower()
        if not normalized or normalized.startswith("audio/") or normalized in {
            "application/octet-stream",
            "binary/octet-stream",
        }:
            return
        raise ComfyUIError(f"参考音频响应类型不支持：{normalized}")

    @staticmethod
    def _new_input_path() -> Path:
        with tempfile.NamedTemporaryFile(
            prefix="h3-input-", suffix=".part", delete=False
        ) as temporary:
            return Path(temporary.name)

    @staticmethod
    def _discard_input(path: Path) -> None:
        try:
            path.unlink(missing_ok=True)
        except OSError as exc:
            logger.warning("清理输入素材临时文件失败：%s", exc)

    def _write_data_url(self, encoded: str, path: Path, asset_kind: str) -> int:
        written = 0
        with path.open("wb") as output:
            for offset in range(0, len(encoded), 65536):
                decoded = base64.b64decode(
                    encoded[offset : offset + 65536], validate=True
                )
                self._check_asset_size(written + len(decoded), asset_kind)
                output.write(decoded)
                written += len(decoded)
        return written

    async def _fetch_data_url(
        self,
        source: str,
        asset_kind: str,
        label: str,
        default_media_type: str,
        default_extension: str,
    ) -> tuple[ComfyFile, int]:
        path = self._new_input_path()
        try:
            try:
                header, encoded = source.split(",", 1)
                media_type = header[5:].split(";", 1)[0] or default_media_type
                self._check_audio_media_type(asset_kind, media_type)
                written = await asyncio.to_thread(
                    self._write_data_url, encoded, path, asset_kind
                )
            except (ValueError, TypeError) as exc:
                raise ComfyUIError(f"无法解析{label} data URL") from exc
            filename = (
                f"{asset_kind}"
                f"{mimetypes.guess_extension(media_type) or default_extension}"
            )
            file = ComfyFile(filename=filename, path=path, media_type=media_type)
            return file, written
        except BaseException:
            await asyncio.to_thread(self._discard_input, path)
            raise

    @staticmethod
    def _input_redirect_target(
        response: httpx.Response, label: str, redirect_count: int
    ) -> str:
        location = response.headers.get("location", "").strip()
        if not location:
            raise ComfyUIError(
                f"{label}下载收到 HTTP {response.status_code}，但缺少 Location"
            )
        if redirect_count >= MAX_INPUT_REDIRECTS:
            raise ComfyUIError(f"{label}下载重定向超过 {MAX_INPUT_REDIRECTS} 跳上限")
        target = urljoin(str(response.url), location)
        parsed = urlparse(target)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ComfyUIError(
                f"{label}下载重定向仅支持 HTTP/HTTPS：{target[:120]}"
            )
        return target

    async def _input_response_error(
        self, response: httpx.Response, label: str
    ) -> str | None:
        if 300 <= response.status_code < 400:
            raise ComfyUIError(
                f"{label}下载返回不支持的重定向 HTTP {response.status_code}"
            )
        if not response.is_error:
            return None
        message = await _read_error_detail(response)
        if response.status_code >= 500:
            return f"HTTP {response.status_code}：{message}"
        raise ComfyUIError(
            f"{label}下载返回 HTTP {response.status_code}：{message}"
        )

    async def _write_input_response(
        self, response: httpx.Response, path: Path, asset_kind: str
    ) -> tuple[str, int]:
        response_media_type = response.headers.get("content-type", "")
        self._check_audio_media_type(asset_kind, response_media_type)
        try:
            declared = int(response.headers.get("content-length", ""))
        except ValueError:
            declared = -1
        if declared >= 0:
            self._check_asset_size(declared, asset_kind)
        written = 0
        write_buffer = bytearray()
        with path.open("wb") as output:
            async for chunk in response.aiter_bytes():
                self._check_asset_size(written + len(chunk), asset_kind)
                written += len(chunk)
                remaining = memoryview(chunk)
                while remaining:
                    take = min(
                        len(remaining),
                        OUTPUT_WRITE_BUFFER_BYTES - len(write_buffer),
                    )
                    write_buffer.extend(remaining[:take])
                    remaining = remaining[take:]
                    if len(write_buffer) >= OUTPUT_WRITE_BUFFER_BYTES:
                        data = bytes(write_buffer)
                        write_buffer.clear()
                        await asyncio.to_thread(output.write, data)
            if write_buffer:
                data = bytes(write_buffer)
                write_buffer.clear()
                await asyncio.to_thread(output.write, data)
        media_type = response.headers.get("content-type", "").split(";", 1)[0]
        return media_type, written

    async def _fetch(
        self, source: Any, asset_kind: str, *, count_asset: bool = True
    ) -> ComfyFile:
        label, default_media_type, default_extension, _ = self._asset_profile(
            asset_kind
        )
        if isinstance(source, dict):
            source = source.get("url") or source.get("download_url")
        if not isinstance(source, str) or not source:
            raise ComfyUIError(f"{label}引用必须是 URL、data URL 或包含 url 的对象")

        if source.startswith("data:"):
            file, written = await self._fetch_data_url(
                source,
                asset_kind,
                label,
                default_media_type,
                default_extension,
            )
            if count_asset:
                self._asset_bytes += written
            return file

        if source.startswith("//"):
            source = "https:" + source
        if not source.startswith(("http://", "https://")):
            raise ComfyUIError(f"不支持的{label}引用：{source[:120]}")

        attempts = self.input_download_retries + 1
        last_error = ""
        for attempt in range(attempts):
            path = self._new_input_path()
            written = 0
            media_type = ""
            retryable = False
            current_url = source
            try:
                for redirect_count in range(MAX_INPUT_REDIRECTS + 1):
                    await self._validate_input_url(current_url)
                    async with self._client.stream("GET", current_url) as response:
                        if response.status_code in INPUT_REDIRECT_STATUSES:
                            current_url = self._input_redirect_target(
                                response, label, redirect_count
                            )
                            continue
                        response_error = await self._input_response_error(
                            response, label
                        )
                        if response_error is None:
                            media_type, written = await self._write_input_response(
                                response, path, asset_kind
                            )
                        else:
                            last_error = response_error
                            retryable = True
                        break
                if not retryable:
                    filename = Path(unquote(urlparse(source).path)).name or asset_kind
                    if not Path(filename).suffix:
                        filename += (
                            mimetypes.guess_extension(media_type) or default_extension
                        )
                    file = ComfyFile(
                        filename=filename, path=path, media_type=media_type
                    )
                    if count_asset:
                        self._asset_bytes += written
                    return file
            except httpx.HTTPError as exc:
                last_error = str(exc)
                retryable = True
            except BaseException:
                await asyncio.to_thread(self._discard_input, path)
                raise
            await asyncio.to_thread(self._discard_input, path)
            if attempt + 1 >= attempts:
                raise ComfyUIError(f"下载{label}失败：{last_error}")
            logger.warning(
                "下载%s失败（第 %d/%d 次）：%s，稍后重试",
                label,
                attempt + 1,
                attempts,
                last_error,
            )
            await asyncio.sleep(self.input_download_retry_backoff * (attempt + 1))

        raise ComfyUIError(f"下载{label}失败：{last_error}")

    async def fetch_image_with_media_type(
        self, source: Any, *, count_asset: bool = False
    ) -> tuple[bytes, str]:
        asset = await self._fetch(source, "image", count_asset=count_asset)
        try:
            data = await asyncio.to_thread(asset.path.read_bytes)
            media_type = asset.media_type.split(";", 1)[0].strip().lower()
            if not media_type.startswith("image/"):
                media_type = "image/png"
            return data, media_type
        finally:
            await asyncio.to_thread(self._discard_input, asset.path)

    async def fetch_audio_with_media_type(
        self, source: Any, *, count_asset: bool = False
    ) -> tuple[bytes, str]:
        asset = await self._fetch(source, "audio", count_asset=count_asset)
        try:
            data = await asyncio.to_thread(asset.path.read_bytes)
            media_type = asset.media_type.split(";", 1)[0].strip().lower()
            if not media_type.startswith("audio/") or media_type == "audio/octet-stream":
                guessed, _ = mimetypes.guess_type(asset.filename)
                if guessed and guessed.startswith("audio/"):
                    media_type = guessed
            return data, media_type
        finally:
            await asyncio.to_thread(self._discard_input, asset.path)

    async def fetch_image_bytes(self, source: Any) -> bytes:
        """读取图片用于代理内部分析；后续上传仍按原素材计入总限额。"""
        data, _ = await self.fetch_image_with_media_type(source)
        return data

    async def extract_last_frame(self, source: Any) -> str:
        asset = await self._fetch(source, "video")
        try:
            return await extract_last_frame(asset.path)
        finally:
            await asyncio.to_thread(self._discard_input, asset.path)

    async def probe_image_dimensions(self, source: Any) -> tuple[int, int] | None:
        """探测参考图宽高，仅用于推导比例，不重复计入素材累计总量。"""
        try:
            data, _ = await self.fetch_image_with_media_type(source, count_asset=False)
        except Exception as exc:
            logger.debug("探测图片尺寸失败：%s", exc)
            return None
        return await asyncio.to_thread(image_dimensions_from_bytes, data)

    async def probe_video_dimensions(self, source: Any) -> tuple[int, int] | None:
        """探测参考视频末帧宽高，失败或无法解码时返回 None。"""
        try:
            asset = await self._fetch(source, "video", count_asset=False)
        except Exception as exc:
            logger.debug("获取参考视频失败：%s", exc)
            return None
        try:
            frame = await extract_last_frame(asset.path)
        except Exception as exc:
            logger.debug("提取参考视频末帧失败：%s", exc)
            return None
        finally:
            await asyncio.to_thread(self._discard_input, asset.path)
        return await asyncio.to_thread(_dimensions_from_data_url, frame)

    async def _upload(self, source: Any, asset_kind: str) -> str:
        label, _, _, _ = self._asset_profile(asset_kind)
        asset = await self._fetch(source, asset_kind)
        filename = f"{uuid.uuid4().hex}_{Path(asset.filename).name}"
        try:
            with asset.path.open("rb") as input_file:
                response = await self._request(
                    "POST",
                    "/upload/image",
                    files={
                        "image": (
                            filename,
                            input_file,
                            asset.media_type or "application/octet-stream",
                        )
                    },
                    data={"overwrite": "true", "type": "input", "subfolder": ""},
                )
        finally:
            await asyncio.to_thread(self._discard_input, asset.path)
        try:
            uploaded = response.json()
        except ValueError as exc:
            raise ComfyUIError(f"ComfyUI 上传{label}后返回了非 JSON 响应") from exc
        name = uploaded.get("name")
        if not name:
            raise ComfyUIError(f"ComfyUI 上传{label}响应缺少 name：{uploaded}")
        subfolder = uploaded.get("subfolder", "")
        return f"{subfolder}/{name}" if subfolder else name

    async def upload_image(self, source: Any) -> str:
        return await self._upload(source, "image")

    async def upload_video(self, source: Any) -> str:
        return await self._upload(source, "video")

    async def upload_audio(self, source: Any) -> str:
        return await self._upload(source, "audio")

    async def submit(
        self, workflow: dict[str, Any], client_id: str, *, deadline: float | None = None
    ) -> str:
        try:
            response = await self._send_request(
                "POST",
                "/prompt",
                deadline=deadline,
                json={"prompt": workflow, "client_id": client_id},
            )
        except _ComfyBudgetExceeded as exc:
            raise ComfyUISubmissionUnknown(
                f"/prompt 超过任务总等待预算，提交结果未知：{exc}"
            ) from exc
        except httpx.TimeoutException as exc:
            raise ComfyUISubmissionUnknown(
                f"/prompt 请求超时，提交结果未知：{_exception_detail(exc)}"
            ) from exc
        except httpx.ConnectError as exc:
            raise ComfyUIError(
                f"无法连接 ComfyUI /prompt：{_exception_detail(exc)}"
            ) from exc
        except httpx.HTTPError as exc:
            raise ComfyUISubmissionUnknown(
                f"/prompt 响应中断，提交结果未知：{_exception_detail(exc)}"
            ) from exc

        if response.status_code >= 500:
            raise ComfyUISubmissionUnknown(
                f"/prompt 返回 HTTP {response.status_code}，提交结果未知：{response.text[:1000]}"
            )
        if response.status_code >= 400:
            raise ComfyUIError(
                f"/prompt 返回 HTTP {response.status_code}：{response.text[:2000]}"
            )
        try:
            data = response.json()
        except ValueError as exc:
            raise ComfyUISubmissionUnknown("/prompt 返回了无效 JSON，提交结果未知") from exc
        if not isinstance(data, dict):
            raise ComfyUISubmissionUnknown("/prompt 返回了非对象 JSON，提交结果未知")
        if data.get("node_errors"):
            raise ComfyUIError(
                f"/prompt 返回节点错误：{json.dumps(data['node_errors'], ensure_ascii=False)[:2000]}"
            )
        prompt_id = data.get("prompt_id")
        if not isinstance(prompt_id, str) or not prompt_id:
            raise ComfyUISubmissionUnknown(
                f"/prompt 未返回 prompt_id，提交结果未知：{response.text[:1000]}"
            )
        return prompt_id

    def _track_poll_error(
        self,
        prompt_id: str,
        exc: Exception,
        last_error: str,
        poll_error_since: float | None,
        now: float,
    ) -> float:
        if poll_error_since is None:
            logger.warning("轮询 ComfyUI 任务 %s 状态失败：%s", prompt_id, exc)
            return now
        if now - poll_error_since >= self.poll_error_grace:
            raise ComfyUIError(
                f"等待 ComfyUI 任务 {prompt_id} 期间连续 "
                f"{now - poll_error_since:.0f} 秒无法获取状态：{last_error}"
            ) from exc
        return poll_error_since

    def _track_missing_prompt(
        self, prompt_id: str, missing_since: float | None, now: float
    ) -> float:
        if missing_since is None:
            return now
        if now - missing_since >= self.missing_prompt_seconds:
            raise ComfyUIError(
                f"ComfyUI 队列和历史中均找不到任务 {prompt_id}（已持续 "
                f"{now - missing_since:.0f} 秒），可能已被取消或 ComfyUI 已重启；"
                "未自动重试，请确认后重新生成"
            )
        return missing_since

    async def _select_result_outputs(
        self, files: list[ComfyFile], output_kind: str, deadline: float
    ) -> list[ComfyFile]:
        try:
            self._remaining(deadline)
            selected = self._select_outputs(files, output_kind)
            selected_paths = {file.path for file in selected}
            await asyncio.to_thread(
                self._cleanup_paths,
                [file for file in files if file.path not in selected_paths],
            )
            self._remaining(deadline)
            return selected
        except BaseException:
            await asyncio.to_thread(self._cleanup_paths, files)
            raise

    async def wait_for_result(
        self,
        prompt_id: str,
        output_kind: str,
        output_dir: Path,
        *,
        deadline: float | None = None,
        phase_observer: Callable[[str, str, float], None] | None = None,
    ) -> list[ComfyFile]:
        if deadline is None:
            deadline = time.monotonic() + self.max_wait

        def observe(phase: str, started_at: float, outcome: str) -> None:
            if phase_observer is None:
                return
            try:
                phase_observer(phase, outcome, time.monotonic() - started_at)
            except Exception:
                logger.exception("记录 ComfyUI 任务 %s 的 %s 阶段耗时失败", prompt_id, phase)

        active_phase = "queue_execute"
        phase_started = time.monotonic()
        poll_error_since: float | None = None
        last_poll_error = ""
        missing_since: float | None = None
        try:
            while True:
                self._remaining(deadline)
                now = time.monotonic()
                try:
                    response = await self._request(
                        "GET", f"/history/{prompt_id}", deadline=deadline
                    )
                    history = response.json()
                    if not isinstance(history, dict):
                        raise ComfyUIError("ComfyUI /history 返回了非对象 JSON")
                    entry = history.get(prompt_id)
                    queued = (
                        False
                        if entry
                        else await self._prompt_in_queue(prompt_id, deadline=deadline)
                    )
                except _ComfyBudgetExceeded:
                    raise
                except (ComfyUIError, ValueError) as exc:
                    last_poll_error = str(exc)
                    now = time.monotonic()
                    poll_error_since = self._track_poll_error(
                        prompt_id,
                        exc,
                        last_poll_error,
                        poll_error_since,
                        now,
                    )
                    await self._sleep_with_deadline(self.poll_interval, deadline)
                    continue

                if poll_error_since is not None:
                    logger.warning(
                        "ComfyUI 任务 %s 状态轮询已恢复（此前错误：%s）",
                        prompt_id,
                        last_poll_error,
                    )
                    poll_error_since = None

                if entry:
                    missing_since = None
                    status = entry.get("status", {})
                    status_name = str(status.get("status_str", "")).lower()
                    if status_name == "error":
                        raise ComfyUIExecutionError(self._history_error(status))
                    if (
                        status.get("completed")
                        or status_name == "success"
                        or entry.get("outputs")
                    ):
                        observe(active_phase, phase_started, "success")
                        active_phase = "output_download"
                        phase_started = time.monotonic()
                        files = await self._download_outputs(
                            entry.get("outputs", {}),
                            output_dir,
                            output_kind=output_kind,
                            deadline=deadline,
                        )
                        observe(active_phase, phase_started, "success")
                        active_phase = ""
                        return await self._select_result_outputs(
                            files, output_kind, deadline
                        )
                elif queued:
                    missing_since = None
                else:
                    now = time.monotonic()
                    self._remaining(deadline)
                    missing_since = self._track_missing_prompt(
                        prompt_id, missing_since, now
                    )
                await self._sleep_with_deadline(self.poll_interval, deadline)
        except _ComfyBudgetExceeded:
            if active_phase:
                observe(active_phase, phase_started, "failed")
            logger.warning("任务 %s 总预算已耗尽，未执行 ComfyUI 队列删除", prompt_id)
            raise
        except asyncio.CancelledError:
            if active_phase:
                observe(active_phase, phase_started, "cancelled")
            raise
        except BaseException:
            if active_phase:
                observe(active_phase, phase_started, "failed")
            raise

    @staticmethod
    def _entry_client_id(entry: Any) -> str | None:
        if not isinstance(entry, (list, tuple)) or len(entry) < 4:
            return None
        extra_data = entry[3]
        if not isinstance(extra_data, dict):
            return None
        client_id = extra_data.get("client_id")
        return client_id if isinstance(client_id, str) else None

    async def find_prompt_id(
        self,
        client_id: str,
        include_history: bool = True,
        timeout: float | None = None,
        *,
        deadline: float | None = None,
    ) -> str | None:
        response = await self._request(
            "GET", "/queue", timeout=timeout, deadline=deadline
        )
        queue = response.json()
        for key in ("queue_running", "queue_pending"):
            for entry in queue.get(key, []):
                if self._entry_client_id(entry) == client_id and len(entry) > 1:
                    prompt_id = entry[1]
                    if isinstance(prompt_id, str) and prompt_id:
                        return prompt_id

        if not include_history:
            return None
        response = await self._request(
            "GET", "/history", timeout=timeout, deadline=deadline
        )
        history = response.json()
        for prompt_id, entry in history.items():
            if not isinstance(entry, dict):
                continue
            if self._entry_client_id(entry.get("prompt")) == client_id:
                return str(prompt_id)
        return None

    async def _prompt_in_queue(
        self,
        prompt_id: str,
        timeout: float | None = None,
        *,
        deadline: float | None = None,
    ) -> bool:
        response = await self._request(
            "GET", "/queue", timeout=timeout, deadline=deadline
        )
        queue = response.json()
        if not isinstance(queue, dict):
            raise ComfyUIError("ComfyUI /queue 返回了非对象 JSON")
        for key in ("queue_running", "queue_pending"):
            for entry in queue.get(key, []):
                if (
                    isinstance(entry, (list, tuple))
                    and len(entry) > 1
                    and entry[1] == prompt_id
                ):
                    return True
        return False

    async def prompt_exists(
        self,
        prompt_id: str,
        timeout: float | None = None,
        *,
        deadline: float | None = None,
    ) -> bool:
        if await self._prompt_in_queue(
            prompt_id, timeout=timeout, deadline=deadline
        ):
            return True
        response = await self._request(
            "GET", f"/history/{prompt_id}", timeout=timeout, deadline=deadline
        )
        history = response.json()
        return isinstance(history, dict) and prompt_id in history

    async def cancel_pending(
        self, prompt_id: str, *, deadline: float | None = None
    ) -> bool:
        """尽力从 ComfyUI 待执行队列删除任务；运行中的任务不会被中断。"""
        try:
            await self._request(
                "POST", "/queue", json={"delete": [prompt_id]}, deadline=deadline
            )
            return True
        except ComfyUIError as exc:
            logger.warning("从 ComfyUI 队列删除任务 %s 失败：%s", prompt_id, exc)
            return False

    @staticmethod
    def _history_error(status: dict[str, Any]) -> str:
        details: list[str] = []
        for message in status.get("messages", []):
            if not isinstance(message, (list, tuple)) or len(message) < 2:
                continue
            if message[0] == "execution_error" and isinstance(message[1], dict):
                error = message[1]
                node = error.get("node_id", "?")
                node_type = error.get("node_type")
                text = error.get("exception_message") or str(error)
                exception_type = error.get("exception_type")
                if exception_type:
                    text = f"{text}（{exception_type}）"
                location = f"节点 {node}"
                if node_type:
                    location += f"（{node_type}）"
                details.append(f"{location}: {text}")
                traceback = error.get("traceback")
                if isinstance(traceback, list) and traceback:
                    logger.error(
                        "ComfyUI prompt=%s 节点 %s 执行异常栈：\n%s",
                        error.get("prompt_id", "?"),
                        node,
                        "".join(str(line) for line in traceback)[-12000:],
                    )
        return "ComfyUI 执行失败：" + ("；".join(details) if details else str(status))

    async def _download_outputs(
        self,
        outputs: dict[str, Any],
        output_dir: Path,
        *,
        output_kind: str | None = None,
        deadline: float | None = None,
    ) -> list[ComfyFile]:
        descriptors: list[dict[str, Any]] = []
        seen: set[tuple[str, str, str]] = set()
        extensions = (
            self._output_extensions(output_kind)
            if output_kind is not None
            else None
        )
        for node_output in outputs.values():
            if not isinstance(node_output, dict):
                continue
            for value in node_output.values():
                if not isinstance(value, list):
                    continue
                for item in value:
                    if (
                        not isinstance(item, dict)
                        or "filename" not in item
                        or item.get("type") != "output"
                    ):
                        continue
                    filename = str(item["filename"])
                    if (
                        extensions is not None
                        and Path(filename).suffix.lower() not in extensions
                    ):
                        continue
                    key = (
                        filename,
                        str(item.get("subfolder", "")),
                        str(item.get("type", "output")),
                    )
                    if key not in seen:
                        seen.add(key)
                        descriptors.append(item)

        # 与选择语义一致：图片保留全部，音频和视频只保留首个匹配项。
        if output_kind is not None and output_kind != "image":
            descriptors = descriptors[:1]
        if len(descriptors) > self.max_output_files:
            raise ComfyUIError(
                f"ComfyUI 任务输出文件数 {len(descriptors)} 超过上限 "
                f"{self.max_output_files}"
            )

        output_dir.mkdir(parents=True, exist_ok=True)
        files: list[ComfyFile] = []
        downloaded_bytes = 0
        try:
            for item in descriptors:
                file = await self._download_output(
                    item,
                    output_dir,
                    deadline=deadline,
                    already_downloaded_bytes=downloaded_bytes,
                )
                files.append(file)
                downloaded_bytes += file.path.stat().st_size
            if deadline is not None:
                self._remaining(deadline)
            return files
        except BaseException:
            await asyncio.to_thread(self._cleanup_paths, files)
            raise

    async def _download_output(
        self,
        item: dict[str, Any],
        output_dir: Path,
        *,
        deadline: float | None = None,
        already_downloaded_bytes: int = 0,
    ) -> ComfyFile:
        source_name = str(item["filename"])
        params = {
            "filename": item["filename"],
            "subfolder": item.get("subfolder", ""),
            "type": item.get("type", "output"),
        }
        attempts = self.output_download_retries + 1
        last_error = ""
        for attempt in range(attempts):
            temporary_path = output_dir / f".{uuid.uuid4().hex}.part"
            retryable = False

            async def download_attempt() -> ComfyFile | None:
                nonlocal last_error, retryable
                view_started = time.monotonic()
                async with self._client.stream(
                    "GET", "/view", params=params, follow_redirects=True
                ) as response:
                    self._log_api_result(
                        "GET",
                        "/view",
                        round((time.monotonic() - view_started) * 1000),
                        status=response.status_code,
                    )
                    if response.is_error:
                        detail = await _read_error_detail(response)
                        if response.status_code >= 500:
                            last_error = f"HTTP {response.status_code}：{detail}"
                            retryable = True
                            return None
                        raise ComfyUIError(
                            f"ComfyUI 返回 HTTP {response.status_code}（GET /view）：{detail}"
                        )
                    try:
                        declared = int(response.headers.get("content-length", ""))
                    except ValueError:
                        declared = -1
                    if declared > self.max_output_bytes:
                        raise ComfyUIError(
                            f"ComfyUI 输出 {source_name} 声明大小 {declared} 字节，"
                            f"超过上限 {self.max_output_bytes} 字节"
                        )
                    if (
                        declared >= 0
                        and already_downloaded_bytes + declared
                        > self.max_total_output_bytes
                    ):
                        raise ComfyUIError(
                            f"ComfyUI 输出 {source_name} 声明大小 {declared} 字节，"
                            f"加上已下载的 {already_downloaded_bytes} 字节后超过任务累计"
                            f"输出上限 {self.max_total_output_bytes} 字节"
                        )
                    written = 0
                    write_buffer = bytearray()

                    async def flush_buffer() -> None:
                        if not write_buffer:
                            return
                        data = bytes(write_buffer)
                        write_buffer.clear()
                        await asyncio.to_thread(output.write, data)

                    with temporary_path.open("xb") as output:
                        async for chunk in response.aiter_bytes():
                            written += len(chunk)
                            if written > self.max_output_bytes:
                                raise ComfyUIError(
                                    f"ComfyUI 输出 {source_name} 超过上限 "
                                    f"{self.max_output_bytes} 字节"
                                )
                            if (
                                already_downloaded_bytes + written
                                > self.max_total_output_bytes
                            ):
                                raise ComfyUIError(
                                    f"ComfyUI 输出 {source_name} 实际写入量使任务累计输出"
                                    f"超过上限 {self.max_total_output_bytes} 字节"
                                )
                            remaining = memoryview(chunk)
                            while remaining:
                                take = min(
                                    len(remaining),
                                    OUTPUT_WRITE_BUFFER_BYTES - len(write_buffer),
                                )
                                write_buffer.extend(remaining[:take])
                                remaining = remaining[take:]
                                if len(write_buffer) >= OUTPUT_WRITE_BUFFER_BYTES:
                                    await flush_buffer()
                        await flush_buffer()
                    media_type = response.headers.get("content-type", "").split(
                        ";", 1
                    )[0]
                    filename = Path(source_name).name
                    return ComfyFile(
                        filename=filename,
                        path=temporary_path,
                        media_type=media_type
                        or mimetypes.guess_type(filename)[0]
                        or "application/octet-stream",
                    )

            try:
                file = await self._with_deadline(download_attempt, deadline)
                if deadline is not None:
                    self._remaining(deadline)
                if file is not None:
                    return file
            except httpx.HTTPError as exc:
                last_error = str(exc)
                retryable = True
            except BaseException:
                await asyncio.to_thread(self._cleanup_path, temporary_path)
                raise
            await asyncio.to_thread(self._cleanup_path, temporary_path)
            if not retryable or attempt + 1 >= attempts:
                raise ComfyUIError(
                    f"下载 ComfyUI 输出 {source_name} 失败（{self.base_url}）：{last_error}"
                )
            logger.warning(
                "下载 ComfyUI 输出 %s 失败（第 %d/%d 次）：%s，稍后重试",
                source_name,
                attempt + 1,
                attempts,
                last_error,
            )
            await self._sleep_with_deadline(
                self.output_download_retry_backoff * (attempt + 1), deadline
            )

    @staticmethod
    def _cleanup_path(path: Path) -> None:
        try:
            path.unlink()
        except FileNotFoundError:
            pass

    @staticmethod
    def _cleanup_paths(files: list[ComfyFile]) -> None:
        for file in files:
            ComfyUIClient._cleanup_path(file.path)

    @staticmethod
    def _output_extensions(kind: str) -> set[str]:
        if kind == "image":
            return {".png", ".jpg", ".jpeg", ".webp"}
        if kind == "audio":
            return {".mp3", ".wav", ".flac", ".ogg", ".m4a", ".aac"}
        return {".mp4", ".webm", ".mov", ".mkv", ".gif", ".webp"}

    @staticmethod
    def _select_outputs(files: list[ComfyFile], kind: str) -> list[ComfyFile]:
        extensions = ComfyUIClient._output_extensions(kind)
        selected = [f for f in files if Path(f.filename).suffix.lower() in extensions]
        if not selected:
            if kind == "image":
                raise ComfyUIError("ComfyUI 工作流完成，但没有找到图片输出")
            if kind == "audio":
                raise ComfyUIError("ComfyUI 工作流完成，但没有找到音频输出（需要 MP3/WAV 等保存节点）")
            raise ComfyUIError("ComfyUI 工作流完成，但没有找到视频输出（需要 MP4/WebM 等保存节点）")
        if kind == "image":
            return selected
        return selected[:1]
