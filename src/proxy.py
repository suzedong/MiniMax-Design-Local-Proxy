from __future__ import annotations

import asyncio
import base64
import collections
import functools
import hashlib
import hmac
import ipaddress
import json
import logging
import math
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
import yaml
from fastapi import BackgroundTasks, FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse

import design_vibe
import storyboard
import tela
import tela_service
from app_version import APP_VERSION
from comfy import (
    ComfyFile,
    ComfyUIClient,
    ComfyUIError,
    ComfyUIExecutionError,
    ComfyUIInstancePool,
    ComfyUIPreflightError,
    ComfyUISubmissionUnknown,
    _ComfyBudgetExceeded,
)
from image_erase import (
    ERASE_PROMPT_PREFIX,
    MAX_ERASE_BOXES,
    erase_untouched_boxes,
    parse_bboxes,
    prepare_inpaint_payload,
)
from image_outpaint import prepare_outpaint_payload
from image_panorama import (
    blend_panorama_seam_bytes,
    is_panorama_prompt,
    panorama_target_size,
    prepare_panorama_payload,
)
from process_identity import process_start_token
from proxy_guards import LoopbackRequestGuardMiddleware, normalize_origin
from proxy_logging import (
    PROXY_MANAGED_LOGS_ENV,
    configure_proxy_logs,
    safe_log_detail,
    safe_log_path,
)
from runtime_paths import PROJECT_ID, runtime_configuration
from tasks import TaskStore, request_fingerprint, retry_clear_journal
from workflows import WorkflowError, WorkflowManager, request_parameters

RUNTIME = runtime_configuration()
if os.environ.get(PROXY_MANAGED_LOGS_ENV) == "1":
    configure_proxy_logs(RUNTIME.paths.logs_dir)
BASE_DIR = RUNTIME.paths.resource_dir
CONFIG_PATH = RUNTIME.config_path
USER_CONFIG_PATH = RUNTIME.user_config_path or RUNTIME.paths.user_config
manager = WorkflowManager(
    CONFIG_PATH,
    user_config_path=RUNTIME.user_config_path,
    storage_base_dir=RUNTIME.storage_base_dir,
)


def _local_takeover_switch(name: str, default: bool) -> bool:
    configured = manager.config.get("desktop", {}).get(name, default)
    if type(configured) is not bool:
        configured = default
    try:
        document = yaml.safe_load(USER_CONFIG_PATH.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return configured
    except (OSError, yaml.YAMLError):
        return configured
    if isinstance(document, dict):
        desktop = document.get("desktop")
        if isinstance(desktop, dict) and type(desktop.get(name)) is bool:
            return desktop[name]
    return configured


def multi_shot_local_enabled() -> bool:
    return _local_takeover_switch("multi_shot_local", True)


def relight_local_enabled() -> bool:
    return _local_takeover_switch("relight_local", True)


def storyboard_local_enabled() -> bool:
    return _local_takeover_switch("storyboard_local", True)


def redraw_local_enabled() -> bool:
    return _local_takeover_switch("redraw_local", True)


def erase_local_enabled() -> bool:
    return _local_takeover_switch("erase_local", True)


def outpaint_local_enabled() -> bool:
    return _local_takeover_switch("outpaint_local", True)


def enhance_local_enabled() -> bool:
    return _local_takeover_switch("enhance_local", True)


def remove_background_local_enabled() -> bool:
    return _local_takeover_switch("remove_background_local", True)


def panorama_local_enabled() -> bool:
    return _local_takeover_switch("panorama_local", True)


def layer_local_enabled() -> bool:
    """仅控制新的图层拆分提交；已提交任务仍可查询。"""
    return _local_takeover_switch("layer_local", True)


def storage_path(name: str, default: str) -> Path:
    return manager.storage_path(name, default)


store = TaskStore(
    storage_path("output_dir", "generated_files"),
    storage_path("state_db", RUNTIME.paths.state_db_default),
)
comfy_pool = ComfyUIInstancePool(manager.config.get("comfyui", {}))
tela_pool = tela.TelaPool(manager.config.get("tela", {}))
local_tela = tela_service.TelaService(
    manager.config.get("tela", {}), RUNTIME.paths.data_dir / "tela"
)
managed_tela_start_lock = asyncio.Lock()
cloud_max_concurrent_requests = int(
    manager.config.get("cloud", {}).get("max_concurrent_requests", 4)
)
reconcile_seconds = float(
    manager.config.get("comfyui", {}).get("submission_reconcile_seconds", 30)
)
# 恢复与对账探测使用较短超时，避免单个离线实例拖住整个对账窗口。
reconcile_timeout = float(
    manager.config.get("comfyui", {}).get("reconcile_timeout_seconds", 10)
)
recovery_tasks: set[asyncio.Task[None]] = set()
tela_lifecycle_task: asyncio.Task[None] | None = None
worker_tasks: dict[str, asyncio.Task[None]] = {}
pending_worker_ids: set[str] = set()
stopping = False
STARTED_AT = time.time()
try:
    PROCESS_START_TOKEN = process_start_token(os.getpid())
except (OSError, RuntimeError):
    PROCESS_START_TOKEN = None
metrics: collections.Counter[str] = collections.Counter()
TIMING_PHASES = (
    "prepare",
    "submit",
    "reconcile",
    "recovery_probe",
    "queue_execute",
    "output_download",
)
timing_metrics: dict[str, dict[str, int | float]] = {
    phase: {"count": 0, "total_ms": 0, "avg_ms": 0, "max_ms": 0}
    for phase in TIMING_PHASES
}

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger("h3-comfy-proxy")

HOP_BY_HOP = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailer",
    "transfer-encoding",
    "upgrade",
}


GENERATION_ROUTES = {
    ("POST", "/api/v1/video/minimax-v3/generate"),
    ("POST", "/api/v1/video/minimax-v3/continuation/generate"),
    ("POST", "/api/v1/image/nano_banana/generate"),
    ("POST", "/api/v1/image/seedream/layer-decompose"),
    ("POST", "/api/v2/audio/music/minimax"),
}

SEEDREAM_REDRAW_MODEL = "doubao-seedream-5-0-pro-260628"
# Design 4.0.18 旧链路与 4.0.22 当前安装的 Nano Banana 扩图使用固定提示词。
NANO_BANANA_OUTPAINT_PROMPT_SHA256 = (
    "2df5cecd0f2b7e620f2bc2d17128b34528fa07c74ea2266395c72eb151ec3e9d"
)
# 图层拆分：云端按图片内容决定层数，本地以请求的层数为准；默认 2 层，上限与客户端接收的 16 层一致。
LAYER_DECOMPOSE_DEFAULT_LAYERS = 2
LAYER_DECOMPOSE_MIN_LAYERS = 1
LAYER_DECOMPOSE_MAX_LAYERS = 16
SYNC_IMAGE_WAIT_SECONDS = 840.0
SYNC_IMAGE_POLL_SECONDS = 1.0
def _valid_seedream_images(payload: dict[str, Any], maximum: int) -> bool:
    if str(payload.get("model", "")).lower() != SEEDREAM_REDRAW_MODEL:
        return False
    image_paths = payload.get("image_paths")
    return (
        isinstance(image_paths, list)
        and 1 <= len(image_paths) <= maximum
        and all(isinstance(item, str) and item for item in image_paths)
    )


def is_seedream_redraw_payload(payload: dict[str, Any]) -> bool:
    """识别已知 Seedream 重绘；擦除使用独立 mask 工作流。"""
    if not _valid_seedream_images(payload, 2):
        return False
    prompt = payload.get("prompt")
    if not isinstance(prompt, str) or prompt.startswith(ERASE_PROMPT_PREFIX):
        return False
    return parse_bboxes(prompt) is not None


def is_seedream_erase_payload(payload: dict[str, Any]) -> bool:
    if not _valid_seedream_images(payload, 1):
        return False
    if len(payload["image_paths"]) != 1:
        return False
    return (
        parse_bboxes(
            payload.get("prompt"), erase_only=True, max_boxes=MAX_ERASE_BOXES
        )
        is not None
    )


def is_nano_banana_outpaint_payload(payload: dict[str, Any]) -> bool:
    if str(payload.get("model_name", "")).lower() != "nano_banana_2":
        return False
    image_paths = payload.get("image_paths")
    if not isinstance(image_paths, list) or not image_paths:
        return False
    prompt = payload.get("prompt")
    if not isinstance(prompt, str):
        return False
    return (
        hashlib.sha256(prompt.encode("utf-8")).hexdigest()
        == NANO_BANANA_OUTPAINT_PROMPT_SHA256
    )


def is_layer_decompose_payload(payload: dict[str, Any]) -> bool:
    image = payload.get("image")
    if not isinstance(image, str) or not image.strip():
        return False
    if not isinstance(payload.get("prompt", ""), str):
        return False
    layers = payload.get("layers")
    if layers is not None and (
        isinstance(layers, bool)
        or not isinstance(layers, int)
        or not LAYER_DECOMPOSE_MIN_LAYERS <= layers <= LAYER_DECOMPOSE_MAX_LAYERS
    ):
        return False
    return (
        payload.get("size", "auto") == "auto"
        and payload.get("output_format", "png") == "png"
        and payload.get("optimize_mode", "standard") == "standard"
        and payload.get("watermark", False) is False
    )


PANORAMA_MODEL = "gpt-image-2"


def is_panorama_payload(payload: dict[str, Any]) -> bool:
    """识别 Design 360 全景请求：gpt-image-2、2:1 视口、固定全景提示词。"""
    if str(payload.get("model", "")).strip().lower() != PANORAMA_MODEL:
        return False
    if panorama_target_size(payload.get("size")) is None:
        return False
    if payload.get("n", 1) != 1:
        return False
    if not is_panorama_prompt(payload.get("prompt")):
        return False
    image_paths = payload.get("image_paths")
    if image_paths is None:
        return True
    return (
        isinstance(image_paths, list)
        and len(image_paths) == 1
        and isinstance(image_paths[0], str)
        and bool(image_paths[0])
    )


def is_generation_request(method: str, path: str) -> bool:
    method = method.upper()
    if (method, path) in GENERATION_ROUTES:
        return True
    if method == "POST" and path == f"/vibe/dag/{design_vibe.DAG_ID}/run":
        return multi_shot_local_enabled()
    if method == "POST" and path == f"/vibe/dag/{design_vibe.RELIGHT_DAG_ID}/run":
        return relight_local_enabled()
    if method == "POST" and path == f"/vibe/dag/{storyboard.DAG_ID}/run":
        return storyboard_local_enabled()
    segments = path.strip("/").split("/")
    return (
        method == "POST"
        and len(segments) == 5
        and segments[:2] == ["api", "v2"]
        and segments[2] == "image"
        and segments[4] == "generate"
    )


class RequestLifecycle:
    """跟踪响应完成前的 HTTP 请求；后台生成 worker 不计入排空等待。"""

    def __init__(self) -> None:
        self.inflight = 0
        self.draining = False
        self._idle = asyncio.Event()
        self._idle.set()

    def reset(self) -> None:
        self.inflight = 0
        self.draining = False
        self._idle.set()

    def enter(self, method: str, path: str) -> bool:
        if self.draining and is_generation_request(method, path):
            return False
        self.inflight += 1
        self._idle.clear()
        return True

    def exit(self) -> None:
        self.inflight = max(0, self.inflight - 1)
        if self.inflight == 0:
            self._idle.set()

    async def wait_idle(self, timeout: float) -> bool:
        if self.inflight == 0:
            return True
        try:
            await asyncio.wait_for(self._idle.wait(), timeout=max(0, timeout))
            return True
        except asyncio.TimeoutError:
            return False


request_lifecycle = RequestLifecycle()


class RequestLifecycleMiddleware:
    def __init__(self, app: Any, lifecycle: RequestLifecycle) -> None:
        self.app = app
        self.lifecycle = lifecycle

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        method = scope.get("method", "GET")
        path = scope.get("path", "/")
        if method == "GET" and path == "/__proxy/health":
            await self.app(scope, receive, send)
            return
        if not self.lifecycle.enter(method, path):
            response = JSONResponse(
                status_code=503,
                content={"base_resp": base_resp(503, "代理正在停止，不再接受新任务")},
            )
            await response(scope, receive, send)
            return

        finished = False

        async def send_with_completion(message: dict[str, Any]) -> None:
            nonlocal finished
            await send(message)
            if (
                message["type"] == "http.response.body"
                and not message.get("more_body", False)
                and not finished
            ):
                finished = True
                self.lifecycle.exit()

        try:
            await self.app(scope, receive, send_with_completion)
        finally:
            if not finished:
                finished = True
                self.lifecycle.exit()


class CompatibilityPreflight:
    def __init__(self) -> None:
        self.cache_seconds = float(
            manager.config.get("comfyui", {}).get("preflight_cache_seconds", 300)
        )
        self.failure_cache_seconds = float(
            manager.config.get("comfyui", {}).get(
                "preflight_failure_cache_seconds", 10
            )
        )
        self._states: dict[str, dict[str, Any]] = {}
        self._inflight: dict[str, asyncio.Task[None]] = {}

    def tasks(self) -> list[asyncio.Task[None]]:
        return list(self._inflight.values())

    def start(self, base_url: str) -> asyncio.Task[None]:
        current = self._inflight.get(base_url)
        if current and not current.done():
            return current
        task = asyncio.create_task(self._check(base_url))
        self._inflight[base_url] = task

        def remove(done: asyncio.Task[None]) -> None:
            if self._inflight.get(base_url) is done:
                self._inflight.pop(base_url, None)

        task.add_done_callback(remove)
        return task

    async def ensure(self, base_url: str, kind: str, spec: dict[str, Any]) -> None:
        key = manager.spec_key(kind, spec)
        state = self._states.get(base_url, {})
        spec_state = state.get("specs", {}).get(key, {})
        checked_at = state.get("checked_at")
        if (
            state.get("status") != "checking"
            and spec_state.get("status") == "passed"
            and isinstance(checked_at, (int, float))
            and time.time() - checked_at < self.cache_seconds
        ):
            return

        # 失败退避只针对整实例预检失败（specs 为空，如 /object_info 不可达）
        # 或当前模板明确失败；同实例其它模板失败不影响本模板重新确认。
        if (
            state.get("status") == "failed"
            and isinstance(checked_at, (int, float))
            and time.time() - checked_at < self.failure_cache_seconds
            and (not state.get("specs") or spec_state.get("status") == "failed")
        ):
            error = (
                spec_state.get("error")
                or state.get("error")
                or "所选工作流未完成预检"
            )
            raise ComfyUIError(f"ComfyUI 实例兼容性预检失败（{base_url}）：{error}")

        await asyncio.shield(self.start(base_url))
        state = self._states.get(base_url, {})
        spec_state = state.get("specs", {}).get(key, {})
        if spec_state.get("status") == "passed":
            return
        error = spec_state.get("error") or state.get("error") or "所选工作流未完成预检"
        raise ComfyUIError(f"ComfyUI 实例兼容性预检失败（{base_url}）：{error}")

    async def _check(self, base_url: str) -> None:
        previous = self._states.get(base_url, {})
        self._states[base_url] = {
            "status": "checking",
            "checked_at": previous.get("checked_at"),
            "error": None,
            "specs": previous.get("specs", {}),
        }
        try:
            async with ComfyUIClient(_instance_settings(base_url)) as comfy:
                object_info = await comfy.object_info()
        except Exception as exc:
            self._states[base_url] = {
                "status": "failed",
                "checked_at": time.time(),
                "error": str(exc),
                "specs": {},
            }
            logger.warning("ComfyUI %s 兼容性预检失败：%s", base_url, exc)
            return

        specs: dict[str, dict[str, Any]] = {}
        try:
            for kind, name, spec in manager.production_specs():
                key = manager.spec_key(kind, spec)
                errors = manager.compatibility_errors(kind, spec, object_info)
                specs[key] = {
                    "name": name,
                    "kind": kind,
                    "template": str(manager.template_path(spec)),
                    "status": "failed" if errors else "passed",
                    "error": "；".join(errors) if errors else None,
                }
            failures = [item["error"] for item in specs.values() if item["error"]]
        except Exception as exc:
            self._states[base_url] = {
                "status": "failed",
                "checked_at": time.time(),
                "error": f"预检内部错误：{exc}",
                "specs": {},
            }
            logger.exception("ComfyUI %s 预检内部错误", base_url)
            return
        self._states[base_url] = {
            "status": "failed" if failures else "passed",
            "checked_at": time.time(),
            "error": "；".join(failures) if failures else None,
            "specs": specs,
        }
        if failures:
            logger.warning("ComfyUI %s 有 %d 个工作流未通过兼容性预检", base_url, len(failures))
        else:
            logger.info("ComfyUI %s 的 %d 个工作流兼容性预检通过", base_url, len(specs))

    def summary(self) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for base_url in comfy_pool.urls:
            state = self._states.get(
                base_url,
                {"status": "checking", "checked_at": None, "error": None, "specs": {}},
            )
            result[base_url] = {
                "status": state.get("status"),
                "checked_at": state.get("checked_at"),
                "error": state.get("error"),
                "specs": {
                    key: dict(value) for key, value in state.get("specs", {}).items()
                },
            }
        return result


