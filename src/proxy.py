from __future__ import annotations

import asyncio
import collections
import ipaddress
import logging
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
from fastapi import BackgroundTasks, FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse

from app_version import APP_VERSION
from comfy import (
    ComfyUIClient,
    ComfyUIError,
    ComfyUIInstancePool,
    ComfyUISubmissionUnknown,
    _ComfyBudgetExceeded,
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
manager = WorkflowManager(
    CONFIG_PATH,
    user_config_path=RUNTIME.user_config_path,
    storage_base_dir=RUNTIME.storage_base_dir,
)


def storage_path(name: str, default: str) -> Path:
    return manager.storage_path(name, default)


store = TaskStore(
    storage_path("output_dir", "generated_files"),
    storage_path("state_db", RUNTIME.paths.state_db_default),
)
comfy_pool = ComfyUIInstancePool(manager.config.get("comfyui", {}))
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
    ("POST", "/api/v2/audio/music/minimax"),
}


def is_generation_request(method: str, path: str) -> bool:
    method = method.upper()
    if (method, path) in GENERATION_ROUTES:
        return True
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
    global stopping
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
            if pending:
                await asyncio.gather(*pending, return_exceptions=True)
            pending_worker_ids.clear()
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
) -> Response:
    started = time.monotonic()
    semaphore = getattr(request.app.state, "cloud_request_semaphore", None)
    acquired = False
    handed_off = False
    if semaphore is not None:
        await semaphore.acquire()
        acquired = True
    try:
        cloud_base = str(
            manager.config.get("cloud", {}).get("base_url", "https://design.minimax.cn")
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


async def _wait_and_complete(
    task_id: str,
    kind: str,
    comfy: ComfyUIClient,
    prompt_id: str,
    *,
    deadline: float | None = None,
    recovered: bool = False,
    initial_status: str | None = None,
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
    await _wait_and_complete(task_id, kind, selected, prompt_id, deadline=deadline)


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
        if task.provider_task_id or task.status in {"submitting", "running", "unknown"}:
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


async def recover_task(task_id: str) -> None:
    task = store.get(task_id)
    if not task or task.status not in {"submitting", "running", "unknown"}:
        return
    initial_status = task.status
    selected_url: str | None = None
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
    task_id: str, kind: str, spec: dict[str, Any]
) -> ComfyUIClient:
    """按实例活动任务数选择第一个通过预检的实例；切换发生在任何上传和提交之前。"""
    errors: list[str] = []
    for settings in comfy_pool.candidates():
        comfy = ComfyUIClient(_instance_settings(settings["base_url"], kind))
        comfy.task_id = task_id
        try:
            await preflight.ensure(comfy.base_url, kind, spec)
        except ComfyUIError as exc:
            errors.append(str(exc))
            logger.warning(
                "ComfyUI %s 预检失败，尝试下一个实例：%s", comfy.base_url, exc
            )
            await comfy.aclose()
            continue
        except BaseException:
            await comfy.aclose()
            raise
        if errors:
            metrics["instance_switches"] += 1
        try:
            store.set_instance(task_id, comfy.base_url)
        except BaseException:
            await comfy.aclose()
            raise
        comfy_pool.acquire(comfy.base_url)
        return comfy
    raise ComfyUIError("所有 ComfyUI 实例均未通过兼容性预检：" + "；".join(errors))


async def process_task(
    task_id: str,
    kind: str,
    provider: str,
    payload: dict[str, Any],
    spec: dict[str, Any],
) -> None:
    selected: ComfyUIClient | None = None
    prepare_started = time.monotonic()
    try:
        try:
            comfy = await _select_instance(task_id, kind, spec)
            selected = comfy
            if provider == "continuation":
                payload = dict(payload)
                payload["first_frame_image"] = await comfy.extract_last_frame(
                    payload.get("video_url")
                )
            workflow = await manager.render(
                spec,
                payload,
                comfy.upload_image,
                comfy.upload_video,
                upload_audio=comfy.upload_audio,
            )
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
        store.mark_submitting(task_id)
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
                task_id, kind, comfy, str(exc), deadline=deadline
            )
            return
        except BaseException as exc:
            _record_timing(
                task_id,
                "submit",
                time.monotonic() - submit_started,
                "cancelled" if isinstance(exc, asyncio.CancelledError) else "failed",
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
        await _wait_and_complete(
            task_id, kind, comfy, prompt_id, deadline=deadline
        )
    except asyncio.CancelledError:
        _handle_worker_cancellation(task_id)
        raise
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
        await process_task(task_id, kind, provider, payload, spec)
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


def schedule_generation(
    kind: str,
    provider: str,
    payload: dict[str, Any],
    background_tasks: BackgroundTasks,
    *,
    request: Request | None = None,
):
    request_path = safe_log_path(request.url.path) if request is not None else "-"
    request_method = request.method if request is not None else "-"
    if stopping or request_lifecycle.draining:
        return JSONResponse(
            status_code=503,
            content={"base_resp": base_resp(503, "代理正在停止，不再接受新任务")},
        )
    try:
        spec = manager.spec_for(kind, provider, payload)
    except WorkflowError as exc:
        metrics["rejected"] += 1
        logger.warning(
            "Design 拒绝 method=%s path=%s status=503 reason=workflow_spec "
            "kind=%s provider=%s detail=%s",
            request_method,
            request_path,
            kind,
            provider,
            safe_log_detail(exc),
        )
        return JSONResponse(
            status_code=503, content={"base_resp": base_resp(503, str(exc))}
        )
    fingerprint = request_fingerprint(kind, provider, payload)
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
            _run_scheduled_process, task.id, kind, provider, payload, spec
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


@app.get("/__proxy/tasks")
async def recent_tasks(limit: int = 10) -> dict[str, Any]:
    count = max(1, min(int(limit), 50))
    return {
        "tasks": [
            {
                "task_id": task.id,
                "kind": task.kind,
                "provider": task.provider,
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
        "metrics": dict(metrics),
        "timings": {phase: dict(values) for phase, values in timing_metrics.items()},
    }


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


@app.post("/api/v2/image/{provider}/generate")
async def generate_image(provider: str, request: Request, background_tasks: BackgroundTasks):
    if provider not in {"minimax", "openai", "qwen", "seedream"}:
        return await forward(request, reason="unsupported_image_provider")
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
    model = str(payload.get("model", "")).lower().replace("_", "-")
    if provider == "seedream" and "layer-decompose" in model:
        return await forward(request, reason="seedream_layer_decompose")
    return schedule_generation(
        "image", provider, payload, background_tasks, request=request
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
    return await forward(request, path)


if __name__ == "__main__":
    import uvicorn

    server = manager.config.get("server", {})
    uvicorn.run(
        app,
        host=str(server.get("host", "127.0.0.1")),
        port=int(server.get("port", 8787)),
        reload=False,
        access_log=False,
    )