async def _retention_loop(interval: float, retention_days: float) -> None:
    while True:
        await asyncio.sleep(interval)
        try:
            tasks_deleted, files_deleted = await asyncio.to_thread(
                store.purge_expired, time.time() - retention_days * 86400
            )
        except Exception:
            logger.exception("定时清理过期任务失败")
            continue
        if tasks_deleted:
            logger.info(
                "定时清理超过 %.1f 天保留期的终态任务 %d 个、输出文件 %d 个",
                retention_days,
                tasks_deleted,
                files_deleted,
            )


@asynccontextmanager
async def lifespan(_: FastAPI):
    global stopping, tela_lifecycle_task
    stopping = False
    request_lifecycle.reset()
    retention_days = float(
        manager.config.get("storage", {}).get("retention_days", 0)
    )
    state_db = storage_path("state_db", RUNTIME.paths.state_db_default)
    _, clear_failures = await asyncio.to_thread(
        retry_clear_journal, state_db, store.output_dir
    )
    if clear_failures:
        logger.warning(
            "一键清除后仍有 %d 个已登记输出文件删除失败，将在后续清理时重试",
            clear_failures,
        )
    _, pending_failures = await asyncio.to_thread(store.retry_pending_deletions)
    if pending_failures:
        logger.warning(
            "启动重试后仍有 %d 个已登记输出文件删除失败，将在后续清理时重试",
            pending_failures,
        )
    stale_parts, orphan_files = await asyncio.to_thread(
        store.cleanup_stale_files,
        bool(manager.config.get("storage", {}).get("cleanup_orphan_files", False)),
    )
    if stale_parts:
        logger.info("清理输出目录遗留临时文件 %d 个", stale_parts)
    if orphan_files:
        if manager.config.get("storage", {}).get("cleanup_orphan_files", False):
            logger.info("清理输出目录未登记文件 %d 个", orphan_files)
        else:
            logger.warning(
                "发现输出目录中 %d 个未被 SQLite 索引的 comfy_file_* 文件；"
                "默认未删除，如确认无历史产物可设置 storage.cleanup_orphan_files=true",
                orphan_files,
            )

    retention_task: asyncio.Task[None] | None = None
    if retention_days > 0:
        tasks_deleted, files_deleted = await asyncio.to_thread(
            store.purge_expired, time.time() - retention_days * 86400
        )
        logger.info(
            "清理超过 %.1f 天保留期的终态任务 %d 个、输出文件 %d 个",
            retention_days,
            tasks_deleted,
            files_deleted,
        )
        interval = float(
            manager.config.get("storage", {}).get(
                "retention_check_interval_seconds", 3600
            )
        )
        if interval > 0:
            retention_task = asyncio.create_task(
                _retention_loop(interval, retention_days)
            )

    for task in await asyncio.to_thread(store.recoverable):
        if task.status == "pending":
            error = "代理重启时任务仍处于提交前阶段；未自动重试，请重新生成"
            await asyncio.to_thread(store.fail, task.id, error)
            logger.error("任务 %s：%s", task.id, error)
            continue
        _schedule_recovery(task.id)

    for base_url in comfy_pool.urls:
        preflight.start(base_url)
    if local_tela.managed:
        tela_lifecycle_task = asyncio.create_task(
            _managed_tela_loop(), name="managed-tela-lifecycle"
        )

    app.state.cloud_request_semaphore = (
        asyncio.Semaphore(cloud_max_concurrent_requests)
        if cloud_max_concurrent_requests > 0
        else None
    )
    timeout = float(manager.config.get("cloud", {}).get("timeout_seconds", 120))
    async with httpx.AsyncClient(timeout=timeout, trust_env=False) as client:
        app.state.cloud_client = client
        try:
            yield
        finally:
            stopping = True
            request_lifecycle.draining = True
            if retention_task is not None:
                retention_task.cancel()
            grace = float(
                manager.config.get("server", {}).get("shutdown_grace_seconds", 10)
            )
            drained = await request_lifecycle.wait_idle(grace)
            if not drained:
                logger.warning(
                    "停止等待 %.1f 秒后仍有 %d 个 HTTP 请求未结束，将取消后台 worker",
                    grace,
                    request_lifecycle.inflight,
                )
            current = asyncio.current_task()
            workers = {
                task
                for task in worker_tasks.values()
                if task is not current and not task.done()
            }
            workers.update(
                task
                for task in recovery_tasks
                if task is not current and not task.done()
            )
            for worker in workers:
                worker.cancel()
            for check in preflight.tasks():
                check.cancel()
            pending = list(workers) + preflight.tasks()
            if retention_task is not None:
                pending.append(retention_task)
            if tela_lifecycle_task is not None:
                tela_lifecycle_task.cancel()
                pending.append(tela_lifecycle_task)
                tela_lifecycle_task = None
            if pending:
                await asyncio.gather(*pending, return_exceptions=True)
            pending_worker_ids.clear()
            try:
                await asyncio.to_thread(local_tela.stop)
            except Exception:
                logger.warning("停止托管 tela serve 失败", exc_info=True)
            app.state.cloud_request_semaphore = None


app = FastAPI(
    title="MiniMax H3 to ComfyUI Proxy",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
    lifespan=lifespan,
)
# 直接调用 forward() 的测试不经过 lifespan，默认不限制；正式运行按配置创建。
app.state.cloud_request_semaphore = None


def base_resp(code: int = 0, message: str = "success") -> dict[str, Any]:
    return {"status_code": code, "status_msg": message}


class _RequestBodyTooLarge(RuntimeError):
    pass


class RequestBodyLimitMiddleware:
    def __init__(self, app, max_bytes: int):
        self.app = app
        self.max_bytes = max_bytes

    async def _reject(self, scope, receive, send, reason: str) -> None:
        metrics["request_rejected"] += 1
        logger.warning(
            "Design 拒绝 method=%s path=%s status=413 reason=%s limit_bytes=%d",
            scope.get("method", "-"),
            safe_log_path(scope.get("path")),
            reason,
            self.max_bytes,
        )
        response = JSONResponse(
            status_code=413,
            content={
                "base_resp": base_resp(
                    413, f"请求体超过 {self.max_bytes} 字节上限"
                )
            },
            headers={"connection": "close"},
        )
        await response(scope, receive, send)

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = {key.lower(): value for key, value in scope.get("headers", [])}
        try:
            declared = int(headers.get(b"content-length", b""))
        except ValueError:
            declared = -1
        if declared > self.max_bytes:
            await self._reject(scope, receive, send, "Content-Length 超过请求体上限")
            return

        received = 0
        request_complete = False
        response_started = False

        async def limited_receive():
            nonlocal received, request_complete
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                request_complete = not message.get("more_body", False)
                if received > self.max_bytes:
                    raise _RequestBodyTooLarge
            elif message["type"] == "http.disconnect":
                request_complete = True
            return message

        async def drain_request() -> None:
            while not request_complete:
                await limited_receive()

        async def limited_send(message):
            nonlocal response_started
            if message["type"] == "http.response.start":
                await drain_request()
                response_started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, limited_send)
        except _RequestBodyTooLarge:
            if response_started:
                raise
            await self._reject(scope, receive, send, "实际接收请求体超过上限")


app.add_middleware(
    RequestBodyLimitMiddleware,
    max_bytes=int(
        manager.config.get("server", {}).get("max_request_body_bytes", 268435456)
    ),
)

def _resolve_server_access(
    server_config: dict[str, Any], environ: dict[str, str] | None = None
) -> tuple[str, bool, str]:
    env = os.environ if environ is None else environ
    listen_host = str(server_config.get("host", "127.0.0.1")).strip("[]").lower()
    try:
        listen_is_loopback = ipaddress.ip_address(listen_host).is_loopback
    except ValueError:
        listen_is_loopback = listen_host == "localhost"
    if not listen_is_loopback and not bool(server_config.get("allow_remote", False)):
        raise ValueError(
            "非回环监听必须显式设置 server.allow_remote: true；"
            "仅本机使用请保持 host=127.0.0.1"
        )
    access_token = str(env.get("PROXY_ACCESS_TOKEN", "")).strip() or str(
        server_config.get("access_token", "")
    ).strip()
    if not listen_is_loopback and not access_token:
        raise ValueError(
            "非回环监听必须通过 PROXY_ACCESS_TOKEN 或 server.access_token 设置独立访问令牌"
        )
    if access_token and len(access_token) < 32:
        logger.warning("代理访问令牌少于 32 个字符，建议使用更长的随机令牌")
    return listen_host, listen_is_loopback, access_token


server_config = manager.config.get("server", {})
server_port = int(server_config.get("port", 8787))
listen_host, listen_is_loopback, access_token = _resolve_server_access(server_config)
allowed_hosts = {
    f"127.0.0.1:{server_port}",
    f"localhost:{server_port}",
    f"[::1]:{server_port}",
}
allowed_origins = {
    f"http://127.0.0.1:{server_port}",
    f"http://localhost:{server_port}",
    f"http://[::1]:{server_port}",
}
public_base_url = str(
    server_config.get("public_base_url", "http://127.0.0.1:8787")
)
public_origin = normalize_origin(public_base_url)
if public_origin:
    allowed_origins.add(public_origin)
    allowed_hosts.add(urlsplit(public_base_url).netloc.lower())
if listen_host not in {"0.0.0.0", "::", "[::]"}:
    normalized_listen_host = (
        f"[{listen_host}]" if ":" in listen_host else listen_host
    )
    allowed_hosts.add(f"{normalized_listen_host}:{server_port}")
for host in server_config.get("allowed_hosts", []):
    allowed_hosts.add(str(host).lower())
for origin in server_config.get("allowed_origins", []):
    normalized = normalize_origin(str(origin))
    if normalized is None:
        raise ValueError("server.allowed_origins 包含无效的完整来源")
    allowed_origins.add(normalized)
cloud_origin = normalize_origin(str(manager.config.get("cloud", {}).get("base_url", "")))
if cloud_origin:
    allowed_origins.add(cloud_origin)
app.add_middleware(
    RequestLifecycleMiddleware, lifecycle=request_lifecycle
)
app.add_middleware(
    LoopbackRequestGuardMiddleware,
    enabled=True,
    allowed_hosts=allowed_hosts,
    allowed_origins=allowed_origins,
    required_access_token=access_token if not listen_is_loopback else None,
)


async def read_payload(request: Request) -> dict[str, Any]:
    try:
        payload = await request.json()
    except (ValueError, UnicodeDecodeError):
        raise WorkflowError("生成请求不是有效的 JSON")
    if not isinstance(payload, dict):
        raise WorkflowError("生成请求 JSON 必须是对象")
    return payload


async def forward(
    request: Request,
    path: str | None = None,
    *,
    reason: str = "no_local_route",
    upstream_base: str | None = None,
) -> Response:
    started = time.monotonic()
    semaphore = getattr(request.app.state, "cloud_request_semaphore", None)
    acquired = False
    handed_off = False
    if semaphore is not None:
        await semaphore.acquire()
        acquired = True
    try:
        cloud_base = (
            upstream_base
            if upstream_base is not None
            else str(manager.config.get("cloud", {}).get(
                "base_url", "https://design.minimax.cn"
            ))
        ).rstrip("/")
        route = request.url.path if path is None else "/" + path.lstrip("/")
        log_path = safe_log_path(route)
        body = await request.body()
        headers = [
            (key, value)
            for key, value in request.headers.raw
            if key.decode("latin-1").lower()
            not in HOP_BY_HOP | {"host", "content-length", "accept-encoding"}
        ]
        client: httpx.AsyncClient = request.app.state.cloud_client
        try:
            upstream_request = client.build_request(
                request.method,
                cloud_base + route,
                params=list(request.query_params.multi_items()),
                content=body,
                headers=headers,
            )
            upstream = await client.send(upstream_request, stream=True)
        except httpx.HTTPError as exc:
            logger.warning(
                "Design 云端转发 method=%s path=%s reason=%s status=502 "
                "error=%s duration_ms=%d",
                request.method,
                log_path,
                reason,
                type(exc).__name__,
                round((time.monotonic() - started) * 1000),
            )
            return JSONResponse(
                status_code=502,
                content={"base_resp": base_resp(502, f"官方云端请求失败：{exc}")},
            )
        logger.info(
            "Design 云端转发 method=%s path=%s reason=%s status=%d duration_ms=%d",
            request.method,
            log_path,
            reason,
            upstream.status_code,
            round((time.monotonic() - started) * 1000),
        )

        excluded = HOP_BY_HOP | {"content-length", "content-encoding"}
        raw_headers = [
            (key, value)
            for key, value in upstream.headers.raw
            if key.decode("latin-1").lower() not in excluded
        ]

        async def stream_body():
            try:
                async for chunk in upstream.aiter_bytes():
                    yield chunk
            except httpx.HTTPError:
                logger.warning("官方云端响应流中断：%s %s", request.method, route)
                raise
            finally:
                try:
                    await upstream.aclose()
                finally:
                    if semaphore is not None:
                        semaphore.release()

        response = StreamingResponse(stream_body(), status_code=upstream.status_code)
        response.raw_headers = raw_headers
        handed_off = True
        return response
    finally:
        if acquired and not handed_off:
            semaphore.release()


def _record_timing(
    task_id: str,
    phase: str,
    duration_seconds: float,
    outcome: str,
    *,
    instance_url: str | None = None,
    prompt_id: str | None = None,
    recovered: bool = False,
    initial_status: str | None = None,
) -> None:
    try:
        duration_ms = max(0, round(duration_seconds * 1000))
        aggregate = timing_metrics[phase]
        aggregate["count"] += 1
        aggregate["total_ms"] += duration_ms
        aggregate["avg_ms"] = round(aggregate["total_ms"] / aggregate["count"], 1)
        aggregate["max_ms"] = max(aggregate["max_ms"], duration_ms)
        logger.info(
            "任务 %s 阶段耗时：task_id=%s prompt_id=%s instance_url=%s "
            "phase=%s duration_ms=%d outcome=%s recovered=%s initial_status=%s",
            task_id,
            task_id,
            prompt_id or "-",
            instance_url or "-",
            phase,
            duration_ms,
            outcome,
            str(recovered).lower(),
            initial_status or "-",
        )
    except Exception:
        logger.exception("记录任务 %s 的 %s 阶段耗时失败", task_id, phase)


def _count_terminal_metric(task_id: str) -> None:
    """按任务最终状态累计 completed/failed；读取失败不影响任务本身。"""
    try:
        record = store.get(task_id)
    except Exception:
        logger.exception("读取任务 %s 最终状态用于指标统计失败", task_id)
        return
    if record is not None and record.status in {"success", "failed"}:
        metrics["completed" if record.status == "success" else "failed"] += 1


def _blend_panorama_outputs(
    files: list[ComfyFile | tela.TelaOutputFile],
) -> None:
    """对全景图片输出做接缝镜像混合；单张失败时保留原文件，不影响任务结果。"""
    for item in files:
        if not str(item.media_type).startswith("image/"):
            continue
        try:
            original = item.path.read_bytes()
            blended = blend_panorama_seam_bytes(original)
            if blended != original:
                item.path.write_bytes(blended)
        except Exception:
            logger.warning(
                "全景接缝后处理失败，保留原输出：%s", item.path.name, exc_info=True
            )


async def _wait_and_complete(
    task_id: str,
    kind: str,
    comfy: ComfyUIClient,
    prompt_id: str,
    *,
    deadline: float | None = None,
    recovered: bool = False,
    initial_status: str | None = None,
    erase_check: tuple[object, bytes] | None = None,
    panorama_seam: bool = False,
) -> None:
    def observe(phase: str, outcome: str, duration_seconds: float) -> None:
        _record_timing(
            task_id,
            phase,
            duration_seconds,
            outcome,
            instance_url=comfy.base_url,
            prompt_id=prompt_id,
            recovered=recovered,
            initial_status=initial_status,
        )

    files = await comfy.wait_for_result(
        prompt_id,
        kind,
        store.output_dir,
        deadline=deadline,
        phase_observer=observe,
    )
    if not files:
        raise ComfyUIError(f"ComfyUI 任务 {prompt_id} 没有返回可用的输出文件")
    try:
        _raise_if_budget_exceeded(deadline)
    except ComfyUIError:
        await asyncio.to_thread(ComfyUIClient._cleanup_paths, files)
        raise
    if erase_check is not None and kind == "image":
        prompt, canvas_bytes = erase_check
        image_file = next(
            (item for item in files if str(item.media_type).startswith("image/")),
            None,
        )
        if image_file is not None:
            try:
                output_bytes = await asyncio.to_thread(image_file.path.read_bytes)
            except OSError:
                output_bytes = b""
            untouched = await asyncio.to_thread(
                erase_untouched_boxes, output_bytes, canvas_bytes, prompt
            )
            if untouched:
                await asyncio.to_thread(ComfyUIClient._cleanup_paths, files)
                raise _EraseRegionUntouched(untouched)
    if panorama_seam:
        await asyncio.to_thread(_blend_panorama_outputs, files)
    await asyncio.to_thread(store.complete, task_id, files, prompt_id)
    logger.info("任务 %s 已完成，ComfyUI prompt_id=%s", task_id, prompt_id)


async def _find_prompt_id(
    task_id: str,
    clients: list[ComfyUIClient],
    timeout_seconds: float,
    *,
    deadline: float | None = None,
) -> tuple[ComfyUIClient, str] | None:
    """返回已找到或经完整队列/历史查询确认不存在；其余情况抛出未知异常。

    deadline 仅为兼容旧调用保留。提交对账使用独立时间预算，不能被生成总预算截断。
    """
    del deadline
    if not clients:
        raise ComfyUISubmissionUnknown("没有可用于对账的 ComfyUI 实例")
    window_deadline = time.monotonic() + timeout_seconds
    last_error = ""
    confirmed_absent = False
    attempt = 0
    while True:
        # 每轮都查 /queue；全量 /history 只在首轮和之后每 3 轮查询，减少历史较大时的开销。
        include_history = attempt % 3 == 0
        confirmed_clients: set[str] = set()
        round_failed = False
        round_incomplete = False
        for comfy in clients:
            if time.monotonic() >= window_deadline:
                # 预算到来前来不及开始查询，不抹掉此前完整查询已确认的结果。
                round_incomplete = True
                break
            try:
                prompt_id = await comfy.find_prompt_id(
                    task_id,
                    include_history=include_history,
                    timeout=reconcile_timeout,
                    deadline=window_deadline,
                )
            except _ComfyBudgetExceeded:
                round_incomplete = True
                break
            except Exception as exc:
                last_error = str(exc)
                round_failed = True
                confirmed_absent = False
                continue
            if prompt_id:
                return comfy, prompt_id
            if include_history:
                confirmed_clients.add(comfy.base_url)
        if (
            include_history
            and not round_failed
            and not round_incomplete
            and len(confirmed_clients) == len(clients)
        ):
            confirmed_absent = True
        attempt += 1
        remaining = window_deadline - time.monotonic()
        if remaining <= 0:
            if last_error:
                logger.warning("任务 %s 对账最后错误：%s", task_id, last_error)
            if confirmed_absent:
                return None
            raise ComfyUISubmissionUnknown(
                f"对账预算耗尽，无法确认任务 {task_id} 是否存在："
                f"{last_error or '至少一个实例未完成成功的队列与历史查询'}"
            )
        await asyncio.sleep(min(clients[0].poll_interval, remaining))


async def _reconcile_submission(
    task_id: str,
    kind: str,
    comfy: ComfyUIClient,
    reason: str,
    *,
    deadline: float | None = None,
    panorama_seam: bool = False,
) -> None:
    store.mark_unknown(task_id, reason)
    reconcile_started = time.monotonic()
    try:
        found = await _find_prompt_id(
            task_id, [comfy], reconcile_seconds, deadline=deadline
        )
    except ComfyUISubmissionUnknown as exc:
        _record_timing(
            task_id,
            "reconcile",
            time.monotonic() - reconcile_started,
            "unknown",
            instance_url=comfy.base_url,
        )
        store.mark_unknown(task_id, f"{reason}；{exc}")
        if not stopping:
            _schedule_recovery(task_id, force=True)
        return
    except BaseException as exc:
        _record_timing(
            task_id,
            "reconcile",
            time.monotonic() - reconcile_started,
            "cancelled" if isinstance(exc, asyncio.CancelledError) else "failed",
            instance_url=comfy.base_url,
        )
        raise
    _record_timing(
        task_id,
        "reconcile",
        time.monotonic() - reconcile_started,
        "success" if found else "not_found",
        instance_url=found[0].base_url if found else comfy.base_url,
        prompt_id=found[1] if found else None,
    )
    if not found:
        error = (
            f"{reason}；{reconcile_seconds:g} 秒内未找到对应 ComfyUI 任务；"
            "未自动重试，请确认后重新生成"
        )
        store.fail(task_id, error)
        logger.error("任务 %s：%s", task_id, error)
        return
    selected, prompt_id = found
    store.mark_running(task_id, prompt_id, selected.base_url)
    logger.info("任务 %s 对账成功，ComfyUI prompt_id=%s", task_id, prompt_id)
    deadline = _deadline_after_reconcile(kind, deadline)
    await _wait_and_complete(
        task_id,
        kind,
        selected,
        prompt_id,
        deadline=deadline,
        panorama_seam=panorama_seam,
    )


def _max_wait_seconds(kind: str | None) -> float:
    settings = manager.config.get("comfyui", {})
    max_wait = float(settings.get("max_wait_seconds", 1800))
    if kind:
        override = settings.get(f"{kind}_max_wait_seconds")
        if isinstance(override, (int, float)):
            max_wait = float(override)
    return max_wait


def _instance_settings(base_url: str, kind: str | None = None) -> dict[str, Any]:
    settings = dict(manager.config.get("comfyui", {}))
    if kind:
        settings["max_wait_seconds"] = _max_wait_seconds(kind)
    settings["base_url"] = base_url
    return settings


def _raise_if_budget_exceeded(deadline: float | None) -> None:
    if deadline is not None and time.monotonic() >= deadline:
        raise ComfyUIError("ComfyUI 任务总等待时间已超时")


def _deadline_after_reconcile(
    kind: str | None, deadline: float | None
) -> float | None:
    if deadline is not None and time.monotonic() >= deadline:
        # 未知提交的独立对账预算可能耗尽原等待预算；找到任务后仍应完成结果下载。
        return time.monotonic() + _max_wait_seconds(kind)
    return deadline


def _worker_alive(task_id: str) -> bool:
    if task_id in pending_worker_ids:
        return True
    worker = worker_tasks.get(task_id)
    return worker is not None and not worker.done()


def _schedule_recovery(task_id: str, delay: float = 0, *, force: bool = False) -> None:
    if stopping or (not force and _worker_alive(task_id)):
        return

    async def run() -> None:
        current = asyncio.current_task()
        try:
            if delay > 0:
                await asyncio.sleep(delay)
            await recover_task(task_id)
            if worker_tasks.get(task_id) is current:
                worker_tasks.pop(task_id, None)
            recovery_tasks.discard(current)
            record = await asyncio.to_thread(store.get, task_id)
            if record and record.status == "unknown" and not stopping:
                _schedule_recovery(
                    task_id,
                    float(
                        manager.config.get("comfyui", {}).get(
                            "unknown_retry_seconds", 60
                        )
                    ),
                )
        finally:
            if worker_tasks.get(task_id) is current:
                worker_tasks.pop(task_id, None)
            recovery_tasks.discard(current)

    task = asyncio.create_task(run())
    worker_tasks[task_id] = task
    recovery_tasks.add(task)


def _handle_worker_cancellation(task_id: str) -> None:
    """提交前取消可终结；可能已提交或已有 prompt 的记录必须保留恢复状态。"""
    try:
        task = store.get(task_id)
        if not task or task.status in {"success", "failed"}:
            return
        if (
            store.task_executor(task_id) == "tela"
            and task.status != "pending"
            and not (task.kind == "video" and task.provider_task_id)
        ):
            message = (
                "tela 视频任务在取得远端任务 ID 前已取消，不进入自动恢复；"
                "请检查 tela 后重新提交"
                if task.kind == "video"
                else "tela 同步生成任务已取消，不进入 ComfyUI 恢复；请检查 tela 后重新提交"
            )
            store.fail(task_id, message)
            should_recover = False
        elif task.provider_task_id or task.status in {"submitting", "running", "unknown"}:
            reason = "后台 worker 被取消，提交或执行状态待对账"
            store.mark_unknown(task_id, reason)
            should_recover = True
        else:
            store.fail(task_id, "提交前任务已取消")
            should_recover = False
    except Exception:
        logger.exception("任务 %s 取消后的状态收敛失败", task_id)
        return
    if should_recover and not stopping:
        _schedule_recovery(task_id, force=True)


preflight = CompatibilityPreflight()


async def _prompt_exists_with_grace(
    comfy: ComfyUIClient, prompt_id: str, *, deadline: float | None = None
) -> bool:
    """确认 prompt 是否仍存在；网络类错误在宽限期内重试，避免瞬时故障被当成任务丢失。"""
    grace = float(getattr(comfy, "poll_error_grace", 60))
    interval = float(getattr(comfy, "poll_interval", 2))
    window_deadline = time.monotonic() + grace
    if deadline is not None:
        window_deadline = min(window_deadline, deadline)
    last_error = ""
    while True:
        _raise_if_budget_exceeded(deadline)
        try:
            return await comfy.prompt_exists(
                prompt_id, timeout=reconcile_timeout, deadline=window_deadline
            )
        except ComfyUIError as exc:
            _raise_if_budget_exceeded(deadline)
            last_error = str(exc)
            remaining = window_deadline - time.monotonic()
            if remaining <= 0:
                raise ComfyUISubmissionUnknown(
                    f"恢复任务时连续 {grace:.0f} 秒无法确认 prompt_id={prompt_id} "
                    f"状态：{last_error}"
                ) from exc
            await asyncio.sleep(min(interval, remaining))


async def _probe_recovery_prompt(
    task_id: str,
    comfy: ComfyUIClient,
    prompt_id: str,
    instance_url: str | None,
    deadline: float,
    initial_status: str,
) -> bool:
    probe_started = time.monotonic()
    try:
        prompt_exists = await _prompt_exists_with_grace(
            comfy, prompt_id, deadline=deadline
        )
    except BaseException as exc:
        _record_timing(
            task_id,
            "recovery_probe",
            time.monotonic() - probe_started,
            "cancelled" if isinstance(exc, asyncio.CancelledError) else "failed",
            instance_url=instance_url,
            prompt_id=prompt_id,
            recovered=True,
            initial_status=initial_status,
        )
        raise
    _record_timing(
        task_id,
        "recovery_probe",
        time.monotonic() - probe_started,
        "success" if prompt_exists else "not_found",
        instance_url=instance_url,
        prompt_id=prompt_id,
        recovered=True,
        initial_status=initial_status,
    )
    return prompt_exists


async def _reconcile_recovery_prompt(
    task_id: str,
    clients: list[ComfyUIClient],
    instance_url: str | None,
    initial_status: str,
) -> tuple[ComfyUIClient, str] | None:
    reconcile_started = time.monotonic()
    try:
        found = await _find_prompt_id(task_id, clients, reconcile_seconds)
    except BaseException as exc:
        _record_timing(
            task_id,
            "reconcile",
            time.monotonic() - reconcile_started,
            "cancelled" if isinstance(exc, asyncio.CancelledError) else "failed",
            instance_url=instance_url,
            recovered=True,
            initial_status=initial_status,
        )
        raise
    _record_timing(
        task_id,
        "reconcile",
        time.monotonic() - reconcile_started,
        "success" if found else "not_found",
        instance_url=found[0].base_url if found else instance_url,
        prompt_id=found[1] if found else None,
        recovered=True,
        initial_status=initial_status,
    )
    return found


async def _recover_tela_video(task_id: str, instance_url: str, video_id: str) -> None:
    if local_tela.managed:
        try:
            await _ensure_managed_tela_ready()
        except tela_service.TelaServiceError as exc:
            raise RuntimeError(f"tela 服务不可用，无法恢复任务：{exc}") from exc
    deadline = time.monotonic() + _max_wait_seconds("video")
    while not tela_pool.try_acquire(instance_url):
        if time.monotonic() >= deadline:
            raise tela.TelaSubmissionUnknown("等待 tela 节点空闲以恢复视频任务超时")
        await asyncio.sleep(1)
    client: tela.TelaClient | None = None
    try:
        settings = _instance_settings(instance_url, "video")
        settings.update(tela_pool.settings)
        client = tela.TelaClient(instance_url, settings, store.output_dir)
        await client.__aenter__()
        store.mark_running(task_id, video_id, instance_url)
        await client.wait_video(video_id, deadline)
        video_file = await client.download_video(video_id, deadline)
        await asyncio.to_thread(store.complete, task_id, [video_file], video_id)
        try:
            await client.delete_video(video_id, time.monotonic() + 30)
        except Exception:
            logger.warning("删除已恢复并下载的 tela 远端视频失败：%s", video_id)
    finally:
        if client is not None:
            await client.__aexit__(None, None, None)
        tela_pool.release(instance_url)


async def recover_task(task_id: str) -> None:
    task = store.get(task_id)
    if not task or task.status not in {"submitting", "running", "unknown"}:
        return
    if store.task_executor(task_id) == "tela":
        if (
            task.kind == "video"
            and task.provider_task_id
            and task.instance_url
        ):
            try:
                await _recover_tela_video(
                    task_id, task.instance_url, task.provider_task_id
                )
            except tela.TelaSubmissionUnknown as exc:
                store.mark_unknown(task_id, str(exc))
                logger.warning("恢复 tela 视频 %s 仍未知：%s", task_id, exc)
            except asyncio.CancelledError:
                _handle_worker_cancellation(task_id)
                raise
            except Exception as exc:
                store.fail(task_id, str(exc))
                logger.exception("恢复 tela 视频任务 %s 失败", task_id)
        else:
            store.fail(
                task_id,
                "tela 同步图片任务或缺少远端任务 ID 的记录不可自动恢复；请检查 tela 节点并重新提交",
            )
        _count_terminal_metric(task_id)
        return
    if task.vibe_dag_id == storyboard.DAG_ID:
        store.fail(task_id, "实验性 Storyboard 任务不支持重启续跑，请重新提交")
        _count_terminal_metric(task_id)
        return
    initial_status = task.status
    selected_url: str | None = None
    # 与正常路径一致：本地 openai 图片任务即 360 全景，恢复下载后同样做接缝混合。
    panorama_seam = task.kind == "image" and task.provider == "openai"
    deadline = time.monotonic() + _max_wait_seconds(task.kind)
    try:
        if task.provider_task_id:
            if not task.instance_url:
                raise ComfyUIError("恢复任务缺少固定 ComfyUI 实例地址")
            comfy = ComfyUIClient(_instance_settings(task.instance_url, task.kind))
            comfy.task_id = task_id
            async with comfy:
                prompt_exists = await _probe_recovery_prompt(
                    task_id,
                    comfy,
                    task.provider_task_id,
                    task.instance_url,
                    deadline,
                    initial_status,
                )
                if not prompt_exists:
                    raise ComfyUIError(
                        f"重启后未在 ComfyUI {task.instance_url} 的队列或历史中找到 "
                        f"prompt_id={task.provider_task_id}；未自动重试，请确认后重新生成"
                    )
                comfy_pool.acquire(task.instance_url)
                selected_url = task.instance_url
                logger.info(
                    "恢复任务 %s 的结果轮询，prompt_id=%s", task_id, task.provider_task_id
                )
                await _wait_and_complete(
                    task_id,
                    task.kind,
                    comfy,
                    task.provider_task_id,
                    deadline=deadline,
                    recovered=True,
                    initial_status=initial_status,
                    panorama_seam=panorama_seam,
                )
            return

        reason = task.error or "代理重启时 ComfyUI 提交结果未知"
        store.mark_unknown(task_id, reason)
        base_urls = [task.instance_url] if task.instance_url else comfy_pool.urls
        clients: list[ComfyUIClient] = []
        try:
            for base_url in base_urls:
                if base_url:
                    client = ComfyUIClient(_instance_settings(base_url, task.kind))
                    client.task_id = task_id
                    clients.append(client)
            if not clients:
                raise ComfyUIError("恢复任务没有可用于对账的 ComfyUI 实例")
            found = await _reconcile_recovery_prompt(
                task_id, clients, task.instance_url, initial_status
            )
            if not found:
                error = (
                    f"{reason}；重启后 {reconcile_seconds:g} 秒内对账未命中；"
                    "未自动重试，请确认后重新生成"
                )
                store.fail(task_id, error)
                logger.error("任务 %s：%s", task_id, error)
                return
            selected, prompt_id = found
            comfy_pool.acquire(selected.base_url)
            selected_url = selected.base_url
            store.mark_running(task_id, prompt_id, selected.base_url)
            logger.info("重启后对账恢复任务 %s，prompt_id=%s", task_id, prompt_id)
            deadline = _deadline_after_reconcile(task.kind, deadline)
            await _wait_and_complete(
                task_id,
                task.kind,
                selected,
                prompt_id,
                deadline=deadline,
                recovered=True,
                initial_status=initial_status,
                panorama_seam=panorama_seam,
            )
        finally:
            if clients:
                await asyncio.gather(
                    *(client.__aexit__() for client in clients), return_exceptions=True
                )
    except ComfyUISubmissionUnknown as exc:
        store.mark_unknown(task_id, str(exc))
        logger.warning("恢复任务 %s 的状态仍未知：%s", task_id, exc)
    except asyncio.CancelledError:
        _handle_worker_cancellation(task_id)
        raise
    except Exception as exc:
        store.fail(task_id, str(exc))
        logger.exception("恢复任务 %s 失败", task_id)
    finally:
        if selected_url is not None:
            comfy_pool.release(selected_url)
        _count_terminal_metric(task_id)


async def _select_instance(
    task_id: str,
    kind: str,
    spec: dict[str, Any],
    *,
    idle_only: bool = False,
) -> ComfyUIClient:
    """按实例活动任务数选择第一个通过预检的实例；切换发生在任何上传和提交之前。

    idle_only=True 用于图片与图片工具任务：只接受当前没有活动任务的实例，并以
    原子占用防止并发重复分配；没有空闲实例或空闲实例均未通过预检时直接抛出
    “本地无可用执行器”，不排队、也不把任务塞进已有活动的实例。
    """
    errors: list[str] = []
    idle_attempted = False
    for settings in comfy_pool.candidates():
        base_url = settings["base_url"]
        if idle_only:
            if not comfy_pool.try_acquire_idle(base_url):
                continue
            idle_attempted = True
        comfy = ComfyUIClient(_instance_settings(base_url, kind))
        comfy.task_id = task_id
        try:
            await preflight.ensure(comfy.base_url, kind, spec)
        except ComfyUIError as exc:
            errors.append(str(exc))
            logger.warning(
                "ComfyUI %s 预检失败，尝试下一个实例：%s", comfy.base_url, exc
            )
            await comfy.aclose()
            if idle_only:
                comfy_pool.release(base_url)
            continue
        except BaseException:
            await comfy.aclose()
            if idle_only:
                comfy_pool.release(base_url)
            raise
        if errors:
            metrics["instance_switches"] += 1
        try:
            store.set_instance(task_id, comfy.base_url)
        except BaseException:
            await comfy.aclose()
            if idle_only:
                comfy_pool.release(base_url)
            raise
        if not idle_only:
            comfy_pool.acquire(comfy.base_url)
        return comfy
    if idle_only:
        if idle_attempted:
            raise ComfyUIPreflightError(
                "本地无可用执行器：ComfyUI 空闲实例均未通过兼容性预检："
                + "；".join(errors)
            )
        raise ComfyUIError("本地无可用执行器：所有 ComfyUI 实例均忙或不可用")
    raise ComfyUIError("所有 ComfyUI 实例均未通过兼容性预检：" + "；".join(errors))


def _idle_tela_candidate_urls() -> list[str]:
    """ComfyUI 无可接实例时的 tela 兜底候选：已开启且当前没有活动任务的节点。"""
    if not tela_pool.enabled:
        return []
    tela_counts = tela_pool.active_counts()
    return [
        url for url in tela_pool.candidates() if tela_counts.get(url, 0) < 1
    ]


def _tela_candidate_urls(*, prefer_comfy_on_tie: bool = False) -> list[str]:
    """按活动负载选择空闲 tela；全景同负载时仍优先现有 ComfyUI 实例。"""
    if not tela_pool.enabled:
        return []
    comfy_counts = comfy_pool.active_counts()
    comfy_min = min(comfy_counts.values(), default=None)
    tela_counts = tela_pool.active_counts()
    result: list[str] = []
    for url in tela_pool.candidates():
        active = tela_counts.get(url, 0)
        if active >= 1:
            continue
        if comfy_min is not None:
            if active > comfy_min:
                continue
            if prefer_comfy_on_tie and active == comfy_min:
                continue
        result.append(url)
    return result


async def _probe_tela_health(url: str, timeout: float = 2.0) -> tuple[bool, str | None]:
    try:
        async with httpx.AsyncClient(timeout=timeout, trust_env=False) as client:
            response = await client.get(url.rstrip("/") + "/health")
    except httpx.HTTPError as exc:
        return False, str(exc) or exc.__class__.__name__
    if response.status_code != 200:
        return False, f"HTTP {response.status_code}"
    try:
        payload = response.json()
    except ValueError:
        return False, "/health 返回非 JSON"
    if isinstance(payload, dict):
        # tela 0.5.21 起加载权重期间已返回 HTTP 200 与 ok=true，但 ready=false、
        # status=loading；必须先看 ready/status，不能把 ok 当成就绪。
        if "ready" in payload:
            if payload.get("ready") is True:
                return True, None
            return False, f"/health 尚未就绪：{safe_log_detail(payload)}"
        if "status" in payload:
            if payload.get("status") in ("ok", "ready"):
                return True, None
            return False, f"/health 尚未就绪：{safe_log_detail(payload)}"
        if payload.get("ok") is True:
            return True, None
        return False, f"/health 尚未就绪：{safe_log_detail(payload)}"
    return False, "/health 响应格式异常"


async def _yield_tela_for_studio() -> None:
    """检测到 Tela-H3-Studio 时让出显存；有活动任务时等其自然结束，由生命周期循环停止。"""
    if not local_tela.managed:
        return
    await asyncio.to_thread(local_tela.note_studio_conflict)
    snapshot = await asyncio.to_thread(local_tela.snapshot)
    if not snapshot.get("pid"):
        return
    active = sum(tela_pool.active_counts().values())
    if active == 0:
        await asyncio.to_thread(
            local_tela.stop,
            clear_wanted=False,
            next_state="conflict",
            error=None,
        )
        tela_pool.clear_preflight()
        logger.warning(
            "检测到 Tela-H3-Studio 运行，已停止代理托管 tela serve 并让出显存"
        )
    else:
        logger.warning(
            "检测到 Tela-H3-Studio 运行；tela 仍有 %d 个活动任务，"
            "完成后停止托管服务并暂停接单",
            active,
        )


async def _ensure_managed_tela_ready() -> bool:
    """托管模式下按需启动并等待 tela serve 就绪；失败抛出 TelaServiceError。"""
    if not local_tela.managed:
        return False
    if not local_tela.enabled:
        raise tela_service.TelaServiceError("tela 总开关未开启")
    if await asyncio.to_thread(local_tela.studio_running):
        await _yield_tela_for_studio()
        raise tela_service.TelaServiceError(tela_service.STUDIO_CONFLICT_MESSAGE)
    async with managed_tela_start_lock:
        snapshot = await asyncio.to_thread(local_tela.snapshot)
        if snapshot.get("state") == "ready" and snapshot.get("pid"):
            await asyncio.to_thread(local_tela.touch)
            return True
        if not snapshot.get("pid"):
            try:
                await asyncio.to_thread(local_tela.start)
            except tela_service.TelaServiceError as exc:
                raise tela_service.TelaServiceError(str(exc)) from exc
            tela_pool.clear_preflight()
        deadline = time.monotonic() + float(local_tela.start_timeout_seconds)
        last_detail: str | None = None
        while True:
            snap = await asyncio.to_thread(local_tela.snapshot)
            if not snap.get("pid"):
                error = str(snap.get("last_error") or "tela serve 启动后退出")
                await asyncio.to_thread(local_tela.mark_start_failed, error)
                raise tela_service.TelaServiceError(error)
            if await asyncio.to_thread(local_tela.studio_running):
                await _yield_tela_for_studio()
                raise tela_service.TelaServiceError(
                    tela_service.STUDIO_CONFLICT_MESSAGE
                )
            ready, detail = await _probe_tela_health(local_tela.endpoint)
            if ready:
                await asyncio.to_thread(local_tela.mark_ready)
                tela_pool.clear_preflight()
                await asyncio.to_thread(local_tela.touch)
                logger.info("托管 tela serve 已就绪：%s", local_tela.endpoint)
                return True
            last_detail = detail
            if time.monotonic() >= deadline:
                message = f"tela serve 启动超时：{last_detail or '健康检查未通过'}"
                await asyncio.to_thread(
                    local_tela.stop,
                    clear_wanted=False,
                    next_state="error",
                    error=message,
                )
                raise tela_service.TelaServiceError(message)
            await asyncio.sleep(0.5)


async def _managed_tela_tick() -> None:
    snapshot = await asyncio.to_thread(local_tela.snapshot)
    studio_active = await asyncio.to_thread(local_tela.studio_running)
    active = sum(tela_pool.active_counts().values())
    if studio_active:
        if snapshot.get("pid"):
            await _yield_tela_for_studio()
        else:
            await asyncio.to_thread(local_tela.note_studio_conflict)
        return
    if snapshot.get("state") == "conflict" and not snapshot.get("pid"):
        await asyncio.to_thread(local_tela.clear_conflict)
        snapshot = await asyncio.to_thread(local_tela.snapshot)
    if snapshot.get("pid"):
        state = snapshot.get("state")
        if state == "starting":
            ready, _ = await _probe_tela_health(local_tela.endpoint)
            if ready:
                await asyncio.to_thread(local_tela.mark_ready)
                tela_pool.clear_preflight()
                logger.info("托管 tela serve 已就绪：%s", local_tela.endpoint)
        elif state == "ready":
            if active > 0:
                await asyncio.to_thread(local_tela.touch)
            elif await asyncio.to_thread(local_tela.idle_expired, active_tasks=active):
                await asyncio.to_thread(local_tela.stop)
                tela_pool.clear_preflight()
                logger.info("按需托管的 tela serve 空闲超时，已停止")
        return
    if (
        local_tela.enabled
        and local_tela.mode == "resident"
        and local_tela.wanted
        and snapshot.get("state") in ("stopped", "conflict")
    ):
        try:
            await asyncio.to_thread(local_tela.start)
            tela_pool.clear_preflight()
        except tela_service.TelaServiceError as exc:
            logger.warning("常驻 tela serve 启动失败：%s", safe_log_detail(exc))


async def _managed_tela_boot_start() -> None:
    """代理启动时按总开关自动拉起托管 tela serve；失败只记录，不阻断代理启动。"""
    if not local_tela.enabled:
        return
    snapshot = await asyncio.to_thread(local_tela.snapshot)
    if snapshot.get("pid"):
        return
    try:
        await asyncio.to_thread(local_tela.start)
        tela_pool.clear_preflight()
    except tela_service.TelaServiceError as exc:
        logger.warning("启动托管 tela serve 失败：%s", safe_log_detail(exc))


async def _managed_tela_loop() -> None:
    try:
        await asyncio.to_thread(local_tela.startup_cleanup)
    except Exception:
        logger.warning("清理残留 tela serve 失败", exc_info=True)
    await _managed_tela_boot_start()
    while not stopping:
        try:
            await _managed_tela_tick()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.warning("tela 生命周期检查失败", exc_info=True)
        await asyncio.sleep(2.0)


async def _prepare_tela_edit_images(payload: dict[str, Any]) -> list[str]:
    sources = manager.reference_sources(payload)
    if not 1 <= len(sources) <= tela.TELA_MAX_EDIT_REFERENCES:
        raise tela.TelaError("tela 图片编辑参考图数量必须为 1–16")
    settings = _instance_settings(comfy_pool.urls[0], "image")
    deadline = time.monotonic() + _max_wait_seconds("image")
    data_urls: list[str] = []
    total_bytes = 0
    async with ComfyUIClient(settings) as client:
        for source in sources:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise asyncio.TimeoutError("下载 tela 参考图超过总等待预算")
            data, media_type = await asyncio.wait_for(
                client.fetch_image_with_media_type(source), timeout=remaining
            )
            total_bytes += len(data)
            if total_bytes > tela.TELA_MAX_EDIT_REFERENCE_BYTES:
                raise tela.TelaError("参考图原始总大小超过 48 MiB，无法装入 64 MiB JSON 请求")
            encoded = base64.b64encode(data).decode("ascii")
            data_urls.append(f"data:{media_type};base64,{encoded}")
    return data_urls


async def _process_tela_image(
    task_id: str,
    payload: dict[str, Any],
    spec: dict[str, Any],
    prepare_started: float,
    route_key: str,
    *,
    panorama_seam: bool = False,
) -> bool:
    """在 ComfyUI 无空闲实例时由 tela 接管图片任务。

    ComfyUI 是默认执行器，tela 只在 ComfyUI 全忙或不可用时进入；因此 tela 在
    提交前无法接单也直接让任务失败（写明“本地无可用执行器”），不再回落 ComfyUI。
    """
    if not tela_pool.enabled:
        raise ComfyUIError("本地无可用执行器：tela 未开启")
    if local_tela.managed:
        try:
            await _ensure_managed_tela_ready()
        except tela_service.TelaServiceError as exc:
            raise ComfyUIError(f"本地无可用执行器：{safe_log_detail(exc)}") from exc
    prompt = payload.get("prompt")
    is_edit = route_key == tela.TELA_EDIT_ROUTE
    is_enhance = route_key == tela.TELA_ENHANCE_ROUTE
    if not is_enhance and (
        not isinstance(prompt, str) or not prompt.strip()
    ):
        raise ComfyUIError("本地无可用执行器：tela 无法接单（提示词为空）")
    multiple: float | None = None
    seed = 0
    try:
        if is_enhance:
            width, height, multiple = manager.tela_enhance_parameters(payload)
        elif is_edit:
            parameters = manager.tela_edit_parameters(spec, payload)
        else:
            parameters = manager.tela_t2i_parameters(spec, payload)
        if not is_enhance:
            if parameters is None:
                raise ValueError("尺寸或参数不受支持")
            width, height, seed = parameters
    except (WorkflowError, TypeError, ValueError) as exc:
        logger.warning("tela 图片参数无法构造，任务失败：%s", safe_log_detail(exc))
        raise ComfyUIError(
            f"本地无可用执行器：tela 无法接单（参数无法构造：{safe_log_detail(exc)}）"
        ) from exc
    if is_enhance and width is None and multiple is None:
        raise ComfyUIError("本地无可用执行器：tela 无法接单（缺少有效缩放参数）")

    candidate_urls = _idle_tela_candidate_urls()
    if not candidate_urls:
        raise ComfyUIError("本地无可用执行器：tela 节点全部忙或未配置")
    reference_images: list[str] | None = None
    if is_edit or is_enhance:
        try:
            reference_images = await _prepare_tela_edit_images(payload)
        except (ComfyUIError, tela.TelaError, OSError, asyncio.TimeoutError) as exc:
            logger.warning("tela 参考图准备失败，任务失败：%s", safe_log_detail(exc))
            raise ComfyUIError(
                f"本地无可用执行器：tela 无法接单（参考图准备失败：{safe_log_detail(exc)}）"
            ) from exc

    selected_url: str | None = None
    selected: tela.TelaClient | None = None
    request_body: dict[str, Any] | None = None
    capability = "upscaler" if is_enhance else "image"
    tela_errors: list[str] = []
    for url in candidate_urls:
        if not tela_pool.try_acquire(url):
            continue
        client: tela.TelaClient | None = None
        committed = False
        try:
            settings = _instance_settings(url, "image")
            settings.update(tela_pool.settings)
            try:
                url = tela.validate_node_url(url, settings.get("api_key"))
                cached, cached_error = tela_pool.cached_preflight(url, capability)
                if cached and cached_error is not None:
                    tela_errors.append(f"{url}: {cached_error}")
                    logger.warning("tela %s 预检缓存失败，跳过：%s", url, cached_error)
                    continue
                client = tela.TelaClient(url, settings, store.output_dir)
                await client.__aenter__()
                if not cached:
                    await client.preflight(capability)
                    tela_pool.cache_preflight(url, None, capability)
            except tela.TelaError as exc:
                if isinstance(exc, tela.TelaPreflightError):
                    tela_pool.cache_preflight(url, str(exc), capability)
                tela_errors.append(f"{url}: {safe_log_detail(exc)}")
                logger.warning("tela %s 不可用，跳过：%s", url, safe_log_detail(exc))
                continue
            try:
                if is_edit:
                    request_body = tela.build_edit_body(
                        model=client.model,
                        quant=settings.get("quant"),
                        prompt=prompt,
                        images=reference_images or [],
                        width=width,
                        height=height,
                        seed=seed,
                    )
                elif is_enhance:
                    assert reference_images is not None and len(reference_images) == 1
                    request_body = tela.build_upscale_body(
                        upscaler=client.upscaler,
                        image=reference_images[0],
                        width=width,
                        height=height,
                        multiple=multiple,
                    )
            except tela.TelaError as exc:
                tela_errors.append(f"{url}: {safe_log_detail(exc)}")
                logger.warning("tela 图片请求无法构造，跳过：%s", safe_log_detail(exc))
                continue
            try:
                store.mark_tela_submitting(task_id, url, service=route_key)
            except BaseException:
                raise
            committed = True
            selected_url = url
            selected = client
            break
        finally:
            if not committed:
                if client is not None:
                    await client.__aexit__(None, None, None)
                tela_pool.release(url)

    if selected is None or selected_url is None:
        detail = "；".join(tela_errors) if tela_errors else "无可用节点"
        raise ComfyUIError(f"本地无可用执行器：tela 无法接单（{detail}）")

    _record_timing(
        task_id,
        "prepare",
        time.monotonic() - prepare_started,
        "success",
        instance_url=selected_url,
    )
    try:
        deadline = time.monotonic() + _max_wait_seconds("image")
        submit_started = time.monotonic()
        try:
            if is_enhance:
                assert request_body is not None
                image = await selected.upscale(body=request_body, deadline=deadline)
            elif is_edit:
                assert request_body is not None
                image = await selected.edit(body=request_body, deadline=deadline)
            else:
                assert isinstance(prompt, str)
                image = await selected.generate(
                    prompt=prompt,
                    width=width,
                    height=height,
                    seed=seed,
                    deadline=deadline,
                )
        except BaseException as exc:
            _record_timing(
                task_id,
                "submit",
                time.monotonic() - submit_started,
                "cancelled"
                if isinstance(exc, asyncio.CancelledError)
                else "unknown"
                if isinstance(exc, tela.TelaSubmissionUnknown)
                else "failed",
                instance_url=selected_url,
            )
            raise
        _record_timing(
            task_id,
            "submit",
            time.monotonic() - submit_started,
            "success",
            instance_url=selected_url,
            prompt_id=image.image_id,
        )
        store.mark_running(task_id, image.image_id, selected_url)
        if image.actual_size:
            logger.info(
                "tela 任务 %s 返回实际尺寸：%s", task_id, image.actual_size
            )
        download_started = time.monotonic()
        try:
            files = [await selected.download(image, deadline)]
        except BaseException as exc:
            _record_timing(
                task_id,
                "output_download",
                time.monotonic() - download_started,
                "cancelled"
                if isinstance(exc, asyncio.CancelledError)
                else "failed",
                instance_url=selected_url,
                prompt_id=image.image_id,
            )
            raise
        _record_timing(
            task_id,
            "output_download",
            time.monotonic() - download_started,
            "success",
            instance_url=selected_url,
            prompt_id=image.image_id,
        )
        if panorama_seam:
            await asyncio.to_thread(_blend_panorama_outputs, files)
        await asyncio.to_thread(store.complete, task_id, files, image.image_id)
        return True
    finally:
        await selected.__aexit__(None, None, None)
        tela_pool.release(selected_url)


def _tela_audio_mode(payload: dict[str, Any]) -> str | None:
    raw = payload.get("generate_audio")
    if raw is None:
        raw = payload.get("audio", True)
    if isinstance(raw, bool):
        return "generate" if raw else "none"
    if isinstance(raw, str):
        normalized = raw.strip().lower()
        if normalized in ("true", "generate", "on", "yes"):
            return "generate"
        if normalized in ("false", "none", "off", "no"):
            return "none"
    return None


def _tela_video_data_uri(data: bytes, media_type: str, *, audio: bool) -> str:
    normalized = media_type.split(";", 1)[0].strip().lower()
    if not audio and normalized == "image/jpg":
        normalized = "image/jpeg"
    supported = (
        tela.TELA_VIDEO_AUDIO_MEDIA_TYPES
        if audio
        else tela.TELA_VIDEO_IMAGE_MEDIA_TYPES
    )
    if normalized not in supported:
        kind = "音频" if audio else "图片"
        raise ComfyUIError(f"tela 不支持该视频参考{kind}格式：{normalized or '未知'}")
    encoded = base64.b64encode(data).decode("ascii")
    return f"data:{normalized};base64,{encoded}"


async def _prepare_tela_video_media(
    payload: dict[str, Any], route_key: str
) -> dict[str, Any]:
    if route_key == tela.TELA_T2V_ROUTE:
        return {}
    settings = _instance_settings(comfy_pool.urls[0], "video")
    async with ComfyUIClient(settings) as client:
        if route_key == tela.TELA_KEYFRAME_ROUTE:
            media: dict[str, Any] = {}
            for payload_key, body_key in (
                ("first_frame_image", "first_frame"),
                ("last_frame_image", "last_frame"),
            ):
                if not tela.has_payload_value(payload, payload_key):
                    continue
                data, media_type = await client.fetch_image_with_media_type(
                    payload[payload_key], count_asset=True
                )
                media[body_key] = _tela_video_data_uri(data, media_type, audio=False)
            return media
        if route_key == tela.TELA_R2V_ROUTE:
            refs: list[str] = []
            for source in manager.reference_sources(payload):
                data, media_type = await client.fetch_image_with_media_type(
                    source, count_asset=True
                )
                refs.append(_tela_video_data_uri(data, media_type, audio=False))
            for source in manager.audio_sources(payload):
                data, media_type = await client.fetch_audio_with_media_type(
                    source, count_asset=True
                )
                refs.append(_tela_video_data_uri(data, media_type, audio=True))
            if not refs:
                raise ComfyUIError("tela R2V 没有可转换的参考素材")
            return {"refs": refs}
    raise ComfyUIError(f"未知 tela 视频路由：{route_key}")


async def _process_tela_video(
    task_id: str,
    payload: dict[str, Any],
    spec: dict[str, Any],
    prepare_started: float,
    route_key: str,
) -> bool:
    """返回 False 仅表示尚未写入 tela 提交记录，可继续原 ComfyUI 路径。"""
    if not tela_pool.enabled:
        return False
    if local_tela.managed:
        try:
            await _ensure_managed_tela_ready()
        except tela_service.TelaServiceError as exc:
            logger.warning(
                "tela 托管服务不可用，回退 ComfyUI：%s", safe_log_detail(exc)
            )
            return False
    parameters = manager.tela_video_parameters(spec, payload)
    if parameters is None:
        logger.warning("tela 视频参数无法构造，回退 ComfyUI")
        return False
    width, height, frames, seed = parameters
    audio = _tela_audio_mode(payload)
    if audio is None:
        logger.warning("tela 视频音频参数无法识别，回退 ComfyUI")
        return False
    prompt = payload.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        return False
    candidate_urls = _tela_candidate_urls()
    if not candidate_urls:
        return False
    try:
        media = await _prepare_tela_video_media(payload, route_key)
    except (
        ComfyUIError,
        WorkflowError,
        tela.TelaError,
        OSError,
        asyncio.TimeoutError,
    ) as exc:
        logger.warning("tela 视频参考素材准备失败，回退 ComfyUI：%s", safe_log_detail(exc))
        return False

    selected_url: str | None = None
    selected: tela.TelaClient | None = None
    body: dict[str, Any] | None = None
    capability = "video_ref" if route_key == tela.TELA_R2V_ROUTE else "video"
    for url in candidate_urls:
        if not tela_pool.try_acquire(url):
            continue
        client: tela.TelaClient | None = None
        committed = False
        try:
            settings = _instance_settings(url, "video")
            settings.update(tela_pool.settings)
            try:
                url = tela.validate_node_url(url, settings.get("api_key"))
                cached, cached_error = tela_pool.cached_preflight(url, capability)
                if cached and cached_error is not None:
                    logger.warning(
                        "tela %s 视频预检缓存失败，回退 ComfyUI：%s",
                        url,
                        cached_error,
                    )
                    continue
                client = tela.TelaClient(url, settings, store.output_dir)
                await client.__aenter__()
                if not cached:
                    await client.preflight(capability)
                    tela_pool.cache_preflight(url, None, capability)
            except tela.TelaPreflightError as exc:
                tela_pool.cache_preflight(url, str(exc), capability)
                logger.warning(
                    "tela %s 不可用于视频，回退 ComfyUI：%s",
                    url,
                    safe_log_detail(exc),
                )
                continue
            try:
                body = tela.build_video_body(
                    model=(
                        client.video_ref_model
                        if capability == "video_ref"
                        else client.video_model
                    ),
                    prompt=prompt,
                    width=width,
                    height=height,
                    frames=frames,
                    seed=seed,
                    audio=audio,
                    **media,
                )
            except tela.TelaError as exc:
                logger.warning(
                    "tela 视频请求无法构造，回退 ComfyUI：%s",
                    safe_log_detail(exc),
                )
                continue
            store.mark_tela_submitting(task_id, url, service=route_key)
            committed = True
            selected_url = url
            selected = client
            break
        finally:
            if not committed:
                if client is not None:
                    await client.__aexit__(None, None, None)
                tela_pool.release(url)

    if selected is None or selected_url is None or body is None:
        return False

    _record_timing(
        task_id,
        "prepare",
        time.monotonic() - prepare_started,
        "success",
        instance_url=selected_url,
    )
    video_id = ""
    try:
        deadline = time.monotonic() + _max_wait_seconds("video")
        submit_started = time.monotonic()
        try:
            video_id = await selected.create_video(body, deadline)
        except BaseException as exc:
            _record_timing(
                task_id,
                "submit",
                time.monotonic() - submit_started,
                "cancelled"
                if isinstance(exc, asyncio.CancelledError)
                else "unknown"
                if isinstance(exc, tela.TelaSubmissionUnknown)
                else "failed",
                instance_url=selected_url,
            )
            raise
        _record_timing(
            task_id,
            "submit",
            time.monotonic() - submit_started,
            "success",
            instance_url=selected_url,
            prompt_id=video_id,
        )
        store.mark_running(task_id, video_id, selected_url)

        execute_started = time.monotonic()
        try:
            await selected.wait_video(video_id, deadline)
        except BaseException as exc:
            _record_timing(
                task_id,
                "queue_execute",
                time.monotonic() - execute_started,
                "cancelled"
                if isinstance(exc, asyncio.CancelledError)
                else "unknown"
                if isinstance(exc, tela.TelaSubmissionUnknown)
                else "failed",
                instance_url=selected_url,
                prompt_id=video_id,
            )
            raise
        _record_timing(
            task_id,
            "queue_execute",
            time.monotonic() - execute_started,
            "success",
            instance_url=selected_url,
            prompt_id=video_id,
        )

        download_started = time.monotonic()
        try:
            video_file = await selected.download_video(video_id, deadline)
        except BaseException as exc:
            _record_timing(
                task_id,
                "output_download",
                time.monotonic() - download_started,
                "cancelled"
                if isinstance(exc, asyncio.CancelledError)
                else "failed",
                instance_url=selected_url,
                prompt_id=video_id,
            )
            raise
        _record_timing(
            task_id,
            "output_download",
            time.monotonic() - download_started,
            "success",
            instance_url=selected_url,
            prompt_id=video_id,
        )
        await asyncio.to_thread(store.complete, task_id, [video_file], video_id)
        try:
            await selected.delete_video(video_id, time.monotonic() + 30)
        except Exception:
            logger.warning("删除已下载的 tela 远端视频失败：%s", video_id, exc_info=True)
        return True
    finally:
        await selected.__aexit__(None, None, None)
        tela_pool.release(selected_url)


def _apply_unique_output_prefix(
    workflow: dict[str, Any], task_id: str, *, suffix: str = ""
) -> None:
    """给带 ``filename_prefix`` 的保存节点追加任务唯一前缀。

    多台 ComfyUI 实例共享输出目录时，SaveImage/SaveVideo 等节点按实例各自
    递增的 ``*_000XX_`` 计数器会生成同名文件并互相覆盖，导致 /view 取到别
    的任务的产物；把任务标识写入文件名可避免不同任务落到同一路径。
    """
    for node in workflow.values():
        if not isinstance(node, dict):
            continue
        inputs = node.get("inputs")
        if not isinstance(inputs, dict):
            continue
        class_type = str(node.get("class_type", ""))
        prefix = inputs.get("filename_prefix")
        if isinstance(prefix, str) and prefix:
            inputs["filename_prefix"] = f"{prefix}_{task_id}{suffix}"
        elif class_type.startswith("Save"):
            inputs["filename_prefix"] = f"output_{task_id}{suffix}"


class _EraseRegionUntouched(Exception):
    """擦除输出框内仍是涂黑画布，需要换 seed 重试一次。"""

    def __init__(self, boxes):
        self.boxes = boxes
        super().__init__(f"擦除未生效：框内仍为涂黑画布 {boxes}")


def _mark_retry_outputs(workflow: dict[str, Any], marker: str) -> None:
    """给保存节点前缀追加重试标记，避免与首次尝试的文件同名。"""
    for node in workflow.values():
        if not isinstance(node, dict):
            continue
        inputs = node.get("inputs")
        if not isinstance(inputs, dict):
            continue
        prefix = inputs.get("filename_prefix")
        if isinstance(prefix, str) and prefix:
            inputs["filename_prefix"] = f"{prefix}{marker}"


def _bump_workflow_seeds(workflow: dict[str, Any], offset: int = 7919) -> None:
    """重试前改写工作流中的随机种子，避免同一实例得到同样结果。"""
    for node in workflow.values():
        if not isinstance(node, dict):
            continue
        inputs = node.get("inputs")
        if not isinstance(inputs, dict):
            continue
        for key in ("seed", "noise_seed"):
            value = inputs.get(key)
            if isinstance(value, int) and not isinstance(value, bool):
                inputs[key] = (value + offset) % (2**32)


def _decode_data_url(value: object) -> bytes | None:
    if not isinstance(value, str):
        return None
    header, _, data = value.partition(",")
    if not header.startswith("data:") or ";base64" not in header:
        return None
    try:
        return base64.b64decode(data)
    except (ValueError, TypeError):
        return None


_COMFY_SERVICE_BY_TEMPLATE = {
    "api_video_minimax_h3_t2v.json": "h3 t2v",
    "api_video_minimax_h3_i2v.json": "h3 i2v",
    "api_video_minimax_h3_i2v_first_last.json": "h3 i2v first-last",
    "api_video_minimax_h3_r2v_audio.json": "h3 r2v",
    "api_video_minimax_h3_multiframe_reference.json": "h3 multiframe",
    "api_video_minimax_h3_r2v_video.json": "h3 r2v video",
    "api_video_minimax_h3_fun_controlnet_union.json": "h3 control",
    "api_video_minimax_h3_i2v_continuation.json": "h3 continuation",
    "api_image_minimax_h3_image_t2i.json": "h3 t2i",
    "api_image_minimax_h3_image_edit_16.json": "h3 edit",
    "api_image_qwen_edit_2511_multiangle.json": "qwen multi-shot",
    "api_image_qwen_edit_2509_relight.json": "qwen relight",
    "api_image_seedvr2_upscale.json": "seedvr2 upscale",
    "api_image_birefnet_remove_background.json": "birefnet",
    "api_image_qwen_image_layered.json": "qwen layered",
    "api_image_qwen_edit_2511_inpaint.json": "qwen inpaint",
    "api_image_qwen_edit_2511_outpaint.json": "qwen outpaint",
    "api_image_qwen_2_1_panorama_outpaint.json": "qwen panorama",
    "api_audio_minimax_music_3.json": "music3",
}


def _comfy_service_label(
    kind: str,
    spec: dict[str, Any] | None,
    provider: str | None = None,
    *,
    payload: dict[str, Any] | None = None,
    workflow_provider: str | None = None,
) -> str:
    if isinstance(payload, dict) and isinstance(payload.get("_storyboard"), dict):
        return "storyboard"
    template = spec.get("template") if isinstance(spec, dict) else None
    if isinstance(template, str) and template.strip():
        name = Path(template.strip()).name
        label = _COMFY_SERVICE_BY_TEMPLATE.get(name)
        if label is not None:
            return label
        stem = Path(name).stem
        if stem.startswith("api_"):
            stem = stem[4:]
        if stem:
            return stem
    return str(workflow_provider or provider or kind)


async def process_task(
    task_id: str,
    kind: str,
    provider: str,
    payload: dict[str, Any],
    spec: dict[str, Any],
    route_key: str | None = None,
    *,
    workflow_provider: str | None = None,
    fallback_plan: dict[str, Any] | None = None,
) -> None:
    selected: ComfyUIClient | None = None
    erase_check: tuple[object, bytes] | None = None
    prepare_started = time.monotonic()
    is_storyboard = kind == "image" and isinstance(payload.get("_storyboard"), dict)
    # 本地 openai 图片任务只有 360 全景接管，输出需要做环绕接缝混合。
    panorama_seam = kind == "image" and provider == "openai"
    try:
        try:
            if kind == "image":
                # 图片与图片工具（含高清）：H3 路径先找 ComfyUI 空闲健康实例，全部忙
                # 或不可用才按固定白名单交给 tela；B 类非 H3 专用工作流只在预检
                # 不适用时改出 H3 版本，实例全忙直接失败（不进入 tela）。
                plans: list[dict[str, Any]] = [
                    {
                        "payload": payload,
                        "spec": spec,
                        "workflow_provider": workflow_provider,
                        "route_key": route_key,
                    }
                ]
                if fallback_plan is not None:
                    plans.append(fallback_plan)
                comfy: ComfyUIClient | None = None
                last_exc: ComfyUIError | None = None
                for index, plan in enumerate(plans):
                    try:
                        comfy = await _select_instance(
                            task_id, kind, plan["spec"], idle_only=True
                        )
                    except ComfyUIError as exc:
                        last_exc = exc
                        if index + 1 < len(plans):
                            if isinstance(exc, ComfyUIPreflightError):
                                logger.warning(
                                    "非 H3 工作流预检不适用，改出 H3 版本继续调度：%s",
                                    safe_log_detail(exc),
                                )
                                continue
                            raise ComfyUIError(
                                f"{exc}；非 H3 工作流不进入 tela"
                            ) from exc
                        plan_route = plan["route_key"]
                        if plan_route in (
                            tela.TELA_T2I_ROUTE,
                            tela.TELA_EDIT_ROUTE,
                            tela.TELA_ENHANCE_ROUTE,
                        ):
                            if await _process_tela_image(
                                task_id,
                                plan["payload"],
                                plan["spec"],
                                prepare_started,
                                plan_route,
                                panorama_seam=panorama_seam,
                            ):
                                return
                        raise ComfyUIError(
                            f"{exc}；tela 未开启或不支持该能力"
                        ) from exc
                    else:
                        payload = plan["payload"]
                        spec = plan["spec"]
                        workflow_provider = plan["workflow_provider"]
                        route_key = plan["route_key"]
                        selected = comfy
                        break
                else:
                    assert last_exc is not None
                    raise ComfyUIError(
                        f"{last_exc}；tela 未开启或不支持该能力"
                    ) from last_exc
                selected = comfy
            else:
                # 视频与 Music-3.0 的调度规则后续单独分析，暂保持原执行顺序。
                if route_key in (
                    tela.TELA_T2V_ROUTE,
                    tela.TELA_KEYFRAME_ROUTE,
                    tela.TELA_R2V_ROUTE,
                ):
                    if await _process_tela_video(
                        task_id, payload, spec, prepare_started, route_key
                    ):
                        return
                comfy = await _select_instance(task_id, kind, spec)
                selected = comfy
            if provider == "continuation":
                payload = dict(payload)
                payload["first_frame_image"] = await comfy.extract_last_frame(
                    payload.get("video_url")
                )
            elif kind == "image" and provider == "seedream":
                erase = is_seedream_erase_payload(payload)
                if erase or is_seedream_redraw_payload(payload):
                    erase_prompt = payload.get("prompt")
                    image_bytes = await comfy.fetch_image_bytes(
                        payload["image_paths"][0]
                    )
                    payload = await asyncio.to_thread(
                        prepare_inpaint_payload, payload, image_bytes, erase=erase
                    )
                    if erase:
                        canvas_bytes = _decode_data_url(payload.get("inpaint_canvas"))
                        if canvas_bytes is not None:
                            erase_check = (erase_prompt, canvas_bytes)
            elif (
                kind == "image"
                and provider == "nano_banana"
                and workflow_provider == "nano_outpaint"
                and len(payload.get("image_paths") or []) == 1
                and isinstance(payload.get("org_input"), str)
                and payload["org_input"]
            ):
                try:
                    canvas_bytes = await comfy.fetch_image_bytes(
                        payload["image_paths"][0]
                    )
                    original_bytes = await comfy.fetch_image_bytes(
                        payload["org_input"]
                    )
                    prepared = await asyncio.to_thread(
                        prepare_outpaint_payload,
                        payload,
                        canvas_bytes,
                        original_bytes,
                    )
                    if prepared is None:
                        raise WorkflowError("扩图几何恢复失败，无法可靠恢复原图位置")
                    payload, geometry = prepared
                except WorkflowError:
                    raise
                except Exception as exc:
                    raise WorkflowError(f"扩图几何恢复失败：{exc}") from exc
                else:
                    logger.info(
                        "Nano outpaint 已恢复画布几何 task=%s x=%s y=%s w=%s h=%s",
                        task_id,
                        geometry.x,
                        geometry.y,
                        geometry.width,
                        geometry.height,
                    )
            storyboard_render_payload = payload
            output_suffix = ""
            if is_storyboard:
                storyboard_render_payload = {
                    key: value
                    for key, value in payload.items()
                    if not key.endswith("_storyboard")
                }
                output_suffix = "-storyboard"
            workflow = await manager.render(
                spec,
                storyboard_render_payload,
                comfy.upload_image,
                comfy.upload_video,
                upload_audio=comfy.upload_audio,
                probe_image_dimensions=comfy.probe_image_dimensions,
                probe_video_dimensions=comfy.probe_video_dimensions,
            )
            _apply_unique_output_prefix(workflow, task_id, suffix=output_suffix)
        except BaseException as exc:
            _record_timing(
                task_id,
                "prepare",
                time.monotonic() - prepare_started,
                "cancelled" if isinstance(exc, asyncio.CancelledError) else "failed",
                instance_url=selected.base_url if selected else None,
            )
            raise
        _record_timing(
            task_id,
            "prepare",
            time.monotonic() - prepare_started,
            "success",
            instance_url=comfy.base_url,
        )
        deadline = time.monotonic() + _max_wait_seconds(kind)
        store.mark_submitting(
            task_id,
            executor="comfyui",
            service=_comfy_service_label(
                kind,
                spec,
                provider,
                payload=payload,
                workflow_provider=workflow_provider,
            ),
        )
        for attempt in range(2):
            submit_started = time.monotonic()
            try:
                prompt_id = await comfy.submit(workflow, task_id, deadline=deadline)
            except ComfyUISubmissionUnknown as exc:
                _record_timing(
                    task_id,
                    "submit",
                    time.monotonic() - submit_started,
                    "unknown",
                    instance_url=comfy.base_url,
                )
                await _reconcile_submission(
                    task_id,
                    kind,
                    comfy,
                    str(exc),
                    deadline=deadline,
                    panorama_seam=panorama_seam,
                )
                return
            except BaseException as exc:
                _record_timing(
                    task_id,
                    "submit",
                    time.monotonic() - submit_started,
                    "cancelled"
                    if isinstance(exc, asyncio.CancelledError)
                    else "failed",
                    instance_url=comfy.base_url,
                )
                raise
            _record_timing(
                task_id,
                "submit",
                time.monotonic() - submit_started,
                "success",
                instance_url=comfy.base_url,
                prompt_id=prompt_id,
            )
            store.mark_running(task_id, prompt_id, comfy.base_url)
            logger.info(
                "任务 %s 已提交到 ComfyUI %s，prompt_id=%s",
                task_id,
                comfy.base_url,
                prompt_id,
            )
            try:
                await _wait_and_complete(
                    task_id,
                    kind,
                    comfy,
                    prompt_id,
                    deadline=deadline,
                    erase_check=erase_check,
                    panorama_seam=panorama_seam,
                )
                return
            except _EraseRegionUntouched as exc:
                if attempt == 1 or time.monotonic() >= deadline:
                    raise
                logger.warning(
                    "任务 %s 的 prompt %s 框内仍为涂黑画布（%s），换 seed 重试一次",
                    task_id,
                    prompt_id,
                    exc.boxes,
                )
                _mark_retry_outputs(workflow, "-retry1")
                _bump_workflow_seeds(workflow)
                store.mark_retry_submitting(task_id)
            except ComfyUIExecutionError as exc:
                if (
                    attempt == 1
                    or kind != "image"
                    or "Fault failed: 2" not in str(exc)
                    or time.monotonic() >= deadline
                ):
                    raise
                logger.warning(
                    "任务 %s 的 prompt %s 出现符合重试条件的执行错误，"
                    "将在同一实例重试一次：%s",
                    task_id,
                    prompt_id,
                    exc,
                )
                # 清除旧 prompt，确保第二次提交期间停止后按“提交未知”恢复。
                store.mark_retry_submitting(task_id)
    except asyncio.CancelledError:
        _handle_worker_cancellation(task_id)
        raise
    except tela.TelaSubmissionUnknown as exc:
        current = store.get(task_id)
        if kind == "video" and current is not None and current.provider_task_id:
            message = f"tela 视频结果未知，保留远端任务待恢复：{exc}"
            store.mark_unknown(task_id, message)
            logger.warning("任务 %s 已保留 tela 视频恢复状态：%s", task_id, exc)
            if not stopping:
                _schedule_recovery(
                    task_id,
                    float(
                        manager.config.get("comfyui", {}).get(
                            "unknown_retry_seconds", 60
                        )
                    ),
                    force=True,
                )
        else:
            store.fail(task_id, str(exc))
            logger.exception("任务 %s 失败", task_id)
    except Exception as exc:
        store.fail(task_id, str(exc))
        logger.exception("任务 %s 失败", task_id)
    finally:
        if selected is not None:
            try:
                await selected.aclose()
            except Exception:
                logger.warning("关闭 ComfyUI 客户端失败（%s）", selected.base_url, exc_info=True)
            finally:
                comfy_pool.release(selected.base_url)
        _count_terminal_metric(task_id)


async def _run_scheduled_process(
    task_id: str,
    kind: str,
    provider: str,
    payload: dict[str, Any],
    spec: dict[str, Any],
    route_key: str | None = None,
    *,
    workflow_provider: str | None = None,
    fallback_plan: dict[str, Any] | None = None,
) -> None:
    pending_worker_ids.discard(task_id)
    current = asyncio.current_task()
    if current is not None:
        worker_tasks[task_id] = current
    try:
        if stopping:
            # 响应已发送但 BackgroundTask 尚未启动时进入停止流程，不能再开始提交。
            _handle_worker_cancellation(task_id)
            return
        await process_task(
            task_id,
            kind,
            provider,
            payload,
            spec,
            route_key,
            workflow_provider=workflow_provider,
            fallback_plan=fallback_plan,
        )
    finally:
        if current is not None and worker_tasks.get(task_id) is current:
            worker_tasks.pop(task_id, None)
        pending_worker_ids.discard(task_id)


async def _run_scheduled_recovery(task_id: str) -> None:
    pending_worker_ids.discard(task_id)
    current = asyncio.current_task()
    if current is not None:
        worker_tasks[task_id] = current
    try:
        if stopping:
            _handle_worker_cancellation(task_id)
            return
        await recover_task(task_id)
        record = await asyncio.to_thread(store.get, task_id)
        if record and record.status == "unknown" and not stopping:
            _schedule_recovery(
                task_id,
                float(
                    manager.config.get("comfyui", {}).get(
                        "unknown_retry_seconds", 60
                    )
                ),
                force=True,
            )
    finally:
        if current is not None and worker_tasks.get(task_id) is current:
            worker_tasks.pop(task_id, None)
        pending_worker_ids.discard(task_id)


def _tela_route_key_for(
    kind: str,
    provider: str,
    payload: dict[str, Any],
    *,
    vibe_dag_id: str | None,
    workflow_provider: str | None,
) -> str | None:
    if not tela_pool.enabled:
        return None
    is_t2i = manager.is_text_to_image(payload)
    route_key = tela.t2i_route_key(
        enabled=True,
        kind=kind,
        provider=provider,
        payload=payload,
        vibe_dag_id=vibe_dag_id,
        workflow_provider=workflow_provider,
        is_t2i=is_t2i,
    )
    if route_key is None:
        route_key = tela.edit_route_key(
            enabled=True,
            kind=kind,
            provider=provider,
            payload=payload,
            vibe_dag_id=vibe_dag_id,
            workflow_provider=workflow_provider,
            is_t2i=is_t2i,
            reference_count=len(manager.reference_sources(payload)),
        )
    if route_key is None:
        route_key = tela.enhance_route_key(
            enabled=True,
            kind=kind,
            provider=provider,
            workflow_provider=workflow_provider,
            is_t2i=is_t2i,
            reference_count=len(manager.reference_sources(payload)),
            payload=payload,
        )
    if route_key is None:
        video_mode = "unsupported"
        if kind == "video":
            try:
                video_mode = manager.video_workflow_mode(payload)
            except WorkflowError:
                pass
        route_key = tela.video_route_key(
            enabled=True,
            kind=kind,
            provider=provider,
            payload=payload,
            workflow_provider=workflow_provider,
            workflow_mode=video_mode,
            reference_count=len(manager.reference_sources(payload)),
        )
    return route_key


def schedule_generation(
    kind: str,
    provider: str,
    payload: dict[str, Any],
    background_tasks: BackgroundTasks,
    *,
    request: Request | None = None,
    vibe_dag_id: str | None = None,
    workflow_provider: str | None = None,
    h3_fallback: dict[str, Any] | None = None,
):
    request_path = safe_log_path(request.url.path) if request is not None else "-"
    request_method = request.method if request is not None else "-"
    if stopping or request_lifecycle.draining:
        return JSONResponse(
            status_code=503,
            content={"base_resp": base_resp(503, "代理正在停止，不再接受新任务")},
        )
    spec_error: WorkflowError | None = None
    try:
        spec = manager.spec_for(kind, workflow_provider or provider, payload)
    except WorkflowError as exc:
        spec_error = exc
    if spec_error is not None and h3_fallback is not None:
        logger.warning(
            "非 H3 工作流不适用于当前请求，改出 H3 版本：%s",
            safe_log_detail(spec_error),
        )
        payload = h3_fallback["payload"]
        workflow_provider = h3_fallback.get("workflow_provider")
        h3_fallback = None
        try:
            spec = manager.spec_for(kind, workflow_provider or provider, payload)
        except WorkflowError as exc:
            spec_error = exc
        else:
            spec_error = None
    if spec_error is not None:
        metrics["rejected"] += 1
        logger.warning(
            "Design 拒绝 method=%s path=%s status=503 reason=workflow_spec "
            "kind=%s provider=%s detail=%s",
            request_method,
            request_path,
            kind,
            provider,
            safe_log_detail(spec_error),
        )
        return JSONResponse(
            status_code=503, content={"base_resp": base_resp(503, str(spec_error))}
        )
    route_key = _tela_route_key_for(
        kind,
        provider,
        payload,
        vibe_dag_id=vibe_dag_id,
        workflow_provider=workflow_provider,
    )
    fallback_plan: dict[str, Any] | None = None
    if h3_fallback is not None:
        fallback_provider = h3_fallback.get("workflow_provider")
        fallback_payload = h3_fallback["payload"]
        try:
            fallback_spec = manager.spec_for(
                kind, fallback_provider or provider, fallback_payload
            )
        except WorkflowError as exc:
            logger.warning(
                "H3 兜底工作流不可用，仅保留非 H3 工作流：%s",
                safe_log_detail(exc),
            )
        else:
            fallback_plan = {
                "payload": fallback_payload,
                "spec": fallback_spec,
                "workflow_provider": fallback_provider,
                "route_key": _tela_route_key_for(
                    kind,
                    provider,
                    fallback_payload,
                    vibe_dag_id=vibe_dag_id,
                    workflow_provider=fallback_provider,
                ),
            }
    fingerprint_payload = (
        {**payload, "vibe_dag_id": vibe_dag_id} if vibe_dag_id else payload
    )
    fingerprint = request_fingerprint(kind, provider, fingerprint_payload)
    max_active = int(manager.config.get("server", {}).get("max_active_tasks", 3))
    prompt = payload.get("prompt")
    params = request_parameters(kind, payload)
    task, created = store.get_or_create(
        kind,
        provider,
        fingerprint,
        max_active=max_active,
        prompt=prompt if isinstance(prompt, str) else None,
        params=params or None,
        vibe_dag_id=vibe_dag_id,
    )
    if task is None:
        metrics["rejected"] += 1
        logger.warning(
            "Design 拒绝 method=%s path=%s status=503 reason=active_task_limit "
            "kind=%s provider=%s limit=%d",
            request_method,
            request_path,
            kind,
            provider,
            max_active,
        )
        return JSONResponse(
            status_code=503,
            content={
                "base_resp": base_resp(
                    503, f"本地任务已达 {max_active} 个上限，请稍后重试"
                )
            },
        )
    if not created and not _worker_alive(task.id) and task.status == "pending":
        # pending 只可能处于提交前；旧 worker 已消失时终结它，避免唯一索引永久复用孤儿记录。
        store.fail(task.id, "后台 worker 已停止，提交前任务未继续执行，请重新生成")
        task, created = store.get_or_create(
            kind,
            provider,
            fingerprint,
            max_active=max_active,
            prompt=prompt if isinstance(prompt, str) else None,
            params=params or None,
            vibe_dag_id=vibe_dag_id,
        )
        if task is None:
            return JSONResponse(
                status_code=503,
                content={
                    "base_resp": base_resp(
                        503, f"本地任务已达 {max_active} 个上限，请稍后重试"
                    )
                },
            )

    if created:
        metrics["accepted"] += 1
        pending_worker_ids.add(task.id)
        background_tasks.add_task(
            _run_scheduled_process,
            task.id,
            kind,
            provider,
            payload,
            spec,
            route_key=route_key,
            workflow_provider=workflow_provider,
            fallback_plan=fallback_plan,
        )
        logger.info(
            "Design 接管 method=%s path=%s task_id=%s kind=%s provider=%s",
            request_method,
            request_path,
            task.id,
            kind,
            provider,
        )
    else:
        if not _worker_alive(task.id):
            pending_worker_ids.add(task.id)
            background_tasks.add_task(_run_scheduled_recovery, task.id)
            logger.info("任务 %s 没有存活 worker，已安排恢复对账", task.id)
        metrics["reused"] += 1
        logger.info(
            "Design 复用 method=%s path=%s task_id=%s kind=%s provider=%s",
            request_method,
            request_path,
            task.id,
            kind,
            provider,
        )
    return {"task_id": task.id, "base_resp": base_resp()}


def log_local_task_query(request: Request, kind: str, task: Any) -> None:
    level = logging.INFO if task.status in {"success", "failed"} else logging.DEBUG
    logger.log(
        level,
        "Design 本地查询 method=%s path=%s task_id=%s kind=%s status=%s",
        getattr(request, "method", "-"),
        safe_log_path(getattr(getattr(request, "url", None), "path", None)),
        task.id,
        kind,
        task.status,
    )


def _local_admin_error(
    request: Request, *, non_loopback_message: str = "仅允许本机回环地址请求"
) -> JSONResponse | None:
    client_host = request.client.host if request.client is not None else ""
    if client_host.startswith("::ffff:"):
        client_host = client_host.rsplit(":", 1)[-1]
    try:
        loopback = ipaddress.ip_address(client_host).is_loopback
    except ValueError:
        loopback = False
    if not loopback:
        return JSONResponse({"error": non_loopback_message}, status_code=403)
    if PROCESS_START_TOKEN is None:
        return JSONResponse({"error": "当前进程缺少启动令牌"}, status_code=503)
    supplied_token = request.headers.get("x-proxy-process-token", "").encode("utf-8")
    expected_token = str(PROCESS_START_TOKEN).encode("utf-8")
    if not supplied_token or not hmac.compare_digest(supplied_token, expected_token):
        return JSONResponse({"error": "代理进程启动令牌不匹配"}, status_code=403)
    return None


@app.post("/__proxy/shutdown")
async def shutdown_proxy(request: Request) -> JSONResponse:
    failure = _local_admin_error(
        request, non_loopback_message="仅允许本机回环地址请求关闭"
    )
    if failure is not None:
        return failure
    http_server = getattr(request.app.state, "uvicorn_server", None)
    if http_server is None:
        return JSONResponse({"error": "当前代理未运行可编程关闭入口"}, status_code=503)
    http_server.should_exit = True
    return JSONResponse({"ok": True, "stopping": True})


@app.get("/__proxy/tasks")
async def recent_tasks(limit: int = 10) -> dict[str, Any]:
    count = max(1, min(int(limit), 50))
    return {
        "tasks": [
            {
                "task_id": task.id,
                "kind": task.kind,
                "provider": task.provider,
                "executor": task.executor,
                "service": task.service,
                "status": task.status,
                "error": task.error,
                "prompt": task.prompt,
                "params": task.params,
                "provider_task_id": task.provider_task_id,
                "instance_url": task.instance_url,
                "file_count": len(task.file_ids),
                "created_at": task.created_at,
                "updated_at": task.updated_at,
            }
            for task in store.recent(count)
        ],
        "base_resp": base_resp(),
    }


@app.get("/__proxy/health")
async def health() -> dict[str, Any]:
    comfy = manager.config.get("comfyui", {})
    tela_active = tela_pool.active_counts()
    tela_instances: dict[str, dict[str, Any]] = {}
    for url in tela_pool.urls:
        cached, error = tela_pool.cached_preflight(url)
        if not cached:
            status = "unknown"
            error = None
        elif error:
            status = "failed"
        else:
            status = "passed"
        tela_instances[url] = {
            "active": tela_active.get(url, 0),
            "capacity": 1,
            "preflight": status,
            "error": error,
        }
    return {
        "status": "ok",
        "pid": os.getpid(),
        "started_at": STARTED_AT,
        "process_start_token": PROCESS_START_TOKEN,
        "project_id": PROJECT_ID,
        "instance_id": RUNTIME.paths.instance_id,
        "project_root": str(BASE_DIR),
        "data_dir": str(RUNTIME.paths.data_dir),
        "comfyui": comfy_pool.urls,
        "cloud": manager.config.get("cloud", {}).get("base_url"),
        "tasks": await asyncio.to_thread(store.count),
        "active_tasks": await asyncio.to_thread(store.active_count),
        "active_workers": len(pending_worker_ids)
        + sum(1 for task in worker_tasks.values() if not task.done()),
        "inflight_requests": request_lifecycle.inflight,
        "accepting_new": not stopping and not request_lifecycle.draining,
        "draining": request_lifecycle.draining,
        "version": APP_VERSION,
        "limits": {
            "max_request_body_bytes": int(
                manager.config.get("server", {}).get(
                    "max_request_body_bytes", 268435456
                )
            ),
            "max_cloud_concurrent_requests": cloud_max_concurrent_requests,
            "max_active_tasks": int(
                manager.config.get("server", {}).get("max_active_tasks", 3)
            ),
            "max_image_bytes": int(comfy.get("max_image_bytes", 33554432)),
            "max_video_bytes": int(comfy.get("max_video_bytes", 134217728)),
            "max_audio_bytes": int(comfy.get("max_audio_bytes", 33554432)),
            "max_total_asset_bytes": int(
                comfy.get("max_total_asset_bytes", 201326592)
            ),
            "max_output_bytes": int(comfy.get("max_output_bytes", 536870912)),
            "max_output_files": int(comfy.get("max_output_files", 32)),
            "max_total_output_bytes": int(
                comfy.get("max_total_output_bytes", 1073741824)
            ),
        },
        "instances": comfy_pool.active_counts(),
        "preflight": preflight.summary(),
        "tela": {
            "enabled": tela_pool.enabled,
            "instances": tela_instances,
            "service": local_tela.snapshot(),
        },
        "metrics": dict(metrics),
        "timings": {phase: dict(values) for phase, values in timing_metrics.items()},
    }


async def _probe_tela_models(url: str) -> tuple[bool, str]:
    try:
        async with httpx.AsyncClient(timeout=3.0, trust_env=False) as client:
            response = await client.get(url.rstrip("/") + "/v1/models")
    except httpx.HTTPError as exc:
        return False, f"/v1/models 请求失败：{exc}"
    if response.status_code != 200:
        return False, f"/v1/models HTTP {response.status_code}"
    try:
        body = response.json()
    except ValueError:
        return False, "/v1/models 返回非 JSON"
    entries = body.get("data") if isinstance(body, dict) else None
    models = {
        item["id"]
        for item in entries
        if isinstance(item, dict) and isinstance(item.get("id"), str)
    } if isinstance(entries, list) else set()
    if tela.DEFAULT_TELA_MODEL not in models:
        return False, f"/v1/models 未列出 {tela.DEFAULT_TELA_MODEL}"
    return True, f"服务健康，模型 {tela.DEFAULT_TELA_MODEL} 可见"


@app.post("/__proxy/tela/action")
async def tela_service_action(request: Request) -> JSONResponse:
    failure = _local_admin_error(request)
    if failure is not None:
        return failure
    try:
        body = await request.json()
    except (ValueError, UnicodeDecodeError):
        return JSONResponse({"error": "请求体必须是 JSON 对象"}, status_code=400)
    action = body.get("action") if isinstance(body, dict) else None
    if action not in {"start", "stop", "restart", "check"}:
        return JSONResponse({"error": "未知 tela 服务操作"}, status_code=400)
    if not local_tela.managed:
        return JSONResponse(
            {"error": "未配置 Tela-H3-Studio 根目录", "tela": local_tela.snapshot()},
            status_code=409,
        )
    if action == "check":
        ready, detail = await _probe_tela_health(local_tela.endpoint)
        if ready:
            model_ok, model_detail = await _probe_tela_models(local_tela.endpoint)
            return JSONResponse(
                {
                    "ok": bool(model_ok),
                    "detail": model_detail,
                    "health": True,
                    "tela": local_tela.snapshot(),
                }
            )
        return JSONResponse(
            {
                "ok": False,
                "detail": f"tela serve 未就绪：{detail or '健康检查未通过'}",
                "health": False,
                "tela": local_tela.snapshot(),
            }
        )
    try:
        if action == "start":
            await asyncio.to_thread(local_tela.start)
            tela_pool.clear_preflight()
        elif action == "stop":
            await asyncio.to_thread(local_tela.stop)
            tela_pool.clear_preflight()
        else:
            await asyncio.to_thread(local_tela.stop)
            tela_pool.clear_preflight()
            await asyncio.to_thread(local_tela.start)
            tela_pool.clear_preflight()
    except tela_service.TelaServiceError as exc:
        return JSONResponse(
            {"error": safe_log_detail(exc), "tela": local_tela.snapshot()},
            status_code=409,
        )
    return JSONResponse({"ok": True, "tela": local_tela.snapshot()})


@app.post("/api/v1/video/minimax-v3/generate")
async def generate_video(request: Request, background_tasks: BackgroundTasks):
    try:
        payload = await read_payload(request)
    except WorkflowError as exc:
        logger.warning(
            "Design 拒绝 method=%s path=%s status=400 reason=invalid_json detail=%s",
            request.method,
            safe_log_path(request.url.path),
            safe_log_detail(exc),
        )
        return JSONResponse(
            status_code=400, content={"base_resp": base_resp(400, str(exc))}
        )
    return schedule_generation(
        "video", "minimax_v3", payload, background_tasks, request=request
    )


@app.post("/api/v1/video/minimax-v3/continuation/generate")
async def continue_video(request: Request, background_tasks: BackgroundTasks):
    try:
        payload = await read_payload(request)
    except WorkflowError as exc:
        logger.warning(
            "Design 拒绝 method=%s path=%s status=400 reason=invalid_json detail=%s",
            request.method,
            safe_log_path(request.url.path),
            safe_log_detail(exc),
        )
        return JSONResponse(
            status_code=400, content={"base_resp": base_resp(400, str(exc))}
        )
    return schedule_generation(
        "video", "continuation", payload, background_tasks, request=request
    )


@app.get("/api/v1/video/minimax-v3/tasks/{task_id}")
async def query_video_task(task_id: str, request: Request):
    task = store.get(task_id)
    if not task or task.kind != "video":
        return await forward(request, reason="unknown_or_nonvideo_task")
    log_local_task_query(request, "video", task)
    if task.status == "failed":
        return {"status": "failed", "base_resp": base_resp(500, task.error or "生成失败")}
    if task.status != "success":
        return {"status": "pending", "base_resp": base_resp()}
    if not task.file_ids:
        message = "任务没有可用的输出文件"
        return {"status": "failed", "base_resp": base_resp(500, message)}
    return {
        "status": "success",
        "file_id": task.file_ids[0],
        "provider_task_id": task.provider_task_id,
        "base_resp": base_resp(),
    }


@app.get("/api/v1/video/minimax/files/{file_id}")
async def retrieve_video_file(file_id: str, request: Request):
    stored = store.get_file(file_id)
    if not stored:
        return await forward(request, reason="video_file_not_indexed")
    logger.info(
        "Design 本地文件信息 method=%s path=%s file_id=%s",
        request.method,
        safe_log_path(request.url.path),
        file_id,
    )
    public_base = str(
        manager.config.get("server", {}).get(
            "public_base_url", "http://127.0.0.1:8787"
        )
    ).rstrip("/")
    return {
        "file": {
            "file_id": file_id,
            "filename": stored.filename,
            "download_url": f"{public_base}/__proxy/files/{file_id}",
        },
        "base_resp": base_resp(),
    }


async def await_sync_image_result(
    task_id: str, background_tasks: BackgroundTasks, request: Request
) -> Any:
    """在 V1 同步图片接口内等待已有任务，并返回客户端要求的 image_url。"""
    # 路由内主动等待时先接管任务列表，避免响应返回后 Starlette 再执行一次。
    scheduled_tasks = BackgroundTasks(background_tasks.tasks)
    background_tasks.tasks.clear()
    runner = asyncio.create_task(scheduled_tasks()) if scheduled_tasks.tasks else None
    deadline = time.monotonic() + SYNC_IMAGE_WAIT_SECONDS
    while True:
        task = store.get(task_id)
        if task is not None:
            if task.status == "failed":
                message = task.error or "本地图片任务失败"
                return JSONResponse(
                    status_code=502,
                    content={
                        "base_resp": base_resp(502, message),
                        "base": {"message": message, "user_message": message},
                    },
                )
            if task.status == "success" and task.file_ids:
                public_base = str(
                    manager.config.get("server", {}).get("public_base_url")
                    or request.base_url
                ).rstrip("/")
                urls = [
                    f"{public_base}/__proxy/files/{file_id}"
                    for file_id in task.file_ids
                ]
                return {
                    "status": "success",
                    "task_id": task_id,
                    "image_url": urls[0],
                    "image_urls": urls,
                    "base_resp": base_resp(0, "success"),
                }
        if time.monotonic() >= deadline:
            if runner is not None and not runner.done():
                runner.add_done_callback(
                    lambda done: None if done.cancelled() else done.exception()
                )
            return JSONResponse(
                status_code=504,
                content={
                    "base_resp": base_resp(504, "本地图片任务等待超时"),
                    "task_id": task_id,
                },
            )
        await asyncio.sleep(SYNC_IMAGE_POLL_SECONDS)


async def _outpaint_geometry_recoverable(payload: dict[str, Any]) -> bool:
    """提交前确认画布几何可恢复；不可恢复时由调用方改走 ComfyUI H3 版本。"""
    candidates = comfy_pool.candidates()
    if not candidates:
        return False
    try:
        async with ComfyUIClient(
            _instance_settings(candidates[0]["base_url"])
        ) as comfy:
            canvas_bytes = await comfy.fetch_image_bytes(payload["image_paths"][0])
            original_bytes = await comfy.fetch_image_bytes(payload["org_input"])
        prepared = await asyncio.to_thread(
            prepare_outpaint_payload, payload, canvas_bytes, original_bytes
        )
    except Exception as exc:
        logger.warning(
            "Nano outpaint 几何预检失败，改走 ComfyUI H3：%s", safe_log_detail(exc)
        )
        return False
    return prepared is not None


@app.post("/api/v1/image/nano_banana/generate")
async def generate_nano_banana_outpaint(
    request: Request, background_tasks: BackgroundTasks
):
    try:
        payload = await read_payload(request)
    except WorkflowError:
        return await forward(request, reason="nano_outpaint_invalid_json")
    if not is_nano_banana_outpaint_payload(payload):
        return await forward(request, reason="nano_non_outpaint")
    if not outpaint_local_enabled():
        return await forward(request, reason="nano_outpaint_local_disabled")
    workflow_provider = None
    h3_fallback: dict[str, Any] | None = None
    if (
        len(payload["image_paths"]) == 1
        and isinstance(payload.get("org_input"), str)
        and payload["org_input"]
    ):
        if await _outpaint_geometry_recoverable(payload):
            workflow_provider = "nano_outpaint"
            h3_fallback = {"payload": payload, "workflow_provider": None}
        else:
            logger.info("Nano outpaint 几何不可恢复，改走 ComfyUI H3 工作流")
    submission = schedule_generation(
        "image",
        "nano_banana",
        payload,
        background_tasks,
        request=request,
        workflow_provider=workflow_provider,
        h3_fallback=h3_fallback,
    )
    if not isinstance(submission, dict) or not submission.get("task_id"):
        return submission
    return await await_sync_image_result(
        submission["task_id"], background_tasks, request
    )


@app.post("/api/v1/image/seedream/layer-decompose")
async def generate_layer_decompose(
    request: Request, background_tasks: BackgroundTasks
):
    try:
        payload = await read_payload(request)
    except WorkflowError:
        return await forward(request, reason="layer_decompose_invalid_json")
    if not is_layer_decompose_payload(payload):
        return await forward(request, reason="layer_decompose_unsupported_payload")
    if not layer_local_enabled():
        return await forward(request, reason="layer_local_disabled")

    image = payload["image"]
    local_payload = {
        **payload,
        "image_paths": [image],
        "layers": payload.get("layers", LAYER_DECOMPOSE_DEFAULT_LAYERS),
    }
    submission = schedule_generation(
        "image", "layer-decompose", local_payload, background_tasks, request=request
    )
    if not isinstance(submission, dict) or not submission.get("task_id"):
        return submission
    task_id = submission["task_id"]
    result = await await_sync_image_result(task_id, background_tasks, request)
    if not isinstance(result, dict) or result.get("status") != "success":
        return result

    task = store.get(task_id)
    if task is None:
        return JSONResponse(
            status_code=502,
            content={"base_resp": base_resp(502, "图层任务记录不存在")},
        )
    base_image_url = None
    layers: list[dict[str, Any]] = []
    for file_id, url in zip(task.file_ids, result["image_urls"], strict=True):
        stored = store.get_file(file_id)
        filename = stored.filename if stored is not None else ""
        if filename.startswith("qwen-layered-full"):
            if base_image_url is None:
                base_image_url = url
        elif filename.startswith("qwen-layered-layers"):
            layers.append(
                {
                    "image_url": url,
                    "z_index": len(layers),
                    "size": "",
                    "bounding_box": "",
                }
            )

    # 云端层数由模型按图片内容决定，本地以请求的层数为准，因此只要求完整图和至少一个图层。
    if base_image_url is None or not layers:
        message = "图层任务输出不完整"
        return JSONResponse(
            status_code=502,
            content={
                "base_resp": base_resp(502, message),
                "base": {"message": message, "user_message": message},
            },
        )
    return {
        "base_image_url": base_image_url,
        "layers": layers,
        "base_resp": base_resp(0, "success"),
    }


@app.post("/api/v2/image/{provider}/generate")
async def generate_image(provider: str, request: Request, background_tasks: BackgroundTasks):
    if provider not in {"minimax", "enhance", "seedream", "remove-background", "openai"}:
        return await forward(request, reason="unsupported_image_provider")
    try:
        payload = await read_payload(request)
    except WorkflowError as exc:
        if provider in {"seedream", "remove-background", "openai"}:
            return await forward(request, reason=f"{provider}_invalid_json")
        logger.warning(
            "Design 拒绝 method=%s path=%s status=400 reason=invalid_json detail=%s",
            request.method,
            safe_log_path(request.url.path),
            safe_log_detail(exc),
        )
        return JSONResponse(
            status_code=400, content={"base_resp": base_resp(400, str(exc))}
        )
    if provider == "remove-background":
        image_path = payload.get("image_path")
        if not isinstance(image_path, str) or not image_path.strip():
            return await forward(
                request, reason="remove_background_unsupported_payload"
            )
        if not remove_background_local_enabled():
            return await forward(request, reason="remove_background_local_disabled")
        payload = {**payload, "image_paths": [image_path]}

    if provider == "openai":
        if not is_panorama_payload(payload):
            return await forward(request, reason="openai_unsupported_payload")
        if not panorama_local_enabled():
            return await forward(request, reason="panorama_local_disabled")
        local_payload = {**payload}
        target = panorama_target_size(payload.get("size"))
        if target is not None:
            local_payload["target_width"], local_payload["target_height"] = target
        image_paths = payload.get("image_paths")
        panorama_provider = "panorama"
        h3_fallback: dict[str, Any] | None = None
        if image_paths:
            reference = _decode_data_url(image_paths[0])
            prepared: dict[str, Any] | None = None
            if reference is None:
                logger.warning("全景参考图不是 data URL，改走 ComfyUI H3")
            else:
                try:
                    prepared = await asyncio.to_thread(
                        prepare_panorama_payload, local_payload, reference
                    )
                except Exception as exc:
                    logger.warning(
                        "全景参考图预处理失败，改走 ComfyUI H3：%s",
                        safe_log_detail(exc),
                    )
            if prepared is None:
                panorama_provider = None
            else:
                local_payload = prepared
                h3_fallback = {
                    "payload": {**prepared},
                    "workflow_provider": None,
                }
        return schedule_generation(
            "image",
            "openai",
            local_payload,
            background_tasks,
            request=request,
            workflow_provider=panorama_provider,
            h3_fallback=h3_fallback,
        )

    workflow_provider = None
    if provider == "seedream":
        if is_seedream_erase_payload(payload):
            if not erase_local_enabled():
                return await forward(
                    request, reason="seedream_erase_local_disabled"
                )
            workflow_provider = "seedream_erase"
        elif is_seedream_redraw_payload(payload):
            if not redraw_local_enabled():
                return await forward(
                    request, reason="seedream_redraw_local_disabled"
                )
            workflow_provider = "seedream_redraw"
        else:
            return await forward(request, reason="seedream_unsupported_edit")
    if provider == "enhance":
        if not enhance_local_enabled():
            return await forward(request, reason="enhance_local_disabled")
        target_width = payload.get("target_width")
        target_height = payload.get("target_height")
        multiple = payload.get("multiple")
        if target_width is not None and target_height is not None:
            try:
                target_width = int(target_width)
                target_height = int(target_height)
            except (TypeError, ValueError, OverflowError):
                return await forward(request, reason="enhance_invalid_target")
            if target_width <= 0 or target_height <= 0:
                return await forward(request, reason="enhance_invalid_target")
            # 普通面板会同时携带 multiple 与目标宽高，此时以显式目标尺寸为准。
            payload = {
                **payload,
                "target_width": target_width,
                "target_height": target_height,
            }
        elif multiple is not None:
            try:
                multiple = float(multiple)
            except (TypeError, ValueError, OverflowError):
                return await forward(request, reason="enhance_invalid_multiple")
            if not math.isfinite(multiple) or multiple <= 0:
                return await forward(request, reason="enhance_invalid_multiple")
            payload = {**payload, "multiple": multiple}
        else:
            return await forward(request, reason="enhance_without_resize")
    return schedule_generation(
        "image",
        provider,
        payload,
        background_tasks,
        request=request,
        workflow_provider=workflow_provider,
    )


@app.get("/api/v2/image/{provider}/tasks/{task_id}")
async def query_image_task(provider: str, task_id: str, request: Request):
    task = store.get(task_id)
    if not task or task.kind != "image" or task.provider != provider:
        return await forward(request, reason="unknown_or_mismatched_image_task")
    log_local_task_query(request, "image", task)
    public_base = str(
        manager.config.get("server", {}).get(
            "public_base_url", "http://127.0.0.1:8787"
        )
    ).rstrip("/")
    if task.status == "failed":
        message = task.error or "生成失败"
        return {
            "status": "failed",
            "base_resp": base_resp(500, message),
            "base": {"message": message, "user_message": message},
        }
    if task.status != "success":
        return {"status": "pending", "base_resp": base_resp()}
    if not task.file_ids:
        message = "任务没有可用的输出文件"
        return {
            "status": "failed",
            "base_resp": base_resp(500, message),
            "base": {"message": message, "user_message": message},
        }
    urls = [f"{public_base}/__proxy/files/{file_id}" for file_id in task.file_ids]
    return {
        "status": "success",
        "image_urls": urls,
        "image_url": urls[0],
        "provider_task_id": task.provider_task_id,
        "base_resp": base_resp(),
    }


def vibe_cloud_base() -> str:
    return str(
        manager.config.get("cloud", {}).get("vibe_base_url", "https://hailuoai.com")
    ).rstrip("/")


@app.post("/vibe/dag/{dag_id}/run")
async def run_vibe_dag(
    dag_id: str, request: Request, background_tasks: BackgroundTasks
):
    if dag_id == design_vibe.DAG_ID and multi_shot_local_enabled():
        converter = design_vibe.multi_shot_image_request
        workflow_provider = "multi_shot_qwen"
    elif dag_id == design_vibe.RELIGHT_DAG_ID and relight_local_enabled():
        converter = functools.partial(
            design_vibe.relight_image_request, engine="qwen2509"
        )
        workflow_provider = "relight_qwen2509"
    elif dag_id == storyboard.DAG_ID and storyboard_local_enabled():
        converter = storyboard.image_request
        workflow_provider = "storyboard"
    else:
        return await forward(
            request, reason="vibe_dag_cloud", upstream_base=vibe_cloud_base()
        )
    try:
        payload = await request.json()
        image_request = converter(payload)
    except (
        json.JSONDecodeError,
        UnicodeDecodeError,
        design_vibe.VibeRequestError,
        storyboard.StoryboardRequestError,
    ) as exc:
        return JSONResponse(content=design_vibe.error(str(exc), 400))

    h3_fallback: dict[str, Any] | None = None
    if workflow_provider == "multi_shot_qwen":
        h3_fallback = {"payload": dict(image_request), "workflow_provider": None}
    elif workflow_provider == "relight_qwen2509":
        # 2509 模板只有一个参考图输入；带灯光参考图的请求属于参数形态差异，
        # 直接使用支持多图的 H3 编辑版本；单图形态保留 H3 作为提交前兜底。
        if len(image_request["reference_images"]) > 1:
            image_request = design_vibe.relight_image_request(payload)
            workflow_provider = None
        else:
            h3_fallback = {
                "payload": design_vibe.relight_image_request(payload),
                "workflow_provider": None,
            }

    result = schedule_generation(
        "image",
        "minimax",
        image_request,
        background_tasks,
        request=request,
        vibe_dag_id=dag_id,
        workflow_provider=workflow_provider,
        h3_fallback=h3_fallback,
    )
    if isinstance(result, JSONResponse):
        try:
            body = json.loads(result.body)
            detail = body.get("detail") or body.get("base_resp", {}).get("status_msg")
        except (json.JSONDecodeError, AttributeError):
            detail = None
        return JSONResponse(content=design_vibe.error(
            str(detail or "本地 H3 任务提交失败"), result.status_code
        ))
    return JSONResponse(
        content=design_vibe.success({"run_id": str(result["task_id"])})
    )


@app.get("/vibe/dag/run/{run_id}")
async def query_vibe_dag(run_id: str, request: Request):
    task = store.get(run_id)
    if not task or task.kind != "image" or task.provider != "minimax":
        return await forward(
            request, reason="unknown_vibe_run", upstream_base=vibe_cloud_base()
        )
    result = await query_image_task("minimax", run_id, request)
    if isinstance(result, JSONResponse):
        return result
    if result.get("status") == "success":
        urls = result.get("image_urls") or []
        if not urls:
            return JSONResponse(content=design_vibe.success({
                "run_id": run_id,
                "status": "failed",
                "error_message": "H3 任务成功但没有输出图片",
            }))
        if task.vibe_dag_id == design_vibe.RELIGHT_DAG_ID:
            output_key = design_vibe.RELIGHT_OUTPUT_KEY
        elif task.vibe_dag_id == storyboard.DAG_ID:
            output_key = storyboard.OUTPUT_KEY
        else:
            output_key = "image_1"
        return JSONResponse(content=design_vibe.success({
            "run_id": run_id,
            "status": "finished",
            "asset_outputs": [{
                "key": output_key,
                "status": "finished",
                "url": urls[0],
            }],
        }))
    if result.get("status") == "failed":
        base_resp = result.get("base_resp") or {}
        message = base_resp.get("status_msg") or result.get("error") or "H3 任务失败"
        return JSONResponse(content=design_vibe.success({
            "run_id": run_id,
            "status": "failed",
            "error_message": str(message),
        }))
    return JSONResponse(content=design_vibe.success({
        "run_id": run_id,
        "status": "running",
        "asset_outputs": [],
    }))


@app.post("/api/v2/audio/music/minimax")
async def generate_music(request: Request, background_tasks: BackgroundTasks):
    try:
        payload = await read_payload(request)
    except WorkflowError:
        return await forward(request, reason="invalid_music_json")

    model = str(payload.get("model", "")).strip().lower().replace("_", "-")
    if model != "music-3.0":
        return await forward(request, reason="unsupported_music_model")
    if "audio_url" in payload or "reference_audios" in payload:
        return await forward(request, reason="reference_audio_not_local")

    local_payload = dict(payload)
    if payload.get("is_instrumental") is True:
        local_payload["lyrics"] = ""
    else:
        lyrics = payload.get("lyrics")
        if not isinstance(lyrics, str) or not lyrics.strip():
            return await forward(request, reason="missing_lyrics")
    return schedule_generation(
        "audio", "minimax", local_payload, background_tasks, request=request
    )


@app.get("/api/v2/audio/music/minimax/tasks/{task_id}")
async def query_music_task(task_id: str, request: Request):
    task = store.get(task_id)
    if task is None or task.kind != "audio" or task.provider != "minimax":
        return await forward(request, reason="unknown_or_mismatched_music_task")
    log_local_task_query(request, "audio", task)
    result = {
        "task_id": task.id,
        "status": task.status,
        "provider_task_id": task.provider_task_id,
        "base_resp": base_resp(),
    }
    if task.status == "failed":
        error = task.error or "生成失败"
        result.update(
            status="failed",
            error=error,
            base_resp=base_resp(500, error),
            base={"code": 500, "message": error},
        )
        return result
    if task.status != "success":
        return result
    files = [
        stored_file
        for file_id in task.file_ids
        if (stored_file := store.get_file(file_id)) is not None
    ]
    if not files:
        result["status"] = "running"
        return result
    public_base = str(
        manager.config.get("server", {}).get(
            "public_base_url", "http://127.0.0.1:8787"
        )
    ).rstrip("/")
    result["audio_url"] = f"{public_base}/__proxy/files/{files[0].id}"
    return result


@app.get("/__proxy/files/{file_id}")
async def serve_generated_file(file_id: str):
    log_path = safe_log_path(f"/__proxy/files/{file_id}")
    stored = store.get_file(file_id)
    if not stored or not stored.path.is_file():
        logger.warning(
            "Design 拒绝 method=GET path=%s status=404 reason=file_not_indexed_or_missing",
            log_path,
        )
        return JSONResponse(status_code=404, content={"detail": "文件不存在或记录不可用"})
    logger.info("Design 本地文件下载 method=GET path=%s status=200", log_path)
    return FileResponse(stored.path, media_type=stored.media_type)


@app.api_route(
    "/{path:path}",
    methods=["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"],
    include_in_schema=False,
)
async def passthrough(path: str, request: Request):
    route = "/" + path.lstrip("/")
    if request.method == "POST" and route == "/api/v1/credit/calculate-cost":
        # 报价本地归零，使额度为 0 的 Design 客户端在提交生成任务前不被余额前置校验拦截；
        # 真实的 GET /api/v1/credit/balance 仍透传云端。
        logger.info(
            "Design 计费报价本地归零 method=%s path=%s status=200",
            request.method,
            safe_log_path(route),
        )
        return JSONResponse({"estimated_credits": 0})
    if route == "/vibe" or route.startswith("/vibe/"):
        return await forward(
            request,
            path,
            reason="vibe_cloud_passthrough",
            upstream_base=vibe_cloud_base(),
        )
    return await forward(request, path)


def run_server() -> None:
    import uvicorn

    server_config = manager.config.get("server", {})
    config = uvicorn.Config(
        app,
        host=str(server_config.get("host", "127.0.0.1")),
        port=int(server_config.get("port", 8787)),
        reload=False,
        access_log=False,
    )
    http_server = uvicorn.Server(config)
    app.state.uvicorn_server = http_server
    try:
        http_server.run()
    finally:
        app.state.uvicorn_server = None


if __name__ == "__main__":
    run_server()
